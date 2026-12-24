import json
import os
import socket
import struct
import threading
from pathlib import Path

import pytest

from richy import presence


# ---- a fake Discord: the same unix-socket framing the real client speaks -----------------------------------------

class FakeDiscord:
    def __init__(self, path: Path, ready=True):
        self.path, self.ready = path, ready
        self.frames, self.handshakes = [], []
        self.srv = socket.socket(socket.AF_UNIX)
        self.srv.bind(str(path))
        self.srv.listen(4)
        self.conns = []
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    def _read(self, conn, n):
        buf = b""
        while len(buf) < n:
            chunk = conn.recv(n - len(buf))
            if not chunk:
                raise EOFError
            buf += chunk
        return buf

    def _serve(self):
        while True:
            try:
                conn, _ = self.srv.accept()
            except OSError:
                return
            self.conns.append(conn)
            threading.Thread(target=self._client, args=(conn,), daemon=True).start()

    def _client(self, conn):
        try:
            while True:
                op, ln = struct.unpack("<II", self._read(conn, 8))
                data = json.loads(self._read(conn, ln))
                if op == presence.OP_HANDSHAKE:
                    self.handshakes.append(data)
                    if self.ready:
                        conn.sendall(presence.encode(presence.OP_FRAME, {"cmd": "DISPATCH", "evt": "READY",
                                                                         "data": {"v": 1}}))
                else:
                    self.frames.append(data)
                    conn.sendall(presence.encode(presence.OP_FRAME, {"cmd": data.get("cmd"), "evt": None,
                                                                     "nonce": data.get("nonce"), "data": {}}))
        except (EOFError, OSError):
            return

    def drop_clients(self):
        for c in self.conns:
            try:
                c.shutdown(socket.SHUT_RDWR)
                c.close()
            except OSError:
                pass
        self.conns.clear()

    def close(self):
        self.drop_clients()
        self.srv.close()


@pytest.fixture
def runtime(tmp_path):
    d = tmp_path / "run"
    d.mkdir()
    return d


def wait_for(cond, timeout=2.0):
    import time
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.01)
    return cond()


# ---- framing -----------------------------------------------------------------------------------------------------

def test_frames_are_little_endian_opcode_length_then_json():
    raw = presence.encode(presence.OP_HANDSHAKE, {"v": 1, "client_id": "123"})
    op, ln = struct.unpack("<II", raw[:8])
    assert op == 0 and ln == len(raw) - 8 and json.loads(raw[8:]) == {"v": 1, "client_id": "123"}


def test_decode_returns_none_until_a_whole_frame_has_arrived():
    raw = presence.encode(presence.OP_FRAME, {"a": 1})
    assert presence.decode(raw[:5]) is None and presence.decode(raw[:-1]) is None
    op, payload, rest = presence.decode(raw + b"xyz")
    assert (op, payload, rest) == (presence.OP_FRAME, {"a": 1}, b"xyz")


# ---- finding Discord's socket ------------------------------------------------------------------------------------

def test_socket_candidates_cover_native_flatpak_and_snap_installs(tmp_path):
    env = {"XDG_RUNTIME_DIR": str(tmp_path)}
    names = [str(p.relative_to(tmp_path)) for p in presence.socket_candidates(env)]
    assert names[0] == "discord-ipc-0" and "discord-ipc-9" in names
    assert "app/com.discordapp.Discord/discord-ipc-0" in names
    assert "snap.discord/discord-ipc-0" in names


def test_no_runtime_dir_means_no_candidates():
    assert presence.socket_candidates({}) == []


# ---- the IPC client ----------------------------------------------------------------------------------------------

def test_connect_does_the_handshake_with_the_client_id_and_waits_for_ready(runtime):
    srv = FakeDiscord(runtime / "discord-ipc-0")
    d = presence.Discord("4242", env={"XDG_RUNTIME_DIR": str(runtime)})
    assert d.connect() is True
    assert srv.handshakes == [{"v": 1, "client_id": "4242"}]
    d.close()
    srv.close()


