"""Task manager logic: system stats, process sampling, app grouping, and safe termination."""
import os
import signal
import subprocess
import sys
import textwrap
import time
from collections import namedtuple
from pathlib import Path

import psutil
import pytest

from richy.taskman import model


Net = namedtuple("Net", "bytes_sent bytes_recv")
Temp = namedtuple("Temp", "label current high critical")


# ---- formatting ---------------------------------------------------------------------------------
@pytest.mark.parametrize("n,text", [(0, "0 B"), (1023, "1023 B"), (1024, "1.0 KB"), (1536, "1.5 KB"),
                                     (5 * 1024 ** 2, "5.0 MB"), (3 * 1024 ** 3, "3.0 GB"),
                                     (2 * 1024 ** 4, "2.0 TB")])
def test_fmt_bytes(n, text):
    assert model.fmt_bytes(n) == text


def test_fmt_rate_and_duration():
    assert model.fmt_rate(2048) == "2.0 KB/s"
    assert model.fmt_duration(59) == "0m"
    assert model.fmt_duration(3600 * 5 + 60 * 7) == "5h 7m"
    assert model.fmt_duration(86400 * 2 + 3600 * 3) == "2d 3h"


# ---- systemd scope names -> application ids -----------------------------------------------------
@pytest.mark.parametrize("cgroup,app_id", [
    ("0::/user.slice/user-1000.slice/user@1000.service/app.slice/app-flatpak-org.mozilla.firefox-4242.scope",
     "org.mozilla.firefox"),
    ("0::/user.slice/user-1000.slice/user@1000.service/app.slice/app-org.kde.dolphin@a1b2c3.service",
     "org.kde.dolphin"),
    ("0::/user.slice/user-1000.slice/user@1000.service/app.slice/app-gnome-vlc-9981.scope", "vlc"),
    ("0::/user.slice/user-1000.slice/user@1000.service/app.slice/app-steam@autostart.service", "steam"),
    (r"0::/user.slice/user-1000.slice/user@1000.service/app.slice/app-heroic\x2dgames-77.scope", "heroic-games"),
    ("0::/system.slice/sshd.service", None),
    ("0::/user.slice/user-1000.slice/session-2.scope", None),
    ("", None),
])
def test_scope_app_id(cgroup, app_id):
    assert model.scope_app_id(cgroup) == app_id


# ---- desktop entries ----------------------------------------------------------------------------
def write_desktop(d: Path, fname, name, exec_, icon="", extra=""):
    (d / fname).write_text(f"[Desktop Entry]\nType=Application\nName={name}\nExec={exec_}\nIcon={icon}\n{extra}\n")


def test_desktop_entries_read_name_icon_and_executable_names(tmp_path):
    write_desktop(tmp_path, "firefox.desktop", "Firefox", "/usr/lib/firefox/firefox %u", "firefox")
    write_desktop(tmp_path, "vlc.desktop", "VLC media player", "env QT_X11=1 vlc --started-from-file %U", "vlc")
    write_desktop(tmp_path, "chiaki.desktop", "Chiaki", "flatpak run io.github.streetpea.Chiaki4deck", "chiaki")
    write_desktop(tmp_path, "hidden.desktop", "Hidden", "hidden", extra="NoDisplay=true")
    entries = model.desktop_entries([tmp_path])
    assert entries["firefox"].name == "Firefox" and "firefox" in entries["firefox"].exec_names
    assert entries["vlc"].exec_names >= {"vlc"} and "env" not in entries["vlc"].exec_names
    assert "io.github.streetpea.Chiaki4deck" in entries["chiaki"].exec_names
    assert "hidden" not in entries


def test_desktop_entries_survive_a_broken_file(tmp_path):
    (tmp_path / "broken.desktop").write_bytes(b"\xff\xfe not an ini file \x00")
    write_desktop(tmp_path, "ok.desktop", "OK", "ok")
    assert list(model.desktop_entries([tmp_path])) == ["ok"]


