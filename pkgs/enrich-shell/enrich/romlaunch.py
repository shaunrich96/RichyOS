"""enrich-rom: open any ROM/disc image with the right built-in emulator."""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
from pathlib import Path

from .player.main import report_error
from .systems import SYSTEMS, detect_system

MiB = 1024 * 1024


class LaunchError(Exception):
    pass


def default_core_dir() -> Path:
    return Path(os.environ.get("ENRICH_LIBRETRO_DIR", "/usr/lib/libretro"))


def default_bios_dir() -> Path:
    return Path(os.environ.get("ENRICH_BIOS_DIR", Path.home() / "Games/BIOS"))


def _has_ps1_bios(bios_dir: Path) -> bool:
    return bios_dir.is_dir() and any(p.name.lower().startswith("scph") and p.suffix.lower() == ".bin"
                                     for p in bios_dir.iterdir())


def _has_ps2_bios(bios_dir: Path) -> bool:
    d = bios_dir / "ps2"
    return d.is_dir() and any(p.is_file() and p.stat().st_size >= 2 * MiB for p in d.iterdir())


def _ppsspp_bin() -> str:
    for name in ("ppsspp", "PPSSPPSDL"):
        if shutil.which(name):
            return name
    return "PPSSPPSDL"


def _vita_title_id(path: Path):
    try:
        for line in path.read_text(errors="ignore").splitlines():
            if line.strip():
                m = re.fullmatch(r"[A-Z]{4}\d{5}", line.strip())
                return m.group(0) if m else None
    except OSError:
        pass
    return None


def build_command(rom, core_dir=None, bios_dir=None) -> list:
    rom = Path(rom)
    core_dir = Path(core_dir) if core_dir else default_core_dir()
    bios_dir = Path(bios_dir) if bios_dir else default_bios_dir()
    sid = detect_system(rom)
    if not sid:
        raise LaunchError(f"enRichOS does not know how to open {rom.name}. Put ROMs in ~/Games/ROMs/<system>/.")
    system = SYSTEMS[sid]
    if sid == "ps1" and not _has_ps1_bios(bios_dir):
        raise LaunchError(f"{system.name} games need a BIOS file (scph5501.bin or similar). "
                          f"Copy your own BIOS into {bios_dir}.")
    if sid == "ps2":
        if not _has_ps2_bios(bios_dir):
            raise LaunchError(f"{system.name} games need a BIOS. Copy your own BIOS file into {bios_dir / 'ps2'}.")
        return ["pcsx2-qt", "-batch", "-fullscreen", "--", str(rom)]
    if sid == "psp":
        return [_ppsspp_bin(), "--fullscreen", str(rom)]
    if sid == "vita":
        if rom.suffix.lower() != ".psvita":
            return ["Vita3K", str(rom)]        # .vpk/.zip/.pkg: Vita3K installs it, you then launch from the XMB
        tid = _vita_title_id(rom)
        if not tid:
            raise LaunchError(f"{rom.name} must contain the game's title ID (like PCSE00005) on its first line.")
        return ["Vita3K", "--fullscreen", "-r", tid]
    for core in system.cores:
        if (core_dir / core).exists():
            return ["enrich-player", "--fullscreen", "--core", str(core_dir / core), str(rom)]
    raise LaunchError(f"The emulator core {system.cores[0]} for {system.name} is not installed.")


def link_pcsx2_bios(bios_ps2: Path, config_home: Path):
    """PCSX2 looks for its BIOS in ~/.config/PCSX2/bios; point that at ~/Games/BIOS/ps2."""
    link = Path(config_home) / "PCSX2" / "bios"
    link.parent.mkdir(parents=True, exist_ok=True)
    if link.is_symlink() and Path(os.readlink(link)) == Path(bios_ps2):
        return
    if link.is_symlink():
        link.unlink()
    if not link.exists():
        link.symlink_to(bios_ps2)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="enrich-rom")
    ap.add_argument("rom")
    ap.add_argument("--dry-run", action="store_true", help="print the command instead of running it")
    args = ap.parse_args(argv)
    try:
        cmd = build_command(args.rom)
        if cmd[0] == "pcsx2-qt":
            link_pcsx2_bios(default_bios_dir() / "ps2",
                            Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")))
    except LaunchError as e:
        report_error(str(e))
        return 1
    if args.dry_run:
        print(json.dumps(cmd))
        return 0
    try:
        os.execvp(cmd[0], cmd)
    except FileNotFoundError:
        report_error(f"{cmd[0]} is not installed.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