def test_connect_finds_the_flatpak_socket_when_the_native_one_is_absent(runtime):
    (runtime / "app/com.discordapp.Discord").mkdir(parents=True)
    srv = FakeDiscord(runtime / "app/com.discordapp.Discord/discord-ipc-0")
    d = presence.Discord("1", env={"XDG_RUNTIME_DIR": str(runtime)})
    assert d.connect() is True
    d.close()
    srv.close()


def test_connect_is_false_when_discord_is_not_running(runtime):
    assert presence.Discord("1", env={"XDG_RUNTIME_DIR": str(runtime)}).connect() is False


def test_connect_is_false_when_discord_never_answers_the_handshake(runtime):
    srv = FakeDiscord(runtime / "discord-ipc-0", ready=False)
    d = presence.Discord("1", env={"XDG_RUNTIME_DIR": str(runtime)}, timeout=0.2)
    assert d.connect() is False
    srv.close()


def test_set_activity_sends_the_activity_and_our_pid(runtime):
    srv = FakeDiscord(runtime / "discord-ipc-0")
    d = presence.Discord("1", env={"XDG_RUNTIME_DIR": str(runtime)})
    d.connect()
    assert d.set_activity({"details": "Zelda"}, pid=77) is True
    assert wait_for(lambda: srv.frames)
    f = srv.frames[0]
    assert f["cmd"] == "SET_ACTIVITY" and f["args"] == {"pid": 77, "activity": {"details": "Zelda"}} and f["nonce"]
    d.set_activity(None, pid=77)
    assert wait_for(lambda: len(srv.frames) == 2)
    assert srv.frames[1]["args"]["activity"] is None
    d.close()
    srv.close()


def test_set_activity_reports_failure_after_discord_goes_away_and_reconnects_later(runtime):
    srv = FakeDiscord(runtime / "discord-ipc-0")
    d = presence.Discord("1", env={"XDG_RUNTIME_DIR": str(runtime)})
    d.connect()
    srv.drop_clients()
    results = [d.set_activity({"details": "x"}, pid=1) for _ in range(3)]
    assert results[-1] is False and not d.connected
    assert d.connect() is True and d.set_activity({"details": "x"}, pid=1) is True
    d.close()
    srv.close()


# ---- the activity card -------------------------------------------------------------------------------------------

def test_activity_shows_the_game_the_system_and_when_it_started():
    a = presence.build_activity(presence.Game("Super Metroid", "Super Nintendo"), started=1700000000)
    assert a["details"] == "Super Metroid" and a["state"] == "Super Nintendo"
    assert a["timestamps"] == {"start": 1700000000}
    assert a["assets"]["large_text"] == "RichyOS"


def test_activity_fields_respect_discords_2_to_128_character_limits():
    long = presence.build_activity(presence.Game("x" * 300, "y" * 300), started=1)
    assert len(long["details"]) == 128 and len(long["state"]) == 128
    short = presence.build_activity(presence.Game("Q", None), started=1)
    assert len(short["details"]) >= 2 and short["state"] == "RichyOS"


# ---- recognising games from running programs ---------------------------------------------------------------------

def detect(argvs, steam=None):
    return presence.detect_games([(100 + i, a) for i, a in enumerate(argvs)], steam_name=steam or (lambda appid: None))


def test_builtin_player_uses_the_cleaned_rom_name_and_the_system_it_belongs_to():
    games = detect([["/usr/bin/python", "/usr/bin/richy-player", "--fullscreen", "--system", "snes", "--core",
                     "/usr/lib/libretro/snes9x_libretro.so", "/home/u/Games/ROMs/snes/Super Metroid (USA) [!].sfc"]])
    assert [(g.name, g.system) for g in games] == [("Super Metroid", "Super Nintendo")]


def test_game_boy_color_roms_are_not_mistaken_for_game_boy():
    games = detect([["python", "/usr/bin/richy-player", "--core", "/x/gambatte_libretro.so", "/r/Pokemon Gold.gbc"]])
    assert games[0].system == "Game Boy Color"


