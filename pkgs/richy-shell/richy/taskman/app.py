"""richy-taskman: system stats, running apps and processes, with a safe 'end task' (PySide6 + QtQuick)."""
from __future__ import annotations

import argparse
import os
import sys
from collections import deque
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, QUrl, Property, Signal, Slot
from PySide6.QtGui import QGuiApplication, QImage
from PySide6.QtQml import QQmlApplicationEngine

from .. import library
from ..xmb.app import ThemeIcons, _settle
from . import model

HERE = Path(__file__).parent
HISTORY = 60
MAX_PROCESS_ROWS = 300
REFRESH_MS = 1500
SORTS = {"cpu": (lambda r: r["cpu"], True), "rss": (lambda r: r["rss"], True),
         "name": (lambda r: r["name"].casefold(), False), "pid": (lambda r: r["pid"], False)}


def _demo_state():
    """Fixed, believable data for screenshots and tests."""
    gb = 1024 ** 3
    stats = {"cpu": 37.0, "cores": [62, 30, 45, 12, 55, 20, 18, 41, 70, 25, 8, 33], "core_count": 12, "freq": 3860,
             "mem_total": 32 * gb, "mem_used": int(14.2 * gb), "mem_percent": 44.4,
             "swap_total": 8 * gb, "swap_used": int(0.4 * gb), "swap_percent": 5.0,
             "disks": [{"mount": "/", "total": 953 * gb, "used": 412 * gb, "percent": 43.2},
                       {"mount": "/home", "total": 1862 * gb, "used": 1190 * gb, "percent": 63.9}],
             "net_up": 180 * 1024, "net_down": 5.2 * 1024 ** 2, "temps": [], "cpu_temp": 61.0, "gpu": 54,
             "battery": {"percent": 82, "plugged": True, "secs_left": None},
             "uptime": 3600 * 7 + 60 * 21, "load": [1.8, 1.5, 1.2]}
    mk = model.Proc
    procs = [
        mk(1, 0, "systemd", ["systemd"], "root", 0.0, 12 * 1024 ** 2, 0.04, 1, 1.0, "sleeping"),
        mk(612, 1, "kwin_wayland", ["kwin_wayland"], "me", 14.0, 310 * 1024 ** 2, 1.0, 22, 2.0, "running"),
        mk(700, 1, "steam", ["steam"], "me", 3.0, 480 * 1024 ** 2, 1.5, 40, 3.0, "sleeping"),
        mk(701, 700, "starlightdrifter.exe", ["starlightdrifter.exe"], "me", 310.0, int(5.1 * gb), 16.0, 64, 4.0, "running"),
        mk(800, 1, "discord", ["discord"], "me", 22.0, 720 * 1024 ** 2, 2.2, 31, 5.0, "sleeping"),
        mk(801, 800, "Discord Helper", ["discord"], "me", 9.0, 410 * 1024 ** 2, 1.3, 18, 6.0, "sleeping"),
        mk(900, 1, "vlc", ["vlc", "movie.mkv"], "me", 18.0, 260 * 1024 ** 2, 0.8, 14, 7.0, "running"),
        mk(950, 1, "qbittorrent", ["qbittorrent"], "me", 6.0, 190 * 1024 ** 2, 0.6, 20, 8.0, "sleeping"),
        mk(1000, 1, "richy-xmb", ["richy-xmb"], "me", 2.0, 140 * 1024 ** 2, 0.4, 9, 9.0, "sleeping"),
        mk(1100, 1, "pipewire", ["pipewire"], "me", 1.0, 30 * 1024 ** 2, 0.1, 3, 1.5, "sleeping"),
    ]
    entries = {"steam": model.DesktopApp("steam", "Steam", "steam", frozenset({"steam"})),
               "discord": model.DesktopApp("discord", "Discord", "discord", frozenset({"discord"})),
               "vlc": model.DesktopApp("vlc", "VLC media player", "vlc", frozenset({"vlc"})),
               "qbittorrent": model.DesktopApp("qbittorrent", "qBittorrent", "qbittorrent", frozenset({"qbittorrent"}))}
    return stats, procs, entries


