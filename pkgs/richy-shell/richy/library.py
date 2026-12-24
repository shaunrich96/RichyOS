"""Builds the XMB menu data: Steam games, Windows apps, ROMs, desktop apps.

Every item is a plain dict: id, title, subtitle, icon, argv.  The UI only ever
launches ``argv`` - it never builds shell strings.
"""
from __future__ import annotations

import configparser
import json
import os
import struct
import re
import sqlite3
import tempfile
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path

from . import sounds
from .systems import SYSTEMS, clean_title, detect_system, vita3k_bin

_SYSTEM_ORDER = list(SYSTEMS)
_STEAM_SKIP = re.compile(r"^(Proton|Steam Linux Runtime|Steamworks Common Redistributables)", re.I)


@dataclass
class Paths:
    home: Path
    steam_roots: list = field(default_factory=list)
    rom_root: Path = None
    windows_registry: Path = None
    app_dirs: list = field(default_factory=list)
    vita_root: Path = None
    metadata_db: Path = None      # the richy-metadata scraper's cache (cover art); read-only here
    recent_file: Path = None      # ids of the last things launched from the menu, newest first

    @classmethod
    def default(cls):
        home = Path.home()
        return cls(
            home=home,
            steam_roots=[home / ".local/share/Steam", home / ".steam/steam",
                         home / ".var/app/com.valvesoftware.Steam/.local/share/Steam"],
            rom_root=home / "Games/ROMs",
            windows_registry=home / ".local/share/richy/windows.json",
            app_dirs=[home / ".local/share/applications", Path("/usr/share/applications"),
                      Path("/var/lib/flatpak/exports/share/applications"),
                      home / ".local/share/flatpak/exports/share/applications"],
            vita_root=Path(os.environ.get("RICHY_VITA3K_DIR", home / ".local/share/Vita3K/Vita3K")),
            metadata_db=home / ".local/share/richyos/metadata.db",
            recent_file=home / ".local/share/richy/recent.json",
        )

    def ensure_dirs(self):
        """Create ~/Games/ROMs/<system>/ and ~/Games/BIOS so users know where to drop files."""
        for sid in SYSTEMS:
            (self.rom_root / sid).mkdir(parents=True, exist_ok=True)
        (self.rom_root.parent / "BIOS").mkdir(parents=True, exist_ok=True)


def _item(id_, title, subtitle, argv, icon=""):
    return {"id": id_, "title": title, "subtitle": subtitle, "icon": icon, "argv": list(argv)}


def _acf_field(text, key):
    m = re.search(r'"%s"\s+"([^"]*)"' % key, text)
    return m.group(1) if m else None


def _steam_libraries(root: Path):
    libs = [root]
    vdf = root / "steamapps" / "libraryfolders.vdf"
    try:
        for m in re.finditer(r'"path"\s+"([^"]+)"', vdf.read_text(errors="replace")):
            p = Path(m.group(1))
            if p not in libs:
                libs.append(p)
    except OSError:
        pass
    return libs


def _steam_art(root: Path, appid: str) -> str:
    cache = root / "appcache" / "librarycache"
    for pattern in (f"{appid}_library_600x900.jpg", f"{appid}/**/library_600x900.jpg", f"{appid}_icon.jpg"):
        for hit in cache.glob(pattern):
            return str(hit)
    return ""


def scan_steam(steam_roots) -> list:
    seen, items = set(), []
    for root in map(Path, steam_roots):
        if not root.exists():
            continue
        for lib in _steam_libraries(root):
            for acf in sorted((lib / "steamapps").glob("appmanifest_*.acf")):
                try:
                    text = acf.read_text(errors="replace")
                except OSError:
                    continue
                appid, name = _acf_field(text, "appid"), _acf_field(text, "name")
                if not appid or not name or appid in seen or _STEAM_SKIP.match(name):
                    continue
                seen.add(appid)
                items.append(_item(f"steam:{appid}", name, "Steam",
                                   ["steam", f"steam://rungameid/{appid}"], _steam_art(root, appid)))
    return sorted(items, key=lambda i: i["title"].lower())


def _sfo_title(path: Path):
    """TITLE from a PSF/SFO file (param.sfo), or None."""
    try:
        b = path.read_bytes()
        if b[:4] != b"\0PSF":
            return None
        kt, dt, n = struct.unpack_from("<III", b, 8)
        for i in range(n):
            ko, _fmt, ln, _mx, do = struct.unpack_from("<HHIII", b, 20 + 16 * i)
            kend = b.index(b"\0", kt + ko)
            if b[kt + ko:kend] == b"TITLE":
                return b[dt + do:dt + do + ln].split(b"\0")[0].decode("utf-8", "replace").replace("\n", " ")
    except (OSError, struct.error, ValueError):
        pass
    return None


