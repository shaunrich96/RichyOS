#!/usr/bin/env python3
"""
RichyOS File Manager - QML-based, controller-friendly file manager.
Features: places sidebar, list view, copy/move/rename/trash, mount detection.
"""
import os
import sys
import shutil
import subprocess
from pathlib import Path

try:
    from PySide6.QtWidgets import QApplication
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtCore import QObject, QUrl, Slot, Signal, Property, QTimer, QModelIndex, QAbstractListModel, Qt
except ImportError:
    print("PySide6 not available. Install with: pip install PySide6")
    sys.exit(1)

class FileEntry:
    def __init__(self, path: Path):
        self.path = path
        self.name = path.name
        self.is_dir = path.is_dir()
        self.is_file = path.is_file()
        self.size = path.stat().st_size if path.exists() else 0
        self.mtime = path.stat().st_mtime if path.exists() else 0

class FileModel(QAbstractListModel):
    NameRole = Qt.UserRole + 1
    PathRole = Qt.UserRole + 2
    IsDirRole = Qt.UserRole + 3
    SizeRole = Qt.UserRole + 4
    MtimeRole = Qt.UserRole + 5

    def __init__(self):
        super().__init__()
        self._entries = []
        self._current_path = Path.home()

    def roleNames(self):
        return {
            self.NameRole: b"name",
            self.PathRole: b"path",
            self.IsDirRole: b"isDir",
            self.SizeRole: b"size",
            self.MtimeRole: b"mtime",
        }

    def rowCount(self, parent=QModelIndex()):
        return len(self._entries)

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid() or index.row() >= len(self._entries):
            return None
        entry = self._entries[index.row()]
        if role == self.NameRole:
            return entry.name
        elif role == self.PathRole:
            return str(entry.path)
        elif role == self.IsDirRole:
            return entry.is_dir
        elif role == self.SizeRole:
            return entry.size
        elif role == self.MtimeRole:
            return entry.mtime
        return None

    @Property(str, notify=Signal())
    def currentPath(self):
        return str(self._current_path)

    @Slot(str)
    def setPath(self, path):
        path = Path(path).expanduser().resolve()
        if path.exists() and path.is_dir():
            self.beginResetModel()
            self._current_path = path
            self._load()
            self.endResetModel()
            self.pathChanged.emit()

    @Slot()
    def goUp(self):
        parent = self._current_path.parent
        if parent != self._current_path:
            self.setPath(str(parent))

    def _load(self):
        self._entries = []
        try:
            for p in sorted(self._current_path.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower())):
                if p.name.startswith('.'):
                    continue
                self._entries.append(FileEntry(p))
        except PermissionError:
            pass

    pathChanged = Signal()

    def formatSize(self, size):
        for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
            if size < 1024:
                return f"{size:.1f} {unit}"
            size /= 1024
        return f"{size:.1f} PB"

class PlacesModel(QAbstractListModel):
    NameRole = Qt.UserRole + 1
    PathRole = Qt.UserRole + 2
    IconRole = Qt.UserRole + 3
    IsMountRole = Qt.UserRole + 4

    def __init__(self):
        super().__init__()
        self._places = []

    def roleNames(self):
        return {
            self.NameRole: b"name",
            self.PathRole: b"path",
            self.IconRole: b"icon",
            self.IsMountRole: b"isMount",
        }

    def rowCount(self, parent=QModelIndex()):
        return len(self._places)

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid() or index.row() >= len(self._places):
            return None
        place = self._places[index.row()]
        if role == self.NameRole:
            return place["name"]
        elif role == self.PathRole:
            return place["path"]
        elif role == self.IconRole:
            return place["icon"]
        elif role == self.IsMountRole:
            return place.get("isMount", False)
        return None

    @Slot()
    def refresh(self):
        self.beginResetModel()
        self._places = []
        home = Path.home()

        # Standard places
        self._places.append({"name": "Home", "path": str(home), "icon": "user-home", "isMount": False})
        self._places.append({"name": "Desktop", "path": str(home / "Desktop"), "icon": "user-desktop", "isMount": False})
        self._places.append({"name": "Downloads", "path": str(home / "Downloads"), "icon": "folder-download", "isMount": False})
        self._places.append({"name": "Documents", "path": str(home / "Documents"), "icon": "folder-documents", "isMount": False})
        self._places.append({"name": "Pictures", "path": str(home / "Pictures"), "icon": "folder-pictures", "isMount": False})
        self._places.append({"name": "Videos", "path": str(home / "Videos"), "icon": "folder-videos", "isMount": False})
        self._places.append({"name": "Music", "path": str(home / "Music"), "icon": "folder-music", "isMount": False})
        self._places.append({"name": "Games", "path": str(home / "Games"), "icon": "applications-games", "isMount": False})

        # Mounted volumes
        for mnt in Path("/mnt").iterdir() if Path("/mnt").exists() else []:
            if mnt.is_dir():
                self._places.append({"name": mnt.name, "path": str(mnt), "icon": "drive-harddisk", "isMount": True})
        for mnt in Path("/media").iterdir() if Path("/media").exists() else []:
            for sub in mnt.iterdir():
                if sub.is_dir():
                    self._places.append({"name": sub.name, "path": str(sub), "icon": "drive-removable-media", "isMount": True})
        for mnt in Path("/run/media").iterdir() if Path("/run/media").exists() else []:
            for user in mnt.iterdir():
                if user.is_dir():
                    for sub in user.iterdir():
                        if sub.is_dir():
                            self._places.append({"name": sub.name, "path": str(sub), "icon": "drive-removable-media", "isMount": True})

        self.endResetModel()

    def refreshMounts(self):
        # Called periodically to update mounted drives
        self.refresh()

