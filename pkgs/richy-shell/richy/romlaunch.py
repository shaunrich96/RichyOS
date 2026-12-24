"""richy-rom: open any ROM/disc image with the right built-in emulator."""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
from pathlib import Path

from .player.main import report_error
from .systems import SYSTEMS, detect_system, vita3k_bin

MiB = 1024 * 1024


class LaunchError(Exception):
    pass


def default_core_dir() -> Path:
    return Path(os.environ.get("RICHY_LIBRETRO_DIR", "/usr/lib/libretro"))


def default_bios_dir() -> Path:
    return Path(os.environ.get("RICHY_BIOS_DIR", Path.home() / "Games/BIOS"))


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


def _melonds_bin() -> str:
    for name in ("melonDS", "melonds"):
        if shutil.which(name):
            return name
    return "melonDS"


_XBOX_PIECES = (("bootrom_path", "MCPX boot ROM (like mcpx_1.0.bin)"),
                ("flashrom_path", "flash BIOS (like Complex_4627.bin)"),
                ("hdd_path", "hard disk image (xbox_hdd.qcow2)"))
_FLASH_SIZES = (256 * 1024, 512 * 1024, 1024 * 1024)


def find_xbox_firmware(xbox_dir: Path) -> dict:
    """Locate the user's own xemu files in ~/Games/BIOS/xbox by name and size; only the ones found are returned."""
    found = {}
    if not xbox_dir.is_dir():
        return found
    for p in sorted(xbox_dir.iterdir()):
        if not p.is_file():
            continue
        ext, size = p.suffix.lower(), p.stat().st_size
        if ext in (".qcow2", ".img"):
            found.setdefault("hdd_path", str(p))
        elif ext == ".bin" and (p.name.lower().startswith("mcpx") or size == 512):
            found.setdefault("bootrom_path", str(p))
        elif ext in (".bin", ".rom") and size in _FLASH_SIZES:
            found.setdefault("flashrom_path", str(p))
    return found


def _xemu_native() -> bool:
    return bool(shutil.which("xemu"))


def xemu_config_path(native: bool) -> Path:
    home = Path.home()
    if native:
        return Path(os.environ.get("XDG_DATA_HOME", home / ".local/share")) / "xemu/xemu/xemu.toml"
    return home / ".var/app/app.xemu.xemu/data/xemu/xemu/xemu.toml"


def ensure_xemu_config(toml_path: Path, firmware: dict) -> None:
    """Point xemu.toml's [sys.files] at the firmware, leaving every other setting alone."""
    toml_path = Path(toml_path)
    lines = toml_path.read_text().splitlines() if toml_path.exists() else []
    want = {k: f"{k} = {json.dumps(v)}" for k, v in firmware.items()}
    start = next((i for i, l in enumerate(lines) if l.strip() == "[sys.files]"), None)
    if start is None:
        lines += ([""] if lines else []) + ["[sys.files]"] + list(want.values())
    else:
        end = next((i for i in range(start + 1, len(lines)) if lines[i].lstrip().startswith("[")), len(lines))
        body, seen = lines[start + 1:end], set()
        for i, l in enumerate(body):
            key = l.split("=", 1)[0].strip()
            if key in want:
                body[i] = want[key]
                seen.add(key)
        insert_at = len(body)
        while insert_at > 0 and not body[insert_at - 1].strip():
            insert_at -= 1
        body[insert_at:insert_at] = [v for k, v in want.items() if k not in seen]
        lines[start + 1:end] = body
    toml_path.parent.mkdir(parents=True, exist_ok=True)
    toml_path.write_text("\n".join(lines) + "\n")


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
        raise LaunchError(f"RichyOS does not know how to open {rom.name}. Put ROMs in ~/Games/ROMs/<system>/.")
    system = SYSTEMS[sid]
    if sid == "ps1" and not _has_ps1_bios(bios_dir):
        raise LaunchError(f"{system.name} games need a BIOS file (scph5501.bin or similar). "
                          f"Copy your own BIOS into {bios_dir}.")
    if sid == "ps2":
        if not _has_ps2_bios(bios_dir):
            raise LaunchError(f"{system.name} games need a BIOS. Copy your own BIOS file into {bios_dir / 'ps2'}.")
        return ["pcsx2-qt", "-batch", "-fullscreen", "--", str(rom)]
    if sid in ("gamecube", "wii"):             # Dolphin needs no BIOS (it emulates the console firmware)
        return ["dolphin-emu", "--batch", f"--exec={rom}", "--config=Dolphin.Display.Fullscreen=True",
                "--config=Dolphin.Interface.ConfirmStop=False"]         # Esc goes straight back to the desktop
    if sid == "xbox":
        xbox_dir = bios_dir / "xbox"
        missing = [label for key, label in _XBOX_PIECES if key not in find_xbox_firmware(xbox_dir)]
        if missing:
            raise LaunchError(f"Xbox games need files RichyOS cannot ship. Missing: {', '.join(missing)}. "
                              f"Copy your own into {xbox_dir}.")
        base = ["xemu"] if _xemu_native() else ["flatpak", "run", "app.xemu.xemu"]
        return [*base, "-full-screen", "-dvd_path", str(rom)]
    if sid == "psp":
        return [_ppsspp_bin(), "--fullscreen", str(rom)]
    if sid == "nds":                           # standalone melonDS (0.9.5 and later know -f / --fullscreen)
        return [_melonds_bin(), "-f", str(rom)]
    if sid == "vita":
        if rom.suffix.lower() != ".psvita":
            return [vita3k_bin(), str(rom)]    # .vpk/.zip/.pkg: Vita3K installs it, you then launch from the XMB
        tid = _vita_title_id(rom)
        if not tid:
            raise LaunchError(f"{rom.name} must contain the game's title ID (like PCSE00005) on its first line.")
        return [vita3k_bin(), "--fullscreen", "-r", tid]
    for core in system.cores:
        if (core_dir / core).exists():
            return ["richy-player", "--fullscreen", "--system", system.id, "--core", str(core_dir / core), str(rom)]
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
    ap = argparse.ArgumentParser(prog="richy-rom")
    ap.add_argument("rom")
    ap.add_argument("--dry-run", action="store_true", help="print the command instead of running it")
    args = ap.parse_args(argv)
    try:
        cmd = build_command(args.rom)
        if cmd[0] == "pcsx2-qt":
            link_pcsx2_bios(default_bios_dir() / "ps2",
                            Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")))
        elif "-dvd_path" in cmd:                # xemu: keep its config pointed at the user's firmware
            ensure_xemu_config(xemu_config_path(cmd[0] == "xemu"),
                               find_xbox_firmware(default_bios_dir() / "xbox"))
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
