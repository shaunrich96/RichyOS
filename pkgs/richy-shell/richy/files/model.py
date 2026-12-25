"""File manager logic (no Qt): listing, safe copy/move/rename, the freedesktop trash, places and drives.

Nothing here ever overwrites an existing file: a name clash gets a numbered copy name. Deleting means moving to
the trash (``~/.local/share/Trash``, freedesktop layout); only ``empty_trash`` removes anything for good.
"""
from __future__ import annotations

import os
import re
import shutil
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote, unquote, unquote_to_bytes, urlparse


class FilesError(Exception):
    """A problem worded for the person using the file manager."""


# ---- kinds --------------------------------------------------------------------------------------
_KINDS = {
    "image": "png jpg jpeg gif webp bmp svg tif tiff avif ico",
    "video": "mkv mp4 avi mov webm m4v wmv flv mpg mpeg",
    "audio": "mp3 flac ogg opus wav m4a aac wma",
    "archive": "zip rar 7z tar gz xz bz2 zst tgz",
    "rom": "nes sfc smc gb gbc gba md gen smd n64 z64 v64 cue chd iso pbp cso gcm rvz wbfs wad xiso vpk",
    "windows": "exe msi bat",
    "android": "apk",
    "text": "txt md py sh json yaml yml toml ini cfg conf log c h cpp js html css xml csv rs go",
}
_KIND_BY_EXT = {ext: kind for kind, exts in _KINDS.items() for ext in exts.split()}


def kind_of(name: str) -> str:
    ext = os.path.splitext(name)[1].lstrip(".").casefold()
    return _KIND_BY_EXT.get(ext, "file")


# ---- listing ------------------------------------------------------------------------------------
@dataclass
class Entry:
    name: str
    path: Path
    is_dir: bool
    is_link: bool
    size: int
    mtime: int
    hidden: bool
    kind: str


def _natural(name: str):
    return [int(t) if t.isdecimal() else t.casefold() for t in re.split(r"(\d+)", name)]   # isdigit() is true for '²', int() is not


_SORTS = {"name": lambda e: _natural(e.name), "size": lambda e: (e.size, _natural(e.name)),
          "modified": lambda e: (e.mtime, _natural(e.name)), "kind": lambda e: (e.kind, _natural(e.name))}


def list_dir(path, show_hidden: bool = False, sort: str = "name", reverse: bool = False) -> list:
    path = Path(path)
    try:
        scan = os.scandir(path)
    except FileNotFoundError:
        raise FilesError(f"“{path}” does not exist") from None
    except NotADirectoryError:
        raise FilesError(f"“{path.name}” is not a folder") from None
    except PermissionError:
        raise FilesError(f"You don't have permission to open “{path.name or path}”") from None
    except OSError as e:
        raise FilesError(f"Cannot open “{path}”: {e.strerror or e}") from None
    entries = []
    with scan:
        for de in scan:
            if de.name.startswith(".") and not show_hidden:
                continue
            try:
                is_link = de.is_symlink()
                is_dir = de.is_dir()
                st = de.stat()
            except OSError:
                try:
                    st = de.stat(follow_symlinks=False)
                    is_dir = False
                except OSError:
                    continue
            entries.append(Entry(de.name, path / de.name, is_dir, is_link, 0 if is_dir or (is_link and not os.path.exists(de.path)) else st.st_size,
                                 int(st.st_mtime), de.name.startswith("."), "folder" if is_dir else kind_of(de.name)))
    key = _SORTS.get(sort, _SORTS["name"])
    folders = sorted((e for e in entries if e.is_dir), key=key, reverse=reverse)
    files = sorted((e for e in entries if not e.is_dir), key=key, reverse=reverse)
    return folders + files