def scan_vita(vita_root) -> list:
    """Games already installed in Vita3K (ux0/app/<TITLE_ID>)."""
    if not vita_root:
        return []
    apps = Path(vita_root) / "ux0/app"
    if not apps.is_dir():
        return []
    items = []
    for d in sorted(apps.iterdir()):
        if d.is_dir():
            title = _sfo_title(d / "sce_sys/param.sfo") or d.name
            items.append(_item(f"vita:{d.name}", title, SYSTEMS["vita"].name,
                               [vita3k_bin(), "--fullscreen", "-r", d.name],
                               str(d / "sce_sys/icon0.png") if (d / "sce_sys/icon0.png").is_file() else ""))
    return sorted(items, key=lambda i: i["title"].lower())


def _vita_launcher_id(path: Path):
    """The title ID on the first line of a .psvita launcher file, or None."""
    try:
        for line in path.read_text(errors="ignore").splitlines():
            if line.strip():
                m = re.fullmatch(r"[A-Z]{4}\d{5}", line.strip())
                return m.group(0) if m else None
    except OSError:
        pass
    return None


def scan_retro(rom_root, metadata_db, vita_root) -> list:
    """ROMs plus the games installed in Vita3K.  A .psvita launcher file for a game that is also installed is the same
    game, so it is listed once (the installed entry, which carries the title from the game itself)."""
    roms, vita = scan_roms(rom_root, metadata_db), scan_vita(vita_root)
    installed = {i["id"][len("vita:"):]: i for i in vita}
    kept = []
    for it in roms:
        argv = it["argv"]
        if len(argv) == 2 and argv[1].lower().endswith(".psvita"):
            twin = installed.get(_vita_launcher_id(Path(argv[1])))
            if twin is not None:
                if it["icon"]:
                    twin["icon"] = it["icon"]               # keep a cover that was fetched for the launcher file
                continue
        kept.append(it)
    return kept + vita


def _scraped_covers(db) -> dict:
    """{rom path: cover picture} from the richy-metadata scraper's cache; {} when it is missing or unreadable.

    The cache belongs to the scraper: it is opened read-only (so it is never created or changed here), waits only a
    moment if the scraper has it locked, and every row that does not name a real picture file is skipped.
    """
    db = Path(db) if db else None
    if db is None or not db.is_file():
        return {}
    covers = {}
    try:
        with closing(sqlite3.connect(Path(os.path.abspath(db)).as_uri() + "?mode=ro", uri=True, timeout=0.2)) as con:
            rows = con.execute("SELECT rom_path, metadata_json FROM metadata").fetchall()
    except (sqlite3.Error, OSError, ValueError):
        return {}
    for rom_path, blob in rows:
        try:
            cover = json.loads(blob).get("local_cover")
            if isinstance(rom_path, str) and isinstance(cover, str) and cover and Path(cover).is_file():
                covers[rom_path] = cover
        except (ValueError, TypeError, AttributeError, OSError):
            continue
    return covers


def _orphan_covers(covers: dict) -> dict:
    """{file name: cover} for scraper rows whose ROM is no longer at the path they name (it was moved or renamed folder),
    only where one name means one cover; the tile of a ROM that is still where the row says is never touched by this."""
    by_name = {}
    for rom_path, cover in covers.items():
        if not os.path.lexists(rom_path):
            by_name.setdefault(Path(rom_path).name, set()).add(cover)
    return {name: next(iter(found)) for name, found in by_name.items() if len(found) == 1}


def cover_for(db, rom) -> str:
    """The cover picture the scraper saved for this ROM, or ""."""
    return _scraped_covers(db).get(str(rom), "")


def scan_roms(rom_root, metadata_db=None) -> list:
    rom_root = Path(rom_root)
    if not rom_root.exists():
        return []
    covers = _scraped_covers(metadata_db)
    orphans = _orphan_covers(covers)
    found = []
    for path in rom_root.rglob("*"):
        if not path.is_file() or path.name.startswith("."):
            continue
        sid = detect_system(path)
        if not sid:
            continue
        if path.suffix.lower() == ".bin" and path.with_suffix(".cue").exists():
            continue                                   # track file of a cue sheet
        found.append((sid, path))
    found.sort(key=lambda sp: (_SYSTEM_ORDER.index(sp[0]), clean_title(sp[1].name).lower()))
    return [_item(f"rom:{p}", clean_title(p.name), SYSTEMS[s].name, ["richy-rom", str(p)],
                 covers.get(str(p)) or orphans.get(p.name, ""))
            for s, p in found]


def scan_windows(registry) -> list:
    try:
        entries = json.loads(Path(registry).read_text())
        assert isinstance(entries, list)
    except (OSError, ValueError, AssertionError):
        return []
    items = []
    for e in entries:
        if isinstance(e, dict) and e.get("name") and e.get("exe"):
            items.append(_item(f"win:{e['name']}", e["name"], "Windows",
                               ["richy-run", "--prefix", e.get("prefix") or "default", e["exe"]]))
    return sorted(items, key=lambda i: i["title"].lower())


