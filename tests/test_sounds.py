import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from richy import library, sounds

ROOT = Path(__file__).parent.parent
THEME = ROOT / "pkgs/richy-shell/sounds/Richy"
REAL_PLAY = sounds.Player.play
needs_ffmpeg = pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="ffmpeg not installed")


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(sounds, "_xdg", lambda var, default: tmp_path / default)
    return tmp_path


def own_sound(home, name, data=b"x"):
    folder = home / ".config/richy/sounds"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_bytes(data)
    return folder / name


class FakeProcess:
    def __init__(self, code=0):
        self.code, self.killed = code, False

    def poll(self):
        return self.code

    def wait(self, timeout=None):
        return self.code

    def kill(self):
        self.killed = True


def player(started, code=0, busy=False, now=lambda: 0.0):
    def spawn(argv):
        started.append(FakeProcess(code))
        started[-1].argv = argv
        return started[-1]
    return sounds.Player(spawn=spawn, busy=lambda: busy, which=lambda n: f"/usr/bin/{n}" if n == "pw-play" else None, clock=now)


# ---- the files -------------------------------------------------------------------------------------------------------

def test_every_sound_exists_and_every_plasma_event_leads_to_one():
    for name in sounds.NAMES:
        assert sounds.find(name) == THEME / f"stereo/richy-{name}.oga"
    links = {p.name: os.readlink(p) for p in (THEME / "stereo").iterdir() if p.is_symlink()}
    assert links == {f"{e}.oga": f"richy-{n}.oga" for n, events in sounds.ALIASES.items() for e in events}
    assert (THEME / "stereo/desktop-login.disabled").exists()       # or Plasma's startup sound would play on top of ours
    assert "Inherits=ocean" in (THEME / "index.theme").read_text()


@needs_ffmpeg
def test_the_sounds_are_short_and_neither_silent_nor_clipped():
    np = pytest.importorskip("numpy")
    longest = {"startup": 5.1, "trophy": 2.2, "notification": 1.2}
    for name in sounds.NAMES:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(sounds.find(name)), "-f", "s16le", "-ac", "2", "-ar", "48000", "-"],
                             capture_output=True, check=True).stdout
        pcm = np.frombuffer(raw, "<i2").reshape(-1, 2) / 32768
        assert len(pcm) / 48000 <= longest.get(name, 0.65), name
        assert 0.08 < np.abs(pcm).max() < 0.75, name
        assert np.abs(pcm[-24:]).max() < 0.02, name                 # it fades out instead of being cut off


# ---- your own files --------------------------------------------------------------------------------------------------

def test_your_own_file_wins_and_deleting_it_brings_ours_back(home):
    ours = sounds.find("move")
    own_sound(home, "notes.txt"), own_sound(home, "move.txt")
    assert sounds.find("move") == ours
    mine = own_sound(home, "Move.MP3")
    assert sounds.find("move") == mine
    mine.unlink()
    assert sounds.find("move") == ours
    assert sounds.find("../../etc/passwd") is None


@needs_ffmpeg
def test_your_notification_sound_reaches_plasma_and_leaves_again(home):
    mp3 = home / "in.mp3"
    subprocess.run(["ffmpeg", "-v", "error", "-i", str(sounds.find("trophy")), str(mp3)], check=True)
    mine = own_sound(home, "notification.mp3", mp3.read_bytes())
    own_sound(home, "error.mp3", b"this is not a sound")
    theme = home / ".local/share/sounds/Richy/stereo"
    theme.mkdir(parents=True)
    (theme / "message-highlight.wav").write_bytes(b"somebody else's")
    events = sounds.sync()
    assert "message-new-instant" in events and "message-highlight" not in events and "dialog-error" not in events
    assert (theme / "message-new-instant.wav").read_bytes()[:4] == b"RIFF"
    assert not list(theme.glob(".*.part.wav"))

    def fail(*a, **kw):
        raise AssertionError("converted again although nothing changed")
    assert sounds.sync(run=lambda argv, **kw: subprocess.run(["false"]) if "error.mp3" in argv[6] else fail()) == events
    mine.unlink()
    assert sounds.sync() == []
    assert [p.name for p in theme.iterdir()] == ["message-highlight.wav"]


def test_the_folder_explains_itself(home, monkeypatch):
    monkeypatch.setattr(sounds.subprocess, "run", lambda argv, **kw: subprocess.CompletedProcess(argv, 0))
    assert sounds.main(["folder"]) == 0
    text = (home / ".config/richy/sounds/README.txt").read_text()
    assert all(name in text for name in sounds.NAMES)


# ---- the switch ------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("text, on", [("", True), ("[Sounds]\nEnable=false\n", False), ("[Sounds]\nTheme=Richy\nEnable = true\n", True),
                                      ("[Other]\nEnable=false\n[Sounds]\nTheme=x\n", True), ("[Sounds]\nEnable=false\n[KDE]\nEnable=true\n", False)])
def test_plasmas_own_switch_decides(home, text, on):
    (home / ".config").mkdir()
    (home / ".config/kdeglobals").write_text(text)
    assert sounds.enabled() is on
    item = next(i for i in library._settings(library.Paths.default()) if i["id"] == "set:sounds")
    assert item["subtitle"] == ("On" if on else "Off") and item["argv"] == ["richy-sounds", "toggle"]


def test_toggle_flips_the_switch_and_reports_a_failure(home, monkeypatch, capsys):
    asked = []
    monkeypatch.setattr(sounds, "set_enabled", lambda on: asked.append(on) or True)
    assert sounds.main(["toggle"]) == 0 and asked == [False]
    monkeypatch.setattr(sounds, "set_enabled", lambda on: False)
    assert sounds.main(["off"]) == 1 and "could not save" in capsys.readouterr().err


