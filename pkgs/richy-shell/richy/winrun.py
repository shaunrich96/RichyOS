"""richy-run: run or install Windows programs through Proton (umu-launcher).

Every program gets its own Wine prefix.  Installers are watched: whatever they put under
"Program Files" is registered so it shows up in the XMB Windows list.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from .player.main import report_error

_INSTALLER_RE = re.compile(r"(^|[^a-z])(setup|install|installer)([^a-z]|$)|\.msi$", re.I)
_JUNK_RE = re.compile(r"unins|uninstall|crash|redist|vcredist|dxsetup|dotnet|setup|install|update|helper", re.I)

# what Wine itself puts under Program Files when it creates a prefix; never something the user installed
_WINE_FOLDERS = {"internet explorer", "windows media player", "windows nt", "common files"}


def data_dir() -> Path:
    return Path(os.environ.get("RICHY_DATA_DIR", Path.home() / ".local/share/richy"))


def find_proton(search_dirs=None):
    """Newest Proton build (a directory containing a 'proton' script), or None."""
    if search_dirs is None:
        override = os.environ.get("RICHY_PROTON_DIR")
        dirs = [Path(override)] if override else [
            Path("/usr/share/steam/compatibilitytools.d"),
            Path.home() / ".local/share/Steam/compatibilitytools.d",
            Path.home() / ".steam/root/compatibilitytools.d"]
    else:
        dirs = search_dirs
    found = []
    for d in map(Path, dirs):
        if d.is_dir():
            found += [p for p in d.iterdir() if (p / "proton").is_file()]

    def natural(p: Path):
        return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", p.name.lower())]
    return max(found, key=natural) if found else None


def prefix_for(name: str, base=None) -> Path:
    slug = re.sub(r"[^A-Za-z0-9_.-]+", "-", name).strip("-.")
    if not slug:                                          # a name with no Latin letters or digits (ゲーム, Игра, …)
        slug = "app-" + hashlib.sha1(name.encode("utf-8", "replace")).hexdigest()[:8]    # its own stable prefix, not a shared one
    return Path(base or data_dir() / "prefixes") / slug


_GENERIC_STEMS = {"setup", "install", "installer", "launcher", "game", "start", "run", "play", "autorun"}


def default_prefix_name(exe) -> str:
    """The prefix name for a program run without --prefix: its file name, but a generic one (setup.exe) is told apart by the
    folder it sits in, so two different installers never share a Wine prefix."""
    exe = Path(exe)
    if exe.stem.lower() in _GENERIC_STEMS:
        return f"{exe.parent.name or 'root'}-{exe.stem}" if exe.parent.name else exe.stem + "-" + hashlib.sha1(
            str(exe.parent).encode("utf-8", "replace")).hexdigest()[:8]
    return exe.stem


def is_installer(exe: Path) -> bool:
    return bool(_INSTALLER_RE.search(Path(exe).name))


def build_command(exe, prefix, proton):
    exe = Path(exe)
    argv = ["umu-run", "msiexec", "/i", str(exe)] if exe.suffix.lower() == ".msi" else ["umu-run", str(exe)]
    env = {"WINEPREFIX": str(prefix), "GAMEID": "umu-default", "STORE": "none",
           "PROTONPATH": str(proton) if proton else "GE-Proton"}   # "GE-Proton" = umu downloads the latest
    return argv, env


def list_exes(prefix: Path) -> set:
    return {p for pf in Path(prefix, "drive_c").glob("Program Files*") for p in pf.rglob("*.exe")}


def _load(registry: Path) -> list:
    try:
        data = json.loads(Path(registry).read_text())
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def _add(registry: Path, entries: list) -> list:
    current = _load(registry)
    known = {e.get("exe") for e in current if isinstance(e, dict)}
    fresh = [e for e in entries if e["exe"] not in known]
    if fresh:
        Path(registry).parent.mkdir(parents=True, exist_ok=True)
        Path(registry).write_text(json.dumps(current + fresh, indent=2, ensure_ascii=False))
    return fresh


def register_new_programs(prefix: Path, before: set, registry: Path) -> list:
    """Register one program per newly created folder under Program Files."""
    by_folder = {}
    for exe in list_exes(prefix) - set(before):
        if _JUNK_RE.search(exe.stem):
            continue
        folder = exe.relative_to(next(p for p in exe.parents if p.name.startswith("Program Files"))).parts[0]
        if folder.lower() in _WINE_FOLDERS:
            continue
        if folder not in by_folder or exe.stat().st_size > by_folder[folder].stat().st_size:
            by_folder[folder] = exe
    entries = [{"name": folder, "exe": str(exe), "prefix": Path(prefix).name}
               for folder, exe in sorted(by_folder.items())]
    return _add(registry, entries)


def _pick_file():
    if shutil.which("kdialog"):
        cmd = ["kdialog", "--getopenfilename", str(Path.home()), "*.exe *.msi|Windows programs"]
    elif shutil.which("zenity"):
        cmd = ["zenity", "--file-selection", "--title=Run Windows program"]
    else:
        return None
    out = subprocess.run(cmd, capture_output=True, text=True).stdout.strip()
    return out or None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="richy-run", description="Run or install a Windows program with Proton")
    ap.add_argument("exe", nargs="?")
    ap.add_argument("--prefix", help="prefix name (default: derived from the file name)")
    ap.add_argument("--pick", action="store_true", help="choose a file with a dialog")
    ap.add_argument("--winecfg", action="store_true", help="open winecfg for the prefix instead")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    exe = _pick_file() if args.pick else args.exe
    if args.pick and not exe:
        return 0                                        # dialog cancelled
    if not exe:
        ap.print_usage(sys.stderr)
        return 2
    exe = Path(os.path.abspath(Path(exe).expanduser()))    # the program is started from its own folder, so a relative path would break
    if not exe.is_file():
        report_error(f"Windows program not found: {exe}")
        return 1
    prefix = prefix_for(args.prefix or default_prefix_name(exe))
    cmd, env = build_command(exe, prefix, find_proton())
    if args.winecfg:
        cmd = ["umu-run", "winecfg"]
    if args.dry_run:
        print(json.dumps({"argv": cmd, "env": env, "cwd": str(exe.parent)}))
        return 0
    if not shutil.which("umu-run"):
        report_error("Windows support (umu-launcher) is not installed.")
        return 1
    registry = data_dir() / "windows.json"
    installer = is_installer(exe)
    before = list_exes(prefix) if installer else set()
    if not installer and not args.prefix:               # portable program: remember it
        _add(registry, [{"name": exe.stem, "exe": str(exe), "prefix": prefix.name}])
    prefix.mkdir(parents=True, exist_ok=True)
    rc = subprocess.run(cmd, env={**os.environ, **env}, cwd=exe.parent).returncode
    if installer:
        register_new_programs(prefix, before, registry)
    return rc


if __name__ == "__main__":
    sys.exit(main())