# ---- names --------------------------------------------------------------------------------------
def name_problem(name: str):
    """Why this cannot be a file or folder name, or None."""
    if not name.strip():
        return "The name cannot be empty"
    if name in (".", ".."):
        return "That name is not allowed"
    if "/" in name or "\0" in name:
        return "A name cannot contain “/”"
    if len(name.encode("utf-8", "surrogateescape")) > 255:
        return "That name is too long"
    return None


_COMPOUND = re.compile(r"^(.*?)(\.tar\.[A-Za-z0-9]+)$")


def unique_name(dest_dir, name: str, is_dir: bool = False) -> str:
    """``name`` if free in ``dest_dir``, else ``name (copy).ext``, ``name (copy 2).ext`` …"""
    dest_dir = Path(dest_dir)
    if not os.path.lexists(dest_dir / name):
        return name
    m = _COMPOUND.match(name)
    stem, suffix = (m.group(1), m.group(2)) if m else (name, "") if is_dir else os.path.splitext(name)
    candidate, n = f"{stem} (copy){suffix}", 2
    while os.path.lexists(dest_dir / candidate):
        candidate = f"{stem} (copy {n}){suffix}"
        n += 1
    return candidate


# ---- create, rename, copy, move -----------------------------------------------------------------
def new_folder(parent, name: str) -> Path:
    problem = name_problem(name)
    if problem:
        raise FilesError(problem)
    target = Path(parent) / name
    if os.path.lexists(target):
        raise FilesError(f"“{name}” already exists")
    try:
        target.mkdir()
    except OSError as e:
        raise FilesError(f"Cannot create the folder: {e.strerror or e}") from None
    return target


def rename(path, new_name: str) -> Path:
    path = Path(path)
    if new_name == path.name:
        return path
    problem = name_problem(new_name)
    if problem:
        raise FilesError(problem)
    target = path.with_name(new_name)
    if os.path.lexists(target):
        raise FilesError(f"“{new_name}” already exists")
    try:
        os.rename(path, target)
    except FileNotFoundError:
        raise FilesError(f"“{path.name}” no longer exists") from None
    except OSError as e:
        raise FilesError(f"Cannot rename: {e.strerror or e}") from None
    return target


def _check_transfer(src: Path, dest_dir: Path) -> bool:
    if not os.path.lexists(src):
        raise FilesError(f"“{src.name}” no longer exists")
    if not dest_dir.is_dir():
        raise FilesError(f"“{dest_dir}” is not a folder")
    is_real_dir = src.is_dir() and not src.is_symlink()
    if is_real_dir:
        s, d = Path(os.path.realpath(src)), Path(os.path.realpath(dest_dir))
        if d == s or s in d.parents:
            raise FilesError(f"A folder cannot be put into itself (“{src.name}”)")
    return is_real_dir


def copy_into(src, dest_dir) -> Path:
    src, dest_dir = Path(src), Path(dest_dir)
    is_dir = _check_transfer(src, dest_dir)
    target = dest_dir / unique_name(dest_dir, src.name, is_dir)
    try:
        if src.is_symlink():
            shutil.copy2(src, target, follow_symlinks=False)
        elif is_dir:
            shutil.copytree(src, target, symlinks=True)
        else:
            shutil.copy2(src, target)
    except (OSError, shutil.Error) as e:
        # the target did not exist before (its name was made unique), so whatever is there now is a half-written copy
        if is_dir:
            shutil.rmtree(target, ignore_errors=True)
        elif os.path.lexists(target):
            try:
                target.unlink()
            except OSError:
                pass
        raise FilesError(f"Cannot copy “{src.name}”: {getattr(e, 'strerror', None) or e}") from None
    return target


def move_into(src, dest_dir) -> Path:
    src, dest_dir = Path(src), Path(dest_dir)
    is_dir = _check_transfer(src, dest_dir)
    if src.parent == dest_dir:
        return src
    target = dest_dir / unique_name(dest_dir, src.name, is_dir)
    try:
        shutil.move(str(src), str(target))
    except (OSError, shutil.Error) as e:
        raise FilesError(f"Cannot move “{src.name}”: {getattr(e, 'strerror', None) or e}") from None
    return target


