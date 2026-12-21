"""Supported game systems, ROM type detection and title cleanup."""
from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

MiB = 1024 * 1024


@dataclass(frozen=True)
class System:
    id: str
    name: str
    exts: tuple
    cores: tuple  # libretro core file names, best first; () = standalone emulator
    aliases: tuple = ()


SYSTEMS = {
    "nes": System("nes", "Nintendo Entertainment System", (".nes", ".fds", ".unf", ".unif"),
                  ("nestopia_libretro.so",), ("famicom", "nintendo")),
    "snes": System("snes", "Super Nintendo", (".sfc", ".smc", ".swc", ".fig"),
                   ("snes9x_libretro.so",), ("sfc", "supernintendo", "super nintendo")),
    "gb": System("gb", "Game Boy", (".gb",), ("gambatte_libretro.so",), ("gameboy", "game boy")),
    "gbc": System("gbc", "Game Boy Color", (".gbc",), ("gambatte_libretro.so",),
                  ("gameboycolor", "game boy color")),
    "gba": System("gba", "Game Boy Advance", (".gba",), ("mgba_libretro.so",),
                  ("gameboyadvance", "game boy advance")),
    "genesis": System("genesis", "Sega Genesis", (".md", ".gen", ".smd"),
                      ("genesis_plus_gx_libretro.so",), ("megadrive", "mega drive", "md", "sega")),
    "n64": System("n64", "Nintendo 64", (".z64", ".n64", ".v64"),
                  ("mupen64plus_next_libretro.so",), ("nintendo64",)),
    "ps1": System("ps1", "PlayStation", (".cue", ".pbp", ".m3u", ".ccd"),
                  ("mednafen_psx_hw_libretro.so", "mednafen_psx_libretro.so"),
                  ("psx", "psone", "playstation", "ps one")),
    "ps2": System("ps2", "PlayStation 2", (), (), ("playstation2", "playstation 2")),
    "psp": System("psp", "PlayStation Portable", (".cso",), (), ("playstationportable", "playstation portable")),
    "vita": System("vita", "PlayStation Vita", (".vpk", ".psvita"), (),
                   ("psvita", "playstationvita", "ps vita", "playstation vita")),
}

_EXT_TO_SYSTEM = {e: s.id for s in SYSTEMS.values() for e in s.exts}
_NAME_TO_SYSTEM = {n: s.id for s in SYSTEMS.values() for n in (s.id, *s.aliases)}
_DISC_EXTS = {".iso", ".chd", ".bin"}
_PS2_MIN_SIZE = 800 * MiB      # CD images (PS1, most PS2 CD titles) are < ~700 MiB
_GENESIS_MAX_BIN = 8 * MiB


def _read_system_cnf(path: Path):
    """Return SYSTEM.CNF text from an ISO9660 image, or None."""
    try:
        out = subprocess.run(["bsdtar", "-xOf", str(path), "SYSTEM.CNF"],
                             capture_output=True, timeout=10, check=True).stdout
        return out.decode("latin-1")
    except (OSError, subprocess.SubprocessError):
        return None


def _has_psp_game(path: Path) -> bool:
    """True if an ISO9660 image carries PSP_GAME/PARAM.SFO (a PSP disc)."""
    try:
        out = subprocess.run(["bsdtar", "-xOf", str(path), "PSP_GAME/PARAM.SFO"],
                             capture_output=True, timeout=10, check=True).stdout
        return bool(out)
    except (OSError, subprocess.SubprocessError):
        return False


def _hint_from_parents(path: Path):
    for part in reversed(path.parent.parts):
        sid = _NAME_TO_SYSTEM.get(part.lower())
        if sid:
            return sid
    return None


def detect_system(path):
    """Return the system id for a ROM/disc image, or None if unknown."""
    path = Path(path)
    ext = path.suffix.lower()
    if ext == ".pbp":                       # PS1 and PSP both use EBOOT.PBP; a folder name decides, PS1 otherwise
        return "psp" if _hint_from_parents(path) == "psp" else "ps1"
    if ext in _EXT_TO_SYSTEM:
        return _EXT_TO_SYSTEM[ext]
    if ext not in _DISC_EXTS:
        return _hint_from_parents(path) if ext == ".zip" else None
    hint = _hint_from_parents(path)
    if hint:
        return hint
    try:
        size = path.stat().st_size
    except OSError:
        return None
    if ext == ".bin" and size <= _GENESIS_MAX_BIN:
        return "genesis"
    if ext == ".iso":
        if _has_psp_game(path):
            return "psp"
        cnf = _read_system_cnf(path) or ""
        if re.search(r"^\s*BOOT2\s*=", cnf, re.M | re.I):
            return "ps2"
        if re.search(r"^\s*BOOT\s*=", cnf, re.M | re.I):
            return "ps1"
    return "ps2" if size > _PS2_MIN_SIZE else "ps1"


def clean_title(filename: str) -> str:
    """Turn 'Super Game (USA) [!].sfc' into 'Super Game'."""
    stem = Path(filename).stem
    stem = re.sub(r"\s*[\(\[][^\)\]]*[\)\]]", "", stem)
    stem = stem.replace("_", " ")
    return re.sub(r"\s+", " ", stem).strip()
