"""The boot splash: theme files, the package, and the helper that adds the plymouth hook to mkinitcpio.conf."""
import os
import re
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
PKG = ROOT / "pkgs/richy-plymouth"
HELPER = PKG / "bin/richy-plymouth-enable"
THEME_DIR = "usr/share/plymouth/themes/richyos"
BASH = shutil.which("bash")

DEFAULT_HOOKS = "HOOKS=(base udev autodetect microcode modconf kms keyboard keymap consolefont block filesystems fsck)\n"
SYSTEMD_HOOKS = "HOOKS=(base systemd autodetect microcode modconf kms keyboard sd-vconsole block filesystems fsck)\n"


def conf_file(tmp_path, text, name="mkinitcpio.conf"):
    p = tmp_path / name
    p.write_text(text)
    return p


def stub_command(directory: Path, name: str, body: str):
    directory.mkdir(exist_ok=True)
    p = directory / name
    p.write_text("#!/usr/bin/env bash\n" + body)
    p.chmod(p.stat().st_mode | stat.S_IXUSR)
    return p


def run_helper(conf, tmp_path, *, dry=True, bin_dir=None, only_bin_dir=False, dropins=None):
    env = {**os.environ, "RICHY_MKINITCPIO_CONF": str(conf)}
    env.pop("RICHY_MKINITCPIO_DROPINS", None)
    if dropins is not None:
        env["RICHY_MKINITCPIO_DROPINS"] = str(dropins)
    env.pop("RICHY_PLYMOUTH_DRYRUN", None)
    if dry:
        env["RICHY_PLYMOUTH_DRYRUN"] = "1"
    if bin_dir is not None:
        env["PATH"] = str(bin_dir) if only_bin_dir else f"{bin_dir}:{env['PATH']}"
    return subprocess.run([BASH, str(HELPER)], capture_output=True, text=True, env=env, cwd=tmp_path)


def hooks_line(conf: Path):
    return [line for line in conf.read_text().splitlines() if line.startswith("HOOKS=")]


# ---- the helper ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("hooks,expect", [
    (DEFAULT_HOOKS, "HOOKS=(base udev plymouth autodetect microcode modconf kms keyboard keymap consolefont block filesystems fsck)"),
    (SYSTEMD_HOOKS, "HOOKS=(base systemd plymouth autodetect microcode modconf kms keyboard sd-vconsole block filesystems fsck)"),
], ids=["after-udev", "after-systemd"])
def test_enable_inserts_plymouth_after_the_early_hook(tmp_path, hooks, expect):
    conf = conf_file(tmp_path, "# comment\nMODULES=()\nBINARIES=()\n" + hooks + "COMPRESSION=\"zstd\"\n")
    r = run_helper(conf, tmp_path)
    assert r.returncode == 0, r.stderr
    assert hooks_line(conf) == [expect]
    assert conf.read_text().startswith("# comment\nMODULES=()\nBINARIES=()\n")
    assert conf.read_text().endswith('COMPRESSION="zstd"\n')


def test_enable_is_idempotent_and_backs_up_the_original(tmp_path):
    original = "MODULES=()\n" + DEFAULT_HOOKS
    conf = conf_file(tmp_path, original)
    assert run_helper(conf, tmp_path).returncode == 0
    once = conf.read_text()
    backup = Path(str(conf) + ".richy-bak")
    assert backup.read_text() == original
    again = run_helper(conf, tmp_path)
    assert again.returncode == 0, again.stderr
    assert "already" in again.stdout
    assert conf.read_text() == once
    assert once.count("plymouth") == 1
    assert backup.read_text() == original, "the second run must not overwrite the backup of the real original"


