"""richy-files: a controller-friendly file manager (PySide6 + QtQuick) on top of ``model``."""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QObject, QUrl, Property, Signal, Slot
from PySide6.QtGui import QGuiApplication, QImage
from PySide6.QtQml import QQmlApplicationEngine

from .. import library
from ..fmt import fmt_bytes
from ..systems import detect_system
from ..xmb.app import ThemeIcons, _settle
from . import model
from .model import FilesError

HERE = Path(__file__).parent


def start_location(argv, base) -> Path:
    """Folder to open for the command-line arguments (a URI, a path, or a file whose folder is wanted)."""
    if not argv:
        return Path.home()
    p = model.parse_location(argv[0], base)
    if p.is_file():
        p = p.parent
    return p if p.is_dir() else Path.home()


def _when(ts: int) -> str:
    return time.strftime("%d/%m/%Y %I:%M %p", time.localtime(ts))


class Host(QObject):
    changed = Signal()
    pathChanged = Signal()
    messageChanged = Signal()
    emptyTrashRequested = Signal()

    def __init__(self, home, start, dry_run=False):
        super().__init__()
        self.home, self.dry_run, self.launched = Path(home), dry_run, []
        self._path, self._entries, self._places = Path(start), [], []
        self._back, self._fwd = [], []
        self._hidden, self._sort, self._reverse = False, "name", False
        self._clip, self._clip_mode = [], "copy"
        self._msg, self._focus_name, self._in_trash = "", None, False
        rom_root = library.Paths.default().rom_root
        self._rom_root = rom_root
        self.refreshPlaces()
        if not self._load(self._path):
            self._path = self.home
            self._load(self._path)

    # -- properties
    @Property(str, notify=pathChanged)
    def path(self):
        return str(self._path)

    @Property(str, notify=pathChanged)
    def pathName(self):
        return "Trash" if self._in_trash else (self._path.name or "/")

    @Property("QVariantList", notify=changed)
    def entries(self):
        return self._entries

    @Property("QVariantList", notify=changed)
    def places(self):
        return self._places

    @Property(bool, notify=pathChanged)
    def inTrash(self):
        return self._in_trash

    @Property(bool, notify=changed)
    def showHidden(self):
        return self._hidden

    @Property(str, notify=changed)
    def sortBy(self):
        return self._sort

    @Property(bool, notify=changed)
    def sortReverse(self):
        return self._reverse

    @Property(str, notify=changed)
    def clipMode(self):
        return self._clip_mode

    @Property(int, notify=changed)
    def clipCount(self):
        return len(self._clip)

    @Property(bool, notify=pathChanged)
    def canBack(self):
        return bool(self._back)

    @Property(bool, notify=pathChanged)
    def canForward(self):
        return bool(self._fwd)

    @Property(str, notify=changed)
    def summary(self):
        n = len(self._entries)
        text = f"{n} item{'s' if n != 1 else ''}"
        if not self._in_trash:
            try:
                text += f"  \u00b7  {fmt_bytes(shutil.disk_usage(self._path).free)} free"
            except OSError:
                pass
        return text

    @Property(str, notify=messageChanged)
    def lastMessage(self):
        return self._msg

    # -- loading
    def refreshPlaces(self):
        self._places = [{"label": p.label, "path": str(p.path), "icon": p.icon}
                        for p in model.places(self.home, model.current_drives(), self._rom_root)]

    def _load(self, path: Path) -> bool:
        try:
            trash_files = model.trash_dir() / "files"
            in_trash = Path(os.path.abspath(path)) == trash_files
            if in_trash:
                rows = [{"name": i.name, "path": str(i.path), "isDir": i.is_dir, "isLink": False, "hidden": False,
                         "kind": "folder" if i.is_dir else model.kind_of(i.name),
                         "sizeText": "" if i.is_dir else fmt_bytes(i.size),
                         "size": i.size, "mtime": 0,
                         "modifiedText": ("Deleted " + i.deleted.replace("T", " ")[:16]) if i.deleted else "",
                         "original": str(i.original) if i.original else ""} for i in model.list_trash()]
            else:
                rows = [{"name": e.name, "path": str(e.path), "isDir": e.is_dir, "isLink": e.is_link,
                         "hidden": e.hidden, "kind": e.kind, "size": e.size, "mtime": e.mtime,
                         "sizeText": "" if e.is_dir else fmt_bytes(e.size), "modifiedText": _when(e.mtime),
                         "original": ""} for e in model.list_dir(path, self._hidden, self._sort, self._reverse)]
        except FilesError as e:
            self.say(str(e))
            return False
        self._entries, self._in_trash = rows, in_trash
        return True

    def _go(self, path: Path, push=True, focus=None) -> bool:
        old = self._path
        if not self._load(path):
            return False
        if push and path != old:
            self._back.append(old)
            self._fwd.clear()
        self._path, self._focus_name = path, focus
        self.pathChanged.emit()
        self.changed.emit()
        return True

    def _reload(self):
        self._load(self._path)
        self.changed.emit()

    # -- navigation
    @Slot(str)
    def go(self, path):
        p = Path(os.path.abspath(os.path.expanduser(path))) if path else self.home
        self._go(p)

    @Slot()
    def up(self):
        if self._in_trash:
            self._go(self.home, focus="Trash")
            return
        if self._path.parent != self._path:
            self._go(self._path.parent, focus=self._path.name)

    @Slot()
    def back(self):
        if self._back:
            target = self._back.pop()
            self._fwd.append(self._path)
            self._go(target, push=False, focus=self._path.name)

    @Slot()
    def forward(self):
        if self._fwd:
            target = self._fwd.pop()
            self._back.append(self._path)
            self._go(target, push=False)

    @Slot()
    def refresh(self):
        self.refreshPlaces()
        self._reload()

    @Slot(result=int)
    def focusIndex(self):
        name, self._focus_name = self._focus_name, None
        return next((i for i, e in enumerate(self._entries) if e["name"] == name), 0)

    @Slot(str, result=int)
    def indexOf(self, name):
        return next((i for i, e in enumerate(self._entries) if e["name"] == name), 0)

    @Slot(int)
    def activate(self, i):
        if not 0 <= i < len(self._entries):
            return
        e = self._entries[i]
        if self._in_trash:
            return self.say("Use Restore to bring it back")
        if e["isDir"]:
            return self._go(Path(e["path"]))
        is_rom = bool(detect_system(Path(e["path"])))
        # these two are normally text and music, so xdg-open would not start the game
        direct = is_rom and Path(e["path"]).suffix.lower() in (".md", ".m3u")
        argv = ["richy-rom", e["path"]] if direct else model.open_argv(e["path"])
        self.launched.append(argv)
        if self.dry_run:
            return
        try:
            subprocess.Popen(argv, start_new_session=True, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as err:
            self.say(f"Cannot open it: {err.strerror or err}")
            return
        if is_rom:               # a game opened from here counts for the Recent row
            library.remember_launched(library.Paths.default(), ["richy-rom", e["path"]])

    # -- view options
    @Slot()
    def toggleHidden(self):
        self._hidden = not self._hidden
        self._reload()

    @Slot(str)
    def setSort(self, key):
        self._reverse = (not self._reverse) if key == self._sort else False
        self._sort = key
        self._reload()

    # -- messages
    @Slot(str)
    def say(self, text):
        self._msg = text
        self.messageChanged.emit()

    # -- operations (indices refer to the current listing)
    def _paths(self, indices):
        return [Path(self._entries[i]["path"]) for i in indices if 0 <= i < len(self._entries)]

    @Slot(str, result=bool)
    def newFolder(self, name):
        if self._in_trash:
            self.say("Cannot create folders in the trash")
            return False
        try:
            model.new_folder(self._path, name)
        except FilesError as e:
            self.say(str(e))
            return False
        self._reload()
        self.say(f"Created “{name}”")
        return True

    @Slot(int, str, result=bool)
    def rename(self, index, name):
        paths = self._paths([index])
        if not paths or self._in_trash:
            return False
        try:
            model.rename(paths[0], name)
        except FilesError as e:
            self.say(str(e))
            return False
        self._reload()
        return True

    @Slot("QVariantList")
    def trashItems(self, indices):
        if self._in_trash:
            return self.say("Already in the trash")
        done, errors = 0, []
        for p in self._paths([int(i) for i in indices]):
            try:
                model.trash(p)
                done += 1
            except FilesError as e:
                errors.append(str(e))
        self._reload()
        self.say(errors[0] if errors else f"Moved {done} item{'s' if done != 1 else ''} to the trash")

    def _remember(self, indices, mode):
        paths = self._paths([int(i) for i in indices])
        if self._in_trash or not paths:
            return
        self._clip, self._clip_mode = paths, mode
        self.changed.emit()
        self.say(f"{'Cut' if mode == 'cut' else 'Copied'} {len(paths)} item{'s' if len(paths) != 1 else ''}")

    @Slot("QVariantList")
    def copyItems(self, indices):
        self._remember(indices, "copy")

    @Slot("QVariantList")
    def cutItems(self, indices):
        self._remember(indices, "cut")

    @Slot()
    def paste(self):
        if not self._clip or self._in_trash:
            return
        res = model.paste(self._clip, self._clip_mode, self._path)
        if self._clip_mode == "cut":
            self._clip = []
        self._reload()
        if res.errors:
            self.say(res.errors[0])
        else:
            self.say(f"Pasted {len(res.done)} item{'s' if len(res.done) != 1 else ''}")

    @Slot("QVariantList")
    def restoreSelected(self, indices):
        if not self._in_trash:
            return
        wanted = {self._entries[int(i)]["name"] for i in indices if 0 <= int(i) < len(self._entries)}
        errors, done = [], 0
        for item in model.list_trash():
            if item.name in wanted:
                try:
                    model.restore(item)
                    done += 1
                except FilesError as e:
                    errors.append(str(e))
        self._reload()
        self.say(errors[0] if errors else f"Restored {done} item{'s' if done != 1 else ''}")

    @Slot()
    def askEmptyTrash(self):
        self.emptyTrashRequested.emit()

    @Slot()
    def emptyTrash(self):
        problems = []
        n = model.empty_trash(problems)
        self._reload()
        left = len(problems)
        self.say(f"Emptied the trash ({n} item{'s' if n != 1 else ''})" if not left else
                 f"Deleted {n} item{'s' if n != 1 else ''}; {left} could not be deleted ({problems[0]})")


@dataclass
class Ctx:
    app: QGuiApplication
    engine: QQmlApplicationEngine
    host: Host
    root: object

    def close(self):
        self.engine.deleteLater()


def demo_home() -> Path:
    """A believable home folder in a temporary directory, for --demo and screenshots."""
    home = Path(tempfile.mkdtemp(prefix="richy-files-demo-"))
    os.environ["XDG_DATA_HOME"] = str(home / ".local/share")
    files = {"Documents/Resume 2026.pdf": 182_000, "Documents/Notes.txt": 2_300, "Documents/Budget.csv": 14_000,
             "Downloads/Discord Setup.AppImage": 94_000_000, "Downloads/movie.mkv": 1_400_000_000,
             "Downloads/Starlight Drifter Setup.exe": 640_000_000, "Pictures/screenshot 2026-12-20.png": 2_400_000,
             "Music/Track 01.flac": 31_000_000, "Games/ROMs/snes/Pixel Quest.sfc": 2_097_152,
             "Games/ROMs/gba/Metroid Fusion.gba": 8_388_608, "Games/ROMs/ps1/Iron Saga.pbp": 412_000_000}
    for rel, size in files.items():
        p = home / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "wb") as f:
            f.truncate(size)
    for d in ("Documents/Projects", "Documents/School", "Videos", "Desktop"):
        (home / d).mkdir(parents=True, exist_ok=True)
    (home / ".config").mkdir(exist_ok=True)
    return home


