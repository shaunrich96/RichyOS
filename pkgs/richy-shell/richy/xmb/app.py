"""richy-xmb: the PS3-XMB-style dock / full-screen menu (PySide6 + QtQuick)."""
from __future__ import annotations

import argparse
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QEventLoop, QObject, QRect, QTimer, QUrl, Property, Signal, Slot
from PySide6.QtGui import QGuiApplication, QIcon, QImage, QPixmap, QRegion
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickImageProvider

from .. import library, sounds, windows
from .covers import CoverFinder

HERE = Path(__file__).parent
SERVER_NAME = "richy-xmb"


def demo_categories():
    def mk(prefix, title, sub, argv=None, icon=""):
        return {"id": f"{prefix}:{title}", "title": title, "subtitle": sub, "icon": icon,
                "argv": argv or [prefix, title]}
    return [
        {"id": "games", "title": "Games", "icon": "games", "items": [
            mk("steam", n, "Steam") for n in ("Starlight Drifter", "Deep Harbor", "Mothlight", "Paper Kingdom",
                                               "Ember Trail", "Orbital Keeper", "Quiet Forge", "Nine Lanterns")]},
        {"id": "windows", "title": "Windows", "icon": "windows", "items": [
            mk("richy-run", n, "Windows") for n in ("Neon District", "Old Mill Tycoon", "Coastline Racer")]},
        {"id": "retro", "title": "Retro", "icon": "retro", "items": [
            mk("richy-rom", n, s) for n, s in (("Pixel Quest", "Nintendo Entertainment System"),
                                                 ("Turbo Racer", "Super Nintendo"), ("Blade Kingdom", "Sega Genesis"),
                                                 ("Star Pilot 64", "Nintendo 64"), ("Night Circuit", "PlayStation"),
                                                 ("Iron Saga", "PlayStation 2"))]},
        {"id": "apps", "title": "Apps", "icon": "apps", "items": [
            mk("gio", n, "", icon=i) for n, i in (("Files", "richy-files"), ("Terminal", "richy-terminal"),
                                                    ("Web Browser", "richy-web"), ("Text Editor", "richy-editor"))]},
        {"id": "settings", "title": "Settings", "icon": "settings", "items": [
            mk("richy-run", "Run Windows Program…", "Install or open a .exe / .msi", icon="richy-windows")]},
        {"id": "power", "title": "Power", "icon": "power", "items": [
            mk("systemctl", n, "", icon=i) for n, i in (("Sleep", "richy-sleep"), ("Log Out", "richy-logout"),
                                                          ("Restart", "richy-restart"), ("Shut Down", "richy-shutdown"))]},
    ]


# Where our own icons are: installed, or next to the sources when run from the repository.
ICON_DIRS = (Path("/usr/share/icons/Richy"), HERE.parent.parent / "icons/Richy")


def find_icon(name) -> QIcon:
    """The active theme's icon (Richy on RichyOS, which falls back to WhiteSur), else our own whatever theme is chosen."""
    icon = QIcon.fromTheme(name)
    if icon.isNull() and "/" not in name:
        for file in (d / sub / f"{name}.svg" for d in ICON_DIRS for sub in ("apps", "files")):
            if file.is_file():
                return QIcon(str(file))
    return icon


class ThemeIcons(QQuickImageProvider):
    """image://theme/<name> -> that icon, or nothing when no theme has it."""

    def __init__(self):
        super().__init__(QQuickImageProvider.ImageType.Pixmap)

    def requestPixmap(self, name, size, requested):
        side = requested.width() if requested.width() > 0 else 128
        icon = find_icon(name)
        return icon.pixmap(side, side) if not icon.isNull() else QPixmap()


