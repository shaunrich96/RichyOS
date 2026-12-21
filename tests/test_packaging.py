import configparser
import os
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
SHELL, DESKTOP = ROOT / "pkgs/arcadia-shell", ROOT / "pkgs/arcadia-desktop"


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
    tree = ET.parse(SHELL / "data/arcadia-mime.xml")
    globs = {g.get("pattern") for g in tree.iter("{http://www.freedesktop.org/standards/shared-mime-info}glob")}
    for ext in ("nes", "sfc", "smc", "md", "gen", "z64", "n64", "v64", "cue", "pbp", "chd"):
        assert f"*.{ext}" in globs, ext


def test_arcadia_shell_package_contents_and_no_retroarch(tmp_path):
    pkg, meta = pkg_build(SHELL, tmp_path)
    for rel in ("usr/bin/arcadia-xmb", "usr/bin/arcadia-player", "usr/bin/arcadia-rom", "usr/bin/arcadia-run",
                "usr/lib/arcadia/arcadia/systems.py", "usr/lib/arcadia/arcadia/player/core.py",
                "usr/lib/arcadia/arcadia/xmb/Main.qml", "usr/lib/arcadia/arcadia/xmb/assets/games.svg",
                "usr/share/applications/arcadia-rom.desktop", "usr/share/applications/arcadia-run.desktop",
                "usr/share/mime/packages/arcadia.xml", "usr/lib/binfmt.d/arcadia-exe.conf",
                "etc/xdg/autostart/arcadia-xmb.desktop", "usr/share/applications/arcadia-xmb.desktop"):
        assert (pkg / rel).exists(), rel
    assert not list(pkg.rglob("__pycache__"))
    deps = meta["DEPENDS"].split()
    for d in ("pyside6", "python-pysdl2", "umu-launcher", "libretro-nestopia", "libretro-snes9x",
              "libretro-genesis-plus-gx", "libretro-mupen64plus-next", "libretro-beetle-psx",
              "libretro-beetle-psx-hw", "pcsx2", "proton-ge-custom-bin", "libarchive", "kdialog"):
        assert d in deps, d
    assert "retroarch" not in deps and not any(d.startswith("retroarch") for d in deps)
    first = (pkg / "usr/bin/arcadia-player").read_text().splitlines()[0]
    assert first.startswith("#!/usr/bin/")


def test_arcadia_desktop_package_contents(tmp_path):
    pkg, meta = pkg_build(DESKTOP, tmp_path)
    for rel in ("usr/bin/arcadia-first-login", "usr/bin/arcadia-session", "usr/lib/arcadia/plasma-layout.js",
                "usr/share/wayland-sessions/arcadia-desktop.desktop", "usr/share/wayland-sessions/arcadia-console.desktop",
                "etc/skel/.config/kwinrulesrc", "etc/skel/.config/kglobalshortcutsrc",
                "etc/xdg/autostart/arcadia-first-login.desktop", "usr/share/backgrounds/arcadia/arcadia-wave.svg",
                "usr/lib/sysctl.d/99-arcadia-gaming.conf", "usr/share/icons/hicolor/scalable/apps/arcadia-logo.svg",
                "etc/xdg/mimeapps.list"):
        assert (pkg / rel).exists(), rel
    deps = meta["DEPENDS"].split()
    for d in ("arcadia-shell", "plasma-desktop", "whitesur-kde-theme", "whitesur-icon-theme", "sddm",
              "gamescope", "steam", "qt6-tools", "pipewire-pulse"):
        assert d in deps, d


def test_kwin_rule_pins_the_xmb_overlay():
    cp = configparser.ConfigParser(interpolation=None, strict=False)
    cp.optionxform = str
    cp.read(DESKTOP / "data/kwinrulesrc")
    rule = cp["arcadia-xmb"]
    assert rule["wmclass"] == "arcadia-xmb"
    for key in ("above", "noborder", "skiptaskbar", "skippager", "skipswitcher", "maximizehoriz", "maximizevert"):
        assert rule[key] == "true" and rule[key + "rule"] == "2", key
    assert cp["General"]["rules"] == "arcadia-xmb"


def test_binfmt_registers_exe_with_arcadia_run():
    line = (SHELL / "data/binfmt-arcadia-exe.conf").read_text().strip()
    assert re.fullmatch(r":arcadia-exe:M::MZ::/usr/bin/arcadia-run:[A-Z]*", line)


def test_sessions_and_toggle_shortcut():
    console = (DESKTOP / "data/arcadia-console.desktop").read_text()
    assert "Exec=/usr/bin/arcadia-session console" in console
    assert "startplasma-wayland" in (DESKTOP / "data/arcadia-desktop.desktop").read_text()
    assert "Meta+Space" in (DESKTOP / "data/kglobalshortcutsrc").read_text()


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_plasma_layout_script_is_valid_js():
    r = subprocess.run(["node", "--check", str(DESKTOP / "data/plasma-layout.js")], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