def create_app(home=None, start=None, demo=False, size=None, dry_run=False):
    app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])
    app.setApplicationName("richy-files")
    app.setDesktopFileName("richy-files")
    if demo:
        home = demo_home()
        start, dry_run = start or home / "Downloads", True
    home = Path(home) if home else Path.home()
    engine = QQmlApplicationEngine()
    engine.addImageProvider("theme", ThemeIcons())
    host = Host(home, Path(start) if start else home, dry_run=dry_run)
    engine.rootContext().setContextProperty("host", host)
    engine.load(QUrl.fromLocalFile(str(HERE / "Main.qml")))
    if not engine.rootObjects():
        raise RuntimeError("could not load the file manager interface (see Qt errors above)")
    root = engine.rootObjects()[0]
    if size:
        root.setWidth(size[0])
        root.setHeight(size[1])
    return Ctx(app, engine, host, root)


def render(ctx: Ctx) -> QImage:
    _settle(250)
    return ctx.root.grabWindow()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="richy-files")
    ap.add_argument("location", nargs="*", help="folder (or file:// URI) to open")
    ap.add_argument("--demo", action="store_true", help="use a sample home folder")
    args = ap.parse_args(argv)
    ctx = create_app(start=None if args.demo else start_location(args.location, Path.cwd()), demo=args.demo)
    ctx.root.show()
    return ctx.app.exec()


if __name__ == "__main__":
    sys.exit(main())