def test_pcsx2_dolphin_ppsspp_and_xemu_are_recognised():
    games = detect([
        ["pcsx2-qt", "-batch", "-fullscreen", "--", "/g/Gran Turismo 4 (USA).iso"],
        ["dolphin-emu", "--batch", "--exec=/g/Super Mario Galaxy.rvz", "--config=Dolphin.Display.Fullscreen=True"],
        ["/usr/bin/PPSSPPSDL", "--fullscreen", "/g/Patapon.cso"],
        ["xemu", "-full-screen", "-dvd_path", "/g/Halo.xiso"],
    ])
    assert [(g.name, g.system) for g in games] == [
        ("Gran Turismo 4", "PlayStation 2"), ("Super Mario Galaxy", "Nintendo Wii"),
        ("Patapon", "PlayStation Portable"), ("Halo", "Xbox")]


def test_pcsx2_without_a_game_is_just_the_launcher_not_a_game():
    assert detect([["pcsx2-qt"], ["dolphin-emu"], ["xemu"], ["Vita3K"], ["richy-player"]]) == []


def test_vita3k_shows_the_title_id_it_was_asked_to_run():
    games = detect([["Vita3K", "--fullscreen", "-r", "PCSE00005"]])
    assert games[0].system == "PlayStation Vita" and "PCSE00005" in games[0].name


def test_steam_games_are_named_from_their_app_id():
    argv = ["/home/u/.local/share/Steam/ubuntu12_32/reaper", "SteamLaunch", "AppId=1245620", "--",
            "/home/u/.local/share/Steam/ubuntu12_32/steam-launch-wrapper", "--", "proton", "waitforexitandrun", "elden.exe"]
    games = detect([argv], steam=lambda appid: {"1245620": "ELDEN RING"}.get(appid))
    assert [(g.name, g.system) for g in games] == [("ELDEN RING", "Steam")]


def test_steam_game_with_an_unknown_name_still_shows_up():
    games = detect([["reaper", "SteamLaunch", "AppId=999", "--", "x"]])
    assert games[0].name == "Steam game 999"


def test_windows_programs_run_through_umu_use_the_exe_name_but_installers_are_ignored():
    games = detect([["/usr/bin/python", "/usr/bin/umu-run", "/home/u/Games/Hades/Hades.exe"],
                    ["python", "/usr/bin/umu-run", "/tmp/setup.exe"],
                    ["python", "/usr/bin/umu-run", "winecfg"]])
    assert [(g.name, g.system) for g in games] == [("Hades", "Windows")]


def test_unrelated_programs_are_ignored():
    assert detect([["/usr/bin/firefox"], ["bash", "-c", "echo richy-player"], []]) == []


# ---- reading /proc and Steam's library ---------------------------------------------------------------------------

def make_proc(root: Path, procs: dict, btime=1_000_000, hz=100):
    root.mkdir(exist_ok=True)
    (root / "stat").write_text(f"cpu  1 2 3\nbtime {btime}\n")
    for pid, (argv, start_ticks) in procs.items():
        d = root / str(pid)
        d.mkdir()
        (d / "cmdline").write_bytes(b"\0".join(a.encode() for a in argv) + b"\0")
        fields = ["S"] + ["0"] * 18 + [str(start_ticks)] + ["0"] * 5
        (d / "stat").write_text(f"{pid} (my (weird) name) {' '.join(fields)}\n")


def test_scan_proc_reads_every_numeric_process_and_skips_kernel_threads(tmp_path):
    root = tmp_path / "proc"
    make_proc(root, {5: (["pcsx2-qt", "--", "a b.iso"], 100), 6: ([], 1)})
    (root / "self").mkdir()
    assert presence.scan_proc(root) == [(5, ["pcsx2-qt", "--", "a b.iso"])]


def test_scan_proc_survives_processes_that_vanish_mid_scan(tmp_path):
    root = tmp_path / "proc"
    make_proc(root, {5: (["x"], 1)})
    (root / "9").mkdir()           # no cmdline file at all
    assert presence.scan_proc(root) == [(5, ["x"])]


def test_process_start_time_is_boot_time_plus_ticks_even_with_parentheses_in_the_name(tmp_path):
    root = tmp_path / "proc"
    make_proc(root, {5: (["x"], 12345)}, btime=1_000_000, hz=100)
    assert presence.process_start_time(5, root, hz=100) == 1_000_000 + 123
    assert presence.process_start_time(99, root, hz=100) is None