class Host(QObject):
    categoriesChanged = Signal()
    toggleRequested = Signal()

    def __init__(self, demo=False):
        super().__init__()
        self.demo = demo
        self.launched = []
        self.sounds = None if demo else sounds.Player()
        self.window = None
        self._cats = []
        self._env = None
        self.reload()

    @Property("QVariantList", notify=categoriesChanged)
    def categories(self):
        return self._cats

    @Slot()
    def reload(self):
        if self.demo:
            cats = demo_categories()
        else:
            env = self._env = library.Paths.default()
            env.ensure_dirs()
            cats = library.build_categories(env)
            running = windows.running_items()
            if running:
                cats.insert(0, {"id": "running", "title": "Running", "icon": "running", "items": running})
        if cats != self._cats:
            self._cats = cats
            self.categoriesChanged.emit()

    @Slot(str)
    def sound(self, name):
        if self.sounds:
            self.sounds.play(name)

    @Slot("QVariantList")
    def launch(self, argv):
        argv = [str(a) for a in argv]
        self.launched.append(argv)
        if self.demo:
            return
        try:
            subprocess.Popen(argv, start_new_session=True, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as e:
            print(f"richy-xmb: cannot start {argv[0]}: {e}", file=sys.stderr)
            self.sound("error")
            return
        self.sound("select")
        library.remember_launch(self._env, self._cats, argv)      # shows up in the Recent row next time the menu opens

    @Slot("QVariantList")
    def setInputRects(self, rects):
        """Limit mouse input to the dock/list so the transparent overlay never blocks the desktop."""
        if self.window is None:
            return
        region = QRegion()
        for x, y, w, h in rects:
            region = region.united(QRegion(QRect(int(x), int(y), int(w), int(h))))
        self.window.setMask(region)            # empty region = no mask (full-screen mode)


@dataclass
class Ctx:
    app: QGuiApplication
    engine: QQmlApplicationEngine
    host: Host
    root: object

    def close(self):
        self.engine.deleteLater()


def create_app(demo=False, size=None, mode="dock"):
    app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])
    app.setApplicationName("richy-xmb")
    app.setDesktopFileName("richy-xmb")          # Wayland app_id, matched by the KWin rule
    engine = QQmlApplicationEngine()
    engine.addImageProvider("theme", ThemeIcons())
    host = Host(demo=demo)
    engine.rootContext().setContextProperty("host", host)
    engine.load(QUrl.fromLocalFile(str(HERE / "Main.qml")))
    if not engine.rootObjects():
        raise RuntimeError("could not load the XMB interface (see Qt errors above)")
    root = engine.rootObjects()[0]
    host.window = root
    if size is None:
        geo = app.primaryScreen().availableGeometry()
        root.setPosition(geo.topLeft())
        size = (geo.width(), geo.height())
    root.setWidth(size[0])
    root.setHeight(size[1])
    root.setProperty("mode", mode)
    return Ctx(app, engine, host, root)


def _settle(ms=450):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def render(ctx: Ctx, mode="dock", popup=False, cat=0, sel=0) -> QImage:
    """Put the UI in a state and grab it (used by tests and the screenshot script)."""
    root = ctx.root
    root.setProperty("mode", mode)
    root.setProperty("cat", cat)
    root.setProperty("sel", sel)
    root.setProperty("popupOpen", popup)
    if popup:
        root.setProperty("popupX", root.width() / 2)
    _settle()
    return root.grabWindow()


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
    ap = argparse.ArgumentParser(prog="richy-xmb")
    ap.add_argument("--demo", action="store_true", help="show sample data")
    ap.add_argument("--fullscreen", action="store_true", help="start in full-screen XMB mode")
    ap.add_argument("--toggle", action="store_true", help="toggle dock/full mode of the running instance")
    args = ap.parse_args(argv)
    if not args.demo and _send_toggle():          # one dock per session: starting it again toggles the running one
        return 0
    ctx = create_app(demo=args.demo, mode="full" if (args.fullscreen or args.toggle) else "dock")
    QLocalServer.removeServer(SERVER_NAME)
    server = QLocalServer()
    server.listen(SERVER_NAME)
    server.newConnection.connect(lambda: (server.nextPendingConnection(), ctx.host.toggleRequested.emit()))
    QTimer(ctx.app, interval=60_000, timeout=ctx.host.reload).start()
    if not args.demo:
        finder = CoverFinder()
        QTimer(ctx.app, interval=20_000, timeout=lambda: finder.check(ctx.host.categories)).start()
    if not args.demo:
        sounds.at_login()
    return ctx.app.exec()


if __name__ == "__main__":
    sys.exit(main())
