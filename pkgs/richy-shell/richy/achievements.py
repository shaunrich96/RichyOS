"""RetroAchievements for the built-in player: sign in once, then every unlock pops up like on a console.

The heavy lifting (hashing the game, evaluating the achievement conditions every frame, talking to the server) is done
by the official `rcheevos` library, which RichyOS builds as librcheevos.so. This module is the glue:

    Session        - ctypes binding of rc_client; HTTP runs on worker threads, results are handed back on the caller's
                     thread from frame(), so the emulator loop never blocks on the network
    LibretroMemory - lets rcheevos read a libretro core's RAM at RetroAchievements' addresses
    Toaster        - the popup (notify-send) with the trophy badge, plus a short chime
    player_hook    - what richy-player uses; None unless you are signed in and the game's system is supported
    main           - `richy-achievements login | logout | status | test-popup`
"""
from __future__ import annotations

import argparse
import ctypes as C
import html
import json
import math
import os
import queue
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import wave
from dataclasses import dataclass
from pathlib import Path

from . import chd

USER_AGENT = "RichyOS/0.1 (rcheevos)"
DEFAULT_LIB = "/usr/lib/richy/librcheevos.so"

# RetroAchievements console ids (https://retroachievements.org/system-list); only systems RichyOS can play
CONSOLE_IDS = {"genesis": 1, "n64": 2, "snes": 3, "gb": 4, "gba": 5, "gbc": 6, "nes": 7, "ps1": 12, "ps2": 21, "psp": 41}


def console_id(system_id):
    return CONSOLE_IDS.get(system_id)


def lib_path(env=None) -> str:
    return (os.environ if env is None else env).get("RICHY_RCHEEVOS_LIB") or DEFAULT_LIB


# ---- plain data ---------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Toast:
    kind: str            # achievement | mastered | error | warning | info
    title: str
    body: str = ""
    points: int = 0
    icon_url: str | None = None


@dataclass(frozen=True)
class LoginResult:
    ok: bool
    username: str | None = None
    token: str | None = None
    error: str | None = None


# ---- configuration (~/.config/richy/retroachievements.json) --------------------------------------------------------

@dataclass(frozen=True)
class Config:
    username: str | None = None
    token: str | None = None
    enabled: bool = True
    hardcore: bool = False


def default_config_path() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "richy" / "retroachievements.json"


def default_pending_path() -> Path:
    """Unlocks earned while the server could not be reached, waiting to be sent."""
    return Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local" / "state")) / "richy" / "ra-pending.json"


def _read_json(path) -> dict:
    try:
        data = json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_private(path, data: dict) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")     # its own name, and 0600
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(data, f, indent=2)
            f.write("\n")
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise


def load_config(path=None) -> Config:
    d = _read_json(path or default_config_path())
    return Config(d.get("username") or None, d.get("token") or None, d.get("enabled", True) is not False,
                  d.get("hardcore", False) is True)


def save_credentials(path, username, token) -> None:
    d = _read_json(path)
    d.update({"username": username, "token": token})          # the password is never written anywhere
    _write_private(path, d)


def clear_credentials(path) -> None:
    d = _read_json(path)
    d.pop("username", None), d.pop("token", None)
    _write_private(path, d)


# ---- HTTP ---------------------------------------------------------------------------------------------------------------

