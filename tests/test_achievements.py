import json
import os
import shutil
import stat
import subprocess
import threading
import time
import urllib.parse
from pathlib import Path

import pytest

from richy import achievements as ra
from richy import chd
from richy.systems import SYSTEMS


# ---- a fake retroachievements.org: the answers rcheevos expects, nothing more --------------------------------------

class FakeRA:
    """Callable with the same shape as achievements.http_post: (url, data, content_type) -> (body, status)."""

    def __init__(self, threshold=10, login_ok=True, game_id=77, down=False, memaddr=None, award_down=False):
        self.threshold, self.login_ok, self.game_id, self.down = threshold, login_ok, game_id, down
        self.memaddr, self.award_down = memaddr, award_down
        self.requests = []
        self.lock = threading.Lock()

    def __call__(self, url, data, content_type="application/x-www-form-urlencoded", timeout=15):
        if self.down:
            raise OSError("network is unreachable")
        q = {k: v[0] for k, v in urllib.parse.parse_qs(data).items()}
        if self.award_down and q.get("r") == "awardachievement":
            raise OSError("network is unreachable")             # only the unlock submission fails
        with self.lock:
            self.requests.append(q)
        r = q.get("r")
        if r == "login2":
            if not self.login_ok or q.get("p") not in (None, "pw"):
                body = {"Success": False, "Error": "Invalid user/password combination.", "Code": "invalid_credentials"}
            else:
                body = {"Success": True, "User": q["u"], "Token": "tok123", "Score": 10, "SoftcoreScore": 5, "Messages": 0}
        elif r == "achievementsets":
            body = {"Success": True, "GameId": self.game_id, "Title": "Fake Quest", "ConsoleId": 7,
                    "ImageIconUrl": "https://media.retroachievements.org/Images/000001.png", "Sets": [] if not self.game_id else [
                {"AchievementSetId": 1, "GameId": self.game_id, "Title": "Fake Quest", "Type": "core",
                 "ImageIconUrl": "https://media.retroachievements.org/Images/000001.png",
                 "Achievements": [{"ID": 501, "Title": "Warm Up", "Description": "Run for a while", "Flags": 3, "Points": 5,
                                   "MemAddr": self.memaddr or f"0xH0000>={self.threshold}", "Author": "me", "BadgeName": "00234",
                                   "Created": 1700000000, "Modified": 1700000000, "Type": "", "Rarity": 50.0,
                                   "RarityHardcore": 20.0,
                                   "BadgeURL": "https://media.retroachievements.org/Badge/00234.png",
                                   "BadgeLockedURL": "https://media.retroachievements.org/Badge/00234_lock.png"}],
                 "Leaderboards": []}]}
        elif r == "startsession":
            body = {"Success": True, "Unlocks": [], "HardcoreUnlocks": [], "ServerNow": 1700000100}
        elif r == "awardachievement":
            body = {"Success": True, "Score": 20, "SoftcoreScore": 10, "AchievementID": 501, "AchievementsRemaining": 0}
        else:
            body = {"Success": True}
        return json.dumps(body).encode(), 200

    def asked(self, r):
        with self.lock:
            return [q for q in self.requests if q.get("r") == r]


def counter_memory(box):
    """The 'emulated RAM': address 0 holds box['frame']."""
    def read(address, n):
        if address == 0 and n == 1:
            return bytes([box["frame"] & 255])
        return None
    return read


@pytest.fixture
def rom(tmp_path):
    p = tmp_path / "Fake Quest.nes"
    p.write_bytes(b"NES\x1a" + bytes(range(12)) + bytes(512))
    return p


def new_session(rcheevos_lib, http, box, toasts, **kw):
    return ra.Session(rcheevos_lib, counter_memory(box), http=http, notify=toasts.append, **kw)


def run_frames(session, box, n, start=0):
    for i in range(start, start + n):
        box["frame"] = i
        session.frame()
        time.sleep(0.001)


# ---- consoles ----------------------------------------------------------------------------------------------------