@pytest.mark.parametrize("text", [
    "MODULES=()\nBINARIES=()\n",                                          # no HOOKS line at all
    "HOOKS=(base autodetect modconf block filesystems fsck)\n",           # neither udev nor systemd
    "# HOOKS=(base udev autodetect)\nMODULES=()\n",                       # HOOKS only inside a comment
    "HOOKS=(base mudev udevd sd-udev autodetect)\n",                      # udev only as part of other words
    "HOOKS=(base udev autodetect\n",                                      # array never closed
    "",                                                                   # empty file
], ids=["no-hooks", "no-early-hook", "comment-only", "udev-in-other-words", "unclosed", "empty"])
def test_enable_refuses_odd_files_and_leaves_them_alone(tmp_path, text):
    conf = conf_file(tmp_path, text)
    r = run_helper(conf, tmp_path)
    assert r.returncode != 0
    assert r.stderr.strip(), "a refusal says why"
    assert conf.read_text() == text
    assert not Path(str(conf) + ".richy-bak").exists()


def test_enable_refuses_a_missing_file(tmp_path):
    r = run_helper(tmp_path / "nope.conf", tmp_path)
    assert r.returncode != 0
    assert "nope.conf" in r.stderr


def test_enable_handles_a_multiline_array_with_comments_and_a_commented_example(tmp_path):
    text = ("# Example, do not edit:\n"
            "#HOOKS=(base udev autodetect)\n"
            "   HOOKS=(base   # the early hook comes next (really)\n"
            "          udev   # udev here is real\n"
            "          autodetect modconf block filesystems)\n")
    conf = conf_file(tmp_path, text)
    r = run_helper(conf, tmp_path)
    assert r.returncode == 0, r.stderr
    assert conf.read_text() == text.replace("udev   # udev here is real", "udev plymouth   # udev here is real")


def test_enable_edits_the_hooks_assignment_the_shell_will_actually_use(tmp_path):
    """mkinitcpio.conf is a shell script: when HOOKS is assigned twice, the last assignment wins."""
    text = "HOOKS=(base udev first-one-is-overridden)\nHOOKS=(base udev autodetect block)\n"
    conf = conf_file(tmp_path, text)
    assert run_helper(conf, tmp_path).returncode == 0
    assert conf.read_text() == "HOOKS=(base udev first-one-is-overridden)\nHOOKS=(base udev plymouth autodetect block)\n"


def test_enable_refuses_hooks_that_are_added_to_later_in_the_file(tmp_path):
    text = "HOOKS=(base udev autodetect)\nHOOKS+=(lvm2)\n"
    conf = conf_file(tmp_path, text)
    r = run_helper(conf, tmp_path)
    assert r.returncode != 0 and "+=" in r.stderr
    assert conf.read_text() == text


@pytest.mark.parametrize("text", [
    "HOOKS=(base udev # was (old)\n       plymouth autodetect)\n",       # a bracket inside a comment must not end the array
    'HOOKS=(base udev "plymouth" autodetect)\n',                          # quoted entry
    "HOOKS=(base udev 'plymouth' autodetect)\n",
], ids=["bracket-in-comment", "double-quoted", "single-quoted"])
def test_enable_never_inserts_plymouth_a_second_time(tmp_path, text):
    conf = conf_file(tmp_path, text)
    r = run_helper(conf, tmp_path)
    assert r.returncode == 0, r.stderr
    assert "already" in r.stdout
    assert conf.read_text() == text


def test_enable_ignores_udev_that_only_appears_in_a_comment_inside_the_array(tmp_path):
    text = "HOOKS=(base # udev\n       autodetect block)\n"
    conf = conf_file(tmp_path, text)
    r = run_helper(conf, tmp_path)
    assert r.returncode != 0
    assert conf.read_text() == text


def test_enable_accepts_the_old_quoted_form(tmp_path):
    conf = conf_file(tmp_path, 'HOOKS="base udev autodetect block filesystems"\n')
    assert run_helper(conf, tmp_path).returncode == 0
    assert hooks_line(conf) == ['HOOKS="base udev plymouth autodetect block filesystems"']