def http_post(url, data, content_type="application/x-www-form-urlencoded", timeout=15):
    """(body, status). `data` None means GET. Raises OSError when the server cannot be reached."""
    req = urllib.request.Request(url, data=None if data is None else data.encode(), method="GET" if data is None else "POST",
                                 headers={"User-Agent": USER_AGENT, "Content-Type": content_type or "text/plain"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read(), r.status
    except urllib.error.HTTPError as e:
        return e.read(), e.code
    except urllib.error.URLError as e:
        raise OSError(str(e.reason)) from e


def http_get(url, timeout=3) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read(1 << 20)
    except urllib.error.URLError as e:
        raise OSError(str(e.reason)) from e


# ---- rcheevos ctypes ---------------------------------------------------------------------------------------------------

class _Request(C.Structure):
    _fields_ = [("url", C.c_char_p), ("post_data", C.c_char_p), ("content_type", C.c_char_p)]


class _Response(C.Structure):
    _fields_ = [("body", C.c_char_p), ("body_length", C.c_size_t), ("http_status_code", C.c_int)]


class _Achievement(C.Structure):
    _fields_ = [("title", C.c_char_p), ("description", C.c_char_p), ("badge_name", C.c_char * 8),
                ("measured_progress", C.c_char * 24), ("measured_percent", C.c_float), ("id", C.c_uint32),
                ("points", C.c_uint32), ("unlock_time", C.c_int64), ("state", C.c_uint8), ("category", C.c_uint8),
                ("bucket", C.c_uint8), ("unlocked", C.c_uint8), ("rarity", C.c_float), ("rarity_hardcore", C.c_float),
                ("type", C.c_uint8), ("badge_url", C.c_char_p), ("badge_locked_url", C.c_char_p)]


class _Event(C.Structure):
    _fields_ = [("type", C.c_uint32), ("achievement", C.POINTER(_Achievement))]


class _User(C.Structure):
    _fields_ = [("display_name", C.c_char_p), ("username", C.c_char_p), ("token", C.c_char_p)]


class _Game(C.Structure):
    _fields_ = [("id", C.c_uint32), ("console_id", C.c_uint32), ("title", C.c_char_p), ("hash", C.c_char_p)]


READ_CB = C.CFUNCTYPE(C.c_uint32, C.c_uint32, C.c_void_p, C.c_uint32, C.c_void_p)
SERVER_DONE = C.CFUNCTYPE(None, C.POINTER(_Response), C.c_void_p)
SERVER_CB = C.CFUNCTYPE(None, C.POINTER(_Request), SERVER_DONE, C.c_void_p, C.c_void_p)
RESULT_CB = C.CFUNCTYPE(None, C.c_int, C.c_char_p, C.c_void_p, C.c_void_p)
EVENT_CB = C.CFUNCTYPE(None, C.POINTER(_Event), C.c_void_p)

EVENT_ACHIEVEMENT, EVENT_GAME_COMPLETED, EVENT_DISCONNECTED, EVENT_RECONNECTED = 1, 15, 17, 18
RC_INVALID_CREDENTIALS, RC_EXPIRED_TOKEN, RC_NO_GAME_LOADED = -34, -35, -29
NETWORK_ERROR = -2                          # RC_API_SERVER_RESPONSE_RETRYABLE_CLIENT_ERROR
BADGE_URL = "https://media.retroachievements.org/Badge/{}.png"


def _text(raw) -> str:
    return raw.decode("utf-8", "replace") if raw else ""


def load_lib(path) -> C.CDLL:
    lib = C.CDLL(str(path))
    lib.rc_client_create.restype = C.c_void_p
    lib.rc_client_create.argtypes = [READ_CB, SERVER_CB]
    lib.rc_client_destroy.argtypes = [C.c_void_p]
    lib.rc_client_set_event_handler.argtypes = [C.c_void_p, EVENT_CB]
    lib.rc_client_set_hardcore_enabled.argtypes = [C.c_void_p, C.c_int]
    lib.rc_client_begin_login_with_token.argtypes = [C.c_void_p, C.c_char_p, C.c_char_p, RESULT_CB, C.c_void_p]
    lib.rc_client_begin_login_with_password.argtypes = [C.c_void_p, C.c_char_p, C.c_char_p, RESULT_CB, C.c_void_p]
    lib.rc_client_begin_identify_and_load_game.argtypes = [C.c_void_p, C.c_uint32, C.c_char_p, C.c_void_p, C.c_size_t,
                                                           RESULT_CB, C.c_void_p]
    lib.rc_client_do_frame.argtypes = [C.c_void_p]
    lib.rc_client_reset.argtypes = [C.c_void_p]
    lib.rc_client_get_user_info.restype = C.POINTER(_User)
    lib.rc_client_get_user_info.argtypes = [C.c_void_p]
    lib.rc_client_get_game_info.restype = C.POINTER(_Game)
    lib.rc_client_get_game_info.argtypes = [C.c_void_p]
    lib.rc_client_unload_game.argtypes = [C.c_void_p]
    return lib


def _retryable(status) -> bool:
    """An answer that says 'try again later' rather than 'got it' (or 'no')."""
    return status == NETWORK_ERROR or status == 429 or status >= 500 or status <= 0


def _award_entry(url, post):
    """{'url', 'post'} for an unlock submission (without the sign-in token), else None."""
    if not isinstance(url, str) or not isinstance(post, str):
        return None
    fields = dict(urllib.parse.parse_qsl(post))
    if fields.get("r") != "awardachievement":
        return None
    fields.pop("t", None)
    return {"url": url, "post": urllib.parse.urlencode(fields)}


def _valid_pending(e) -> bool:
    """Whatever is in the file is only ever sent to RetroAchievements, and only as an unlock submission."""
    if not (isinstance(e, dict) and isinstance(e.get("url"), str) and isinstance(e.get("post"), str)):
        return False
    host = urllib.parse.urlsplit(e["url"])
    if host.scheme != "https" or not (host.hostname == "retroachievements.org" or (host.hostname or "").endswith(".retroachievements.org")):
        return False
    return dict(urllib.parse.parse_qsl(e["post"])).get("r") == "awardachievement"


class _DaemonPool:
    """A few worker threads for HTTP calls. Unlike ThreadPoolExecutor's, they are daemon threads: Python joins the
    executor's threads at exit, so one slow request kept the player (and the pad-mouse it pauses) alive for its
    whole network timeout after the game had closed."""

    def __init__(self, workers: int, prefix: str):
        self._jobs: queue.SimpleQueue = queue.SimpleQueue()
        self._workers = workers
        for n in range(workers):
            threading.Thread(target=self._work, name=f"{prefix}-{n}", daemon=True).start()

    def _work(self):
        while True:
            job = self._jobs.get()
            if job is None:
                return
            fn, args = job
            try:
                fn(*args)
            except Exception:                       # a failed request must not kill the worker
                pass

    def submit(self, fn, *args) -> None:
        self._jobs.put((fn, args))

    def shutdown(self) -> None:
        try:
            while True:
                self._jobs.get_nowait()             # drop what has not started
        except queue.Empty:
            pass
        for _ in range(self._workers):
            self._jobs.put(None)


class Session:
    """One RetroAchievements session: a user, and (once start() is used) one loaded game."""

    def __init__(self, lib, read_memory, http=http_post, notify=None, hardcore=False, pending=None):
        self.lib = load_lib(lib) if isinstance(lib, (str, Path)) else lib
        self.read_memory, self.http, self.notify = read_memory, http, notify or (lambda toast: None)
        self._pending_path = Path(pending) if pending else None
        self._journal_lock = threading.Lock()
        self._token = None
        self._dirty = False                 # an answer was handed to rcheevos since the last frame
        self.username = self.game_title = self.error = None
        self.ready = self.finished = False
        self._login = None
        self._done = queue.Queue()          # finished HTTP calls waiting to be handed back to rcheevos
        self._pool = _DaemonPool(3, "richy-ra")
        self._alive = True
        self._warned = False
        self._keep = []                     # ctypes callbacks must outlive the client
        self._read_cb, self._server_cb, self._event_cb = READ_CB(self._on_read), SERVER_CB(self._on_server), EVENT_CB(self._on_event)
        self.client = self.lib.rc_client_create(self._read_cb, self._server_cb)
        self.lib.rc_client_set_event_handler(self.client, self._event_cb)
        self._chd = chd.install(self.lib, self.client)      # lets rcheevos identify .chd discs; kept alive with the client
        self.lib.rc_client_set_hardcore_enabled(self.client, 1 if hardcore else 0)

    # -- callbacks from C --------------------------------------------------------------------------------------------
    def _on_read(self, address, buf, n, _client):
        try:
            data = self.read_memory(address, n)
        except Exception:
            return 0
        if not data or len(data) != n:
            return 0
        C.memmove(buf, data, n)
        return n

    def _on_server(self, request, callback, cbdata, _client):
        req = request.contents
        url, post, ctype = _text(req.url), (req.post_data.decode() if req.post_data else None), _text(req.content_type)
        if self._alive:
            self._pool.submit(self._http_job, url, post, ctype, callback, cbdata)

    def _http_job(self, url, post, ctype, callback, cbdata):
        entry = self._journal_add(url, post)         # an unlock is written down before it is sent
        try:
            body, status = self.http(url, post, ctype)
        except Exception as e:                       # offline, DNS, TLS, a bug in a fake: all just "no answer"
            body, status = str(e).encode() or b"network error", NETWORK_ERROR
        if entry is not None and not _retryable(status):
            self._journal_remove(entry)              # the server has answered: it is no longer ours to keep
        self._done.put((callback, cbdata, body, status))

    # -- unlocks that could not be sent ------------------------------------------------------------------------------
    def _journal_load(self) -> list:
        data = _read_json(self._pending_path) if self._pending_path else {}
        items = data.get("pending") if isinstance(data, dict) else None
        return [e for e in items if _valid_pending(e)] if isinstance(items, list) else []

    def _journal_save(self, items: list) -> None:
        try:
            _write_private(self._pending_path, {"pending": items})
        except OSError:
            pass                                     # a read-only home must not stop the game

    def _journal_add(self, url, post):
        entry = _award_entry(url, post)
        if entry is None or not self._pending_path:
            return None
        with self._journal_lock:
            items = [e for e in self._journal_load() if e["post"] != entry["post"]]
            items.append(entry)
            self._journal_save(items)
        return entry

    def _journal_remove(self, entry) -> None:
        with self._journal_lock:
            items = [e for e in self._journal_load() if e["post"] != entry["post"]]
            self._journal_save(items)

    def _replay_pending(self) -> None:
        """Send what an earlier session could not (the player closed before the connection came back)."""
        if not self._pending_path:
            return
        with self._journal_lock:
            mine = [e for e in self._journal_load() if dict(urllib.parse.parse_qsl(e["post"])).get("u") == self.username]
        if mine:
            self._pool.submit(self._replay_job, mine)

    def _replay_job(self, entries) -> None:
        sent = 0
        for e in entries:
            if not self._alive:
                return
            fields = dict(urllib.parse.parse_qsl(e["post"]))
            fields["t"] = self._token or ""          # the token is never stored: use today's
            try:
                body, status = self.http(e["url"], urllib.parse.urlencode(fields), "application/x-www-form-urlencoded")
            except Exception:
                continue                             # still offline: it stays in the file for next time
            if _retryable(status):
                continue
            self._journal_remove(e)
            sent += 1
        if sent:
            self.notify(Toast("info", "RetroAchievements", f"Sent {sent} achievement{'s' if sent != 1 else ''} you earned offline."))

    def _on_event(self, event, _client):
        try:
            e = event.contents
            if e.type == EVENT_ACHIEVEMENT and e.achievement:
                a = e.achievement.contents
                badge = _text(a.badge_url) or BADGE_URL.format(_text(a.badge_name))
                self.notify(Toast("achievement", _text(a.title), _text(a.description), a.points, badge))
            elif e.type == EVENT_GAME_COMPLETED:
                self.notify(Toast("mastered", f"Mastered {self.game_title or 'this game'}",
                                  "You have earned every achievement."))
            elif e.type == EVENT_DISCONNECTED:
                self.notify(Toast("warning", "RetroAchievements offline",
                                  "Unlocks are kept and will be sent when the connection is back."))
            elif e.type == EVENT_RECONNECTED:
                self.notify(Toast("info", "RetroAchievements", "Back online: your unlocks have been sent."))
        except Exception as err:
            print(f"richy achievements: {err}", file=sys.stderr)

    # -- the network pump ---------------------------------------------------------------------------------------------
    def pump(self) -> None:
        while True:
            try:
                callback, cbdata, body, status = self._done.get_nowait()
            except queue.Empty:
                return
            resp = _Response(body, len(body), status)
            self._dirty = True
            callback(C.byref(resp), cbdata)

    def wait(self, predicate, timeout=10.0) -> bool:
        end = time.monotonic() + timeout
        while True:
            self.pump()
            if predicate():
                return True
            if time.monotonic() >= end:
                return False
            time.sleep(0.005)

    def frame(self) -> None:
        """Call once per emulated frame, after the core has run."""
        if self.client:
            self.pump()
            self.lib.rc_client_do_frame(self.client)
            self._dirty = False

    def reset(self) -> None:
        """The emulation jumped (a save state was loaded): forget what the trophies were tracking, so a value that
        merely differs from the one before the jump cannot count as the game having done something."""
        if self.client:
            self.lib.rc_client_reset(self.client)

    # -- sign in ------------------------------------------------------------------------------------------------------
    def _result_cb(self, fn):
        cb = RESULT_CB(lambda result, msg, _c, _u: fn(result, _text(msg)))
        self._keep.append(cb)
        return cb

    def login_with_password(self, username, password, timeout=15.0) -> LoginResult:
        box = []
        cb = self._result_cb(lambda result, msg: box.append((result, msg)))
        self.lib.rc_client_begin_login_with_password(self.client, username.encode(), password.encode(), cb, None)
        if not self.wait(lambda: box, timeout):
            return LoginResult(False, error="RetroAchievements did not answer in time.")
        result, msg = box[0]
        if result != 0:
            return LoginResult(False, error=msg or "Sign-in failed.")
        user = self.lib.rc_client_get_user_info(self.client).contents
        return LoginResult(True, _text(user.username), _text(user.token))

    # -- play ---------------------------------------------------------------------------------------------------------
    def start(self, username, token, console_id, rom_path) -> None:
        """Sign in with a saved token, then identify and load the game; both finish while the game is already running."""
        self.username, self._token = username, token
        self._console, self._rom = console_id, str(rom_path)
        cb = self._result_cb(self._after_login)
        self.lib.rc_client_begin_login_with_token(self.client, username.encode(), token.encode(), cb, None)

    def _after_login(self, result, msg):
        if result != 0:
            self.error, self.finished = msg or "sign-in failed", True
            if result in (RC_INVALID_CREDENTIALS, RC_EXPIRED_TOKEN):
                self._toast_once(Toast("error", "RetroAchievements sign-in expired",
                                       "Run `richy-achievements login` in a terminal to sign in again."))
            else:
                self._toast_once(Toast("error", "RetroAchievements unreachable",
                                       "Achievements will not count in this session."))
            return
        self._replay_pending()
        cb = self._result_cb(self._after_load)
        self.lib.rc_client_begin_identify_and_load_game(self.client, self._console, self._rom.encode(), None, 0, cb, None)

    def _after_load(self, result, msg):
        self.finished = True
        if result == 0:
            game = self.lib.rc_client_get_game_info(self.client)
            self.game_title = _text(game.contents.title) if game else None
            self.ready = True
        else:
            self.error = msg or "game not recognised"
            if result == NETWORK_ERROR or "network" in self.error.lower():
                self._toast_once(Toast("error", "RetroAchievements unreachable",
                                       "Achievements will not count in this session."))
            # an unknown ROM (a hack, a homebrew game) is normal: play on without a popup

    def _toast_once(self, toast):
        if not self._warned:
            self._warned = True
            self.notify(toast)

    def close(self) -> None:
        if self.client and self.ready and self._dirty:
            # rcheevos raises a pending "mastered" event while it unloads the game, and (unmodified upstream code)
            # reads the already-detached game doing so: a segfault.  One more evaluation, with the core still loaded,
            # raises it while the game is there.
            self.lib.rc_client_do_frame(self.client)
            self._dirty = False
        self._alive = False
        self._pool.shutdown()
        if self.client:
            self.lib.rc_client_destroy(self.client)
            self.client = None


# ---- reading a libretro core's memory ---------------------------------------------------------------------------------

class _CoreMemInfo(C.Structure):
    _fields_ = [("data", C.POINTER(C.c_uint8)), ("size", C.c_size_t)]


class _Regions(C.Structure):
    _fields_ = [("data", C.POINTER(C.c_uint8) * 32), ("size", C.c_size_t * 32), ("total_size", C.c_size_t),
                ("count", C.c_uint32)]


CORE_INFO_CB = C.CFUNCTYPE(None, C.c_uint32, C.POINTER(_CoreMemInfo))


class LibretroMemory:
    """Maps RetroAchievements addresses onto the core's system RAM / save RAM (rcheevos' own rc_libretro tables)."""

    def __init__(self, rc_lib, retro_lib, console):
        self._lib = rc_lib
        retro_lib.retro_get_memory_data.restype = C.c_void_p
        retro_lib.retro_get_memory_data.argtypes = [C.c_uint]
        retro_lib.retro_get_memory_size.restype = C.c_size_t
        retro_lib.retro_get_memory_size.argtypes = [C.c_uint]

        def info(memory_id, out):
            out.contents.data = C.cast(retro_lib.retro_get_memory_data(memory_id), C.POINTER(C.c_uint8))
            out.contents.size = retro_lib.retro_get_memory_size(memory_id)

        self._cb = CORE_INFO_CB(info)
        self._regions = _Regions()
        rc_lib.rc_libretro_memory_init.argtypes = [C.POINTER(_Regions), C.c_void_p, CORE_INFO_CB, C.c_uint32]
        rc_lib.rc_libretro_memory_read.argtypes = [C.POINTER(_Regions), C.c_uint32, C.c_void_p, C.c_uint32]
        rc_lib.rc_libretro_memory_read.restype = C.c_uint32
        rc_lib.rc_libretro_memory_init(C.byref(self._regions), None, self._cb, console)

    def read(self, address, n):
        buf = C.create_string_buffer(n)
        got = self._lib.rc_libretro_memory_read(C.byref(self._regions), address, buf, n)
        return buf.raw if got == n else None


class PlayerHook:
    """What richy-player talks to: attach(core_lib) after the game loads, frame() every frame, close() at the end."""

    def __init__(self, session, console, rom_path, username, token):
        self.session, self.console, self.rom_path = session, console, str(rom_path)
        self.username, self.token = username, token
        self.memory = None
        session.read_memory = self._read

    def _read(self, address, n):
        return self.memory.read(address, n) if self.memory else None

    def attach(self, retro_lib, rom_path=None) -> None:
        """rom_path: the file the core was really given, when it differs (a zipped ROM is unpacked first)."""
        self.rom_path = str(rom_path or self.rom_path)
        self.memory = LibretroMemory(self.session.lib, retro_lib, self.console)
        self.session.start(self.username, self.token, self.console, self.rom_path)

    def frame(self) -> None:
        self.session.frame()

    def reset(self) -> None:
        self.session.reset()

    def close(self) -> None:
        self.session.close()


def player_hook(rom_path, system_id, config_path=None, http=http_post, notify=None, env=None, pending_path=None):
    """A PlayerHook, or None: not signed in, switched off, system not on RetroAchievements, or no runtime library."""
    cfg = load_config(config_path)
    console = console_id(system_id)
    if not (cfg.enabled and cfg.username and cfg.token and console):
        return None
    try:
        session = Session(lib_path(env), lambda a, n: None, http=http, notify=notify or Toaster().show,
                          hardcore=cfg.hardcore, pending=pending_path or default_pending_path())
    except OSError:
        return None
    return PlayerHook(session, console, rom_path, cfg.username, cfg.token)


# ---- popups ---------------------------------------------------------------------------------------------------------

def make_chime(path) -> None:
    """A short rising three-note chime (16-bit mono WAV)."""
    rate, notes = 44100, [(659.25, 0.12), (783.99, 0.12), (1046.5, 0.36)]
    frames = bytearray()
    for freq, length in notes:
        n = int(rate * length)
        for i in range(n):
            env = math.exp(-5.0 * i / n) * min(1.0, i / 200)
            sample = env * (0.6 * math.sin(2 * math.pi * freq * i / rate) + 0.25 * math.sin(4 * math.pi * freq * i / rate))
            frames += struct.pack("<h", int(sample * 20000))
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(rate)
        w.writeframes(bytes(frames))


def notify_argv(toast: Toast, icon: str) -> list:
    if toast.kind == "achievement":
        summary = "Achievement unlocked"
        body = f"<b>{html.escape(toast.title)}</b>\n{html.escape(toast.body)}\n{toast.points} points"
    else:
        summary, body = toast.title, html.escape(toast.body)
    return ["notify-send", "--app-name=RichyOS Achievements", f"--icon={icon}", "--expire-time=7000",
            "--urgency=normal", "--category=presence", "--", summary, body]


def _spawn(argv, **kw):
    try:
        return subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kw)
    except OSError:
        return None


class Toaster:
    STOCK_ICON = "applications-games"
    PLAYERS = ("pw-play", "paplay", "aplay")

    def __init__(self, run=_spawn, fetch=http_get, cache_dir=None, which=shutil.which, threaded=True):
        self.run, self.fetch, self.which, self.threaded = run, fetch, which, threaded
        self.cache = Path(cache_dir or Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "richy" / "badges")

    def show(self, toast: Toast) -> None:
        if self.threaded:
            threading.Thread(target=self._show, args=(toast,), daemon=True).start()
        else:
            self._show(toast)

    def _badge(self, url):
        name = (url or "").rsplit("/", 1)[-1]
        if not re.fullmatch(r"[A-Za-z0-9_-]+\.(png|jpg|jpeg)", name):
            return None
        path = self.cache / name
        if not path.exists():
            try:
                data = self.fetch(url, timeout=3)
                self.cache.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
            except OSError:
                return None
        return str(path)

    def _show(self, toast: Toast) -> None:
        try:
            icon = self._badge(toast.icon_url) or self.STOCK_ICON
            self.run(notify_argv(toast, icon))
            if toast.kind in ("achievement", "mastered"):
                player = next((p for p in self.PLAYERS if self.which(p)), None)
                if player:
                    chime = self.cache / "chime.wav"
                    if not chime.exists():
                        make_chime(chime)
                    self.run([player, str(chime)])
        except Exception as err:             # a popup must never take the game down
            print(f"richy achievements: {err}", file=sys.stderr)


# ---- command line -------------------------------------------------------------------------------------------------------

def default_prompt(label, secret=False):
    if sys.stdin.isatty():
        import getpass
        return getpass.getpass(f"{label}: ") if secret else input(f"{label}: ")
    kind = "--password" if secret else "--inputbox"
    out = subprocess.run(["kdialog", "--title", "RetroAchievements", kind, label], capture_output=True, text=True)
    if out.returncode != 0:
        raise SystemExit(1)
    return out.stdout.strip()


def main(argv=None, http=http_post, prompt=default_prompt) -> int:
    ap = argparse.ArgumentParser(prog="richy-achievements", description="RetroAchievements for RichyOS")
    ap.add_argument("--config", default=str(default_config_path()), help=argparse.SUPPRESS)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("login", help="sign in (your password is only sent to retroachievements.org, never stored)")
    sub.add_parser("logout", help="forget the saved sign-in")
    sub.add_parser("status", help="show who is signed in")
    sub.add_parser("test-popup", help="show a sample unlock popup")
    args = ap.parse_args(argv)
    cfg = Path(args.config)
    if args.cmd == "status":
        c = load_config(cfg)
        print(f"Signed in as {c.username}." if c.username and c.token else "Not signed in: run `richy-achievements login`.")
        return 0
    if args.cmd == "logout":
        clear_credentials(cfg)
        print("Signed out.")
        return 0
    if args.cmd == "test-popup":
        Toaster(threaded=False).show(Toast("achievement", "Warm Up", "This is what an unlock looks like.", 5))
        return 0
    try:
        session = Session(lib_path(), lambda a, n: None, http=http)
    except OSError as err:
        print(f"richy-achievements: cannot load librcheevos ({err})", file=sys.stderr)
        return 1
    try:
        result = session.login_with_password(prompt("RetroAchievements user name"), prompt("Password", secret=True))
    finally:
        session.close()
    if not result.ok:
        print(f"Sign-in failed: {result.error}", file=sys.stderr)
        return 1
    save_credentials(cfg, result.username, result.token)
    print(f"Signed in as {result.username}. Achievements now pop up in the built-in player.")
    return 0