def test_every_system_with_a_core_has_a_retroachievements_console_id():
    for s in SYSTEMS.values():
        if s.cores:
            assert ra.CONSOLE_IDS.get(s.id), s.id
    assert ra.CONSOLE_IDS["nes"] == 7 and ra.CONSOLE_IDS["snes"] == 3 and ra.CONSOLE_IDS["ps1"] == 12
    assert ra.console_id("gba") == 5 and ra.console_id("xbox") is None


# ---- the session: sign in, load a game, see an unlock ----------------------------------------------------------------

def test_signing_in_loading_a_game_and_playing_on_shows_a_console_style_unlock(rcheevos_lib, rom):
    box, toasts, srv = {"frame": 0}, [], FakeRA(threshold=10)
    s = new_session(rcheevos_lib, srv, box, toasts)
    s.start("tester", "tok123", console_id=7, rom_path=str(rom))
    assert s.wait(lambda: s.ready, timeout=5), s.error
    assert s.game_title == "Fake Quest" and s.username == "tester"
    run_frames(s, box, 20)
    s.wait(lambda: any(t.kind == "achievement" for t in toasts), timeout=5)
    unlocks = [t for t in toasts if t.kind == "achievement"]
    assert len(unlocks) == 1
    t = unlocks[0]
    assert (t.title, t.body, t.points) == ("Warm Up", "Run for a while", 5)
    assert t.icon_url.endswith("/Badge/00234.png")
    s.wait(lambda: srv.asked("awardachievement"), timeout=5)
    assert srv.asked("awardachievement")[0]["a"] == "501"          # the server is told, so the trophy is really yours
    assert srv.asked("achievementsets")[0]["m"] and len(srv.asked("achievementsets")[0]["m"]) == 32     # ROM hash
    s.close()


def test_an_achievement_is_announced_once_not_every_frame(rcheevos_lib, rom):
    box, toasts = {"frame": 0}, []
    s = new_session(rcheevos_lib, FakeRA(threshold=3), box, toasts)
    s.start("tester", "tok123", 7, str(rom))
    s.wait(lambda: s.ready, 5)
    run_frames(s, box, 60)
    s.wait(lambda: len([t for t in toasts if t.kind == "achievement"]) >= 1, 5)
    run_frames(s, box, 60, start=60)
    assert len([t for t in toasts if t.kind == "achievement"]) == 1
    s.close()


def test_nothing_unlocks_while_the_condition_is_not_met(rcheevos_lib, rom):
    box, toasts = {"frame": 0}, []
    s = new_session(rcheevos_lib, FakeRA(threshold=200), box, toasts)
    s.start("tester", "tok123", 7, str(rom))
    s.wait(lambda: s.ready, 5)
    run_frames(s, box, 30)
    assert [t for t in toasts if t.kind == "achievement"] == []
    s.close()


def test_playing_without_hardcore_by_default_so_save_states_stay_available(rcheevos_lib, rom):
    box, toasts, srv = {"frame": 0}, [], FakeRA()
    s = new_session(rcheevos_lib, srv, box, toasts)
    s.start("tester", "tok123", 7, str(rom))
    s.wait(lambda: s.ready, 5)
    assert srv.asked("startsession")[0]["h"] == "0"
    s.close()


def test_an_unknown_game_is_not_an_error_popup(rcheevos_lib, rom):
    box, toasts = {"frame": 0}, []
    s = new_session(rcheevos_lib, FakeRA(game_id=0), box, toasts)
    s.start("tester", "tok123", 7, str(rom))
    s.wait(lambda: s.finished, 5)
    assert not s.ready
    assert [t for t in toasts if t.kind in ("achievement", "error")] == []
    run_frames(s, box, 5)                      # and the game keeps running
    s.close()


def test_server_unreachable_tells_the_user_once_and_never_raises(rcheevos_lib, rom):
    box, toasts = {"frame": 0}, []
    s = new_session(rcheevos_lib, FakeRA(down=True), box, toasts)
    s.start("tester", "tok123", 7, str(rom))
    s.wait(lambda: s.finished, 5)
    run_frames(s, box, 10)
    assert not s.ready
    errors = [t for t in toasts if t.kind == "error"]
    assert len(errors) == 1 and "RetroAchievements" in errors[0].title
    s.close()