def test_enable_keeps_a_symlinked_config_a_symlink(tmp_path):
    real = conf_file(tmp_path, DEFAULT_HOOKS, name="real.conf")
    link = tmp_path / "mkinitcpio.conf"
    link.symlink_to(real)
    assert run_helper(link, tmp_path).returncode == 0
    assert link.is_symlink()
    assert "udev plymouth" in real.read_text()


def test_enable_keeps_the_file_mode(tmp_path):
    conf = conf_file(tmp_path, DEFAULT_HOOKS)
    conf.chmod(0o640)
    assert run_helper(conf, tmp_path).returncode == 0
    assert stat.S_IMODE(conf.stat().st_mode) == 0o640


def test_enable_prints_the_splash_note_and_never_edits_the_bootloader(tmp_path):
    grub, entry = tmp_path / "grub.cfg", tmp_path / "arch.conf"
    grub.write_text("linux /vmlinuz-linux root=/dev/sda2 rw\n")
    entry.write_text("options root=/dev/sda2 rw\n")
    conf = conf_file(tmp_path, DEFAULT_HOOKS)
    r = run_helper(conf, tmp_path)
    assert r.returncode == 0, r.stderr
    assert "splash" in r.stdout and "kernel" in r.stdout
    assert grub.read_text() == "linux /vmlinuz-linux root=/dev/sda2 rw\n"
    assert entry.read_text() == "options root=/dev/sda2 rw\n"
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(
        ["arch.conf", "grub.cfg", "mkinitcpio.conf", "mkinitcpio.conf.richy-bak"])


def test_enable_warns_that_an_encrypted_disk_prompt_may_be_hidden(tmp_path):
    plain = run_helper(conf_file(tmp_path, DEFAULT_HOOKS, "a.conf"), tmp_path)
    crypt = run_helper(conf_file(tmp_path, "HOOKS=(base udev autodetect block encrypt filesystems)\n", "b.conf"), tmp_path)
    assert crypt.returncode == 0, crypt.stderr
    assert "passphrase" in crypt.stdout and "Esc" in crypt.stdout
    assert "passphrase" not in plain.stdout


def test_enable_sets_the_theme_and_rebuilds_the_initramfs_when_not_a_dry_run(tmp_path):
    log = tmp_path / "calls.log"
    bin_dir = tmp_path / "bin"
    stub_command(bin_dir, "plymouth-set-default-theme", f'echo "$*" >> "{log}"\n')
    conf = conf_file(tmp_path, DEFAULT_HOOKS)
    r = run_helper(conf, tmp_path, dry=False, bin_dir=bin_dir)
    assert r.returncode == 0, r.stderr
    assert "plymouth" in conf.read_text()
    assert log.read_text().split("\n")[:-1] == ["-R richyos"]


def test_dry_run_skips_the_theme_step(tmp_path):
    log = tmp_path / "calls.log"
    bin_dir = tmp_path / "bin"
    stub_command(bin_dir, "plymouth-set-default-theme", f'echo "$*" >> "{log}"\n')
    r = run_helper(conf_file(tmp_path, DEFAULT_HOOKS), tmp_path, dry=True, bin_dir=bin_dir)
    assert r.returncode == 0, r.stderr
    assert not log.exists()


def test_enable_without_plymouth_installed_changes_nothing(tmp_path):
    only = tmp_path / "only-python"
    only.mkdir()
    (only / "python3").symlink_to(Path(sys.executable).resolve())
    conf = conf_file(tmp_path, DEFAULT_HOOKS)
    r = run_helper(conf, tmp_path, dry=False, bin_dir=only, only_bin_dir=True)
    assert r.returncode != 0
    assert "plymouth" in r.stderr
    assert conf.read_text() == DEFAULT_HOOKS
    assert not Path(str(conf) + ".richy-bak").exists()


