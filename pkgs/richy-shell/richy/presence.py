"""richy-presence: show the game you are playing on Discord ("Rich Presence").

Discord only shows a presence for a *Discord application*, and an application id is tied to a developer account, so
RichyOS cannot ship one. Create one (free, 1 minute) at https://discord.com/developers/applications, name it
"RichyOS" (that is the name people see after "Playing"), then run `richy-presence --client-id <Application ID>`.

The daemon looks at the running programs: the built-in player, PCSX2, Dolphin, PPSSPP, melonDS, Vita3K, xemu, Steam games
and Windows programs started through richy-run. It speaks Discord's local IPC protocol itself (no extra library).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import signal
import socket
import struct
import sys
import time
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path

from .systems import SYSTEMS, clean_title, detect_system

OP_HANDSHAKE, OP_FRAME, OP_CLOSE, OP_PING, OP_PONG = range(5)

SETUP_HELP = """richy-presence: no Discord application id is set, so nothing will be shown on Discord.
  1. Open https://discord.com/developers/applications and press "New Application". Name it RichyOS
     (people see "Playing RichyOS", with your game on the next line).
  2. Copy its "Application ID".
  3. Run:  richy-presence --client-id <that number>
     then log out and in again (or: systemctl --user restart richy-presence)."""


# ---- Discord's IPC framing ---------------------------------------------------------------------------------------

def encode(op: int, payload: dict) -> bytes:
    data = json.dumps(payload, separators=(",", ":")).encode()
    return struct.pack("<II", op, len(data)) + data


def decode(buf: bytes):
    """(opcode, payload, rest) for the first whole frame in buf, or None if it is not complete yet."""
    if len(buf) < 8:
        return None
    op, ln = struct.unpack("<II", buf[:8])
    if len(buf) < 8 + ln:
        return None
    return op, json.loads(buf[8:8 + ln] or b"{}"), buf[8 + ln:]


def socket_candidates(env) -> list:
    """Where Discord may have put its socket: native, Flatpak and Snap installs."""
    bases = [env.get(k) for k in ("XDG_RUNTIME_DIR", "TMPDIR") if env.get(k)]
    out = []
    for base in bases:
        for sub in ("", "app/com.discordapp.Discord", "snap.discord"):
            out += [Path(base) / sub / f"discord-ipc-{i}" for i in range(10)]
    return out


class Discord:
    def __init__(self, client_id: str, env=None, timeout: float = 2.0):
        self.client_id, self.env, self.timeout = str(client_id), dict(os.environ if env is None else env), timeout
        self._sock = None
        self._buf = b""

    @property
    def connected(self) -> bool:
        return self._sock is not None

    def close(self) -> None:
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
        self._sock, self._buf = None, b""

    def _read_frame(self, sock):
        while True:
            frame = decode(self._buf)
            if frame:
                op, payload, self._buf = frame
                if op == OP_PING:
                    sock.sendall(encode(OP_PONG, payload))
                    continue
                return op, payload
            chunk = sock.recv(4096)
            if not chunk:
                raise ConnectionError("Discord closed the connection")
            self._buf += chunk

    def connect(self) -> bool:
        self.close()
        for path in socket_candidates(self.env):
            if not path.exists():
                continue
            s = socket.socket(socket.AF_UNIX)
            s.settimeout(self.timeout)
            try:
                s.connect(str(path))
                s.sendall(encode(OP_HANDSHAKE, {"v": 1, "client_id": self.client_id}))
                while True:
                    op, payload = self._read_frame(s)
                    if op == OP_CLOSE:
                        break
                    if payload.get("evt") == "READY":
                        self._sock = s
                        return True
            except (OSError, ValueError):
                pass
            self._buf = b""
            s.close()
        return False

    def poll(self) -> bool:
        """Notice, without waiting, that Discord went away while we had nothing to send (and answer its pings).
        Returns whether the connection is still there."""
        if self._sock is None:
            return False
        sock = self._sock
        try:
            sock.setblocking(False)
            try:
                while True:
                    chunk = sock.recv(4096)
                    if not chunk:
                        raise ConnectionError("Discord closed the connection")
                    self._buf += chunk
            except BlockingIOError:
                pass
            finally:
                sock.settimeout(self.timeout)
            while True:
                frame = decode(self._buf)
                if not frame:
                    break
                op, payload, self._buf = frame
                if op == OP_PING:
                    sock.sendall(encode(OP_PONG, payload))
                elif op == OP_CLOSE:
                    raise ConnectionError("Discord closed the connection")
        except (OSError, ValueError):
            self.close()
            return False
        return True

    def set_activity(self, activity, pid=None) -> bool:
        if self._sock is None:
            return False
        frame = {"cmd": "SET_ACTIVITY", "args": {"pid": pid if pid is not None else os.getpid(), "activity": activity},
                 "nonce": str(uuid.uuid4())}
        try:
            self._sock.sendall(encode(OP_FRAME, frame))
            op, payload = self._read_frame(self._sock)
        except (OSError, ValueError):
            self.close()
            return False
        if op == OP_CLOSE:
            self.close()
            return False
        return payload.get("evt") != "ERROR"


# ---- what to show ------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Game:
    name: str
    system: str | None = None
    pid: int | None = None


def _clamp(text: str) -> str:
    text = text[:128]
    return text if len(text) >= 2 else text.ljust(2, "\u00a0")      # Discord rejects fields shorter than 2 characters


def build_activity(game: Game, started: int) -> dict:
    return {"details": _clamp(game.name), "state": _clamp(game.system or "RichyOS"),
            "timestamps": {"start": int(started)}, "assets": {"large_text": "RichyOS"}, "instance": False}


# ---- recognising games from running programs ---------------------------------------------------------------------

_SYS = {k: v.name for k, v in SYSTEMS.items()}
_CORE_SYSTEM = {core: s.id for s in SYSTEMS.values() for core in s.cores}
_NOT_GAMES = re.compile(r"setup|install|unins|uninstall|redist|crash|helper|update", re.I)
_WINE_TOOLS = {"winecfg", "msiexec", "regedit", "wineboot", "winetricks", "wine", "cmd", "explorer"}


def _program(argv) -> str:
    """The program that is running: for `python /usr/bin/foo` that is foo."""
    first = os.path.basename(argv[0]).lower()
    if first.startswith("python") and len(argv) > 1:
        return os.path.basename(argv[1]).lower()
    return first


def _args(argv):
    first = os.path.basename(argv[0]).lower()
    return argv[2:] if first.startswith("python") and len(argv) > 1 else argv[1:]


def _positional(args, skip_values=("--core",)):
    out, skip = [], False
    for a in args:
        if skip:
            skip = False
        elif a in skip_values:
            skip = True
        elif a and not a.startswith("-"):
            out.append(a)
    return out


def _rom_game(rom, pid, system_id=None, allowed=None) -> Game:
    sid = system_id or detect_system(rom)
    if allowed and sid not in allowed:
        sid = allowed[0]
    return Game(clean_title(os.path.basename(rom)) or os.path.basename(rom), _SYS.get(sid), pid)


def _detect_one(pid, argv, steam_name):
    prog, args = _program(argv), _args(argv)
    if prog == "richy-player":
        pos = _positional(args)
        if not pos:
            return None
        sid = detect_system(pos[-1])
        if sid is None and "--core" in args:
            i = args.index("--core")
            sid = _CORE_SYSTEM.get(os.path.basename(args[i + 1])) if i + 1 < len(args) else None
        return _rom_game(pos[-1], pid, sid)
    if prog in ("pcsx2-qt", "pcsx2"):
        rest = args[args.index("--") + 1:] if "--" in args else _positional(args)
        return _rom_game(rest[-1], pid, "ps2") if rest else None
    if prog.startswith("dolphin-emu"):
        rom = None
        for i, a in enumerate(args):
            if a.startswith("--exec="):
                rom = a.split("=", 1)[1]
            elif a in ("-e", "--exec") and i + 1 < len(args):
                rom = args[i + 1]
        return _rom_game(rom, pid, allowed=("gamecube", "wii")) if rom else None
    if prog in ("ppsspp", "ppssppsdl", "ppssppqt"):
        pos = _positional(args)
        return _rom_game(pos[-1], pid, "psp") if pos else None
    if prog == "melonds":
        pos = _positional(args)
        return _rom_game(pos[-1], pid, "nds") if pos else None
    if prog == "xemu":
        if "-dvd_path" in args and args.index("-dvd_path") + 1 < len(args):
            return _rom_game(args[args.index("-dvd_path") + 1], pid, "xbox")
        return None
    if prog == "vita3k":
        if "-r" in args and args.index("-r") + 1 < len(args):
            return Game(f"PS Vita game {args[args.index('-r') + 1]}", _SYS["vita"], pid)
        return None
    if prog == "reaper" and "SteamLaunch" in args:
        m = next((re.fullmatch(r"AppId=(\d+)", a) for a in args if re.fullmatch(r"AppId=\d+", a)), None)
        if m:
            appid = m.group(1)
            return Game(steam_name(appid) or f"Steam game {appid}", "Steam", pid)
        return None
    if prog == "umu-run":
        exe = args[0] if args else ""
        base = exe.replace("\\", "/").rsplit("/", 1)[-1]
        if base.lower() in _WINE_TOOLS or not base.lower().endswith(".exe") or _NOT_GAMES.search(base):
            return None
        return Game(base[:-4], "Windows", pid)
    return None


def detect_games(procs, steam_name) -> list:
    games = []
    for pid, argv in procs:
        if not argv:
            continue
        try:
            game = _detect_one(pid, argv, steam_name)
        except (IndexError, ValueError):
            game = None
        if game:
            games.append(game)
    return games


# ---- reading /proc and Steam's library ---------------------------------------------------------------------------

def scan_proc(root=Path("/proc")) -> list:
    out = []
    for d in sorted((p for p in Path(root).iterdir() if p.name.isdigit()), key=lambda p: int(p.name)):
        try:
            raw = (d / "cmdline").read_bytes()
        except OSError:
            continue
        argv = [a.decode("utf-8", "replace") for a in raw.split(b"\0") if a]
        if argv:
            out.append((int(d.name), argv))
    return out


def process_start_time(pid: int, root=Path("/proc"), hz=None):
    """When the process started, as a Unix time (boot time + start ticks), or None if it is gone."""
    try:
        boot = next(int(l.split()[1]) for l in (Path(root) / "stat").read_text().splitlines() if l.startswith("btime"))
        stat = (Path(root) / str(pid) / "stat").read_text()
        ticks = int(stat.rsplit(")", 1)[1].split()[19])      # field 22; the name (field 2) may contain spaces and ')'
    except (OSError, StopIteration, ValueError, IndexError):
        return None
    return boot + ticks // (hz or os.sysconf("SC_CLK_TCK"))


def steam_libraries(home=None) -> list:
    home = Path(home or Path.home())
    libs = [home / ".local/share/Steam/steamapps", home / ".steam/steam/steamapps",
            home / ".var/app/com.valvesoftware.Steam/.local/share/Steam/steamapps"]
    for lib in list(libs):
        try:
            text = (lib / "libraryfolders.vdf").read_text(errors="ignore")
        except OSError:
            continue
        libs += [Path(p) / "steamapps" for p in re.findall(r'"path"\s+"([^"]+)"', text)]
    return libs


def steam_name(appid: str, libs) -> str | None:
    if not str(appid).isdigit():
        return None
    for lib in libs:
        try:
            text = (Path(lib) / f"appmanifest_{appid}.acf").read_text(errors="ignore")
        except OSError:
            continue
        m = re.search(r'"name"\s+"([^"]*)"', text)
        if m:
            return m.group(1)
    return None


# ---- the daemon --------------------------------------------------------------------------------------------------

class Daemon:
    def __init__(self, client, scan, detect, now=time.time, start_time=process_start_time):
        self.client, self.scan, self.detect, self.now, self.start_time = client, scan, detect, now, start_time
        self._current = None        # the game we consider "the" game right now
        self._shown = None          # what Discord currently displays for us

    def _pick(self, games):
        if self._current in games:
            return self._current                  # keep showing it: do not flip back and forth between two games
        return games[-1] if games else None       # otherwise the newest (highest pid)

    def tick(self) -> None:
        self._current = self._pick(self.detect(self.scan()))
        if self.client.connected:
            self.client.poll()                    # Discord may have quit and come back since the game last changed
        if not self.client.connected:
            if not self.client.connect():
                return                            # Discord is not running: try again next tick
            self._shown = None                    # fresh connection: Discord shows nothing of ours yet
        if self._current == self._shown:
            return
        game = self._current
        activity = None
        if game is not None:
            started = (self.start_time(game.pid) if game.pid else None) or self.now()
            activity = build_activity(game, started)
        if self.client.set_activity(activity, pid=os.getpid()) or self.client.connected:
            self._shown = game                    # sent, or rejected while still connected (do not spam it every tick)

    def run(self, interval: float = 5.0) -> None:
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
        try:
            while True:
                try:
                    self.tick()
                except Exception as err:          # a daemon must outlive one odd process
                    print(f"richy-presence: {err}", file=sys.stderr)
                time.sleep(interval)
        finally:
            self.client.set_activity(None, pid=os.getpid())
            self.client.close()


# ---- configuration and command line ------------------------------------------------------------------------------

def default_config() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "richy" / "discord.json"


def load_client_id(path, env=None):
    env = os.environ if env is None else env
    value = env.get("RICHY_DISCORD_CLIENT_ID")
    if value is None:
        try:
            value = json.loads(Path(path).read_text()).get("client_id")
        except (OSError, ValueError, AttributeError):
            return None
    value = str(value or "").strip()
    return value if re.fullmatch(r"\d+", value) else None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="richy-presence", description="Show your game on Discord")
    ap.add_argument("--config", default=str(default_config()))
    ap.add_argument("--client-id", help="your Discord application id (see discord.com/developers)")
    ap.add_argument("--detect", action="store_true", help="print the games that would be shown, then exit")
    ap.add_argument("--proc", default="/proc", help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    if args.client_id is not None:
        if not re.fullmatch(r"\d+", args.client_id):
            print("richy-presence: the application id is a number like 123456789012345678", file=sys.stderr)
            return 2
        cfg = Path(args.config)
        cfg.parent.mkdir(parents=True, exist_ok=True)
        cfg.write_text(json.dumps({"client_id": args.client_id}) + "\n")
        print(f"Saved. Discord will show your games as soon as you restart the service "
              f"(systemctl --user restart richy-presence).")
        return 0
    libs = steam_libraries()
    detect = lambda procs: detect_games(procs, steam_name=lambda appid: steam_name(appid, libs))  # noqa: E731
    scan = lambda: scan_proc(args.proc)  # noqa: E731
    if args.detect:
        print(json.dumps([asdict(g) for g in detect(scan())]))
        return 0
    client_id = load_client_id(args.config)
    if not client_id:
        print(SETUP_HELP, file=sys.stderr)
        return 0
    Daemon(Discord(client_id), scan, detect).run()
    return 0