def test_a_rejected_token_asks_the_user_to_sign_in_again(rcheevos_lib, rom):
    box, toasts = {"frame": 0}, []
    s = new_session(rcheevos_lib, FakeRA(login_ok=False), box, toasts)
    s.start("tester", "stale", 7, str(rom))
    s.wait(lambda: s.finished, 5)
    errors = [t for t in toasts if t.kind == "error"]
    assert len(errors) == 1 and "richy-achievements login" in errors[0].body
    s.close()


def test_password_sign_in_returns_the_token_and_the_password_never_leaves_the_login_request(rcheevos_lib):
    srv = FakeRA()
    s = ra.Session(rcheevos_lib, lambda a, n: None, http=srv, notify=lambda t: None)
    result = s.login_with_password("tester", "pw")
    assert result.ok and result.username == "tester" and result.token == "tok123"
    assert [q["r"] for q in srv.requests if "p" in q] == ["login2"]
    s.close()


def test_wrong_password_reports_the_servers_words(rcheevos_lib):
    s = ra.Session(rcheevos_lib, lambda a, n: None, http=FakeRA(login_ok=False), notify=lambda t: None)
    result = s.login_with_password("tester", "nope")
    assert not result.ok and "Invalid" in result.error and result.token is None
    s.close()


def test_login_with_the_network_down_says_so(rcheevos_lib):
    s = ra.Session(rcheevos_lib, lambda a, n: None, http=FakeRA(down=True), notify=lambda t: None)
    result = s.login_with_password("tester", "pw", timeout=5)
    assert not result.ok and result.error
    s.close()


def test_mastering_a_game_gets_its_own_popup(rcheevos_lib, rom):
    box, toasts = {"frame": 0}, []
    s = new_session(rcheevos_lib, FakeRA(threshold=3), box, toasts)
    s.start("tester", "tok123", 7, str(rom))
    s.wait(lambda: s.ready, 5)
    run_frames(s, box, 20)
    s.wait(lambda: any(t.kind == "mastered" for t in toasts), 5)
    m = [t for t in toasts if t.kind == "mastered"]
    assert len(m) == 1 and "Fake Quest" in m[0].title
    s.close()


# ---- credentials ---------------------------------------------------------------------------------------------------

def test_credentials_are_stored_privately_without_the_password(tmp_path):
    p = tmp_path / "cfg/retroachievements.json"
    ra.save_credentials(p, "tester", "tok123")
    assert stat.S_IMODE(p.stat().st_mode) == 0o600
    data = json.loads(p.read_text())
    assert data["username"] == "tester" and data["token"] == "tok123" and "password" not in data
    assert ra.load_config(p).username == "tester"
    ra.clear_credentials(p)
    assert ra.load_config(p).username is None and ra.load_config(p).token is None


def test_config_survives_missing_or_broken_files_and_keeps_other_settings(tmp_path):
    p = tmp_path / "ra.json"
    assert ra.load_config(p).token is None and ra.load_config(p).enabled is True
    p.write_text("{oops")
    assert ra.load_config(p).token is None
    p.write_text(json.dumps({"username": "a", "token": "b", "enabled": False, "hardcore": True}))
    c = ra.load_config(p)
    assert (c.enabled, c.hardcore) == (False, True)
    ra.save_credentials(p, "x", "y")
    assert json.loads(p.read_text())["hardcore"] is True          # signing in again must not reset other settings


# ---- popups ---------------------------------------------------------------------------------------------------------

def test_the_popup_shows_the_trophy_title_description_and_points():
    t = ra.Toast("achievement", "Warm Up", "Run for a while", points=5, icon_url="https://x/Badge/1.png")
    argv = ra.notify_argv(t, icon="/cache/1.png")
    assert argv[0] == "notify-send" and "--icon=/cache/1.png" in argv
    assert "--app-name=RichyOS Achievements" in argv
    assert any(a.startswith("--expire-time=") for a in argv)
    text = " ".join(argv)
    assert "Achievement unlocked" in text and "Warm Up" in text and "Run for a while" in text and "5" in text