def test_enable_reports_a_failed_theme_step_after_the_hook_was_added(tmp_path):
    bin_dir = tmp_path / "bin"
    stub_command(bin_dir, "plymouth-set-default-theme", "exit 3\n")
    conf = conf_file(tmp_path, DEFAULT_HOOKS)
    r = run_helper(conf, tmp_path, dry=False, bin_dir=bin_dir)
    assert r.returncode != 0
    assert "richy-bak" in r.stderr, "the message tells where the backup is"


# ---- /etc/mkinitcpio.conf.d: drop-in files override the main file -----------------------------------------------------

def dropin_dir(tmp_path, files):
    d = tmp_path / "mkinitcpio.conf.d"
    d.mkdir()
    for name, text in files.items():
        (d / name).write_text(text)
    return d


def test_a_dropin_that_sets_hooks_is_the_file_that_gets_the_plymouth_hook(tmp_path):
    """mkinitcpio reads /etc/mkinitcpio.conf.d/*.conf after the main file and they win: editing only the main file
    would report success and change nothing in the initramfs."""
    conf = conf_file(tmp_path, DEFAULT_HOOKS)
    d = dropin_dir(tmp_path, {"10-mine.conf": "HOOKS=(base udev autodetect block)\n", "99-notes.txt": "HOOKS=(not a conf file)\n"})
    r = run_helper(conf, tmp_path, dropins=d)
    assert r.returncode == 0, r.stderr
    assert (d / "10-mine.conf").read_text() == "HOOKS=(base udev plymouth autodetect block)\n"
    assert conf.read_text() == DEFAULT_HOOKS and (d / "99-notes.txt").read_text() == "HOOKS=(not a conf file)\n"
    assert str(d / "10-mine.conf") in r.stdout and (d / "10-mine.conf.richy-bak").exists()


def test_the_last_dropin_that_sets_hooks_wins_and_one_without_hooks_is_skipped(tmp_path):
    conf = conf_file(tmp_path, DEFAULT_HOOKS)
    d = dropin_dir(tmp_path, {"10-a.conf": "HOOKS=(base udev first)\n", "20-b.conf": "HOOKS=(base systemd second)\n",
                              "30-c.conf": "COMPRESSION=zstd\n"})
    assert run_helper(conf, tmp_path, dropins=d).returncode == 0
    assert (d / "20-b.conf").read_text() == "HOOKS=(base systemd plymouth second)\n"
    assert (d / "10-a.conf").read_text() == "HOOKS=(base udev first)\n"
    assert conf.read_text() == DEFAULT_HOOKS


def test_with_no_hooks_in_any_dropin_the_main_file_is_edited_as_before(tmp_path):
    conf = conf_file(tmp_path, DEFAULT_HOOKS)
    d = dropin_dir(tmp_path, {"10-x.conf": "COMPRESSION=zstd\n"})
    assert run_helper(conf, tmp_path, dropins=d).returncode == 0
    assert "udev plymouth autodetect" in conf.read_text() and (d / "10-x.conf").read_text() == "COMPRESSION=zstd\n"


def test_a_dropin_that_adds_to_hooks_after_the_live_line_is_refused_untouched(tmp_path):
    conf = conf_file(tmp_path, DEFAULT_HOOKS)
    d = dropin_dir(tmp_path, {"50-more.conf": "HOOKS+=(lvm2)\n"})
    r = run_helper(conf, tmp_path, dropins=d)
    assert r.returncode != 0 and "+=" in r.stderr
    assert conf.read_text() == DEFAULT_HOOKS and (d / "50-more.conf").read_text() == "HOOKS+=(lvm2)\n"


