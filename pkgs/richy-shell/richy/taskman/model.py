"""Task manager logic (no Qt): system statistics, process sampling, app grouping and safe termination.

Everything here works on plain data so it can be tested with synthetic processes. ``Sampler`` is the only part that
touches the live system (via psutil and /sys). CPU figures are per-core like top (100 = one busy core); the
interface divides by the core count when it wants a share of the whole machine.
"""
from __future__ import annotations

import configparser
import os
import re
import shlex
import signal
import time
from dataclasses import dataclass, field
from pathlib import Path

import psutil

from ..fmt import fmt_bytes


# ---- formatting ---------------------------------------------------------------------------------
def fmt_rate(n: float) -> str:
    return f"{fmt_bytes(n)}/s"


def fmt_duration(seconds: float) -> str:
    s = int(max(seconds, 0))
    d, rem = divmod(s, 86400)
    h, rem = divmod(rem, 3600)
    m = rem // 60
    if d:
        return f"{d}d {h}h"
    if h:
        return f"{h}h {m}m"
    return f"{m}m"


# ---- data ---------------------------------------------------------------------------------------
@dataclass
class Proc:
    pid: int
    ppid: int
    name: str
    cmdline: list
    user: str
    cpu: float
    rss: int
    mem_percent: float
    threads: int
    started: float
    status: str
    cgroup: str = ""


@dataclass
class DesktopApp:
    id: str
    name: str
    icon: str
    exec_names: frozenset
    wmclass: str = ""


@dataclass
class AppGroup:
    id: str
    name: str
    icon: str
    pids: list = field(default_factory=list)
    cpu: float = 0.0
    rss: int = 0
    mem_percent: float = 0.0

    @property
    def count(self) -> int:
        return len(self.pids)


@dataclass
class KillResult:
    ok: bool
    reason: str = ""


@dataclass
class GroupResult:
    ended: int = 0
    skipped: int = 0
    failed: int = 0
    reasons: list = field(default_factory=list)


# ---- systemd scopes: the reliable way to know which application a process belongs to -------------
_LAUNCHERS = {"flatpak", "gnome", "glib", "kde", "plasma", "snap", "dbus"}
_UNIT = re.compile(r"app-(.+?)\.(?:scope|service)$")
_ESCAPE = re.compile(r"\\x([0-9a-fA-F]{2})")


# The dock and the search window run as their own systemd units and everything they start lands in that same unit.
_LAUNCHER_PREFIXES = ("richy-xmb", "richy-search")


def is_launcher(app_id) -> bool:
    return bool(app_id) and app_id.startswith(_LAUNCHER_PREFIXES)


def scope_app_id(cgroup: str):
    """Application id from a /proc/<pid>/cgroup text such as ``0::/.../app-flatpak-org.foo.Bar-123.scope``."""
    for line in (cgroup or "").splitlines():
        path = line.split(":", 2)[-1]
        for comp in reversed(path.split("/")):
            m = _UNIT.fullmatch(comp)
            if not m:
                continue
            body = m.group(1)
            if "@" in body:
                parts = body.split("@", 1)[0].split("-")
            else:
                parts = body.split("-")[:-1]                       # the scope form ends in a random part
            if len(parts) > 1 and parts[0] in _LAUNCHERS:
                parts = parts[1:]
            app_id = _ESCAPE.sub(lambda e: chr(int(e.group(1), 16)), "-".join(parts))
            if app_id:
                return app_id
    return None