placesModel = PlacesModel()

class FileManager(QObject):
    def __init__(self):
        super().__init__()
        self.file_model = FileModel()
        self.places_model = placesModel
        self._clipboard = []
        self._clipboard_op = None  # 'copy' or 'move'

    @Slot(str)
    def navigate(self, path):
        self.file_model.setPath(path)

    @Slot()
    def goUp(self):
        self.file_model.goUp()

    @Slot(str)
    def copy(self, path):
        self._clipboard = [Path(path)]
        self._clipboard_op = 'copy'

    @Slot(str)
    def move(self, path):
        self._clipboard = [Path(path)]
        self._clipboard_op = 'move'

    @Slot(str)
    def paste(self, dest_dir):
        if not self._clipboard:
            return
        dest = Path(dest_dir)
        for src in self._clipboard:
            try:
                if self._clipboard_op == 'copy':
                    if src.is_dir():
                        shutil.copytree(src, dest / src.name, dirs_exist_ok=True)
                    else:
                        shutil.copy2(src, dest / src.name)
                elif self._clipboard_op == 'move':
                    shutil.move(str(src), str(dest / src.name))
            except Exception as e:
                print(f"Paste error: {e}")
        self._clipboard = []
        self._clipboard_op = None
        self.file_model.setPath(str(self.file_model._current_path))

    @Slot(str)
    def rename(self, old_path, new_name):
        old = Path(old_path)
        new = old.parent / new_name
        try:
            old.rename(new)
            self.file_model.setPath(str(self.file_model._current_path))
        except Exception as e:
            print(f"Rename error: {e}")

    @Slot(str)
    def trash(self, path):
        # Move to trash using gio
        try:
            subprocess.run(["gio", "trash", path], check=False)
            self.file_model.setPath(str(self.file_model._current_path))
        except Exception as e:
            print(f"Trash error: {e}")

    @Slot(str)
    def openTerminal(self, path):
        subprocess.Popen(["kitty", "--directory", path])

    @Slot(str)
    def execute(self, path):
        subprocess.Popen(["xdg-open", path])

    @Slot()
    def emptyTrash(self):
        subprocess.run(["gio", "trash", "--empty"], check=False)

def main():
    app = QApplication(sys.argv)
    app.setApplicationName("RichyOS File Manager")
    app.setOrganizationName("RichyOS")

    engine = QQmlApplicationEngine()

    fm = FileManager()
    engine.rootContext().setContextProperty("fileManager", fm)
    engine.rootContext().setContextProperty("fileModel", fm.file_model)
    engine.rootContext().setContextProperty("placesModel", fm.places_model)

    qml_path = os.path.join(os.path.dirname(__file__), "qml", "FileManager.qml")
    engine.load(QUrl.fromLocalFile(qml_path))

    if not engine.rootObjects():
        sys.exit(-1)

    fm.places_model.refresh()

    # Refresh mounts periodically
    timer = QTimer()
    timer.timeout.connect(fm.places_model.refreshMounts)
    timer.start(10000)

    sys.exit(app.exec())

if __name__ == "__main__":
    main()