def test_an_add_before_a_later_plain_assignment_does_not_matter(tmp_path):
    """HOOKS+= in an early drop-in is wiped by a later HOOKS=(...), so the later one is simply the live line."""
    conf = conf_file(tmp_path, DEFAULT_HOOKS)
    d = dropin_dir(tmp_path, {"10-more.conf": "HOOKS+=(lvm2)\n", "20-all.conf": "HOOKS=(base udev block)\n"})
    assert run_helper(conf, tmp_path, dropins=d).returncode == 0
    assert (d / "20-all.conf").read_text() == "HOOKS=(base udev plymouth block)\n"


def test_running_it_twice_with_a_dropin_adds_the_hook_once(tmp_path):
    conf = conf_file(tmp_path, DEFAULT_HOOKS)
    d = dropin_dir(tmp_path, {"10-mine.conf": "HOOKS=(base udev block)\n"})
    assert run_helper(conf, tmp_path, dropins=d).returncode == 0
    again = run_helper(conf, tmp_path, dropins=d)
    assert again.returncode == 0 and "already" in again.stdout
    assert (d / "10-mine.conf").read_text().count("plymouth") == 1


def test_a_custom_config_file_ignores_dropins_like_mkinitcpio_dash_c_does(tmp_path):
    conf = conf_file(tmp_path, DEFAULT_HOOKS)
    d = dropin_dir(tmp_path, {"10-mine.conf": "HOOKS=(base udev block)\n"})
    assert run_helper(conf, tmp_path).returncode == 0                       # no drop-in folder named: none is read
    assert "udev plymouth autodetect" in conf.read_text() and (d / "10-mine.conf").read_text() == "HOOKS=(base udev block)\n"


# ---- the theme -------------------------------------------------------------------------------------------------

THEME_IMAGES = {"particle": (32, 32), "richyos_logo": (400, 120), "richyos_text": (300, 50)}


def test_theme_descriptor_points_at_the_installed_files():
    text = (PKG / "data/richyos.plymouth").read_text()
    assert "ModuleName=script" in text
    assert "ImageDir=/usr/share/plymouth/themes/richyos/images" in text
    assert "ScriptFile=/usr/share/plymouth/themes/richyos/scripts/richyos.script" in text


def test_theme_script_is_written_in_plymouth_script_not_javascript():
    """The other repository's script used JavaScript calls Plymouth does not have; none may come back."""
    code = "\n".join(re.sub(r"(//|#).*", "", line) for line in (PKG / "data/scripts/richyos.script").read_text().splitlines())
    code = re.sub(r"/\*.*?\*/", "", code, flags=re.S)
    for bad in ("Math.random", "Object.create", ".push(", "function(", "function ", "this.", "GetTimeElapsed", "DrawRect",
                "Math.PI", "const ", "let ", "=>"):
        assert bad not in code, bad
    assert "Plymouth.SetRefreshFunction" in code
    assert "Window.SetBackgroundTopColor" in code


def test_theme_script_only_loads_images_the_package_ships():
    code = (PKG / "data/scripts/richyos.script").read_text()
    names = set(re.findall(r'Image\("([^"]+)"\)', code))
    assert names, "the script shows images"
    assert names <= {f"{n}.png" for n in THEME_IMAGES}
    for n in THEME_IMAGES:
        assert (PKG / f"data/images/{n}.svg").is_file()


def test_theme_images_are_plain_vector_files():
    for n in THEME_IMAGES:
        text = (PKG / f"data/images/{n}.svg").read_text().lower()
        assert text.lstrip().startswith("<svg")
        for bad in ("<script", "href=", "xlink", "<foreignobject", "@import", "onload", "<image"):
            assert bad not in text, f"{n}.svg: {bad}"


def png_size(path: Path):
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n", f"{path.name} is not a PNG"
    return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")