def test_toaster_downloads_the_badge_once_and_falls_back_to_a_stock_icon(tmp_path):
    calls, fetched = [], []

    def fetch(url, timeout=3):
        fetched.append(url)
        return b"\x89PNG fake"

    toaster = ra.Toaster(run=lambda argv, **kw: calls.append(argv), fetch=fetch, cache_dir=tmp_path, which=lambda n: None,
                         threaded=False)
    t = ra.Toast("achievement", "Warm Up", "d", points=5, icon_url="https://media.retroachievements.org/Badge/00234.png")
    toaster.show(t), toaster.show(t)
    assert fetched == ["https://media.retroachievements.org/Badge/00234.png"]
    assert (tmp_path / "00234.png").read_bytes() == b"\x89PNG fake"
    assert f"--icon={tmp_path / '00234.png'}" in calls[0]

    def broken(url, timeout=3):
        raise OSError("offline")

    calls.clear()
    ra.Toaster(run=lambda argv, **kw: calls.append(argv), fetch=broken, cache_dir=tmp_path / "other", which=lambda n: None,
               threaded=False).show(t)
    assert calls and any(a.startswith("--icon=") and "/" not in a.split("=", 1)[1] for a in calls[0])


def test_badge_urls_cannot_write_outside_the_cache(tmp_path):
    seen = []
    toaster = ra.Toaster(run=lambda argv, **kw: None, fetch=lambda url, timeout=3: seen.append(url) or b"x",
                         cache_dir=tmp_path / "c", which=lambda n: None, threaded=False)
    toaster.show(ra.Toast("achievement", "t", "b", icon_url="https://evil/Badge/../../../../etc/passwd"))
    assert not (tmp_path / "etc").exists() and all(p.parent == tmp_path / "c" for p in (tmp_path / "c").glob("*"))


def test_an_unlock_plays_the_trophy_sound_unless_sounds_are_off(tmp_path, monkeypatch):
    calls = []
    t = ra.Toaster(run=lambda argv, **kw: calls.append(argv), fetch=lambda u, timeout=3: b"x", cache_dir=tmp_path,
                   which=lambda n: "/usr/bin/pw-play" if n == "pw-play" else None, threaded=False)
    t.show(ra.Toast("achievement", "t", "b"))
    assert [c[-1].rsplit("/", 1)[-1] for c in calls if c[0] == "pw-play"] == ["richy-trophy.oga"]
    calls.clear()
    monkeypatch.setattr(ra.sounds, "enabled", lambda: False)
    t.show(ra.Toast("achievement", "t", "b"))
    assert [c[0] for c in calls] == ["notify-send"]                   # the popup still comes


# ---- the command line -----------------------------------------------------------------------------------------------

def test_cli_login_saves_the_token_and_status_logout_work(rcheevos_lib, tmp_path, capsys, monkeypatch):
    cfg = tmp_path / "ra.json"
    monkeypatch.setenv("RICHY_RCHEEVOS_LIB", rcheevos_lib)
    answers = iter(["tester", "pw"])
    rc = ra.main(["--config", str(cfg), "login"], http=FakeRA(), prompt=lambda label, secret=False: next(answers))
    assert rc == 0 and "tester" in capsys.readouterr().out
    assert json.loads(cfg.read_text())["token"] == "tok123" and "pw" not in cfg.read_text()
    assert ra.main(["--config", str(cfg), "status"]) == 0 and "tester" in capsys.readouterr().out
    assert ra.main(["--config", str(cfg), "logout"]) == 0
    assert ra.main(["--config", str(cfg), "status"]) == 0 and "not signed in" in capsys.readouterr().out.lower()


