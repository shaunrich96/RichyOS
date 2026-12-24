import hashlib
import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
BUILD = ROOT / "build.sh"
FINISH = ROOT / "iso/airootfs/usr/local/bin/richy-finish-install"


@pytest.fixture
def fake_releng(tmp_path):
    r = tmp_path / "releng"
    (r / "airootfs/etc/systemd/system/multi-user.target.wants").mkdir(parents=True)
    (r / "airootfs/etc/systemd/network").mkdir(parents=True)
    (r / "packages.x86_64").write_text("base\nlinux\nlinux-firmware\narchinstall\n")
    (r / "profiledef.sh").write_text('#!/usr/bin/env bash\niso_name="archlinux"\niso_label="ARCH_$(date +%Y%m)"\n'
                                     'file_permissions=(\n  ["/etc/shadow"]="0:0:400"\n)\n')
    (r / "pacman.conf").write_text("[options]\nHoldPkg = pacman glibc\n\n[core]\nInclude = /etc/pacman.d/mirrorlist\n\n"
                                   "[extra]\nInclude = /etc/pacman.d/mirrorlist\n\n#[multilib]\n#Include = /etc/pacman.d/mirrorlist\n")
    a = r / "airootfs/etc"
    (a / "passwd").write_text("root:x:0:0:root:/root:/usr/bin/zsh\n")
    (a / "shadow").write_text("root::14871::::::\n")
    (a / "group").write_text("root:x:0:root\nwheel:x:998:\n")
    (a / "gshadow").write_text("root:!*::root\nwheel:!*::\n")
    for u in ("iwd", "systemd-networkd", "systemd-resolved"):
        (a / f"systemd/system/multi-user.target.wants/{u}.service").symlink_to(f"/usr/lib/systemd/system/{u}.service")
    (a / "systemd/network/20-ethernet.network").write_text("[Match]\nName=en*\n")
    return r