def run_package(tmp_path):
    """Run the PKGBUILD's package() as makepkg would; return (pkgdir, depends, makedepends, has_build_function)."""
    srcdir, pkgdir = tmp_path / "src", tmp_path / "pkg"
    srcdir.mkdir(), pkgdir.mkdir()
    script = ('set -e; startdir="$1"; srcdir="$2"; pkgdir="$3"; cd "$srcdir"; source "$startdir/PKGBUILD"; package; '
              'echo "DEPENDS=${depends[*]}"; echo "MAKEDEPENDS=${makedepends[*]}"; '
              'echo "BUILD=$(declare -F build >/dev/null && echo yes || echo no)"')
    out = subprocess.run(["bash", "-c", script, "bash", str(PKG), str(srcdir), str(pkgdir)], capture_output=True, text=True,
                         env={**os.environ, "PATH": "/usr/bin:/bin"})
    assert out.returncode == 0, out.stderr
    meta = dict(line.split("=", 1) for line in out.stdout.splitlines() if "=" in line)
    return pkgdir, meta["DEPENDS"].split(), meta["MAKEDEPENDS"].split(), meta["BUILD"] == "yes"


def test_the_committed_pngs_have_the_sizes_the_script_expects():
    for name, size in THEME_IMAGES.items():
        assert png_size(PKG / f"data/images/{name}.png") == size, name


def test_the_text_pictures_are_not_clipped_at_the_edges():
    """The tagline used to be wider than its picture ('owered by Arch Linu')."""
    from PySide6.QtGui import QImage
    for name in ("richyos_logo", "richyos_text"):
        img = QImage(str(PKG / f"data/images/{name}.png"))
        assert not img.isNull()
        w, h = img.width(), img.height()
        edge = [img.pixelColor(x, y).alpha() for x in (0, 1, w - 2, w - 1) for y in range(h)]
        assert max(edge) == 0, f"{name}.png has ink touching its left or right edge"
        ink = sum(1 for x in range(0, w, 2) for y in range(0, h, 2) if img.pixelColor(x, y).alpha() > 128)
        assert ink > 40, f"{name}.png looks empty"


def test_plymouth_package_installs_the_theme_and_helper_and_needs_no_build_tools(tmp_path):
    pkg, depends, makedepends, has_build = run_package(tmp_path)
    theme = pkg / THEME_DIR
    assert (theme / "richyos.plymouth").read_text() == (PKG / "data/richyos.plymouth").read_text()
    assert (theme / "scripts/richyos.script").read_text() == (PKG / "data/scripts/richyos.script").read_text()
    for name in THEME_IMAGES:
        assert (theme / f"images/{name}.png").read_bytes() == (PKG / f"data/images/{name}.png").read_bytes()
    helper = pkg / "usr/bin/richy-plymouth-enable"
    assert helper.is_file() and os.access(helper, os.X_OK)
    assert "plymouth" in depends
    assert not has_build and makedepends == [], "the pictures are committed, so building needs no librsvg and no fonts"


def test_plymouth_sources_are_not_in_a_folder_makepkg_wipes():
    """makepkg -c removes $startdir/src and pkg, and .gitignore skips pkgs/*/src/."""
    assert not (PKG / "src").exists()
    for rel in ("data/richyos.plymouth", "data/scripts/richyos.script", "bin/richy-plymouth-enable"):
        r = subprocess.run(["git", "check-ignore", "-q", f"pkgs/richy-plymouth/{rel}"], cwd=ROOT)
        assert r.returncode == 1, f"{rel} is git-ignored"


def test_richy_desktop_depends_on_the_splash():
    out = subprocess.run(["bash", "-c", 'source "$1"; echo "${depends[*]}"', "bash", str(ROOT / "pkgs/richy-desktop/PKGBUILD")],
                         capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    assert "richy-plymouth" in out.stdout.split()


def test_the_helper_is_a_bash_script_shellcheck_checks():
    assert HELPER.read_text().startswith("#!/usr/bin/env bash")
    sc = shutil.which("shellcheck") or str(ROOT / "venv/bin/shellcheck")
    if not Path(sc).exists():
        pytest.skip("shellcheck not installed")
    r = subprocess.run([sc, "-S", "style", str(HELPER)], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout
