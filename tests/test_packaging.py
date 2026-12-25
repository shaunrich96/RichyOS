import configparser
import os
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
SHELL, DESKTOP = ROOT / "pkgs/richy-shell", ROOT / "pkgs/richy-desktop"
HARDWARE = ROOT / "pkgs/richy-hardware"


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
    tree = ET.parse(SHELL / "data/richy-mime.xml")
    globs = {g.get("pattern") for g in tree.iter("{http://www.freedesktop.org/standards/shared-mime-info}glob")}
    for ext in ("nes", "sfc", "smc", "gen", "z64", "n64", "v64", "cue", "pbp", "chd",
                "gb", "gbc", "gba", "nds", "cso", "vpk", "psvita", "gcm", "gcz", "rvz", "wia", "ciso", "wbfs", "wad", "xiso"):
        assert f"*.{ext}" in globs, ext
    assert not globs & {"*.md", "*.m3u"}          # these would take over every Markdown file and music playlist


def test_richy_shell_package_contents_and_no_retroarch(tmp_path):
    pkg, meta = pkg_build(SHELL, tmp_path)
    for rel in ("usr/bin/richy-xmb", "usr/bin/richy-player", "usr/bin/richy-rom", "usr/bin/richy-run",
                "usr/lib/richy/richy/systems.py", "usr/lib/richy/richy/player/core.py",
                "usr/lib/richy/richy/xmb/Main.qml", "usr/share/icons/Richy/index.theme", "usr/share/icons/Richy/apps/richy-games.svg",
                "usr/share/icons/hicolor/scalable/apps/richy-games.svg",
                "usr/share/applications/richy-rom.desktop", "usr/share/applications/richy-run.desktop",
                "usr/share/mime/packages/richy.xml", "usr/lib/binfmt.d/richy-exe.conf",
                "etc/xdg/autostart/richy-xmb.desktop", "usr/share/applications/richy-xmb.desktop",
                "usr/bin/richy-padmouse", "usr/lib/systemd/user/richy-padmouse.service",
                "usr/lib/udev/rules.d/71-richy-input.rules", "usr/lib/modules-load.d/richy-uinput.conf",
                "usr/bin/richy-presence", "usr/lib/systemd/user/richy-presence.service",
                "usr/lib/richy/richy/presence.py",
                "usr/bin/richy-sounds", "usr/share/sounds/Richy/index.theme", "usr/share/sounds/Richy/stereo/richy-startup.oga",
                "usr/share/sounds/Richy/stereo/message-new-instant.oga",
                "usr/bin/richy-search", "usr/lib/richy/richy/search/engine.py", "usr/lib/richy/richy/search/Main.qml",
                "usr/share/applications/richy-search.desktop", "etc/xdg/autostart/richy-search.desktop"):
        assert (pkg / rel).exists(), rel
    assert not list(pkg.rglob("__pycache__"))
    deps = meta["DEPENDS"].split()
    for d in ("pyside6", "python-pysdl2", "umu-launcher", "libretro-nestopia", "libretro-snes9x",
              "libretro-genesis-plus-gx", "libretro-mupen64plus-next", "libretro-beetle-psx",
              "libretro-beetle-psx-hw", "python-evdev", "libretro-gambatte", "libretro-mgba", "ppsspp", "vita3k-bin", "pcsx2", "melonds", "proton-ge-custom-bin", "libarchive", "kdialog", "dolphin-emu",
              "wl-clipboard", "game-devices-udev"):
        assert d in deps, d
    assert "retroarch" not in deps and not any(d.startswith("retroarch") for d in deps)
    first = (pkg / "usr/bin/richy-player").read_text().splitlines()[0]
    assert first.startswith("#!/usr/bin/")