# ---- grouping -----------------------------------------------------------------------------------
def P(pid, ppid, name, cpu=0.0, rss=0, cgroup="", cmd=None, user="me", started=1.0):
    return model.Proc(pid=pid, ppid=ppid, name=name, cmdline=cmd or [name], user=user, cpu=cpu, rss=rss,
                      mem_percent=0.0, threads=1, started=started, status="running", cgroup=cgroup)


def entries_for(tmp_path):
    write_desktop(tmp_path, "firefox.desktop", "Firefox", "firefox %u", "firefox")
    write_desktop(tmp_path, "org.kde.dolphin.desktop", "Dolphin", "dolphin %u", "system-file-manager")
    write_desktop(tmp_path, "steam.desktop", "Steam", "/usr/bin/steam %U", "steam")
    return model.desktop_entries([tmp_path])


def test_group_apps_sums_children_by_scope_and_by_executable_name(tmp_path):
    entries = entries_for(tmp_path)
    scope = "0::/user.slice/user-1000.slice/user@1000.service/app.slice/app-firefox-100.scope"
    procs = [
        P(100, 1, "firefox", cpu=10, rss=300, cgroup=scope),
        P(101, 100, "Web Content", cpu=5, rss=200, cgroup=scope),
        P(102, 100, "RDD Process", cpu=1, rss=50, cgroup=scope),
        P(200, 1, "dolphin", cpu=2, rss=80),                       # no scope: matched by executable name
        P(201, 200, "kio_thumbnail", cpu=1, rss=20),               # no match of its own: inherits the parent's app
        P(300, 1, "sshd", cpu=0, rss=10),                          # not an app at all
    ]
    groups = {g.id: g for g in model.group_apps(procs, entries)}
    assert set(groups) == {"firefox", "org.kde.dolphin"}
    ff = groups["firefox"]
    assert ff.name == "Firefox" and ff.icon == "firefox" and sorted(ff.pids) == [100, 101, 102]
    assert ff.cpu == 16 and ff.rss == 550
    assert sorted(groups["org.kde.dolphin"].pids) == [200, 201]
    assert groups["org.kde.dolphin"].cpu == 3


def test_group_apps_sorts_busiest_first_and_names_unknown_scopes_by_their_id(tmp_path):
    entries = entries_for(tmp_path)
    scope = "0::/x/app.slice/app-flatpak-org.example.Thing-5.scope"
    procs = [P(10, 1, "firefox", cpu=1, rss=1), P(20, 1, "thing", cpu=50, rss=1, cgroup=scope)]
    groups = model.group_apps(procs, entries)
    assert [g.id for g in groups] == ["org.example.Thing", "firefox"]
    assert groups[0].name == "org.example.Thing"


def test_apps_started_from_the_dock_are_not_swallowed_into_the_dock_group(tmp_path):
    # children of the dock inherit its systemd unit: ending "RichyOS XMB" must not close Firefox and every game with it
    write_desktop(tmp_path, "richy-xmb.desktop", "RichyOS XMB", "richy-xmb", "richy-logo")
    entries = entries_for(tmp_path)
    dock = "0::/user.slice/user-1000.slice/user@1000.service/app.slice/app-richy\\x2dxmb@autostart.service"
    procs = [
        P(10, 1, "python3", cmd=["python3", "/usr/bin/richy-xmb"], cgroup=dock),
        P(11, 10, "firefox", cgroup=dock),
        P(12, 10, "some-game", cgroup=dock),              # unknown program started from the dock
    ]
    groups = {g.id: g for g in model.group_apps(procs, entries)}
    assert sorted(groups["richy-xmb"].pids) == [10]
    assert sorted(groups["firefox"].pids) == [11]
    assert all(12 not in g.pids for g in groups.values())