class Host(QObject):
    changed = Signal()
    messageChanged = Signal()

    def __init__(self, demo=False):
        super().__init__()
        self.demo, self.ended = demo, []
        self._msg = ""
        self._sort = "cpu"
        self._stats, self._apps, self._rows, self._procs = {}, [], [], []
        self._history = {k: deque([0.0] * HISTORY, maxlen=HISTORY) for k in ("cpu", "mem", "down", "up")}
        self._timer = QTimer(self)
        self._timer.setInterval(REFRESH_MS)
        self._timer.timeout.connect(self.refresh)
        if demo:
            self._demo = _demo_state()
            for i in range(HISTORY):                              # a believable trace for screenshots
                self._history["cpu"].append(25 + 20 * abs(((i * 7) % 23) - 11) / 11)
                self._history["mem"].append(40 + i * 0.07)
                self._history["down"].append(2e6 + 3e6 * abs(((i * 5) % 17) - 8) / 8)
                self._history["up"].append(1e5 + 2e5 * abs(((i * 3) % 13) - 6) / 6)
        else:
            self._sampler = model.Sampler()
            self._entries = model.desktop_entries(library.Paths.default().app_dirs)
        self.refresh()

    # -- data for the interface
    @Property("QVariantMap", notify=changed)
    def stats(self):
        return self._stats

    @Property("QVariantList", notify=changed)
    def apps(self):
        return self._apps

    @Property("QVariantList", notify=changed)
    def procs(self):
        return self._rows

    @Property("QVariantMap", notify=changed)
    def history(self):
        return {k: list(v) for k, v in self._history.items()}

    @Property(str, notify=messageChanged)
    def lastMessage(self):
        return self._msg

    # -- sampling
    @Slot()
    def start(self):
        self._timer.start()

    @Slot()
    def stop(self):
        self._timer.stop()

    @Slot()
    def refresh(self):
        if self.demo:
            stats, procs, entries = self._demo
        else:
            procs, entries = self._sampler.processes(), self._entries
            stats = self._sampler.stats()
        self._procs = procs
        self._stats = stats
        n = max(stats["core_count"], 1)
        self._groups = model.group_apps(procs, entries)
        self._apps = [self._app_row(g, n) for g in self._groups]
        self._rebuild_rows(n)
        if not self.demo:
            for key, val in (("cpu", stats["cpu"]), ("mem", stats["mem_percent"]),
                             ("down", stats["net_down"]), ("up", stats["net_up"])):
                self._history[key].append(val)
        self.changed.emit()

    def _rebuild_rows(self, n=None):
        n = n or max(self._stats.get("core_count", 1), 1)
        rows = [self._proc_row(p, n) for p in self._procs]
        key, rev = SORTS[self._sort]
        rows.sort(key=key, reverse=rev)
        self._rows = rows[:MAX_PROCESS_ROWS]

    @staticmethod
    def _app_row(g, n):
        share = g.cpu / n
        return {"id": g.id, "name": g.name, "icon": g.icon, "cpu": share, "cpuText": f"{share:.1f}%",
                "rss": g.rss, "rssText": model.fmt_bytes(g.rss), "count": g.count, "pids": list(g.pids)}

    @staticmethod
    def _proc_row(p, n):
        share = p.cpu / n
        why = model.protected_reason(p)
        return {"pid": p.pid, "name": p.name, "user": p.user, "cpu": share, "cpuText": f"{share:.1f}%",
                "rss": p.rss, "rssText": model.fmt_bytes(p.rss), "threads": p.threads, "status": p.status,
                "protected": bool(why), "protectReason": f"Protected: {why}" if why else "",
                "cmd": " ".join(p.cmdline)[:200]}

    @Slot(str)
    def setSort(self, key):
        if key in SORTS and key != self._sort:
            self._sort = key
            self._rebuild_rows()
            self.changed.emit()

    @Property(str, notify=changed)
    def sortBy(self):
        return self._sort

    # -- messages and actions
    @Slot(str)
    def say(self, text):
        self._msg = text
        self.messageChanged.emit()

    @Slot(str, bool)
    def endApp(self, app_id, force):
        self.ended.append(("app", app_id, bool(force)))
        group = next((g for g in self._groups if g.id == app_id), None)
        if group is None:
            return self.say("That app is not running anymore")
        if self.demo:
            return self.say(("Ended " if force else "Asked ") + (group.name + ("" if force else " to quit")))
        members = [p for p in self._procs if p.pid in set(group.pids)]
        res = model.terminate_group(members, bool(force))
        if res.ended:
            self.say(("Ended " if force else "Asked ") + group.name + ("" if force else " to quit"))
        else:
            self.say(res.reasons[0] if res.reasons else "Nothing to end")
        QTimer.singleShot(700, self.refresh)

    @Slot(int, bool)
    def endTask(self, pid, force):
        self.ended.append(("task", int(pid), bool(force)))
        proc = next((p for p in self._procs if p.pid == pid), None)
        name = proc.name if proc else str(pid)
        if self.demo:
            return self.say(("Ended " if force else "Asked ") + (name if force else name + " to quit"))
        res = model.terminate(pid, proc.started if proc else None, bool(force))
        self.say((("Ended " if force else "Asked ") + (name if force else name + " to quit")) if res.ok else res.reason)
        QTimer.singleShot(700, self.refresh)


@dataclass
class Ctx:
    app: QGuiApplication
    engine: QQmlApplicationEngine
    host: Host
    root: object

    def close(self):
        self.host.stop()
        self.engine.deleteLater()


def create_app(demo=False, size=None):
    app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])
    app.setApplicationName("richy-taskman")
    app.setDesktopFileName("richy-taskman")
    engine = QQmlApplicationEngine()
    engine.addImageProvider("theme", ThemeIcons())
    host = Host(demo=demo)
    engine.rootContext().setContextProperty("host", host)
    engine.load(QUrl.fromLocalFile(str(HERE / "Main.qml")))
    if not engine.rootObjects():
        raise RuntimeError("could not load the task manager interface (see Qt errors above)")
    root = engine.rootObjects()[0]
    if size:
        root.setWidth(size[0])
        root.setHeight(size[1])
    return Ctx(app, engine, host, root)


def render(ctx: Ctx) -> QImage:
    _settle(250)
    return ctx.root.grabWindow()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="richy-taskman")
    ap.add_argument("--demo", action="store_true", help="use sample data")
    args = ap.parse_args(argv)
    ctx = create_app(demo=args.demo)
    ctx.root.show()
    ctx.host.start()
    return ctx.app.exec()


if __name__ == "__main__":
    sys.exit(main())