@dataclass
class PasteResult:
    done: list
    errors: list


def paste(items, mode: str, dest_dir) -> PasteResult:
    if mode not in ("copy", "cut"):
        raise ValueError(f"unknown paste mode {mode!r}")
    op = copy_into if mode == "copy" else move_into
    res = PasteResult([], [])
    for item in items:
        try:
            res.done.append(op(item, dest_dir))
        except FilesError as e:
            res.errors.append(f"{Path(item).name}: {e}")
    return res


# ---- trash --------------------------------------------------------------------------------------
@dataclass
class TrashItem:
    name: str
    path: Path
    original: "Path | None"
    deleted: str
    size: int
    is_dir: bool


def trash_dir() -> Path:
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local/share")
    return Path(base) / "Trash"


def trash(path) -> Path:
    p = Path(os.path.abspath(path))
    t = Path(os.path.abspath(trash_dir()))
    if p == Path("/") or p == Path(os.path.abspath(Path.home())) or p == t or t in p.parents:
        raise FilesError(f"“{p.name or '/'}” cannot be moved to the trash")
    if not os.path.lexists(p):
        raise FilesError(f"“{p.name}” no longer exists")
    files, info = t / "files", t / "info"
    try:
        files.mkdir(parents=True, exist_ok=True)
        info.mkdir(parents=True, exist_ok=True)
        name, n = p.name, 1
        stem, suffix = (p.name, "") if p.is_dir() and not p.is_symlink() else os.path.splitext(p.name)
        while os.path.lexists(files / name) or os.path.lexists(info / f"{name}.trashinfo"):
            n += 1
            name = f"{stem} ({n}){suffix}"
        record = info / f"{name}.trashinfo"
        record.write_text("[Trash Info]\nPath=%s\nDeletionDate=%s\n"
                          % (quote(os.fsencode(p)), time.strftime("%Y-%m-%dT%H:%M:%S")))
        is_folder = p.is_dir() and not p.is_symlink()
        try:
            shutil.move(str(p), str(files / name))
        except (OSError, shutil.Error):
            if os.path.lexists(p) and not is_folder:    # a file the move could not remove is intact: drop its copy
                (files / name).unlink(missing_ok=True)
                record.unlink(missing_ok=True)
            # a folder may be half deleted: the trash copy is then the only whole one, so it and its record stay
            raise
    except PermissionError:
        raise FilesError(f"You don't have permission to move “{p.name}” to the trash") from None
    except (OSError, shutil.Error) as e:
        raise FilesError(f"Cannot move “{p.name}” to the trash: {getattr(e, 'strerror', None) or e}") from None
    return files / name


def _read_info(record: Path):
    original, deleted = None, ""
    try:
        for line in record.read_text(errors="replace").splitlines():
            if line.startswith("Path="):
                original = Path(os.fsdecode(unquote_to_bytes(line[5:])))
            elif line.startswith("DeletionDate="):
                deleted = line[13:]
    except OSError:
        pass
    return original, deleted


def list_trash() -> list:
    files, info = trash_dir() / "files", trash_dir() / "info"
    if not files.is_dir():
        return []
    items = []
    for f in files.iterdir():
        original, deleted = _read_info(info / f"{f.name}.trashinfo")
        is_dir = f.is_dir() and not f.is_symlink()
        try:
            size = 0 if is_dir else f.lstat().st_size
        except OSError:
            size = 0
        items.append(TrashItem(f.name, f, original, deleted, size, is_dir))
    return sorted(items, key=lambda i: (i.deleted, i.name), reverse=True)