def test_richy_desktop_package_contents(tmp_path):
    pkg, meta = pkg_build(DESKTOP, tmp_path)
    for rel in ("usr/bin/richy-first-login", "usr/bin/richy-session", "usr/lib/richy/plasma-layout.js",
                "usr/share/wayland-sessions/richy-desktop.desktop", "usr/share/wayland-sessions/richy-console.desktop",
                "usr/share/sddm/themes/breeze/theme.conf.user", "etc/skel/.config/kwinrulesrc", "etc/skel/.config/kglobalshortcutsrc",
                "etc/xdg/autostart/richy-first-login.desktop", "usr/share/backgrounds/richy/richy-wave.svg",
                "usr/lib/sysctl.d/99-richy-gaming.conf", "usr/share/icons/hicolor/scalable/apps/richy-logo.svg",
                "etc/xdg/mimeapps.list", "usr/share/color-schemes/RichyNeon.colors",
                "usr/lib/environment.d/90-richy-cursor.conf", "etc/skel/.icons/default/index.theme",
                "etc/skel/.config/kcminputrc", "etc/skel/.config/kdeglobals"):
        assert (pkg / rel).exists(), rel
    deps = meta["DEPENDS"].split()
    for d in ("richy-shell", "plasma-desktop", "whitesur-kde-theme", "whitesur-icon-theme", "sddm",
              "gamescope", "steam", "qt6-tools", "pipewire-pulse", "apple_cursor", "inter-font"):
        assert d in deps, d


def test_desktop_package_owns_no_file_that_arch_default_cursors_owns(tmp_path):
    # /usr/share/icons/default/index.theme belongs to Arch's default-cursors (a libxcursor dependency):
    # shipping it makes pacman abort with a file conflict, so the cursor default goes in each user's ~/.icons instead
    pkg, _ = pkg_build(DESKTOP, tmp_path)
    assert not (pkg / "usr/share/icons/default/index.theme").exists()
    assert not (pkg / "usr/share/icons/default").exists()
    assert (pkg / "etc/skel/.icons/default/index.theme").read_text().count("Inherits=macOS") == 1


def test_installed_system_gets_the_terminal_browser_and_helpers_the_docs_and_xmb_rely_on(tmp_path):
    # packages.extra only reaches the live image: an archinstall system gets what the packages depend on
    (tmp_path / "d").mkdir()
    _, desk = pkg_build(DESKTOP, tmp_path / "d")
    for d in ("konsole", "firefox", "dolphin", "kate", "spectacle", "kdotool"):
        assert d in desk["DEPENDS"].split(), d
    (tmp_path / "a").mkdir()
    _, apps = pkg_build(ROOT / "pkgs/richy-apps", tmp_path / "a")
    assert "paru-bin" in apps["DEPENDS"].split()


def test_kwin_rules_pin_the_xmb_and_search_overlays():
    cp = configparser.ConfigParser(interpolation=None, strict=False)
    cp.optionxform = str
    cp.read(DESKTOP / "data/kwinrulesrc")
    assert cp["General"]["rules"] == "richy-xmb,richy-search"
    for name in ("richy-xmb", "richy-search"):
        rule = cp[name]
        assert rule["wmclass"] == name
        for key in ("above", "noborder", "skiptaskbar", "skippager", "skipswitcher", "maximizehoriz", "maximizevert"):
            assert rule[key] == "true" and rule[key + "rule"] == "2", (name, key)
    # a search window that KWin refuses to focus would swallow the keyboard: never apply focus-stealing prevention
    assert cp["richy-search"]["fsplevel"] == "0" and cp["richy-search"]["fsplevelrule"] == "2"


def test_every_rom_mime_type_opens_with_richy_rom_by_default():
    ns = "{http://www.freedesktop.org/standards/shared-mime-info}"
    types = {m.get("type") for m in ET.parse(SHELL / "data/richy-mime.xml").iter(ns + "mime-type")}
    desktop = (SHELL / "data/richy-rom.desktop").read_text()
    defaults = (DESKTOP / "data/mimeapps.list").read_text()
    for t in types:
        assert t in desktop and f"{t}=richy-rom.desktop" in defaults, t
    assert {"application/x-richy-rom-gamecube", "application/x-richy-rom-wii", "application/x-richy-rom-xbox",
            "application/x-richy-rom-nds"} <= types


def test_binfmt_registers_exe_with_richy_run():
    line = (SHELL / "data/binfmt-richy-exe.conf").read_text().strip()
    assert re.fullmatch(r":richy-exe:M::MZ::/usr/bin/richy-run:[A-Z]*", line)