def test_cli_failed_login_saves_nothing(rcheevos_lib, tmp_path, capsys, monkeypatch):
    cfg = tmp_path / "ra.json"
    monkeypatch.setenv("RICHY_RCHEEVOS_LIB", rcheevos_lib)
    answers = iter(["tester", "wrong"])
    rc = ra.main(["--config", str(cfg), "login"], http=FakeRA(login_ok=False), prompt=lambda label, secret=False: next(answers))
    assert rc != 0 and not cfg.exists() and "Invalid" in capsys.readouterr().err


def test_cli_without_the_runtime_library_explains_instead_of_crashing(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("RICHY_RCHEEVOS_LIB", str(tmp_path / "missing.so"))
    rc = ra.main(["--config", str(tmp_path / "ra.json"), "login"], prompt=lambda label, secret=False: "x")
    assert rc != 0 and "librcheevos" in capsys.readouterr().err


# ---- hooking into the built-in player ------------------------------------------------------------------------------

def test_hook_is_only_built_when_signed_in_enabled_and_the_system_is_supported(tmp_path, rcheevos_lib, rom, monkeypatch):
    monkeypatch.setenv("RICHY_RCHEEVOS_LIB", rcheevos_lib)
    cfg = tmp_path / "ra.json"
    assert ra.player_hook(rom, "nes", config_path=cfg) is None                 # not signed in
    ra.save_credentials(cfg, "tester", "tok123")
    assert ra.player_hook(rom, "xbox", config_path=cfg) is None                # no cores, no RA console id
    cfg2 = tmp_path / "ra2.json"
    cfg2.write_text(json.dumps({"username": "u", "token": "t", "enabled": False}))
    assert ra.player_hook(rom, "nes", config_path=cfg2) is None                # switched off
    monkeypatch.setenv("RICHY_RCHEEVOS_LIB", str(tmp_path / "missing.so"))
    assert ra.player_hook(rom, "nes", config_path=cfg) is None                 # library not installed: play without it
    monkeypatch.setenv("RICHY_RCHEEVOS_LIB", rcheevos_lib)
    assert ra.player_hook(rom, "nes", config_path=cfg, http=FakeRA(), notify=lambda t: None) is not None


def test_player_reports_a_real_core_unlocking_an_achievement(rcheevos_lib, fakecore, rom, tmp_path):
    from richy.player.core import Player
    toasts = []
    cfg = tmp_path / "ra.json"
    ra.save_credentials(cfg, "tester", "tok123")
    os.environ["RICHY_RCHEEVOS_LIB"] = rcheevos_lib
    try:
        hook = ra.player_hook(rom, "nes", config_path=cfg, http=FakeRA(threshold=10), notify=toasts.append,
                              pending_path=tmp_path / "pending.json")
    finally:
        del os.environ["RICHY_RCHEEVOS_LIB"]
    p = Player(fakecore, rom, headless=True, save_dir=tmp_path / "saves", system_dir=tmp_path / "bios", achievements=hook)
    p.open()
    try:
        assert hook.session.wait(lambda: hook.session.ready, 5), hook.session.error
        for _ in range(30):                       # the fake core's RAM byte 0 counts the frames it has run
            assert p.step()
        hook.session.wait(lambda: any(t.kind == "achievement" for t in toasts), 5)
    finally:
        p.close()
    assert [t.title for t in toasts if t.kind == "achievement"] == ["Warm Up"]


def test_player_still_runs_when_achievements_are_off(fakecore, rom, tmp_path):
    from richy.player.core import Player
    p = Player(fakecore, rom, headless=True, max_frames=5, save_dir=tmp_path / "s", system_dir=tmp_path / "b")
    assert p.run() == 0 and p.frames == 5


def test_player_command_line_asks_for_achievements_only_when_told_the_system(fakecore, rom, tmp_path, monkeypatch):
    from richy.player import main as player_main
    seen = []
    monkeypatch.setattr(ra, "player_hook", lambda rom_path, system_id, **kw: seen.append((str(rom_path), system_id)))
    common = [str(rom), "--core", fakecore, "--headless", "--frames", "3", "--save-dir", str(tmp_path / "s"),
              "--system-dir", str(tmp_path / "b")]
    assert player_main.main(common) == 0 and seen == []
    assert player_main.main(common + ["--system", "nes"]) == 0 and seen == [(str(rom), "nes")]


def test_a_slow_request_does_not_keep_the_player_alive_after_it_quits(rcheevos_lib, tmp_path):
    # pool threads are joined at interpreter exit: one slow server kept the player (and so the paused pad-mouse) up
    import subprocess
    import sys
    rom = tmp_path / "x.sfc"
    rom.write_bytes(b"\0" * 4096)
    root = Path(__file__).parent.parent / "pkgs/richy-shell"
    code = ("import sys, time\nsys.path.insert(0, %r)\nfrom richy import achievements as ra\n"
            "def slow(url, post, ctype):\n    time.sleep(30)\n    return b'{}', 200\n"
            "s = ra.Session(%r, lambda a, n: None, http=slow, notify=lambda t: None)\n"
            "s.start('u', 'tok', 3, %r)\ntime.sleep(0.3)\ns.close()\nprint('closed', flush=True)\n"
            % (str(root), rcheevos_lib, str(rom)))
    t0 = __import__("time").monotonic()
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=20)
    assert "closed" in out.stdout, out.stderr
    assert __import__("time").monotonic() - t0 < 6