def make_profile(tmp_path, releng, with_repo=False):
    out = tmp_path / "build"
    if with_repo:
        (out / "repo").mkdir(parents=True)
        (out / "repo/richy.db.tar.zst").write_bytes(b"db")
    env = {**os.environ, "RICHY_RELENG_DIR": str(releng), "RICHY_BUILD_DIR": str(out)}
    r = subprocess.run(["bash", str(BUILD), "profile"], capture_output=True, text=True, env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    return out / "profile"


def test_profile_has_richy_packages_and_name(tmp_path, fake_releng):
    p = make_profile(tmp_path, fake_releng)
    pk = (p / "packages.x86_64").read_text().split()
    for want in ("base", "linux", "richy-desktop", "richy-hardware", "richy-apps", "archinstall", "firefox", "dolphin"):
        assert want in pk
    d = (p / "profiledef.sh").read_text()
    assert 'iso_name="richyos"' in d and "RICHYOS" in d


def test_pacman_conf_gets_multilib_and_richy_repo(tmp_path, fake_releng):
    p = make_profile(tmp_path, fake_releng)
    conf = (p / "pacman.conf").read_text()
    assert "\n[multilib]\nInclude" in conf and "#[multilib]" not in conf
    assert f"[richy]\nSigLevel = Optional TrustAll\nServer = file://{tmp_path}/build/repo" in conf
    runtime = (p / "airootfs/etc/pacman.conf").read_text()
    assert "Server = file:///opt/richy-repo" in runtime and str(tmp_path) not in runtime


def test_live_user_exists_passwordless_in_wheel(tmp_path, fake_releng):
    p = make_profile(tmp_path, fake_releng)
    e = p / "airootfs/etc"
    assert "richy:x:1000:1000:" in (e / "passwd").read_text()
    assert "richy::" in (e / "shadow").read_text()
    assert "wheel:x:998:richy" in (e / "group").read_text()
    assert "wheel" in (e / "sudoers.d/10-richy-wheel").read_text()
    assert "richy" in (e / "tmpfiles.d/richy-live-home.conf").read_text()
    assert "root:x:0:0" in (e / "passwd").read_text()                  # releng's root kept


def test_live_user_gets_its_groups_even_when_releng_ships_no_group_file(tmp_path, fake_releng):
    # a lone airootfs/etc/group would REPLACE the system's group file (dropping wheel, video, ...) and the append
    # to wheel would silently do nothing, so the live user would have no sudo: sysusers.d adds the memberships at boot
    (fake_releng / "airootfs/etc/group").unlink()
    (fake_releng / "airootfs/etc/gshadow").unlink()
    p = make_profile(tmp_path, fake_releng)
    e = p / "airootfs/etc"
    assert not (e / "group").exists() and not (e / "gshadow").exists()
    su = (e / "sysusers.d/richy-live.conf").read_text().splitlines()
    assert "g richy 1000" in su
    for g in ("wheel", "video", "audio", "input"):
        assert f"m richy {g}" in su, g


def test_sysusers_adds_the_memberships_when_releng_does_ship_group_files_too(tmp_path, fake_releng):
    p = make_profile(tmp_path, fake_releng)
    su = (p / "airootfs/etc/sysusers.d/richy-live.conf").read_text()
    assert "m richy wheel" in su and "g richy 1000" in su


def test_services_enabled_and_conflicting_ones_removed(tmp_path, fake_releng):
    p = make_profile(tmp_path, fake_releng)
    s = p / "airootfs/etc/systemd/system"
    assert os.readlink(s / "multi-user.target.wants/NetworkManager.service") == "/usr/lib/systemd/system/NetworkManager.service"
    assert os.readlink(s / "display-manager.service") == "/usr/lib/systemd/system/sddm.service"
    assert os.readlink(s / "default.target") == "/usr/lib/systemd/system/graphical.target"
    assert (s / "bluetooth.target.wants/bluetooth.service").is_symlink()
    assert not (s / "multi-user.target.wants/iwd.service").exists()
    assert not (s / "multi-user.target.wants/iwd.service").is_symlink()
    assert not (s / "multi-user.target.wants/systemd-networkd.service").is_symlink()
    assert not (p / "airootfs/etc/systemd/network/20-ethernet.network").exists()
    assert (s / "multi-user.target.wants/systemd-resolved.service").is_symlink()   # NetworkManager uses it


def test_sddm_autologin_and_global_pad_mouse_service(tmp_path, fake_releng):
    p = make_profile(tmp_path, fake_releng)
    sddm = (p / "airootfs/etc/sddm.conf.d/richy.conf").read_text()
    assert "User=richy" in sddm and "Session=richy-desktop.desktop" in sddm and "CursorTheme=macOS" in sddm
    assert "Current=breeze" in sddm
    pm = p / "airootfs/etc/systemd/user/graphical-session.target.wants/richy-padmouse.service"
    assert os.readlink(pm) == "/usr/lib/systemd/user/richy-padmouse.service"
    assert (p / "airootfs/etc/hostname").read_text().strip() == "richyos"


def test_local_repo_is_shipped_inside_the_image_when_built(tmp_path, fake_releng):
    p = make_profile(tmp_path, fake_releng, with_repo=True)
    assert (p / "airootfs/opt/richy-repo/richy.db.tar.zst").exists()


def test_build_is_repeatable(tmp_path, fake_releng):
    make_profile(tmp_path, fake_releng)
    p = make_profile(tmp_path, fake_releng)
    assert (p / "packages.x86_64").read_text().split().count("richy-desktop") == 1


def test_finish_install_adds_repo_and_installs_in_target(tmp_path):
    target, repo, bin_ = tmp_path / "mnt", tmp_path / "repo", tmp_path / "bin"
    (target / "etc").mkdir(parents=True)
    (target / "etc/os-release").write_text("ID=arch\n")
    (target / "etc/pacman.conf").write_text("[options]\n\n[core]\nInclude = x\n\n#[multilib]\n#Include = /etc/pacman.d/mirrorlist\n")
    repo.mkdir()
    (repo / "richy.db.tar.zst").write_bytes(b"db")
    bin_.mkdir()
    log = tmp_path / "chroot.log"
    stub = bin_ / "arch-chroot"
    stub.write_text(f'#!/usr/bin/env bash\necho "$@" >> {log}\ncp -n {target}/etc/pacman.conf {tmp_path}/conf-during-install\n')
    stub.chmod(stub.stat().st_mode | stat.S_IEXEC)
    env = {**os.environ, "PATH": f"{bin_}:{os.environ['PATH']}", "RICHY_REPO_SRC": str(repo)}
    for _ in range(2):          # twice: must not duplicate anything
        r = subprocess.run(["bash", str(FINISH), str(target)], capture_output=True, text=True, env=env)
        assert r.returncode == 0, r.stdout + r.stderr
    conf = (target / "etc/pacman.conf").read_text()
    assert conf.count("[richy]") == 1 and conf.count("[multilib]") == 1 and "#[multilib]" not in conf
    assert (target / "opt/richy-repo/richy.db.tar.zst").exists()
    # the published packages come first, the copy from the image is the fallback, and the install itself used only the copy
    assert conf.endswith("[richy]\nSigLevel = Optional TrustAll\n"
                         "Server = https://github.com/shaunrich96/RichyOS/releases/download/packages\n"
                         "Server = file:///opt/richy-repo\n")
    assert "releases/download" not in (tmp_path / "conf-during-install").read_text()
    assert "pacman -Sy --noconfirm --needed richy-desktop richy-hardware richy-apps" in log.read_text()
    sddm = (target / "etc/sddm.conf.d/richy.conf").read_text()
    assert "Session=richy-desktop.desktop" in sddm
    assert "Current=breeze" in sddm                   # SDDM's built-in screen has a fixed 24-hour clock


def test_finish_install_refuses_a_target_that_is_not_an_installed_system(tmp_path):
    r = subprocess.run(["bash", str(FINISH), str(tmp_path)], capture_output=True, text=True)
    assert r.returncode != 0 and "os-release" in r.stderr


def test_finish_install_gives_users_created_before_it_the_desktop_files_without_overwriting_theirs(tmp_path):
    # archinstall makes the user first, so /etc/skel (which richy-desktop fills afterwards) never reaches them:
    # without these files Meta+Space, Meta+X, Meta+E and the dock's window rule do nothing on the installed system
    target, repo, bin_ = tmp_path / "mnt", tmp_path / "repo", tmp_path / "bin"
    (target / "etc/skel/.config").mkdir(parents=True)
    (target / "etc/skel/.icons/default").mkdir(parents=True)
    (target / "etc/os-release").write_text("ID=arch\n")
    (target / "etc/pacman.conf").write_text("[options]\n")
    for rel, text in ((".config/kwinrulesrc", "rules"), (".config/kglobalshortcutsrc", "keys"),
                      (".config/kcminputrc", "mouse"), (".icons/default/index.theme", "[Icon Theme]\nInherits=macOS\n")):
        (target / "etc/skel" / rel).write_text(text)
    (target / "home/alice/.config").mkdir(parents=True)
    (target / "home/alice/.config/kcminputrc").write_text("mine")
    repo.mkdir()
    (repo / "richy.db.tar.zst").write_bytes(b"db")
    bin_.mkdir()
    stub = bin_ / "arch-chroot"
    stub.write_text("#!/usr/bin/env bash\n")
    stub.chmod(stub.stat().st_mode | stat.S_IEXEC)
    env = {**os.environ, "PATH": f"{bin_}:{os.environ['PATH']}", "RICHY_REPO_SRC": str(repo)}
    r = subprocess.run(["bash", str(FINISH), str(target)], capture_output=True, text=True, env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    home = target / "home/alice"
    assert (home / ".config/kwinrulesrc").read_text() == "rules"
    assert (home / ".config/kglobalshortcutsrc").read_text() == "keys"
    assert (home / ".icons/default/index.theme").read_text().count("Inherits=macOS") == 1
    assert (home / ".config/kcminputrc").read_text() == "mine"           # their own file is never replaced


def test_the_live_system_gets_half_the_ram_as_writable_space(tmp_path, fake_releng):
    (fake_releng / "grub").mkdir()
    (fake_releng / "efiboot/loader/entries").mkdir(parents=True)
    line = "archisobasedir=%INSTALL_DIR% archisosearchuuid=%ARCHISO_UUID%\n"
    for rel in ("grub/grub.cfg", "efiboot/loader/entries/01-archiso-linux.conf"):
        (fake_releng / rel).write_text(line)
    p = make_profile(tmp_path, fake_releng)
    for rel in ("grub/grub.cfg", "efiboot/loader/entries/01-archiso-linux.conf"):
        assert (p / rel).read_text() == "archisobasedir=%INSTALL_DIR% cow_spacesize=50% archisosearchuuid=%ARCHISO_UUID%\n"


# ---- the build steps themselves, with stand-ins for the Arch tools ---------------------------------------------------

@pytest.fixture
def arch_tools(tmp_path, fake_releng):
    """Runs a copy of build.sh whose makepkg, sudo, pacman... only write down how they were called."""
    src, bin_, log = tmp_path / "src", tmp_path / "bin", tmp_path / "log"
    (src / "pkgs/ours").mkdir(parents=True)
    bin_.mkdir()
    shutil.copy(BUILD, src)
    shutil.copytree(ROOT / "iso", src / "iso")
    (src / "iso/aur-packages.txt").write_text("# comment\n\nfirst install\nsecond\nthird\n")
    tools = {
        "id": 'echo "${FAKE_UID:-1000}"',
        "git": 'mkdir -p "$3"',
        # like the real one it may read standard input, which must not eat the package list
        "makepkg": 'name="$(basename "$PWD")"; if [ "$1" = --packagelist ]; then echo "$PKGDEST/$name-1.pkg.tar.zst"; '
                   'echo "$PKGDEST/$name-debug-1.pkg.tar.zst"; else cat >/dev/null; touch "$PKGDEST/$name-1.pkg.tar.zst" '
                   '"$PKGDEST/$name-debug-1.pkg.tar.zst"; echo "makepkg $name" >> "$LOG"; fi',
        "pacman": 'echo "pacman $*" >> "$LOG"',
        "gpg": '[ "$1" = --list-keys ] && exit 2; echo "gpg $*" >> "$LOG"',
        "repo-add": 'touch "$1"; echo repo-add >> "$LOG"',
        "sudo": 'echo sudo >> "$LOG"; FAKE_UID=0 exec "$@"',
        "mkarchiso": 'work="$3"; [ -e "$work" ] && echo "stale work" >> "$LOG"; mkdir -p "$work"; echo mkarchiso >> "$LOG"',
    }
    for name, body in tools.items():
        (bin_ / name).write_text(f"#!/usr/bin/env bash\n{body}\n")
        (bin_ / name).chmod(0o755)
    env = {**os.environ, "PATH": f"{bin_}:{os.environ['PATH']}", "LOG": str(log), "RICHY_RELENG_DIR": str(fake_releng),
           "RICHY_BUILD_DIR": str(tmp_path / "out")}
    env.pop("SUDO_UID", None)

    def run(step, **extra):
        log.write_text("")
        r = subprocess.run(["bash", str(src / "build.sh"), *step.split()], capture_output=True, text=True, env={**env, **extra},
                           stdin=subprocess.DEVNULL)
        return r, log.read_text().splitlines()
    run.build = tmp_path / "out"
    return run


def test_build_all_runs_as_a_normal_user_and_only_the_image_step_uses_root(arch_tools):
    r, log = arch_tools("all")
    assert r.returncode == 0, r.stderr
    assert [l.split()[0] for l in log] == ["makepkg", "makepkg", "sudo", "pacman", "makepkg", "makepkg", "repo-add", "sudo",
                                           "mkarchiso"]
    r, _ = arch_tools("all", FAKE_UID="0")
    assert r.returncode != 0 and "normal user" in r.stderr


def test_an_aur_package_that_others_need_is_installed_right_after_it_is_built(arch_tools):
    r, log = arch_tools("repo")
    assert r.returncode == 0, r.stderr
    assert log[:5] == ["makepkg ours", "makepkg first", "sudo",
                       f"pacman -U --noconfirm --needed {arch_tools.build}/repo/first-1.pkg.tar.zst", "makepkg second"]


def test_the_package_steps_can_run_apart(arch_tools):
    assert arch_tools("own")[1] == ["makepkg ours"]
    r, log = arch_tools("aur third")
    assert r.returncode == 0 and log == ["makepkg third"], r.stderr
    r, log = arch_tools("aur second first")          # the list decides the order: second needs first
    assert [l for l in log if l.startswith("makepkg")] == ["makepkg first", "makepkg second"]
    r, log = arch_tools("aur secon")
    assert r.returncode != 0 and "secon is not in" in r.stderr and not log


def test_an_aur_recipe_gets_the_signing_keys_it_names(arch_tools):
    (arch_tools.build.parent / "src/iso/aur-packages.txt").write_text("signed\n")
    recipe = arch_tools.build / "aur/signed"
    recipe.mkdir(parents=True)
    key = "A" * 40
    (recipe / ".SRCINFO").write_text(f"pkgbase = signed\n\tvalidpgpkeys = {key}\n")
    r, log = arch_tools("aur")
    assert r.returncode == 0, r.stderr
    assert log == [f"gpg --keyserver hkps://keyserver.ubuntu.com --recv-keys {key}", "makepkg signed"]


def test_an_aur_package_never_ends_up_without_a_version_number(arch_tools, tmp_path):
    (tmp_path / "src/iso/aur-packages.txt").write_text("emulator\n")
    recipe = arch_tools.build / "aur/emulator"
    recipe.mkdir(parents=True)
    (recipe / "PKGBUILD").write_text("pkgver=r4066\npkgver() { echo r.; }\n")      # the lookup got no answer
    (tmp_path / "bin/git").write_text('#!/usr/bin/env bash\nprintf "pkgver=r4066\\npkgver() { echo r.; }\\n" > "$2/PKGBUILD"\n')
    (tmp_path / "bin/makepkg").write_text("""#!/usr/bin/env bash
source ./PKGBUILD
if [ "$1" = --packagelist ]; then echo "$PKGDEST/emulator-$pkgver-1.pkg.tar.zst"; exit; fi
if declare -F pkgver >/dev/null; then pkgver="$(pkgver)"; sed -i "s/^pkgver=.*/pkgver=$pkgver/" PKGBUILD; fi
touch "$PKGDEST/emulator-$pkgver-1.pkg.tar.zst"
""")
    r, _ = arch_tools("aur")
    assert r.returncode == 0, r.stderr
    assert [f.name for f in (arch_tools.build / "repo").glob("*.zst")] == ["emulator-r4066-1.pkg.tar.zst"]


def test_the_published_package_stands_in_for_one_that_cannot_be_built(tmp_path):
    online, tree = tmp_path / "online", tmp_path / "tree"
    online.mkdir()
    (tree / ".github/scripts").mkdir(parents=True)
    script = shutil.copy(ROOT / ".github/scripts/published-packages.sh", tree / ".github/scripts")
    for name, base in (("yaml", "yaml"), ("python-yaml", "yaml"), ("other", "other")):
        package = online / f"{name}-1-1-any.pkg.tar.zst"
        package.write_text(name)
        desc = tmp_path / "db" / f"{name}-1-1" / "desc"
        desc.parent.mkdir(parents=True)
        desc.write_text(f"%FILENAME%\n{package.name}\n\n%NAME%\n{name}\n\n%BASE%\n{base}\n\n"
                        f"%SHA256SUM%\n{hashlib.sha256(name.encode()).hexdigest()}\n\n")
    subprocess.run(["tar", "-czf", str(online / "richy.db"), "-C", str(tmp_path / "db"), "."], check=True)
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin/bsdtar").write_text('#!/bin/sh\nexec tar "$@"\n')
    (tmp_path / "bin/bsdtar").chmod(0o755)
    env = {**os.environ, "PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}", "RICHY_REPO_URL": online.as_uri()}
    (tree / "build/repo").mkdir(parents=True)
    (tree / "build/repo/half-built.pkg.tar.zst").touch()
    r = subprocess.run(["bash", script, "yaml"], capture_output=True, text=True, env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert sorted(f.name for f in (tree / "build/repo").iterdir()) == ["python-yaml-1-1-any.pkg.tar.zst", "yaml-1-1-any.pkg.tar.zst"]
    r = subprocess.run(["bash", script, "unknown"], capture_output=True, text=True, env=env)
    assert r.returncode != 0 and "never been published" in r.stdout


def test_debug_symbols_stay_out_of_the_package_repository(arch_tools):
    r, _ = arch_tools("repo")
    assert r.returncode == 0, r.stderr
    assert sorted(f.name for f in (arch_tools.build / "repo").glob("*.pkg.tar.zst")) == [
        "first-1.pkg.tar.zst", "ours-1.pkg.tar.zst", "second-1.pkg.tar.zst", "third-1.pkg.tar.zst"]


def test_package_files_get_names_that_a_github_release_keeps(arch_tools):
    (arch_tools.build / "repo").mkdir(parents=True)
    (arch_tools.build / "repo/thing++-2:1.0-1-any.pkg.tar.zst").write_text("x")
    assert arch_tools("index")[0].returncode == 0
    assert [f.name for f in (arch_tools.build / "repo").glob("*.pkg.tar.zst")] == ["thing++-2.1.0-1-any.pkg.tar.zst"]


def test_building_the_image_again_starts_afresh(arch_tools):
    assert arch_tools("repo")[0].returncode == 0
    for attempt in range(2):
        (arch_tools.build / "profile").mkdir(exist_ok=True)
        (arch_tools.build / "profile/stale").write_text("from the previous build")
        r, log = arch_tools("iso", FAKE_UID="0")
        assert r.returncode == 0, r.stderr
        assert log == ["mkarchiso"] and not (arch_tools.build / "profile/stale").exists()