def restore(item: TrashItem) -> Path:
    if item.original is None:
        raise FilesError(f"The original location of “{item.name}” is unknown")
    dest = item.original
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        if os.path.lexists(dest):
            dest = dest.parent / unique_name(dest.parent, dest.name, item.is_dir)
        shutil.move(str(item.path), str(dest))
    except (OSError, shutil.Error) as e:
        raise FilesError(f"Cannot restore “{item.name}”: {getattr(e, 'strerror', None) or e}") from None
    (trash_dir() / "info" / f"{item.name}.trashinfo").unlink(missing_ok=True)
    return dest


def empty_trash(problems: "list | None" = None) -> int:
    """Delete everything in the trash for good; returns how many items really went.  What could not be deleted stays, with
    its record (so it can still be restored), and one line per such item is appended to ``problems`` if given."""
    files, info = trash_dir() / "files", trash_dir() / "info"
    count = 0
    if files.is_dir():
        for f in files.iterdir():
            try:
                if f.is_dir() and not f.is_symlink():
                    shutil.rmtree(f, ignore_errors=True)
                else:
                    f.unlink(missing_ok=True)
            except OSError as e:
                if problems is not None:
                    problems.append(f"{f.name}: {e.strerror or e}")
                continue
            if os.path.lexists(f):                              # rmtree gives no error, so look whether it is gone
                if problems is not None:
                    problems.append(f"{f.name}: could not be removed")
                continue
            count += 1
            try:
                (info / f"{f.name}.trashinfo").unlink(missing_ok=True)
            except OSError:
                pass
    if info.is_dir():
        for r in info.iterdir():                                # records whose file is already gone
            name = r.name[:-len(".trashinfo")] if r.name.endswith(".trashinfo") else r.name
            if not os.path.lexists(files / name):
                try:
                    r.unlink(missing_ok=True)
                except OSError:
                    pass
    return count


# ---- places -------------------------------------------------------------------------------------
@dataclass
class Drive:
    label: str
    path: Path


@dataclass
class Place:
    label: str
    path: Path
    icon: str


_USER_DIRS = (("Desktop", "desktop"), ("Documents", "documents"), ("Downloads", "downloads"),
              ("Pictures", "pictures"), ("Music", "music"), ("Videos", "videos"))
_REMOVABLE_ROOTS = ("/run/media/", "/media/", "/mnt/")


def parse_mounts(text: str) -> list:
    out = []
    for line in text.splitlines():
        parts = line.split()
        if len(parts) >= 4:                                   # device mountpoint fstype options ...
            out.append(re.sub(r"\\([0-7]{3})", lambda m: chr(int(m.group(1), 8)), parts[1]))
    return out


def drives_from_mounts(mounts) -> list:
    return [Drive(os.path.basename(m.rstrip("/")), Path(m)) for m in mounts
            if m.startswith(_REMOVABLE_ROOTS) and os.path.basename(m.rstrip("/"))]


def current_drives() -> list:
    try:
        return drives_from_mounts(parse_mounts(Path("/proc/self/mounts").read_text()))
    except OSError:
        return []


def places(home, drives=(), rom_root=None) -> list:
    home = Path(home)
    out = [Place("Home", home, "home")]
    out += [Place(label, home / label, icon) for label, icon in _USER_DIRS if (home / label).is_dir()]
    if rom_root and Path(rom_root).is_dir():
        out.append(Place("ROMs", Path(rom_root), "games"))
    out += [Place(d.label, d.path, "drive") for d in drives]
    out.append(Place("Trash", trash_dir() / "files", "trash"))
    out.append(Place("Computer", Path("/"), "computer"))
    return out


def parse_location(arg: str, base) -> Path:
    base = Path(base)
    arg = (arg or "").strip()
    if not arg:
        return Path.home()
    if arg.startswith("trash:"):
        return trash_dir() / "files"
    if arg.startswith("file://"):
        return Path(unquote(urlparse(arg).path))
    if arg == "~" or arg.startswith("~/"):
        return Path.home() / arg[2:]
    p = Path(arg)
    return p if p.is_absolute() else base / p


def open_argv(path) -> list:
    return ["xdg-open", str(path)]