# ---- desktop entries ----------------------------------------------------------------------------
def _exec_names(exec_line: str) -> frozenset:
    try:
        tokens = shlex.split(exec_line)
    except ValueError:
        tokens = exec_line.split()
    tokens = [t for t in tokens if not re.fullmatch(r"%[a-zA-Z%]", t)]
    while tokens and (tokens[0] == "env" or re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", tokens[0])):
        tokens.pop(0)
    if not tokens:
        return frozenset()
    if os.path.basename(tokens[0]) == "flatpak" and "run" in tokens:
        rest = [t for t in tokens[tokens.index("run") + 1:] if not t.startswith("-")]
        return frozenset(rest[:1])
    return frozenset({os.path.basename(tokens[0])})


def desktop_entries(dirs) -> dict:
    """{desktop id (file stem): DesktopApp} for visible applications; earlier directories win."""
    found: dict = {}
    for d in map(Path, dirs):
        if not d.is_dir():
            continue
        for f in sorted(d.glob("*.desktop")):
            if f.stem in found:
                continue
            cp = configparser.ConfigParser(interpolation=None, strict=False)
            try:
                cp.read(f, encoding="utf-8")
                e = cp["Desktop Entry"]
            except (configparser.Error, KeyError, UnicodeDecodeError, OSError):
                continue
            if e.get("Type") != "Application" or not e.get("Name"):
                continue
            if "true" in (e.get("NoDisplay", "").lower(), e.get("Hidden", "").lower()):
                continue
            found[f.stem] = DesktopApp(f.stem, e["Name"], e.get("Icon", ""), _exec_names(e.get("Exec", "")),
                                       e.get("StartupWMClass", ""))
    return found


_INTERPRETERS = re.compile(r"(python[\d.]*|sh|bash|java|node|wine[\w-]*|perl|ruby)$")


def _executable_names(p: Proc) -> list:
    names = [p.name]
    if p.cmdline:
        first = os.path.basename(p.cmdline[0])
        names.append(first)
        if _INTERPRETERS.fullmatch(first) and len(p.cmdline) > 1:
            names.append(os.path.basename(p.cmdline[1]))
    return names


def group_apps(procs, entries: dict) -> list:
    """Applications with the combined CPU/memory of every process that belongs to them, busiest first."""
    by_pid = {p.pid: p for p in procs}
    by_exec: dict = {}
    for e in entries.values():
        for n in e.exec_names:
            by_exec.setdefault(n, e.id)
            by_exec.setdefault(n.casefold(), e.id)

    own: dict = {}

    def own_app(p: Proc):
        if p.pid not in own:
            app = scope_app_id(p.cgroup)
            if is_launcher(app):               # that unit also holds what the launcher started: go by executable
                app = None
            if not app:
                for n in _executable_names(p):
                    app = by_exec.get(n) or by_exec.get(n.casefold())
                    if app:
                        break
            own[p.pid] = app
        return own[p.pid]

    groups: dict = {}
    for p in procs:
        cur, seen, app = p, set(), None
        while cur is not None and cur.pid not in seen:           # inherit from the nearest ancestor with an app
            seen.add(cur.pid)
            app = own_app(cur)
            if is_launcher(app) and cur is not p:     # what the dock starts is not part of the dock
                app = None
                break
            if app:
                break
            cur = by_pid.get(cur.ppid)
        if not app:
            continue
        g = groups.get(app)
        if g is None:
            entry = entries.get(app)
            g = groups[app] = AppGroup(app, entry.name if entry else app, entry.icon if entry else "")
        g.pids.append(p.pid)
        g.cpu += p.cpu
        g.rss += p.rss
        g.mem_percent += p.mem_percent
    return sorted(groups.values(), key=lambda g: (-g.cpu, -g.rss, g.name.casefold()))


# ---- ending tasks -------------------------------------------------------------------------------
_PROTECTED_NAMES = {"kwin_wayland", "kwin_x11", "plasmashell", "dbus-daemon", "dbus-broker", "dbus-broker-launch",
                    "pipewire", "pipewire-pulse", "wireplumber", "xwayland", "kded6", "polkitd", "networkmanager",
                    "upowerd", "bluetoothd", "udisksd", "wpa_supplicant", "iwd",
                    "kwin_wayland_wrapper", "startplasma-wayland", "startplasma-x11", "plasma_session", "ksmserver",
                    "kglobalacceld", "plasma-ksplash"}
_PROTECTED_PREFIXES = ("systemd", "sddm")


def protected_reason(p) -> "str | None":
    """Why this process must not be ended from the task manager, or None."""
    if p.pid in (1, 2) or p.ppid == 2:
        return "system or kernel process"
    if p.pid == os.getpid():
        return "the task manager itself"
    n = p.name.casefold()
    if n in _PROTECTED_NAMES or n.startswith(_PROTECTED_PREFIXES):
        return "needed to keep the desktop and system running"
    return None


def terminate(pid: int, started=None, force: bool = False) -> KillResult:
    """Ask a process to quit (SIGTERM), or kill it outright (``force``). ``started`` guards against pid reuse."""
    try:
        p = psutil.Process(pid)
        if started is not None and abs(p.create_time() - started) > 1.0:
            return KillResult(False, "That process changed since the list was drawn; refresh and try again")
        why = protected_reason(Proc(pid, p.ppid(), p.name(), [], "", 0, 0, 0, 1, 0, "", ""))
        if why:
            return KillResult(False, f"Protected: {why}")
        p.send_signal(signal.SIGKILL if force else signal.SIGTERM)
        return KillResult(True)
    except psutil.NoSuchProcess:
        return KillResult(False, "That process is not running anymore")
    except psutil.AccessDenied:
        return KillResult(False, "No permission to end that process (it belongs to another user)")


def terminate_group(procs, force: bool = False) -> GroupResult:
    res = GroupResult()
    for p in procs:
        if protected_reason(p):
            res.skipped += 1
            continue
        r = terminate(p.pid, p.started, force)
        if r.ok:
            res.ended += 1
        else:
            res.failed += 1
            res.reasons.append(r.reason)
    return res


# ---- system statistics --------------------------------------------------------------------------
def gpu_busy(drm_root="/sys/class/drm"):
    """GPU load in percent when the driver exposes it (amdgpu does); None otherwise."""
    for f in sorted(Path(drm_root).glob("card*/device/gpu_busy_percent")):
        try:
            return max(0, min(100, int(f.read_text().strip())))
        except (OSError, ValueError):
            continue
    return None


def flatten_temps(temps: dict) -> list:
    out = []
    for chip, entries in (temps or {}).items():
        for t in entries:
            out.append({"label": f"{chip} {t.label}".strip(), "current": float(t.current)})
    return out


def cpu_temp(flat: list):
    """The CPU package temperature if a sensor for it can be identified."""
    for want in ("package id", "tctl", "tdie"):
        for t in flat:
            if want in t["label"].casefold():
                return t["current"]
    for chip in ("coretemp", "k10temp", "zenpower", "x86_pkg_temp", "cpu_thermal", "acpitz"):
        hits = [t["current"] for t in flat if t["label"].casefold().startswith(chip)]
        if hits:
            return max(hits)
    return None


class Sampler:
    def __init__(self, clock=time.monotonic, net_counters=None, drm_root="/sys/class/drm"):
        self._clock = clock
        self._net = net_counters or psutil.net_io_counters
        self._drm = drm_root
        self._last_net = None
        psutil.cpu_percent(None)
        psutil.cpu_percent(None, percpu=True)

    # -- processes
    def processes(self) -> list:
        total = psutil.virtual_memory().total or 1
        out = []
        for p in psutil.process_iter():
            try:
                with p.oneshot():
                    name = p.name()
                    try:
                        cmd = p.cmdline() or [name]
                    except psutil.AccessDenied:
                        cmd = [name]
                    try:
                        user = p.username()
                    except (psutil.AccessDenied, KeyError):
                        user = str(p.uids().real)
                    rss = p.memory_info().rss
                    out.append(Proc(pid=p.pid, ppid=p.ppid(), name=name, cmdline=cmd, user=user,
                                    cpu=p.cpu_percent(None), rss=rss, mem_percent=rss * 100.0 / total,
                                    threads=p.num_threads(), started=p.create_time(), status=p.status(),
                                    cgroup=self._cgroup(p.pid)))
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                continue
        return out

    @staticmethod
    def _cgroup(pid: int) -> str:
        try:
            return Path(f"/proc/{pid}/cgroup").read_text()
        except OSError:
            return ""

    # -- machine
    def stats(self) -> dict:
        now = self._clock()
        mem, swap = psutil.virtual_memory(), psutil.swap_memory()
        cores = psutil.cpu_percent(None, percpu=True)
        freq = psutil.cpu_freq() if hasattr(psutil, "cpu_freq") else None
        flat = flatten_temps(psutil.sensors_temperatures() if hasattr(psutil, "sensors_temperatures") else {})
        bat = psutil.sensors_battery() if hasattr(psutil, "sensors_battery") else None
        up = down = 0.0
        counters = self._net()
        if self._last_net is not None:
            dt = now - self._last_net[0]
            if dt > 0:
                up = max(counters.bytes_sent - self._last_net[1].bytes_sent, 0) / dt
                down = max(counters.bytes_recv - self._last_net[1].bytes_recv, 0) / dt
        self._last_net = (now, counters)
        return {
            "cpu": psutil.cpu_percent(None), "cores": cores, "core_count": len(cores) or 1,
            "freq": round(freq.current) if freq else None,
            "mem_total": mem.total, "mem_used": mem.total - mem.available, "mem_percent": mem.percent,
            "swap_total": swap.total, "swap_used": swap.used, "swap_percent": swap.percent,
            "disks": self._disks(), "net_up": up, "net_down": down,
            "temps": flat, "cpu_temp": cpu_temp(flat), "gpu": gpu_busy(self._drm),
            "battery": None if bat is None else {"percent": round(bat.percent), "plugged": bool(bat.power_plugged),
                                                  "secs_left": bat.secsleft if bat.secsleft and bat.secsleft > 0 else None},
            "uptime": time.time() - psutil.boot_time(), "load": list(os.getloadavg()),
        }

    @staticmethod
    def _disks() -> list:
        out, seen = [], set()
        mounts = [(p.device, p.mountpoint) for p in psutil.disk_partitions(all=False)] or [("/", "/")]
        for dev, mount in mounts:
            if dev in seen:
                continue
            seen.add(dev)
            try:
                u = psutil.disk_usage(mount)
            except OSError:
                continue
            out.append({"mount": mount, "total": u.total, "used": u.used, "percent": u.percent})
        return out