def scan_apps(dirs) -> list:
    seen, items = set(), []
    for d in map(Path, dirs):
        for f in sorted(d.glob("*.desktop")) if d.exists() else []:
            if f.name in seen:
                continue
            seen.add(f.name)                           # even if it is hidden: that is how a user hides a system app
            cp = configparser.ConfigParser(interpolation=None, strict=False)
            try:
                cp.read(f, encoding="utf-8")
                e = cp["Desktop Entry"]
            except (configparser.Error, KeyError, UnicodeDecodeError):
                continue
            if e.get("Type") != "Application" or "true" in (e.get("NoDisplay", ""), e.get("Hidden", "")):
                continue
            if not e.get("Name"):
                continue
            items.append(_item(f"app:{f.name}", e["Name"], e.get("Comment", ""), ["gio", "launch", str(f)],
                               e.get("Icon", "")))
    return sorted(items, key=lambda i: i["title"].lower())


def _settings(env: Paths):
    return [
        _item("set:run-windows", "Run Windows Program…", "Install or open a .exe / .msi", ["richy-run", "--pick"], "richy-windows"),
        _item("set:fullscreen", "Full-screen XMB", "Toggle the full menu", ["richy-xmb", "--toggle"], "richy-xmb"),
        _item("set:roms", "Open ROM Folder", str(env.rom_root), ["xdg-open", str(env.rom_root)], "richy-place-games"),
        _item("set:sounds", "System Sounds", "On" if sounds.enabled() else "Off", ["richy-sounds", "toggle"], "richy-kind-audio"),
        _item("set:sound-folder", "Open Sounds Folder", "Use your own sounds", ["richy-sounds", "folder"], "richy-place-music"),
        _item("set:system", "System Settings", "", ["systemsettings"], "richy-settings"),
    ]


def _power():
    return [
        _item("pwr:sleep", "Sleep", "", ["systemctl", "suspend"], "richy-sleep"),
        _item("pwr:logout", "Log Out", "", ["qdbus6", "org.kde.Shutdown", "/Shutdown", "logout"], "richy-logout"),
        _item("pwr:reboot", "Restart", "", ["systemctl", "reboot"], "richy-restart"),
        _item("pwr:off", "Shut Down", "", ["systemctl", "poweroff"], "richy-shutdown"),
    ]


RECENT_MAX = 12
_NOT_REMEMBERED = ("recent", "running", "settings", "power")     # rows whose items are not "games you played"


def _remembered_items(categories):
    return [i for c in categories if c["id"] not in _NOT_REMEMBERED for i in c["items"]]


def _read_recent(path) -> list:
    try:
        ids = json.loads(Path(path).read_text()).get("recent")
    except (OSError, ValueError, AttributeError):
        return []
    return [i for i in ids if isinstance(i, str)] if isinstance(ids, list) else []


def remember_launch(env: Paths, categories, argv) -> bool:
    """Note that the menu item with this argv was just launched. Never raises; False when nothing was saved."""
    if not env.recent_file:
        return False
    argv = list(argv)
    item = next((i for i in _remembered_items(categories) if i["argv"] == argv), None)
    if item is None:
        return False
    path = Path(env.recent_file)
    ids = [item["id"]] + [i for i in _read_recent(path) if i != item["id"]]
    tmp = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile("w", dir=path.parent, prefix=path.name + ".", suffix=".tmp", delete=False) as f:
            tmp = f.name
            json.dump({"recent": ids[:RECENT_MAX]}, f)
        os.replace(tmp, path)
        return True
    except OSError:
        if tmp:
            try:
                os.unlink(tmp)
            except OSError:
                pass
        return False


def remember_launched(env: Paths, argv) -> bool:
    """remember_launch for programs that start things without holding the menu (Search, the file manager)."""
    try:
        return remember_launch(env, _build_categories(env), argv)
    except Exception:                                  # the history is a convenience; a launch must never fail because of it
        return False


def _recent_category(env: Paths, categories):
    if not env.recent_file:
        return None
    by_id = {i["id"]: i for i in _remembered_items(categories)}
    items = [dict(by_id[i]) for i in _read_recent(env.recent_file) if i in by_id][:RECENT_MAX]
    return {"id": "recent", "title": "Recent", "icon": "recent", "items": items} if items else None


def build_categories(env: Paths) -> list:
    cats = _build_categories(env)
    recent = _recent_category(env, cats)
    return [recent] + cats if recent else cats


def _build_categories(env: Paths) -> list:
    return [
        {"id": "games", "title": "Games", "icon": "games", "items": scan_steam(env.steam_roots)},
        {"id": "windows", "title": "Windows", "icon": "windows", "items": scan_windows(env.windows_registry)},
        {"id": "retro", "title": "Retro", "icon": "retro", "items": scan_retro(env.rom_root, env.metadata_db, env.vita_root)},
        {"id": "apps", "title": "Apps", "icon": "apps", "items": scan_apps(env.app_dirs)},
        {"id": "settings", "title": "Settings", "icon": "settings", "items": _settings(env)},
        {"id": "power", "title": "Power", "icon": "power", "items": _power()},
    ]
