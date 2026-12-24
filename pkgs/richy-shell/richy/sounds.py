"""RichyOS system sounds: the dock's and Search's ticks, the startup sound, and your own files in their place.

    find / Player   - which file a sound is, and playing it on a worker thread so that the interface never waits for audio
    play_startup    - the startup sound, once per login
    sync            - hands your notification and error sounds to Plasma, which plays those itself from the sound theme "Richy"
    main            - `richy-sounds on | off | toggle | status | play NAME | folder | sync`

There is one on/off switch, Plasma's own (System Settings, Sounds): `[Sounds] Enable` in ~/.config/kdeglobals."""
from __future__ import annotations

import argparse
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from .padmouse import games_running, running_comms

NAMES = {"startup": "when you sign in", "move": "moving up and down a list", "category": "moving to another category",
         "select": "opening or starting something", "open": "the menu, a dock list or Search opens",
         "back": "going back or closing", "error": "something could not be done", "notification": "a notification",
         "trophy": "an achievement unlocks"}
EXTENSIONS = (".oga", ".ogg", ".wav", ".flac", ".mp3")
# Plasma's own events that use our sounds. Every other event keeps the sound of Plasma's Ocean theme.
ALIASES = {
    "notification": ("message-new-instant", "message-attention", "message-highlight", "message-contact-in", "dialog-information",
                     "dialog-question", "theme-demo"),
    "error": ("dialog-error", "dialog-error-critical", "dialog-error-serious", "dialog-warning", "dialog-warning-auth",
              "outcome-failure", "completion-fail", "battery-low", "battery-caution"),
    "select": ("completion-success", "outcome-success", "device-added", "power-plug"),
    "back": ("device-removed", "power-unplug", "trash-empty"),
    "move": ("audio-volume-change", "button-pressed", "button-pressed-modifier", "bell-window-system"),
}
SILENT = ("desktop-login",)         # the dock plays the startup sound; Plasma must not play its own on top

SHIPPED = (Path("/usr/share/sounds/Richy/stereo"), Path(__file__).resolve().parent.parent / "sounds/Richy/stereo")
PLAYERS = ("pw-play", "paplay", "aplay")
MAX_AT_ONCE = 4
LONGEST = 15.0                      # seconds; also ends a player that hangs because there is no audio device
README = """Put your own sounds in this folder to replace the RichyOS ones.
Name each file after the sound it replaces, for example move.mp3 or startup.wav.
WAV, OGG, FLAC and MP3 work, up to 15 seconds. Delete a file to get the original back.
New notification and error sounds are used after you sign in again.

"""


def _xdg(var, default) -> Path:
    return Path(os.environ.get(var) or Path.home() / default)


def user_dir() -> Path:
    return _xdg("XDG_CONFIG_HOME", ".config") / "richy/sounds"


def find_user(name) -> Path | None:
    try:
        files = sorted(user_dir().iterdir())
    except OSError:
        return None
    return next((f for f in files if f.stem.lower() == name and f.suffix.lower() in EXTENSIONS and f.is_file()), None)


def find(name) -> Path | None:
    """Your file for this sound, else ours."""
    if name not in NAMES:
        return None
    return find_user(name) or next((f for d in SHIPPED if (f := d / f"richy-{name}.oga").is_file()), None)


def enabled() -> bool:
    group = ""
    on = True
    try:
        for line in (_xdg("XDG_CONFIG_HOME", ".config") / "kdeglobals").read_text(errors="replace").splitlines():
            line = line.strip()
            if line.startswith("["):
                group = line
            elif group == "[Sounds]" and line.partition("=")[0].strip() == "Enable":
                on = line.partition("=")[2].strip().lower() not in ("false", "0", "off", "no")
    except OSError:
        pass
    return on


def set_enabled(on: bool) -> bool:
    try:
        return subprocess.run(["kwriteconfig6", "--file", "kdeglobals", "--group", "Sounds", "--key", "Enable", "--type", "bool",
                               "true" if on else "false", "--notify"]).returncode == 0
    except OSError:
        return False


def play_argv(file, which=shutil.which) -> list | None:
    player = next((p for p in PLAYERS if which(p)), None)
    if player is None:
        return None
    # The role puts these under "Notification Sounds" in Plasma's volume settings; the default latency would make ticks lag.
    options = ["--media-role=Notification", "--latency=30ms"] if player == "pw-play" else []
    return [player, *options, str(file)]


def _spawn(argv):
    return subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def game_running() -> bool:
    return games_running(running_comms())


class Player:
    """play() only puts a name in a queue. Looking for games, finding the file and starting the program happen on one daemon thread,
    and any failure there means silence, never an error."""

    def __init__(self, spawn=_spawn, busy=game_running, which=shutil.which, clock=time.monotonic):
        self._spawn, self._busy, self._which, self._clock = spawn, busy, which, clock
        self._names: queue.Queue = queue.Queue(maxsize=3)      # a held-down arrow key must not build up a backlog
        self._live: list = []                                  # (process, when it started)
        self._thread = None

    def play(self, name) -> None:
        if self._thread is None:
            self._thread = threading.Thread(target=self._work, name="richy-sounds", daemon=True)
            self._thread.start()
        try:
            self._names.put_nowait(name)
        except queue.Full:
            pass

    def _work(self):
        while True:
            try:
                name = self._names.get(timeout=1 if self._live else None)
            except queue.Empty:
                name = None
            try:
                self.reap()
                if name:
                    self.start(name)
            except Exception as e:
                print(f"richy sounds: {e}", file=sys.stderr)

    def reap(self) -> None:
        now, live = self._clock(), []
        for process, started in self._live:
            if process.poll() is not None:
                continue
            if now - started > LONGEST:
                process.kill()
            live.append((process, started))
        self._live = live

    def start(self, name):
        """The started process, or None when this sound should not or cannot be heard."""
        if len(self._live) >= MAX_AT_ONCE or not enabled() or self._busy():
            return None
        file = find(name)
        argv = play_argv(file, self._which) if file else None
        if argv is None:
            return None
        process = self._spawn(argv)
        self._live.append((process, self._clock()))
        return process