# ---- playing ---------------------------------------------------------------------------------------------------------

def test_silent_when_off_during_a_game_or_without_a_player(home):
    started = []
    assert player(started, busy=True).start("move") is None
    nothing = sounds.Player(spawn=started.append, busy=lambda: False, which=lambda n: None)
    assert nothing.start("move") is None
    (home / ".config").mkdir()
    (home / ".config/kdeglobals").write_text("[Sounds]\nEnable=false\n")
    assert player(started).start("move") is None
    assert started == []


def test_a_running_game_is_recognised_the_way_the_controller_mouse_does_it(monkeypatch):
    monkeypatch.setattr(sounds, "running_comms", lambda: ["bash", "dolphin", "plasmashell"])
    assert not sounds.game_running()
    monkeypatch.setattr(sounds, "running_comms", lambda: ["bash", "dolphin-emu"])
    assert sounds.game_running()


def test_players_that_hang_without_an_audio_device_are_limited_and_ended(home):
    now, started = [0.0], []
    p = player(started, code=None, now=lambda: now[0])
    for _ in range(20):
        p.start("move")
    assert len(started) == sounds.MAX_AT_ONCE
    now[0] = sounds.LONGEST + 1
    p.reap()
    assert all(x.killed for x in started)
    for x in started:
        x.code = -9
    p.reap()
    assert p.start("move") is not None


def test_play_returns_at_once_and_survives_errors(home, capsys):
    release, seen = threading.Event(), []

    def spawn(argv):
        seen.append(argv)
        release.wait(5)
        raise OSError("no audio")
    p = sounds.Player(spawn=spawn, busy=lambda: False, which=lambda n: n)
    t0 = time.monotonic()
    for _ in range(200):                                              # a held-down key
        REAL_PLAY(p, "move")
    assert time.monotonic() - t0 < 0.5
    release.set()
    deadline = time.monotonic() + 5
    while len(seen) < 2 and time.monotonic() < deadline:
        time.sleep(0.01)
    assert 2 <= len(seen) <= 5 and p._thread.is_alive()               # still works after a failure, and dropped the backlog


def test_the_startup_sound_plays_once_per_login_and_waits_for_the_sound_server(home, monkeypatch):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(home))
    started = []
    assert not sounds.play_startup(player(started, code=1), tries=3, pause=0)
    assert len(started) == 3 and started[0].argv[-1].endswith("richy-startup.oga")
    assert not sounds.play_startup(player(started), pause=0) and len(started) == 3
    monkeypatch.setenv("XDG_SESSION_ID", "7")                         # the next login
    assert sounds.play_startup(player(started), pause=0) and len(started) == 4


# ---- the interface ---------------------------------------------------------------------------------------------------

UI = r'''
import json, sys
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from richy.xmb import app as xmb
from richy.search import app as search
heard, out = [], {}
class Ear:
    def play(self, name): heard.append(name)
def step(label):
    out[label] = heard[:]; heard.clear()
def keys(c, *ks):
    for k in ks: QTest.keyClick(c.root, getattr(Qt.Key, "Key_" + k)); xmb._settle(20)
c = xmb.create_app(demo=True, size=(1280, 720)); c.host.sounds = Ear()
c.host.toggleRequested.emit(); xmb._settle(100); step("open")
keys(c, "Left", "Up"); step("edge")
keys(c, "Down", "Right"); step("moved")
keys(c, "Escape"); step("closed")
c.root.openCategory(1, 100); c.root.openCategory(1, 100); step("dock list")
c.root.setProperty("sel", 1); step("pointer")
c.close()
s = search.create_app(demo=True, size=(1280, 720)); s.host.sounds = Ear()
s.host.toggleRequested.emit(); xmb._settle(100); keys(s, "Up", "Down", "Escape"); step("search")
print(json.dumps(out))
'''


def test_the_dock_and_search_make_the_right_sounds():
    pytest.importorskip("PySide6")
    env = {**os.environ, "PYTHONPATH": str(ROOT / "pkgs/richy-shell"), "QT_QPA_PLATFORM": "offscreen", "QT_QUICK_BACKEND": "software"}
    r = subprocess.run([sys.executable, "-c", UI], capture_output=True, text=True, env=env, timeout=60)
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout.splitlines()[-1]) == {
        "open": ["open"], "edge": [], "moved": ["move", "category"], "closed": ["back"], "dock list": ["open", "back"], "pointer": [],
        "search": ["open", "move", "back"]}


def test_starting_something_confirms_and_failing_says_so(tmp_path, monkeypatch):
    pytest.importorskip("PySide6")
    from richy.xmb import app as xmb
    from tests.test_library import recent_env, rom_argv
    env = recent_env(tmp_path)
    monkeypatch.setattr(library.Paths, "default", classmethod(lambda cls: env))
    monkeypatch.setattr(xmb.windows, "running_items", lambda: [])
    heard = []
    monkeypatch.setattr(sounds.Player, "play", lambda self, name: heard.append(name))
    monkeypatch.setattr(xmb.subprocess, "Popen", lambda argv, **kw: None)
    host = xmb.Host()
    host.launch(rom_argv(env, "Beta"))

    def boom(argv, **kw):
        raise OSError("no such program")
    monkeypatch.setattr(xmb.subprocess, "Popen", boom)
    host.launch(rom_argv(env, "Beta"))
    assert heard == ["select", "error"]
