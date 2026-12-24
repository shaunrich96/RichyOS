import json

import pytest

from richy import apps, updater, androidrun


class FakeRun:
    """Records every command; `answers` maps a command prefix to (returncode, stdout)."""
    def __init__(self, answers=None):
        self.calls, self.answers = [], answers or {}

    def __call__(self, argv):
        self.calls.append(list(argv))
        for prefix, result in self.answers.items():
            if " ".join(argv).startswith(prefix):
                return result
        return (0, "")


# ---- the catalog --------------------------------------------------------------------------------
def test_catalog_has_every_requested_app_with_the_right_source():
    by = {a.id: a for a in apps.CATALOG}
    assert by["steam"].source == "pacman" and by["steam"].ref == "steam"
    for name, ref in (("heroic", "com.heroicgameslauncher.hgl"), ("discord", "com.discordapp.Discord"),
                      ("vlc", "org.videolan.VLC"), ("qbittorrent", "org.qbittorrent.qBittorrent"),
                      ("chiaki", "io.github.streetpea.Chiaki4deck"), ("xemu", "app.xemu.xemu")):
        assert by[name].source == "flatpak" and by[name].ref == ref
    assert by["simpmusic"].source == "aur" and by["simpmusic"].ref == "simpmusic-bin"
    assert by["waydroid"].source == "pacman" and by["waydroid"].ref == "waydroid"


def test_only_flatpak_apps_are_auto_installed_and_auto_updated():
    assert {a.id for a in apps.flatpak_apps()} == {"heroic", "discord", "vlc", "qbittorrent", "chiaki", "xemu"}


# ---- updater ------------------------------------------------------------------------------------
def test_ensure_flathub_adds_the_system_remote_idempotently():
    r = FakeRun()
    updater.ensure_flathub(r)
    assert r.calls == [["flatpak", "remote-add", "--system", "--if-not-exists", "flathub", apps.FLATHUB_URL]]


def test_install_missing_installs_only_what_is_absent_non_interactively():
    r = FakeRun({"flatpak list": (0, "org.videolan.VLC\ncom.discordapp.Discord\n")})
    done = updater.install_missing(r)
    assert "org.videolan.VLC" not in done and "com.discordapp.Discord" not in done
    installs = [c for c in r.calls if c[:2] == ["flatpak", "install"]]
    assert installs and all(c[2:6] == ["--system", "-y", "--noninteractive", "flathub"] for c in installs)
    assert {c[-1] for c in installs} == set(done) == {"com.heroicgameslauncher.hgl", "org.qbittorrent.qBittorrent",
                                                       "io.github.streetpea.Chiaki4deck", "app.xemu.xemu"}


def test_xemu_gets_access_to_the_games_folder_after_install():
    r = FakeRun()
    updater.install_missing(r)
    override = ["flatpak", "override", "--system", "--filesystem=~/Games", "app.xemu.xemu"]
    assert override in r.calls
    assert r.calls.index(override) > r.calls.index(["flatpak", "install", "--system", "-y", "--noninteractive",
                                                      "flathub", "app.xemu.xemu"])


def test_a_failed_install_does_not_stop_the_others_and_is_reported():
    r = FakeRun({"flatpak install --system -y --noninteractive flathub org.videolan.VLC": (1, "boom")})
    failed = []
    done = updater.install_missing(r, failed=failed)
    assert failed == ["org.videolan.VLC"] and "org.qbittorrent.qBittorrent" in done


def test_update_flatpaks_runs_one_noninteractive_update():
    r = FakeRun()
    assert updater.update_flatpaks(r) == 0
    assert r.calls == [["flatpak", "update", "--system", "-y", "--noninteractive"]]


def test_config_defaults_to_never_upgrading_the_base_system_unattended(tmp_path):
    assert updater.load_config(tmp_path / "missing.conf") == updater.Config(auto_flatpak=True, auto_system=False)
    p = tmp_path / "update.conf"
    p.write_text("# comment\nAUTO_SYSTEM=true\nAUTO_FLATPAK=false\n")
    assert updater.load_config(p) == updater.Config(auto_flatpak=False, auto_system=True)