def test_steam_names_come_from_the_app_manifests(tmp_path):
    lib = tmp_path / "steamapps"
    lib.mkdir()
    (lib / "appmanifest_1245620.acf").write_text('"AppState"\n{\n\t"appid"\t\t"1245620"\n\t"name"\t\t"ELDEN RING"\n}\n')
    assert presence.steam_name("1245620", [lib]) == "ELDEN RING"
    assert presence.steam_name("1", [lib]) is None
    assert presence.steam_name("../../etc/passwd", [lib]) is None


# ---- the daemon --------------------------------------------------------------------------------------------------

class FakeClient:
    def __init__(self, up=True):
        self.up, self.connected, self.sent = up, False, []

    def connect(self):
        self.connected = self.up
        return self.up

    def set_activity(self, activity, pid=None):
        if not self.connected:
            return False
        self.sent.append(activity)
        return True

    def poll(self):
        return self.connected

    def close(self):
        self.connected = False


def make_daemon(client, games_box, now=lambda: 5000, start=lambda pid: 1234):
    return presence.Daemon(client, scan=lambda: [(1, ["x"])], detect=lambda procs: list(games_box),
                           now=now, start_time=start)


def test_daemon_shows_a_game_once_and_clears_it_when_the_game_closes():
    c, box = FakeClient(), []
    d = make_daemon(c, box)
    d.tick()
    assert c.sent == []                                # nothing running: nothing to say (and nothing to clear)
    box.append(presence.Game("Hades", "Windows", pid=9))
    d.tick(), d.tick()
    assert [a["details"] for a in c.sent] == ["Hades"]            # sent once, not every tick
    assert c.sent[0]["timestamps"]["start"] == 1234               # the process's own start time
    box.clear()
    d.tick()
    assert c.sent[-1] is None


def test_daemon_switches_when_a_different_game_starts_and_keeps_the_current_one_if_still_running():
    c = FakeClient()
    a, b = presence.Game("Alpha", "Windows", pid=1), presence.Game("Bravo", "Windows", pid=2)
    box = [a]
    d = make_daemon(c, box)
    d.tick()
    box[:] = [b, a]                       # Bravo started later, but Alpha is still running: don't flip back and forth
    d.tick()
    assert [x["details"] for x in c.sent] == ["Alpha"]
    box[:] = [b]
    d.tick()
    assert [x["details"] for x in c.sent] == ["Alpha", "Bravo"]


def test_daemon_waits_for_discord_and_sends_the_game_as_soon_as_it_appears():
    c, box = FakeClient(up=False), [presence.Game("Hades", "Windows", pid=9)]
    d = make_daemon(c, box)
    d.tick(), d.tick()
    assert c.sent == []
    c.up = True
    d.tick()
    assert [a["details"] for a in c.sent] == ["Hades"]


def test_daemon_resends_after_discord_restarts():
    c, box = FakeClient(), [presence.Game("Hades", "Windows", pid=9)]
    d = make_daemon(c, box)
    d.tick()
    c.connected = False                    # Discord quit; the next tick reconnects
    d.tick()
    assert [a["details"] for a in c.sent] == ["Hades", "Hades"]


def test_daemon_falls_back_to_now_when_the_start_time_is_unknown():
    c = FakeClient()
    d = make_daemon(c, [presence.Game("Hades", "Windows", pid=9)], now=lambda: 777, start=lambda pid: None)
    d.tick()
    assert c.sent[0]["timestamps"]["start"] == 777


# ---- configuration and the command line ---------------------------------------------------------------------------

def test_client_id_comes_from_the_environment_or_the_config_file(tmp_path):
    cfg = tmp_path / "discord.json"
    assert presence.load_client_id(cfg, env={}) is None
    cfg.write_text(json.dumps({"client_id": "5551234"}))
    assert presence.load_client_id(cfg, env={}) == "5551234"
    assert presence.load_client_id(cfg, env={"RICHY_DISCORD_CLIENT_ID": "99"}) == "99"
    cfg.write_text("{not json")
    assert presence.load_client_id(cfg, env={}) is None
    cfg.write_text(json.dumps({"client_id": "not-a-number"}))
    assert presence.load_client_id(cfg, env={}) is None