def test_group_apps_tolerates_a_parent_cycle(tmp_path):
    entries = entries_for(tmp_path)
    procs = [P(1, 2, "a"), P(2, 1, "b")]
    assert model.group_apps(procs, entries) == []


# ---- protection ---------------------------------------------------------------------------------
@pytest.mark.parametrize("proc", [
    P(1, 0, "systemd"), P(2, 0, "kthreadd"), P(77, 2, "kworker/0:1"),
    P(500, 1, "kwin_wayland"), P(501, 1, "plasmashell"), P(502, 1, "sddm-helper"),
    P(503, 1, "dbus-daemon"), P(504, 1, "pipewire"), P(505, 1, "wireplumber"),
    P(os.getpid(), 1, "python"),
])
def test_protected_processes(proc):
    assert model.protected_reason(proc)


def test_ordinary_apps_are_not_protected():
    assert model.protected_reason(P(9999, 1, "firefox")) is None


# ---- sampling and termination on real processes -------------------------------------------------
@pytest.fixture
def child():
    p = subprocess.Popen(["sleep", "60"])
    yield p
    if p.poll() is None:
        p.kill()
    p.wait()


def test_sampler_lists_a_real_child_with_sane_fields(child):
    s = model.Sampler()
    s.processes()                                    # first call primes the per-process CPU counters
    procs = {p.pid: p for p in s.processes()}
    me = procs[os.getpid()]
    c = procs[child.pid]
    assert c.name == "sleep" and c.ppid == os.getpid() and c.cmdline == ["sleep", "60"]
    assert c.rss > 0 and 0 <= c.cpu and c.threads >= 1 and c.started > 0
    assert me.name and me.user


def test_sampler_cpu_percent_sees_a_busy_process():
    busy = subprocess.Popen([sys.executable, "-c", "while True: pass"])
    try:
        s = model.Sampler()
        s.processes()
        time.sleep(0.6)
        got = {p.pid: p for p in s.processes()}[busy.pid]
        assert got.cpu > 30
    finally:
        busy.kill()
        busy.wait()


def test_sampler_skips_processes_that_vanish(monkeypatch, child):
    real = psutil.Process.name

    def flaky(self):
        if self.pid == child.pid:
            raise psutil.NoSuchProcess(self.pid)
        return real(self)
    monkeypatch.setattr(psutil.Process, "name", flaky)
    pids = [p.pid for p in model.Sampler().processes()]
    assert child.pid not in pids and os.getpid() in pids


def test_terminate_stops_a_process_and_reports_success(child):
    started = psutil.Process(child.pid).create_time()
    res = model.terminate(child.pid, started)
    assert res.ok, res.reason
    assert child.wait(timeout=5) == -signal.SIGTERM


def test_terminate_refuses_when_the_pid_now_belongs_to_a_different_process(child):
    res = model.terminate(child.pid, psutil.Process(child.pid).create_time() + 500)
    assert not res.ok and "changed" in res.reason
    assert child.poll() is None


def test_terminate_refuses_protected_and_missing_processes():
    assert not model.terminate(1, None).ok
    assert "protected" in model.terminate(os.getpid(), None).reason.lower()
    gone = subprocess.Popen(["true"])
    gone.wait()
    assert "not running" in model.terminate(gone.pid, None).reason.lower()


def test_terminate_reports_permission_problems_plainly(monkeypatch, child):
    def deny(self, sig):
        raise psutil.AccessDenied(self.pid)
    monkeypatch.setattr(psutil.Process, "send_signal", deny)
    res = model.terminate(child.pid, None)
    assert not res.ok and "permission" in res.reason.lower()


def test_force_kills_what_ignores_a_polite_request():
    code = textwrap.dedent("""
        import signal, time, sys
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        print("ready", flush=True)
        time.sleep(60)
    """)
    p = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
    try:
        assert p.stdout.readline().strip() == "ready"
        assert model.terminate(p.pid, None).ok
        time.sleep(0.3)
        assert p.poll() is None                       # SIGTERM was ignored, the request itself succeeded
        assert model.terminate(p.pid, None, force=True).ok
        assert p.wait(timeout=5) == -signal.SIGKILL
    finally:
        if p.poll() is None:
            p.kill()
        p.wait()