def test_sessions_and_global_shortcuts():
    console = (DESKTOP / "data/richy-console.desktop").read_text()
    assert "Exec=/usr/bin/richy-session console" in console
    assert "startplasma-wayland" in (DESKTOP / "data/richy-desktop.desktop").read_text()
    cp = configparser.ConfigParser(interpolation=None, strict=False)
    cp.optionxform = str
    cp.read(DESKTOP / "data/kglobalshortcutsrc")
    assert cp["services][richy-search.desktop"]["_launch"] == "Meta+Space"      # Spotlight's key
    assert cp["services][richy-xmb-toggle.desktop"]["_launch"] == "Meta+X"
    assert "Exec=richy-search --toggle" in (SHELL / "data/richy-search.desktop").read_text()
    assert "Exec=richy-search --background" in (SHELL / "data/richy-search-autostart.desktop").read_text()


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_plasma_layout_script_is_valid_js():
    r = subprocess.run(["node", "--check", str(DESKTOP / "data/plasma-layout.js")], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def test_input_rules_grant_uinput_and_8bitdo_access_and_service_runs_the_daemon():
    rules = (SHELL / "data/71-richy-input.rules").read_text()
    assert 'KERNEL=="uinput"' in rules and "uaccess" in rules
    assert '"2dc8"' in rules and 'hidraw' in rules
    assert (SHELL / "data/richy-uinput.conf").read_text().strip() == "uinput"
    svc = configparser.ConfigParser(interpolation=None, strict=False)
    svc.optionxform = str
    svc.read(SHELL / "data/richy-padmouse.service")
    assert svc["Service"]["ExecStart"] == "/usr/bin/richy-padmouse"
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
    inst = (HARDWARE / "richy-hardware.install").read_text()
    for unit in ("NetworkManager.service", "bluetooth.service", "sddm.service", "power-profiles-daemon.service",
                 "thermald.service"):
        assert unit in inst
    assert "post_install" in inst


# ---- apps, auto-update and Android (richy-apps) ----------------------------------------------------------------

APPS = ROOT / "pkgs/richy-apps"


def test_every_pkgs_directory_is_a_real_package():
    # build.sh loops over pkgs/*/ and runs makepkg in each: a leftover directory without a PKGBUILD breaks `build.sh repo`
    for d in (ROOT / "pkgs").iterdir():
        assert (d / "PKGBUILD").is_file(), f"{d.name} has no PKGBUILD"


def test_richy_apps_package_contents(tmp_path):
    pkg, meta = pkg_build(APPS, tmp_path)
    for rel in ("usr/bin/richy-update", "usr/bin/richy-apk",
                "usr/lib/systemd/system/richy-update.service", "usr/lib/systemd/system/richy-update.timer",
                "usr/lib/systemd/user/richy-update-check.service", "usr/lib/systemd/user/richy-update-check.timer",
                "etc/richy/update.conf", "usr/share/applications/richy-apk.desktop"):
        assert (pkg / rel).exists(), rel
    for b in ("richy-update", "richy-apk"):
        text = (pkg / "usr/bin" / b).read_text()
        assert text.startswith("#!/usr/bin/python") and "/usr/lib/richy" in text and "sys.exit(main())" in text
    deps = meta["DEPENDS"].split()
    for d in ("richy-shell", "flatpak", "pacman-contrib", "steam", "waydroid",
              "simpmusic-bin", "xdg-desktop-portal-kde", "xdg-desktop-portal-gtk", "pipewire-pulse", "libnotify"):
        assert d in deps, d


def test_richy_update_units_run_the_auto_action_and_retry_when_offline():
    svc = configparser.ConfigParser(interpolation=None, strict=False)
    svc.optionxform = str
    svc.read(APPS / "data/richy-update.service")
    assert svc["Service"]["Type"] == "oneshot"
    assert svc["Service"]["ExecStart"] == "/usr/bin/richy-update auto"
    assert svc["Service"]["Restart"] == "on-failure" and svc["Service"]["RestartSec"]
    assert svc["Unit"]["StartLimitIntervalSec"] == "0"            # first boot may be offline for a while: keep retrying
    assert "network-online.target" in svc["Unit"]["After"] and "network-online.target" in svc["Unit"]["Wants"]
    tm = configparser.ConfigParser(interpolation=None, strict=False)
    tm.optionxform = str
    tm.read(APPS / "data/richy-update.timer")
    assert tm["Timer"]["OnBootSec"] and tm["Timer"]["OnCalendar"] == "daily" and tm["Timer"]["Persistent"] == "true"
    assert tm["Timer"]["RandomizedDelaySec"]
    assert tm["Install"]["WantedBy"] == "timers.target"
    user = configparser.ConfigParser(interpolation=None, strict=False)
    user.optionxform = str
    user.read(APPS / "data/richy-update-check.service")
    assert user["Service"]["ExecStart"] == "/usr/bin/richy-update check --notify"


def test_default_update_config_updates_flatpaks_but_never_upgrades_the_base_system_unattended():
    from richy.updater import load_config
    text = (APPS / "data/update.conf").read_text()
    assert "AUTO_FLATPAK=true" in text and "AUTO_SYSTEM=false" in text
    cfg = load_config(APPS / "data/update.conf")
    assert cfg.auto_flatpak is True and cfg.auto_system is False


def test_apk_files_open_with_richy_apk_by_default():
    cp = configparser.ConfigParser(interpolation=None, strict=False)
    cp.optionxform = str
    cp.read(APPS / "data/richy-apk.desktop")
    e = cp["Desktop Entry"]
    assert e["Exec"] == "richy-apk install %f" and e["MimeType"].startswith("application/vnd.android.package-archive")
    assert "application/vnd.android.package-archive=richy-apk.desktop" in (DESKTOP / "data/mimeapps.list").read_text()


def test_android_uses_the_kernels_built_in_binderfs_not_an_out_of_tree_module():
    # binder_linux-dkms is broken on Linux 6.13+ and the stock Arch kernel has had binderfs since 6.12.7
    for f in (APPS / "PKGBUILD", HARDWARE / "PKGBUILD", ROOT / "iso/aur-packages.txt"):
        text = f.read_text()
        assert "binder_linux-dkms" not in text and "dkms" not in text.split("depends=")[-1], f
    assert not list((APPS / "data").glob("*binder*"))


def test_apps_install_script_enables_the_update_timer_and_waydroid():
    text = (APPS / "richy-apps.install").read_text()
    assert "richy-update.timer" in text and "waydroid-container.service" in text


def test_aur_list_has_the_apps_that_arch_does_not_ship():
    names = [l.strip() for l in (ROOT / "iso/aur-packages.txt").read_text().splitlines() if l.strip() and not l.startswith("#")]
    for want in ("simpmusic-bin", "paru-bin"):
        assert want in names, want
    # waydroid and its python-gbinder dependency are in Arch's own extra repo: building them from the AUR would shadow them
    assert "waydroid" not in names and "python-gbinder" not in names


def test_every_pacman_or_aur_app_in_the_catalog_is_a_package_dependency():
    from richy import apps
    deps = " ".join(((APPS / "PKGBUILD").read_text() if (APPS / "PKGBUILD").exists() else "",
                     (SHELL / "PKGBUILD").read_text(), (DESKTOP / "PKGBUILD").read_text())).split()
    for a in apps.CATALOG:
        if a.source in ("pacman", "aur"):
            assert a.ref in deps or a.ref + ")" in deps, a.ref
    refs = [a.ref for a in apps.flatpak_apps()]
    assert refs and len(refs) == len(set(refs)) and all(r.count(".") >= 2 for r in refs)


# ---- user services must be enabled on an installed system, not only in the live image ---------------------------

def test_shell_package_enables_its_user_services_for_every_user():
    install = (SHELL / "richy-shell.install").read_text()
    assert "systemctl --global enable" in install
    for unit in ("richy-padmouse.service", "richy-presence.service"):
        assert unit in install
    assert "install=richy-shell.install" in (SHELL / "PKGBUILD").read_text()
    for unit in ("richy-padmouse.service", "richy-presence.service"):
        assert (SHELL / "data" / unit).is_file()


# ---- RetroAchievements runtime (rcheevos) ---------------------------------------------------------------------------

RCHEEVOS = ROOT / "pkgs/richy-rcheevos"


def test_rcheevos_package_builds_a_loadable_library_and_ships_its_licence(tmp_path):
    srcdir, pkgdir = tmp_path / "src", tmp_path / "pkg"
    srcdir.mkdir(), pkgdir.mkdir()
    script = 'set -e; startdir="$1"; srcdir="$2"; pkgdir="$3"; cd "$srcdir"; source "$startdir/PKGBUILD"; build; package'
    out = subprocess.run(["bash", "-c", script, "bash", str(RCHEEVOS), str(srcdir), str(pkgdir)], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr[-2000:]
    so = pkgdir / "usr/lib/richy/librcheevos.so"
    assert so.is_file()
    from richy import achievements
    lib = achievements.load_lib(so)
    assert lib.rc_client_create and lib.rc_libretro_memory_init            # the symbols the player needs
    assert (pkgdir / "usr/share/licenses/richy-rcheevos/LICENSE").is_file()
    text = (RCHEEVOS / "PKGBUILD").read_text()
    assert "arch=(x86_64)" in text and "makedepends=(gcc)" in text


def test_shell_package_ships_the_achievements_command_and_needs_the_runtime(tmp_path):
    pkg, meta = pkg_build(SHELL, tmp_path)
    assert (pkg / "usr/bin/richy-achievements").is_file() and (pkg / "usr/lib/richy/richy/achievements.py").is_file()
    assert "sys.exit(main())" in (pkg / "usr/bin/richy-achievements").read_text()
    deps = meta["DEPENDS"].split()
    assert "richy-rcheevos" in deps and "libnotify" in deps


def desktop_entry(path: Path):
    cp = configparser.ConfigParser(interpolation=None, strict=False)
    cp.optionxform = str
    cp.read(path)
    return cp["Desktop Entry"]


def test_task_manager_is_packaged_launchable_and_has_its_shortcut(tmp_path):
    pkg, meta = pkg_build(SHELL, tmp_path)
    for rel in ("usr/bin/richy-taskman", "usr/lib/richy/richy/taskman/Main.qml", "usr/lib/richy/richy/taskman/Spark.qml",
                "usr/lib/richy/richy/taskman/model.py", "usr/lib/richy/richy/taskman/app.py",
                "usr/share/applications/richy-taskman.desktop"):
        assert (pkg / rel).exists(), rel
    assert "from richy.taskman.app import main" in (pkg / "usr/bin/richy-taskman").read_text()
    assert "python-psutil" in meta["DEPENDS"].split()
    e = desktop_entry(SHELL / "data/richy-taskman.desktop")
    assert e["Exec"] == "richy-taskman" and "Monitor" in e["Categories"] and e["StartupWMClass"] == "richy-taskman"
    cp = configparser.ConfigParser(interpolation=None, strict=False)
    cp.optionxform = str
    cp.read(DESKTOP / "data/kglobalshortcutsrc")
    assert cp["services][richy-taskman.desktop"]["_launch"] == "Ctrl+Shift+Esc"


def test_file_manager_is_packaged_opens_folders_by_default_and_has_its_shortcut(tmp_path):
    pkg, meta = pkg_build(SHELL, tmp_path)
    for rel in ("usr/bin/richy-files", "usr/lib/richy/richy/files/Main.qml", "usr/lib/richy/richy/files/model.py",
                "usr/lib/richy/richy/files/app.py", "usr/lib/richy/richy/fmt.py",
                "usr/share/applications/richy-files.desktop"):
        assert (pkg / rel).exists(), rel
    assert "from richy.files.app import main" in (pkg / "usr/bin/richy-files").read_text()
    e = desktop_entry(SHELL / "data/richy-files.desktop")
    assert e["Exec"] == "richy-files %U" and "FileManager" in e["Categories"] and e["StartupWMClass"] == "richy-files"
    assert "inode/directory" in e["MimeType"]
    assert "inode/directory=richy-files.desktop" in (DESKTOP / "data/mimeapps.list").read_text().splitlines()
    cp = configparser.ConfigParser(interpolation=None, strict=False)
    cp.optionxform = str
    cp.read(DESKTOP / "data/kglobalshortcutsrc")
    assert cp["services][richy-files.desktop"]["_launch"] == "Meta+E"


def test_melonds_is_built_from_the_aur_because_the_official_repos_only_have_its_libretro_core():
    assert "melonds" in (ROOT / "iso/aur-packages.txt").read_text().split()


def test_pcsx2s_own_aur_dependency_is_built_and_installed_before_it():
    lines = [l.split() for l in (ROOT / "iso/aur-packages.txt").read_text().splitlines() if l.strip() and not l.startswith("#")]
    assert lines.index(["rapidyaml", "install"]) < lines.index(["pcsx2"])


def test_the_live_usb_never_updates_itself():
    for unit in ("richy-update.service", "richy-update.timer", "richy-update-check.service", "richy-update-check.timer"):
        head = (APPS / "data" / unit).read_text().split("\n[")[0]
        assert "\nConditionKernelCommandLine=!archisobasedir" in head, unit