# ---- unlocks earned while offline survive the player closing --------------------------------------------------------

def test_an_unlock_that_could_not_be_sent_is_sent_the_next_time_you_play(rcheevos_lib, rom, tmp_path):
    pending = tmp_path / "state" / "pending.json"
    box, toasts = {"frame": 0}, []
    offline = FakeRA(threshold=10, award_down=True)
    s = new_session(rcheevos_lib, offline, box, toasts, pending=pending)
    s.start("tester", "tok123", 7, str(rom))
    assert s.wait(lambda: s.ready, 5), s.error
    run_frames(s, box, 20)
    s.wait(lambda: any(t.kind == "achievement" for t in toasts), 5)
    assert s.wait(lambda: pending.exists() and json.loads(pending.read_text())["pending"], 5)
    s.close()                                                    # the player quits before the connection came back
    assert oct(pending.stat().st_mode & 0o777) == "0o600"        # private, like the credentials file
    assert "tok123" not in pending.read_text()                    # and the sign-in token is not copied into it

    box2, toasts2, online = {"frame": 0}, [], FakeRA(threshold=10)
    s2 = new_session(rcheevos_lib, online, box2, toasts2, pending=pending)
    s2.start("tester", "tok123", 7, str(rom))
    assert s2.wait(lambda: online.asked("awardachievement"), 5), "the saved unlock was never sent"
    assert online.asked("awardachievement")[0]["a"] == "501"
    assert s2.wait(lambda: json.loads(pending.read_text())["pending"] == [], 5)
    assert s2.wait(lambda: any("offline" in t.body.lower() for t in toasts2 if t.kind == "info"), 5)
    s2.close()


def test_an_unlock_that_was_sent_is_not_kept_for_later(rcheevos_lib, rom, tmp_path):
    pending = tmp_path / "pending.json"
    box, toasts, srv = {"frame": 0}, [], FakeRA(threshold=10)
    s = new_session(rcheevos_lib, srv, box, toasts, pending=pending)
    s.start("tester", "tok123", 7, str(rom))
    s.wait(lambda: s.ready, 5)
    run_frames(s, box, 20)
    assert s.wait(lambda: srv.asked("awardachievement"), 5)
    assert s.wait(lambda: not pending.exists() or json.loads(pending.read_text())["pending"] == [], 5)
    s.close()


def test_a_broken_or_hostile_pending_file_is_ignored(rcheevos_lib, rom, tmp_path):
    pending = tmp_path / "pending.json"
    for junk in ("not json", "[]", '{"pending": "x"}', '{"pending": [1, {"url": 5}, {"url": "ftp://x", "post": "r=awardachievement"}]}'):
        pending.write_text(junk)
        box, toasts, srv = {"frame": 0}, [], FakeRA(threshold=200)
        s = new_session(rcheevos_lib, srv, box, toasts, pending=pending)
        s.start("tester", "tok123", 7, str(rom))
        assert s.wait(lambda: s.ready, 5), s.error
        s.close()
        assert srv.asked("awardachievement") == []                  # nothing odd is ever sent