def test_terminate_group_ends_every_member_and_skips_protected_ones():
    kids = [subprocess.Popen(["sleep", "60"]) for _ in range(3)]
    try:
        procs = [P(k.pid, os.getpid(), "sleep", started=psutil.Process(k.pid).create_time()) for k in kids]
        procs.append(P(os.getpid(), 1, "pytest", started=psutil.Process().create_time()))
        res = model.terminate_group(procs)
        assert res.ended == 3 and res.skipped == 1 and res.failed == 0
        for k in kids:
            assert k.wait(timeout=5) == -signal.SIGTERM
    finally:
        for k in kids:
            if k.poll() is None:
                k.kill()
            k.wait()


# ---- system statistics --------------------------------------------------------------------------
def test_system_stats_have_every_field_with_sane_values():
    s = model.Sampler()
    s.stats()
    st = s.stats()
    assert 0 <= st["cpu"] <= 100 and len(st["cores"]) == st["core_count"] >= 1
    assert st["mem_total"] > 0 and 0 <= st["mem_percent"] <= 100 and st["mem_used"] <= st["mem_total"]
    assert st["uptime"] > 0 and len(st["load"]) == 3
    assert isinstance(st["disks"], list) and all({"mount", "total", "used", "percent"} <= d.keys() for d in st["disks"])
    assert isinstance(st["temps"], list) and isinstance(st["battery"], (dict, type(None)))


def test_network_rate_comes_from_two_counter_readings():
    readings = iter([Net(1000, 2000),
                     Net(1000 + 4096, 2000 + 10240)])
    clock = iter([100.0, 102.0])
    s = model.Sampler(clock=lambda: next(clock), net_counters=lambda: next(readings))
    first = s.stats()
    assert first["net_up"] == 0 and first["net_down"] == 0       # nothing to compare with yet
    second = s.stats()
    assert second["net_up"] == pytest.approx(2048) and second["net_down"] == pytest.approx(5120)


def test_a_counter_reset_never_shows_a_negative_rate():
    readings = iter([Net(5000, 5000),
                     Net(10, 10)])
    clock = iter([1.0, 2.0])
    s = model.Sampler(clock=lambda: next(clock), net_counters=lambda: next(readings))
    s.stats()
    st = s.stats()
    assert st["net_up"] == 0 and st["net_down"] == 0


def test_gpu_busy_percent_is_read_from_sysfs_when_present(tmp_path):
    card = tmp_path / "card0/device"
    card.mkdir(parents=True)
    (card / "gpu_busy_percent").write_text("37\n")
    assert model.gpu_busy(tmp_path) == 37
    assert model.gpu_busy(tmp_path / "nothing") is None
    (card / "gpu_busy_percent").write_text("garbage")
    assert model.gpu_busy(tmp_path) is None


def test_hottest_temperature_prefers_cpu_sensors():
    temps = {"nvme": [Temp("Composite", 71.0, 80, 90)],
             "coretemp": [Temp("Package id 0", 58.0, 90, 100),
                          Temp("Core 0", 55.0, 90, 100)],
             "iwlwifi": [Temp("", 44.0, None, None)]}
    flat = model.flatten_temps(temps)
    assert {"label": "coretemp Package id 0", "current": 58.0} in flat
    assert model.cpu_temp(flat) == 58.0
    assert model.cpu_temp([]) is None


@pytest.mark.parametrize("name", ["kwin_wayland_wrapper", "startplasma-wayland", "plasma_session", "ksmserver",
                                  "kglobalacceld", "plasma-ksplash", "Xwayland"])
def test_the_desktop_session_processes_are_protected_too(name):
    p = P(4321, 1000, name)
    assert model.protected_reason(p)