def play_startup(player=None, tries=5, pause=1.5) -> bool:
    """Once per login, however often the dock is started. The sound server may still be starting, so it tries for a few seconds."""
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if not runtime:
        return False
    try:
        (Path(runtime) / f"richy-startup-sound{os.environ.get('XDG_SESSION_ID', '')}").touch(exist_ok=False)
    except OSError:
        return False
    player = player or Player()
    for _ in range(tries):
        try:
            process = player.start("startup")
            if process is None:
                return False
            if process.wait(LONGEST) == 0:
                return True
        except subprocess.TimeoutExpired:
            process.kill()
            return False
        except OSError:
            return False
        player.reap()
        time.sleep(pause)
    return False


def sync(run=subprocess.run) -> list:
    """Plasma looks sounds up by its own event names and reads only WAV and Ogg Vorbis, so your files are converted into the
    per-user part of the sound theme. Files somebody else put there are left alone. Returns the events that now use your sounds."""
    theme = _xdg("XDG_DATA_HOME", ".local/share") / "sounds/Richy/stereo"
    made = theme / ".made-by-richy-sounds"
    try:
        ours = set(made.read_text().split())
    except OSError:
        ours = set()
    wanted, events = set(), []
    for name, aliases in ALIASES.items():
        source = find_user(name)
        if source is None:
            continue
        theme.mkdir(parents=True, exist_ok=True)
        sound = theme / f"richy-{name}.wav"
        if not sound.exists() or sound.stat().st_mtime_ns != source.stat().st_mtime_ns:
            part = theme / f".{name}.part.wav"
            r = run(["ffmpeg", "-v", "error", "-nostdin", "-y", "-i", str(source), "-map", "0:a:0", "-t", str(int(LONGEST)), "-ac", "2",
                     "-ar", "48000", "-c:a", "pcm_s16le", str(part)], stdin=subprocess.DEVNULL)
            if r.returncode != 0:                       # not really a sound: Plasma keeps ours
                part.unlink(missing_ok=True)
                continue
            shutil.copystat(source, part)               # its date says which version of your file this is
            part.replace(sound)
        wanted.add(sound.name)
        for event in aliases:
            link = theme / f"{event}.wav"
            if link.is_symlink() or not link.exists():
                link.unlink(missing_ok=True)
                link.symlink_to(sound.name)
                wanted.add(link.name)
                events.append(event)
    for stale in ours - wanted:
        if "/" not in stale:
            (theme / stale).unlink(missing_ok=True)
    if wanted:
        made.write_text("\n".join(sorted(wanted)) + "\n")
    else:
        made.unlink(missing_ok=True)
    return events


def at_login() -> None:
    """What the dock does with sounds when it starts, without waiting for any of it."""
    def job():
        play_startup()
        try:
            sync()
        except OSError as e:
            print(f"richy sounds: {e}", file=sys.stderr)
    threading.Thread(target=job, name="richy-startup-sound", daemon=True).start()


def make_folder() -> Path:
    folder = user_dir()
    folder.mkdir(parents=True, exist_ok=True)
    text = README + "".join(f"{name:<14}{what}\n" for name, what in NAMES.items())
    (folder / "README.txt").write_text(text)
    return folder


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="richy-sounds", description="RichyOS system sounds")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for cmd, what in (("on", "switch system sounds on"), ("off", "switch them off"), ("toggle", "switch them on or off"),
                      ("status", "show whether they are on and which files are used"),
                      ("folder", "open the folder for your own sounds"),
                      ("sync", "use your own notification and error sounds now")):
        sub.add_parser(cmd, help=what)
    sub.add_parser("play", help="play one sound").add_argument("name", choices=list(NAMES))
    args = ap.parse_args(argv)
    if args.cmd in ("on", "off", "toggle"):
        on = not enabled() if args.cmd == "toggle" else args.cmd == "on"
        if not set_enabled(on):
            print("richy-sounds: could not save the setting (kwriteconfig6 failed)", file=sys.stderr)
            return 1
        print(f"System sounds are {'on' if on else 'off'}.")
        if on:
            _play_and_wait("select")
        return 0
    if args.cmd == "status":
        print(f"System sounds are {'on' if enabled() else 'off'}.")
        for name, what in NAMES.items():
            print(f"{name:<14}{what:<42}{find(name) or 'missing'}")
        return 0
    if args.cmd == "play":
        return _play_and_wait(args.name)
    if args.cmd == "folder":
        folder = make_folder()
        print(folder)
        return subprocess.run(["xdg-open", str(folder)]).returncode
    events = sync()
    print(f"Your sounds are used for {len(events)} of Plasma's events." if events else "Plasma uses the RichyOS sounds.")
    return 0


def _play_and_wait(name) -> int:
    file = find(name)
    argv = play_argv(file) if file else None
    if argv is None:
        print("richy-sounds: nothing to play it with" if file else f"richy-sounds: {name} is missing", file=sys.stderr)
        return 1
    try:
        return subprocess.run(argv, timeout=LONGEST).returncode
    except subprocess.TimeoutExpired:
        print("richy-sounds: the sound server did not answer in time", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
