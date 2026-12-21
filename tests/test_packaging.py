import configparser
import os
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
SHELL, DESKTOP = ROOT / "pkgs/enrich-shell", ROOT / "pkgs/enrich-desktop"
HARDWARE = ROOT / "pkgs/enrich-hardware"


def is_bash_script(p: Path):
    if not p.is_file() or "venv" in p.parts or ".git" in p.parts or "__pycache__" in p.parts:
        return False
    try:
        return p.read_text(errors="ignore").startswith(("#!/usr/bin/env bash", "#!/bin/bash"))
    except OSError:
        return False


def all_scripts():
    return [p for p in ROOT.rglob("*") if is_bash_script(p)]


def pkg_build(pkgdir_src: Path, tmp_path: Path):
    """Run a PKGBUILD's package() against the repo tree, return (pkgdir, metadata)."""
    srcdir, pkgdir = tmp_path / "src", tmp_path / "pkg"
    srcdir.mkdir(), pkgdir.mkdir()
    script = ('set -e; startdir="$1"; srcdir="$2"; pkgdir="$3"; cd "$srcdir"; source "$startdir/PKGBUILD"; '
              'package; echo "NAME=$pkgname"; echo "DEPENDS=${depends[*]}"')
    out = subprocess.run(["bash", "-c", script, "bash", str(pkgdir_src), str(srcdir), str(pkgdir)],
                         capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    meta = dict(line.split("=", 1) for line in out.stdout.splitlines() if "=" in line)
    return pkgdir, meta


def test_scripts_exist_and_pass_bash_n():
    scripts = all_scripts()
    assert len(scripts) >= 2
    for s in scripts:
        r = subprocess.run(["bash", "-n", str(s)], capture_output=True, text=True)
        assert r.returncode == 0, f"{s}: {r.stderr}"


def test_scripts_pass_shellcheck():
    sc = shutil.which("shellcheck") or str(ROOT / "venv/bin/shellcheck")
    if not Path(sc).exists():
        pytest.skip("shellcheck not installed")
    r = subprocess.run([sc, "-S", "warning", *map(str, all_scripts())], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout


def test_desktop_files_parse():
    files = list(ROOT.rglob("*.desktop"))
    assert len(files) >= 6
    for f in files:
        if "venv" in f.parts:
            continue
        cp = configparser.ConfigParser(interpolation=None, strict=False)
        cp.optionxform = str
        cp.read(f)
        e = cp["Desktop Entry"]
        assert e["Name"] and e["Exec"] and e["Type"] in ("Application",), f


def test_mime_types_cover_every_system():
    tree = ET.parse(SHELL / "data/enrich-mime.xml")
    globs = {g.get("pattern") for g in tree.iter("{http://www.freedesktop.org/standards/shared-mime-info}glob")}
    for ext in ("nes", "sfc", "smc", "md", "gen", "z64", "n64", "v64", "cue", "pbp", "chd",
                "gb", "gbc", "gba", "cso", "vpk", "psvita"):
        assert f"*.{ext}" in globs, ext


def test_enrich_shell_package_contents_and_no_retroarch(tmp_path):
    pkg, meta = pkg_build(SHELL, tmp_path)
    for rel in ("usr/bin/enrich-xmb", "usr/bin/enrich-player", "usr/bin/enrich-rom", "usr/bin/enrich-run",
                "usr/lib/enrich/enrich/systems.py", "usr/lib/enrich/enrich/player/core.py",
                "usr/lib/enrich/enrich/xmb/Main.qml", "usr/lib/enrich/enrich/xmb/assets/games.svg",
                "usr/share/applications/enrich-rom.desktop", "usr/share/applications/enrich-run.desktop",
                "usr/share/mime/packages/enrich.xml", "usr/lib/binfmt.d/enrich-exe.conf",
                "etc/xdg/autostart/enrich-xmb.desktop", "usr/share/applications/enrich-xmb.desktop",
                "usr/bin/enrich-padmouse", "usr/lib/systemd/user/enrich-padmouse.service",
                "usr/lib/udev/rules.d/71-enrich-input.rules", "usr/lib/modules-load.d/enrich-uinput.conf"):
        assert (pkg / rel).exists(), rel
    assert not list(pkg.rglob("__pycache__"))
    deps = meta["DEPENDS"].split()
    for d in ("pyside6", "python-pysdl2", "umu-launcher", "libretro-nestopia", "libretro-snes9x",
              "libretro-genesis-plus-gx", "libretro-mupen64plus-next", "libretro-beetle-psx",
              "libretro-beetle-psx-hw", "python-evdev", "libretro-gambatte", "libretro-mgba", "ppsspp", "vita3k-bin", "pcsx2", "proton-ge-custom-bin", "libarchive", "kdialog"):
        assert d in deps, d
    assert "retroarch" not in deps and not any(d.startswith("retroarch") for d in deps)
    first = (pkg / "usr/bin/enrich-player").read_text().splitlines()[0]
    assert first.startswith("#!/usr/bin/")


def test_enrich_desktop_package_contents(tmp_path):
    pkg, meta = pkg_build(DESKTOP, tmp_path)
    for rel in ("usr/bin/enrich-first-login", "usr/bin/enrich-session", "usr/lib/enrich/plasma-layout.js",
                "usr/share/wayland-sessions/enrich-desktop.desktop", "usr/share/wayland-sessions/enrich-console.desktop",
                "etc/skel/.config/kwinrulesrc", "etc/skel/.config/kglobalshortcutsrc",
                "etc/xdg/autostart/enrich-first-login.desktop", "usr/share/backgrounds/enrich/enrich-wave.svg",
                "usr/lib/sysctl.d/99-enrich-gaming.conf", "usr/share/icons/hicolor/scalable/apps/enrich-logo.svg",
                "etc/xdg/mimeapps.list", "usr/share/color-schemes/EnrichNeon.colors",
                "usr/lib/environment.d/90-enrich-cursor.conf", "usr/share/icons/default/index.theme",
                "etc/skel/.config/kcminputrc"):
        assert (pkg / rel).exists(), rel
    deps = meta["DEPENDS"].split()
    for d in ("enrich-shell", "plasma-desktop", "whitesur-kde-theme", "whitesur-icon-theme", "sddm",
              "gamescope", "steam", "qt6-tools", "pipewire-pulse", "apple_cursor", "ttf-orbitron", "ttf-exo-2"):
        assert d in deps, d


def test_kwin_rule_pins_the_xmb_overlay():
    cp = configparser.ConfigParser(interpolation=None, strict=False)
    cp.optionxform = str
    cp.read(DESKTOP / "data/kwinrulesrc")
    rule = cp["enrich-xmb"]
    assert rule["wmclass"] == "enrich-xmb"
    for key in ("above", "noborder", "skiptaskbar", "skippager", "skipswitcher", "maximizehoriz", "maximizevert"):
        assert rule[key] == "true" and rule[key + "rule"] == "2", key
    assert cp["General"]["rules"] == "enrich-xmb"


def test_binfmt_registers_exe_with_enrich_run():
    line = (SHELL / "data/binfmt-enrich-exe.conf").read_text().strip()
    assert re.fullmatch(r":enrich-exe:M::MZ::/usr/bin/enrich-run:[A-Z]*", line)


def test_sessions_and_toggle_shortcut():
    console = (DESKTOP / "data/enrich-console.desktop").read_text()
    assert "Exec=/usr/bin/enrich-session console" in console
    assert "startplasma-wayland" in (DESKTOP / "data/enrich-desktop.desktop").read_text()
    assert "Meta+Space" in (DESKTOP / "data/kglobalshortcutsrc").read_text()


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_plasma_layout_script_is_valid_js():
    r = subprocess.run(["node", "--check", str(DESKTOP / "data/plasma-layout.js")], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def test_input_rules_grant_uinput_and_8bitdo_access_and_service_runs_the_daemon():
    rules = (SHELL / "data/71-enrich-input.rules").read_text()
    assert 'KERNEL=="uinput"' in rules and "uaccess" in rules
    assert '"2dc8"' in rules and 'hidraw' in rules
    assert (SHELL / "data/enrich-uinput.conf").read_text().strip() == "uinput"
    svc = configparser.ConfigParser(interpolation=None, strict=False)
    svc.optionxform = str
    svc.read(SHELL / "data/enrich-padmouse.service")
    assert svc["Service"]["ExecStart"] == "/usr/bin/enrich-padmouse"
    assert svc["Service"]["Restart"] == "on-failure"
    assert svc["Install"]["WantedBy"] == "graphical-session.target"


def test_hardware_meta_package_pulls_laptop_wifi_audio_gpu_and_enables_services(tmp_path):
    pkg, meta = pkg_build(HARDWARE, tmp_path)
    deps = meta["DEPENDS"].split()
    for d in ("linux", "linux-firmware", "sof-firmware", "alsa-ucm-conf", "intel-ucode", "amd-ucode",
              "mesa", "vulkan-intel", "intel-media-driver", "lib32-mesa", "lib32-vulkan-intel", "vulkan-radeon",
              "networkmanager", "wpa_supplicant", "wireless-regdb", "bluez", "bluez-utils",
              "power-profiles-daemon", "thermald", "fwupd"):
        assert d in deps, d
    inst = (HARDWARE / "enrich-hardware.install").read_text()
    for unit in ("NetworkManager.service", "bluetooth.service", "sddm.service", "power-profiles-daemon.service",
                 "thermald.service"):
        assert unit in inst
    assert "post_install" in inst