def test_main_saves_the_client_id_and_rejects_nonsense(tmp_path, capsys):
    cfg = tmp_path / "richy/discord.json"
    assert presence.main(["--config", str(cfg), "--client-id", "123456789012345678"]) == 0
    assert json.loads(cfg.read_text()) == {"client_id": "123456789012345678"}
    assert presence.main(["--config", str(cfg), "--client-id", "abc"]) != 0


def test_main_without_a_client_id_explains_how_to_get_one_and_exits_cleanly(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("RICHY_DISCORD_CLIENT_ID", raising=False)
    assert presence.main(["--config", str(tmp_path / "none.json")]) == 0
    err = capsys.readouterr().err
    assert "discord.com/developers" in err and "richy-presence --client-id" in err


def test_detect_flag_prints_what_would_be_shown(tmp_path, capsys):
    root = tmp_path / "proc"
    make_proc(root, {5: (["pcsx2-qt", "-batch", "--", "/g/Gran Turismo 4.iso"], 1)})
    assert presence.main(["--detect", "--proc", str(root)]) == 0
    assert json.loads(capsys.readouterr().out)[0]["name"] == "Gran Turismo 4"


def test_end_to_end_a_running_emulator_shows_up_on_a_fake_discord(runtime, tmp_path):
    srv = FakeDiscord(runtime / "discord-ipc-0")
    proc = tmp_path / "proc"
    make_proc(proc, {42: (["pcsx2-qt", "-batch", "-fullscreen", "--", "/g/Gran Turismo 4 (USA).iso"], 500)})
    client = presence.Discord("777", env={"XDG_RUNTIME_DIR": str(runtime)})
    d = presence.Daemon(client, scan=lambda: presence.scan_proc(proc),
                        detect=lambda procs: presence.detect_games(procs, steam_name=lambda a: None),
                        start_time=lambda pid: presence.process_start_time(pid, proc, hz=100))
    d.tick()
    assert wait_for(lambda: srv.frames)
    activity = srv.frames[0]["args"]["activity"]
    assert activity["details"] == "Gran Turismo 4" and activity["state"] == "PlayStation 2"
    assert activity["timestamps"]["start"] == 1_000_005
    import shutil
    shutil.rmtree(proc / "42")                      # the game closes
    d.tick()
    assert wait_for(lambda: len(srv.frames) == 2) and srv.frames[1]["args"]["activity"] is None
    client.close()
    srv.close()


def test_melonds_shows_the_nintendo_ds_game_and_ignores_a_launcher_with_no_rom():
    games = detect([["melonDS", "/g/Mario Kart DS (USA).nds"], ["/usr/bin/melonds", "/g/Pokemon Black.nds"]])
    assert [(g.name, g.system) for g in games] == [("Mario Kart DS", "Nintendo DS"), ("Pokemon Black", "Nintendo DS")]
    assert detect([["melonDS"]]) == []


def test_poll_notices_that_discord_went_away_without_waiting_and_answers_its_pings(runtime):
    srv = FakeDiscord(runtime / "discord-ipc-0")
    d = presence.Discord("1", env={"XDG_RUNTIME_DIR": str(runtime)})
    assert d.connect() is True
    assert d.poll() is True and d.connected                       # nothing to read: still connected, and it did not block
    srv.conns[0].sendall(presence.encode(presence.OP_PING, {"n": 1}))
    assert wait_for(lambda: d.poll() is True)                     # a ping is answered, not mistaken for trouble
    srv.drop_clients()
    assert wait_for(lambda: d.poll() is False) and not d.connected
    d.close()
    srv.close()


def test_a_game_is_shown_again_after_discord_restarts_even_though_the_game_did_not_change(runtime):
    srv = FakeDiscord(runtime / "discord-ipc-0")
    client = presence.Discord("1", env={"XDG_RUNTIME_DIR": str(runtime)})
    box = [presence.Game("Hades", "Windows", pid=9)]
    d = make_daemon(client, box)
    d.tick()
    assert wait_for(lambda: len(srv.frames) == 1)
    srv.drop_clients()                                            # Discord restarted; the same game is still running
    import time
    time.sleep(0.1)
    d.tick()
    assert wait_for(lambda: len(srv.frames) == 2) and srv.frames[1]["args"]["activity"]["details"] == "Hades"
    client.close()
    srv.close()
