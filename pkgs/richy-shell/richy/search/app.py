"""richy-search: Spotlight-style overlay (PySide6 + QtQuick). Bound to Meta+Space and the controller's Menu/Options button."""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QEventLoop, QObject, QTimer, QUrl, Property, Signal, Slot
from PySide6.QtGui import QGuiApplication, QImage
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtQml import QQmlApplicationEngine

from .. import library, sounds
from ..xmb.app import ThemeIcons
from .engine import Index, build_index

HERE = Path(__file__).parent
SERVER_NAME = "richy-search"
VISIBLE_ROWS = 9
REINDEX_AFTER = 30.0          # seconds


def demo_index() -> Index:
    def it(id_, title, sub="", icon=""):
        return {"id": id_, "title": title, "subtitle": sub, "icon": icon, "argv": ["demo", title]}
    return Index([
        it("steam:1", "Starlight Drifter", "Steam"),
        it("steam:2", "Deep Harbor", "Steam"), it("steam:3", "Mothlight", "Steam"),
        it("rom:a", "Pixel Quest", "Nintendo Entertainment System"),
        it("rom:b", "Iron Saga", "PlayStation 2"), it("rom:c", "Metroid Fusion", "Game Boy Advance"),
        it("app:ff.desktop", "Firefox", "Web Browser", "firefox"),
        it("app:vlc.desktop", "VLC media player", "Play movies", "vlc"),
        it("app:discord.desktop", "Discord", "Voice and screen share", "discord"),
        it("app:files.desktop", "Files", "Browse your files", "system-file-manager"),
        it("set:roms", "Open ROM Folder", "~/Games/ROMs"), it("pwr:off", "Shut Down", "", "richy-shutdown"),
        {"id": "file:/home/demo/Documents/Resume 2026.pdf", "title": "Resume 2026.pdf",
         "subtitle": "/home/demo/Documents", "icon": "", "argv": ["xdg-open", "/home/demo/Documents/Resume 2026.pdf"]},
    ])


class Host(QObject):
    resultsChanged = Signal()
    toggleRequested = Signal()

    def __init__(self, demo=False, index=None):
        super().__init__()
        self.demo, self.launched, self.window = demo, [], None
        self.sounds = None if demo else sounds.Player()
        self._built = time.monotonic()
        self.index = index or (demo_index() if demo else build_index(library.Paths.default()))
        self._results = self.index.search("", VISIBLE_ROWS)

    @Property("QVariantList", notify=resultsChanged)
    def results(self):
        return self._results

    @Slot(str)
    def query(self, text):
        self._results = self.index.search(text, VISIBLE_ROWS)
        self.resultsChanged.emit()

    @Slot()
    def reindex(self):
        if not self.demo and time.monotonic() - self._built > REINDEX_AFTER:
            self.index = build_index(library.Paths.default())
            self._built = time.monotonic()

    @Slot(str)
    def sound(self, name):
        if self.sounds:
            self.sounds.play(name)

    @Slot(int)
    def activate(self, i):
        if not 0 <= i < len(self._results):
            return
        r = self._results[i]
        self.launched.append(list(r["argv"]))
        self.index.recents.add(r)
        if self.demo:
            return
        try:
            subprocess.Popen(r["argv"], start_new_session=True, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as e:
            print(f"richy-search: cannot start {r['argv'][0]}: {e}", file=sys.stderr)
            self.sound("error")
            return
        self.sound("select")
        library.remember_launched(library.Paths.default(), r["argv"])      # games started here count for the Recent row


@dataclass
class Ctx:
    app: QGuiApplication
    engine: QQmlApplicationEngine
    host: Host
    root: object

    def close(self):
        self.engine.deleteLater()


def create_app(demo=False, size=None, index=None):
    app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])
    app.setApplicationName("richy-search")
    app.setDesktopFileName("richy-search")           # Wayland app_id, matched by the KWin rule
    engine = QQmlApplicationEngine()
    engine.addImageProvider("theme", ThemeIcons())
    host = Host(demo=demo, index=index)
    engine.rootContext().setContextProperty("host", host)
    engine.load(QUrl.fromLocalFile(str(HERE / "Main.qml")))
    if not engine.rootObjects():
        raise RuntimeError("could not load the search interface (see Qt errors above)")
    root = engine.rootObjects()[0]
    host.window = root
    if size is None:
        geo = app.primaryScreen().availableGeometry()
        root.setPosition(geo.topLeft())
        size = (geo.width(), geo.height())
    root.setWidth(size[0])
    root.setHeight(size[1])
    return Ctx(app, engine, host, root)


def _settle(ms=300):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def render(ctx: Ctx) -> QImage:
    _settle(250)
    return ctx.root.grabWindow()


def _send_toggle() -> bool:
    sock = QLocalSocket()
    sock.connectToServer(SERVER_NAME)
    if not sock.waitForConnected(300):
        return False
    sock.write(b"toggle")
    sock.flush()
    sock.waitForBytesWritten(300)
    sock.disconnectFromServer()
    return True


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="richy-search")
    ap.add_argument("--demo", action="store_true", help="use sample data")
    ap.add_argument("--background", action="store_true", help="start hidden and wait for --toggle")
    ap.add_argument("--toggle", action="store_true", help="show/hide the running instance (starting one if needed)")
    args = ap.parse_args(argv)
    if args.toggle and _send_toggle():
        return 0
    ctx = create_app(demo=args.demo)
    QLocalServer.removeServer(SERVER_NAME)
    server = QLocalServer()
    server.listen(SERVER_NAME)
    server.newConnection.connect(lambda: (server.nextPendingConnection(), ctx.host.toggleRequested.emit()))
    if not args.background:
        ctx.host.toggleRequested.emit()
    ctx.app.setQuitOnLastWindowClosed(False)
    return ctx.app.exec()


if __name__ == "__main__":
    sys.exit(main())