def test_auto_runs_flatpaks_by_default_and_the_system_upgrade_only_when_enabled():
    r = FakeRun()
    assert updater.auto(r, updater.Config(auto_flatpak=True, auto_system=False, auto_richyos=False)) == 0
    assert ["pacman", "-Syu", "--noconfirm"] not in r.calls
    assert ["flatpak", "update", "--system", "-y", "--noninteractive"] in r.calls
    r2 = FakeRun()
    updater.auto(r2, updater.Config(auto_flatpak=True, auto_system=True, auto_richyos=False))
    assert ["pacman", "-Syu", "--noconfirm"] in r2.calls


def test_auto_returns_nonzero_if_any_step_failed_so_systemd_retries():
    r = FakeRun({"flatpak update": (1, "offline")})
    assert updater.auto(r, updater.Config(True, False, False)) != 0


def test_pending_system_updates_parse_checkupdates_and_treat_exit_2_as_none():
    assert updater.pending_system(FakeRun({"checkupdates": (2, "")})) == []
    out = "linux 6.12.1-1 -> 6.12.2-1\nmesa 25.0-1 -> 25.1-1\n"
    assert updater.pending_system(FakeRun({"checkupdates": (0, out)})) == ["linux 6.12.1-1 -> 6.12.2-1",
                                                                             "mesa 25.0-1 -> 25.1-1"]


def test_aur_outdated_compares_installed_with_the_aur_version():
    newer = lambda old, new: new > old       # noqa: E731  (stand-in for vercmp)
    fetch = lambda names: {"simpmusic-bin": "2.1.0-1"}
    assert updater.aur_outdated({"simpmusic-bin": "2.0.0-1"}, fetch, newer) == [("simpmusic-bin", "2.0.0-1", "2.1.0-1")]
    assert updater.aur_outdated({"simpmusic-bin": "2.1.0-1"}, fetch, newer) == []
    assert updater.aur_outdated({"simpmusic-bin": "2.0.0-1"}, lambda n: {}, newer) == []


def test_aur_version_fetch_reads_the_rpc_json(monkeypatch):
    class Resp:
        def read(self):
            return json.dumps({"results": [{"Name": "simpmusic-bin", "Version": "2.1.0-1"}]}).encode()

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False
    seen = []
    monkeypatch.setattr("urllib.request.urlopen", lambda url, timeout=0: seen.append(url) or Resp())
    assert updater.fetch_aur_versions(["simpmusic-bin"]) == {"simpmusic-bin": "2.1.0-1"}
    assert "rpc" in seen[0] and "simpmusic-bin" in seen[0]


def test_main_dry_run_prints_the_plan_without_running_anything(capsys):
    assert updater.main(["auto", "--dry-run"]) == 0
    plan = json.loads(capsys.readouterr().out)
    assert ["flatpak", "update", "--system", "-y", "--noninteractive"] in plan


def test_installed_aur_apps_are_found_even_though_they_come_from_our_own_repo():
    # simpmusic-bin is built into the local [richy] repo, so `pacman -Qm` (packages in no sync database) never lists it
    def run(argv):
        if argv == ["pacman", "-Qm"]:
            return 0, ""
        if argv[:2] == ["pacman", "-Q"] and "simpmusic-bin" in argv:
            return 0, "simpmusic-bin 1.2.3-1\n"
        return 1, ""
    assert updater.installed_aur(run) == {"simpmusic-bin": "1.2.3-1"}


def test_aur_action_upgrades_the_installed_aur_apps_by_name(monkeypatch, capsys):
    # `paru -Sua` skips packages that a sync database (our [richy] repo) also carries, so SimpMusic would never update
    monkeypatch.setattr(updater, "installed_aur", lambda run: {"simpmusic-bin": "1.2.3-1"})
    assert updater.main(["aur", "--dry-run"]) == 0
    plan = json.loads(capsys.readouterr().out.splitlines()[-1])
    assert plan == [["paru", "-S", "--aur", "--needed", "simpmusic-bin"]]


def test_system_update_shows_pacmans_output_and_questions(tmp_path, monkeypatch, capfd):
    # output captured instead of shown makes `sudo richy-update system` look hung at pacman's [Y/n]
    stub = tmp_path / "bin/pacman"
    stub.parent.mkdir()
    stub.write_text("#!/bin/sh\necho 'Proceed with installation? [Y/n]'\necho 'error: boom' >&2\nexit 3\n")
    stub.chmod(0o755)
    monkeypatch.setenv("PATH", f"{stub.parent}:/usr/bin:/bin")
    assert updater.main(["system"]) == 3
    seen = capfd.readouterr()
    assert "Proceed with installation? [Y/n]" in seen.out and "error: boom" in seen.err