def test_loading_a_save_state_resets_the_trophy_tracking_so_a_jump_in_memory_cannot_unlock_one(rcheevos_lib, rom):
    """The trophy fires when the byte goes from 4 to 5.  A loaded state that lands on 5 right after a 4 is not that."""
    def play(reset):
        box, toasts = {"frame": 0}, []
        s = new_session(rcheevos_lib, FakeRA(memaddr="0xH0000=5_d0xH0000=4"), box, toasts)
        s.start("tester", "tok123", 7, str(rom))
        assert s.wait(lambda: s.ready, 5), s.error
        run_frames(s, box, 2, start=3)                            # the byte is 3, then 4
        if reset:
            s.reset()                                             # the player has just loaded a state
        run_frames(s, box, 1, start=5)                            # it reads 5
        s.wait(lambda: any(t.kind == "achievement" for t in toasts), 0.5)
        s.close()
        return [t.title for t in toasts if t.kind == "achievement"]
    assert play(reset=False) == ["Warm Up"]                       # the control: the condition does fire from 4 to 5
    assert play(reset=True) == []


def test_closing_right_after_the_server_confirms_the_last_trophy_does_not_crash(rcheevos_lib, rom, tmp_path):
    """rcheevos (unmodified) dereferences the unloaded game when it raises a pending 'mastered' event while the client is
    destroyed.  That used to be a segfault on the way out of the player; it runs in a child so a crash is a failure, not a
    dead test run."""
    import subprocess
    import sys
    code = f"""
import sys
sys.path[:0] = [{str(Path(ra.__file__).resolve().parents[1])!r}, {str(Path(__file__).resolve().parent)!r}]
from test_achievements import FakeRA, new_session, run_frames
box, toasts = {{"frame": 0}}, []
s = new_session({str(rcheevos_lib)!r}, FakeRA(threshold=10), box, toasts)
s.start("tester", "tok123", 7, {str(rom)!r})
assert s.wait(lambda: s.ready, 5), s.error
run_frames(s, box, 11)                              # frame 10 is the one that earns the trophy: the last frame played
import time
time.sleep(0.4)                                    # the server's answer comes back after it ...
s.pump()                                           # ... and is handed to rcheevos with no frame left to raise 'mastered'
assert any(t.kind == "achievement" for t in toasts)
s.close()
print("closed")
"""
    r = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and "closed" in r.stdout, (r.returncode, r.stderr[-400:])


# ---- which game is it: compressed discs ------------------------------------------------------------------------------