# ---- Android (Waydroid) -------------------------------------------------------------------------
APP_LIST = "Name: Files\npackageName: com.android.documentsui\ncategories:\nName: Calc\npackageName: com.android.calculator2\n"


def test_parse_app_list_and_status():
    assert androidrun.parse_app_list(APP_LIST) == {"com.android.documentsui", "com.android.calculator2"}
    assert androidrun.session_running("Session:\tRUNNING\nContainer:\tRUNNING\n") is True
    assert androidrun.session_running("Session:\tSTOPPED\nContainer:\tFROZEN\n") is False


def make_android(tmp_path, answers, initialized=True, statuses=("Session:\tRUNNING\n",), which=True):
    root = tmp_path / "waydroid"
    root.mkdir()
    if initialized:
        (root / "waydroid.cfg").write_text("[waydroid]\n")
    r = FakeRun(answers)
    popen_calls = []
    it = iter(statuses)

    def status_run(argv):
        if argv[:2] == ["waydroid", "status"]:
            r.calls.append(list(argv))
            return (0, next(it, statuses[-1]))
        return r(argv)
    ar = androidrun.Android(run=status_run, popen=lambda a: popen_calls.append(a), root=root,
                            sleep=lambda s: None, which=lambda n: "/usr/bin/waydroid" if which else None)
    return ar, r, popen_calls


def test_install_apk_installs_then_launches_the_new_package(tmp_path):
    lists = iter([(0, APP_LIST), (0, APP_LIST + "Name: Game\npackageName: org.example.game\n")])
    ar, r, popen = make_android(tmp_path, {})
    ar.run_orig = ar.run
    ar.run = lambda argv: next(lists) if argv[:3] == ["waydroid", "app", "list"] else ar.run_orig(argv)
    ar.install_apk("/home/u/Game.apk")
    cmds = [c for c in r.calls]
    assert ["waydroid", "app", "install", "/home/u/Game.apk"] in cmds
    assert ["waydroid", "app", "launch", "org.example.game"] in cmds


def test_an_uninitialised_waydroid_is_initialised_with_polkit_first_without_google_services(tmp_path):
    ar, r, _ = make_android(tmp_path, {}, initialized=False)
    ar.ensure_ready()
    assert r.calls[0] == ["pkexec", "waydroid", "init"]
    assert not any("GAPPS" in " ".join(c) for c in r.calls)         # vanilla LineageOS image: no Play Services


def test_a_stopped_session_is_started_in_the_background_and_waited_for(tmp_path):
    ar, r, popen = make_android(tmp_path, {}, statuses=("Session:\tSTOPPED\n", "Session:\tSTOPPED\n", "Session:\tRUNNING\n"))
    ar.ensure_ready()
    assert popen == [["waydroid", "session", "start"]]


def test_a_session_that_never_starts_gives_a_readable_error_mentioning_binder(tmp_path):
    ar, r, popen = make_android(tmp_path, {}, statuses=("Session:\tSTOPPED\n",))
    with pytest.raises(androidrun.AndroidError) as e:
        ar.ensure_ready(timeout=3)
    msg = str(e.value).lower()
    assert "binder" in msg and "6.12" in msg and "linux-zen" in msg


def test_missing_waydroid_is_a_readable_error(tmp_path):
    ar, r, _ = make_android(tmp_path, {}, which=False)
    with pytest.raises(androidrun.AndroidError) as e:
        ar.ensure_ready()
    assert "waydroid" in str(e.value).lower()


def test_open_ui_shows_the_full_android_ui(tmp_path):
    ar, r, _ = make_android(tmp_path, {})
    ar.show_ui()
    assert ["waydroid", "show-full-ui"] in r.calls


def test_check_report_lists_system_and_aur_updates_and_formats_a_notification():
    r = FakeRun({"checkupdates": (0, "mesa 1 -> 2\n")})
    rep = updater.check_report(r, {"simpmusic-bin": "1-1"}, lambda n: {"simpmusic-bin": "2-1"}, lambda a, b: b > a)
    assert rep == {"system": ["mesa 1 -> 2"], "aur": [("simpmusic-bin", "1-1", "2-1")]}
    text = updater.summarize(rep)
    assert "1 system" in text and "simpmusic-bin" in text
    assert updater.summarize({"system": [], "aur": []}) == ""