def _psx_disc(folder):
    """A tiny PlayStation disc (raw 2352-byte sectors) as disc.cue + disc.bin, big enough to need several reads."""
    exe_at, exe = 250, b"PS-X EXE" + bytes(20) + (28672 - 2048).to_bytes(4, "little") + bytes(i * 7 % 251 for i in range(28672 - 32))
    cnf = b"BOOT = cdrom:\\SLUS_000.01;1\r\n"

    def record(name, sector, size):
        r = bytearray(33) + name + (b"" if len(name) % 2 else b"\0")
        r[0], r[32] = len(r), len(name)
        r[2:6], r[10:14] = sector.to_bytes(4, "little"), size.to_bytes(4, "little")
        return bytes(r)
    sectors = {16: b"\x01CD001\x01".ljust(156, b"\0") + record(b"\0", 20, 2048),
               20: record(b"\0", 20, 2048) + record(b"\1", 20, 2048) + record(b"SLUS_000.01;1", exe_at, len(exe))
               + record(b"SYSTEM.CNF;1", 21, len(cnf)), 21: cnf}
    sectors.update({exe_at + i: exe[i * 2048:(i + 1) * 2048] for i in range(14)})
    sync = b"\0" + b"\xff" * 10 + b"\0"
    with open(folder / "disc.bin", "wb") as f:
        for n in range(600):
            bcd = [int(str(v), 16) for v in ((n + 150) // 4500, (n + 150) // 75 % 60, (n + 150) % 75)]
            f.write((sync + bytes(bcd) + b"\x02" + bytes(8) + sectors.get(n, b"").ljust(2048, b"\0")).ljust(2352, b"\0"))
    (folder / "disc.cue").write_text('FILE "disc.bin" BINARY\n  TRACK 01 MODE2/2352\n    INDEX 01 00:00:00\n')
    return folder / "disc.cue"


def _hash_sent_for(lib, path):
    srv = FakeRA()
    s = new_session(lib, srv, {"frame": 0}, [])
    s.start("tester", "tok123", console_id=12, rom_path=str(path))
    s.wait(lambda: s.ready or s.error, timeout=10)
    s.close()
    return [q.get("m") for q in srv.asked("achievementsets")]


def test_a_chd_disc_is_recognised_as_the_same_game_as_its_cue_sheet(rcheevos_lib, tmp_path):
    if not shutil.which("chdman"):
        pytest.skip("chdman (mame-tools) is not installed")
    cue, chd = _psx_disc(tmp_path), tmp_path / "disc.chd"
    subprocess.run(["chdman", "createcd", "-i", str(cue), "-o", str(chd)], check=True, capture_output=True)
    want = _hash_sent_for(rcheevos_lib, cue)
    assert want and len(want[0]) == 32
    assert _hash_sent_for(rcheevos_lib, chd) == want


def test_a_chd_is_read_in_pieces_with_the_tracks_own_data_offset(tmp_path):
    frames = [bytes(24) + bytes([i % 256]) * 2048 + bytes(376) for i in range(600)]
    calls = []

    def chdman(argv, **kw):
        if argv[1] == "info":
            return subprocess.CompletedProcess(argv, 0, "Metadata: TRACK:1 TYPE:MODE2_RAW SUBTYPE:NONE FRAMES:600 PREGAP:0\n", "")
        at = {k: argv[argv.index(k) + 1] for k in ("-o", "-isb", "-ib")}
        calls.append(int(at["-ib"]))
        Path(at["-o"]).write_bytes(b"".join(frames)[int(at["-isb"]):int(at["-isb"]) + int(at["-ib"])])
        return subprocess.CompletedProcess(argv, 0)
    t = chd.ChdTrack("disc.chd", run=chdman)
    assert t.read(255, 4096) == b"\xff" * 2048 + b"\x00" * 2048           # across two pieces
    assert t.read(1, 10) == b"\x01" * 10 and len(calls) == 2              # the first piece was kept
    assert t.read(599, 4096) == bytes([599 % 256]) * 2048 and t.read(600, 10) == b""


def test_a_broken_chd_or_no_chdman_just_means_no_trophies(rcheevos_lib, tmp_path, monkeypatch):
    bad = tmp_path / "bad.chd"
    bad.write_bytes(b"not a chd")
    assert _hash_sent_for(rcheevos_lib, bad) == []
    monkeypatch.setenv("PATH", str(tmp_path))
    assert _hash_sent_for(rcheevos_lib, bad) == []


def test_two_players_saving_unlocks_at_once_never_leave_a_broken_file(tmp_path):
    """A player that is still shutting down and the next one used to share one temporary file, so the second could publish
    an empty file for a moment, or fail to save at all."""
    path, errors = tmp_path / "pending.json", []
    ra._write_private(path, {"pending": []})

    def save(n):
        try:
            for i in range(300):
                ra._write_private(path, {"pending": [n] * 50})
        except Exception as e:
            errors.append(e)
    threads = [threading.Thread(target=save, args=(n,)) for n in range(2)]
    for t in threads:
        t.start()
    while any(t.is_alive() for t in threads):
        json.loads(path.read_text())
    assert not errors
    assert [f.name for f in tmp_path.iterdir()] == ["pending.json"]
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
