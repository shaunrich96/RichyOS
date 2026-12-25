"""The Richy icon theme: complete, up to date with its script, and replaceable by the user's own pictures."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
import configparser
import importlib.util
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
THEME = ROOT / "pkgs/richy-shell/icons/Richy"
spec = importlib.util.spec_from_file_location("make_icons", ROOT / "scripts/make_icons.py")
make_icons = importlib.util.module_from_spec(spec)
spec.loader.exec_module(make_icons)


def names():
    return {p.stem for p in THEME.glob("*/*.svg")}


def test_the_committed_icons_are_what_the_script_draws(tmp_path):
    make_icons.main(tmp_path)
    def tree(d):
        return {str(p.relative_to(d)): p.read_text() for p in d.rglob("*") if p.is_file()}
    assert tree(tmp_path) == tree(THEME)


def test_every_richy_icon_named_anywhere_exists():
    used = set()
    for p in (ROOT / "pkgs").rglob("*"):
        if p.suffix == ".desktop":
            used |= set(re.findall(r"^Icon=(richy-[\w-]+)$", p.read_text(), re.M))
        elif p.suffix == ".py" and "richy-shell" in p.parts:
            used |= set(re.findall(r'"(richy-(?:place|kind)-\w+)"', p.read_text()))
    from richy import library
    from richy.files import model
    from richy.search import engine
    from richy.xmb.app import demo_categories
    cats = library.build_categories(library.Paths.default()) + demo_categories()
    used |= {"richy-" + c["icon"] for c in cats} | {"richy-recent", "richy-running"}
    used |= {i["icon"] for c in cats if c["id"] in ("settings", "power") for i in c["items"]}
    used |= {f"richy-kind-{k}" for k in (*model._KINDS, "folder", "file")}
    used |= {f"richy-place-{i}" for _, i in model._USER_DIRS} | {f"richy-place-{i}" for i in ("home", "games", "drive", "trash", "computer")}
    used |= set(engine.ICON_BY_PREFIX.values()) | {"richy-trophy"}
    assert "" not in used
    assert used - names() - {"richy-metadata"} == set()


def test_icons_only_use_what_qt_can_draw_and_all_of_them_render():
    pytest.importorskip("PySide6")
    from PySide6.QtGui import QColor, QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer
    for f in THEME.glob("*/*.svg"):
        text = f.read_text()
        assert not re.search(r"<(filter|mask|clipPath|image|text|style|use)\b", text), f.name
        r = QSvgRenderer(str(f))
        assert r.isValid(), f.name
        img = QImage(64, 64, QImage.Format.Format_ARGB32)
        img.fill(QColor(0, 0, 0, 0))
        p = QPainter(img)
        r.render(p)
        p.end()
        assert img.pixelColor(0, 0).alpha() == 0 and img.pixelColor(32, 40).alpha() > 200, f.name


def test_theme_falls_back_to_whitesur():
    cp = configparser.ConfigParser(interpolation=None)
    cp.read(THEME / "index.theme")
    assert cp["Icon Theme"]["Inherits"].split(",")[0] == "WhiteSur-dark"
    assert cp["Icon Theme"]["Directories"].split(",")[0] == "custom"


def test_a_picture_in_the_custom_folder_replaces_our_icon(tmp_path):
    """What the README tells people to do with an icon they downloaded: PNG, in their own folder, no index.theme there."""
    pytest.importorskip("PySide6")
    code = f"""
from PySide6.QtGui import QGuiApplication, QIcon, QImage, QColor
from pathlib import Path
app = QGuiApplication([])
mine = Path({str(tmp_path)!r}) / "Richy/custom"
mine.mkdir(parents=True)
img = QImage(512, 512, QImage.Format.Format_ARGB32); img.fill(QColor("#123456"))
for name in ("richy-games", "someapp"):
    assert img.save(str(mine / (name + ".png")))
QIcon.setThemeSearchPaths([{str(tmp_path)!r}, {str(THEME.parent)!r}])
QIcon.setThemeName("Richy")
from richy.xmb.app import find_icon
def centre(name, side):
    return find_icon(name).pixmap(side, side).toImage().pixelColor(side // 2, side // 2).name()
for side in (16, 48, 128, 256):
    assert centre("richy-games", side) == "#123456", side
    assert centre("someapp", side) == "#123456", side
assert centre("richy-power", 128) != "#123456"
"""
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                       env={**os.environ, "PYTHONPATH": str(ROOT / "pkgs/richy-shell")})
    assert r.returncode == 0, r.stderr


# ---- the first-login script ----------------------------------------------------------------------
def run_first_login(tmp_path, before, first=False):
    """Run the script with stand-ins for KDE's tools; `before` is {(group, key): value}. Returns the settings afterwards."""
    bin_, store = tmp_path / "bin", tmp_path / "store"
    bin_.mkdir(), store.mkdir()
    fake = {"kreadconfig6": 'cat "$STORE/$4@$6" 2>/dev/null || true', "kwriteconfig6": 'printf %s "$7" > "$STORE/$4@$6"; echo "$4 $6 ${XDG_CONFIG_DIRS:-}" >> "$STORE.writes"',
            "qdbus6": "exit 0", "dbus-send": 'echo "$3 $4" >> "$STORE.signals"', "plasma-apply-lookandfeel": "exit 0", "plasma-apply-colorscheme": "exit 0",
            "plasma-apply-cursortheme": "exit 0", "plasma-apply-wallpaperimage": "exit 0"}
    for name, body in fake.items():
        (bin_ / name).write_text(f"#!/bin/bash\n{body}\n")
        (bin_ / name).chmod(0o755)
    for (group, key), value in before.items():
        (store / f"{group}@{key}").write_text(value)
    state = tmp_path / "state/richy"
    state.mkdir(parents=True)
    if not first:
        (state / "first-login-done").touch()
    def run():
        env = {**os.environ, "PATH": f"{bin_}:{os.environ['PATH']}", "STORE": str(store), "XDG_STATE_HOME": str(tmp_path / "state")}
        subprocess.run(["bash", str(ROOT / "pkgs/richy-desktop/bin/richy-first-login")], env=env, check=True)
        return {tuple(p.name.split("@", 1)): p.read_text() for p in store.iterdir()}
    return run


def test_someone_already_set_up_gets_the_new_icons_and_font_once(tmp_path):
    run = run_first_login(tmp_path, {("Icons", "Theme"): "WhiteSur-dark", ("General", "font"): "Exo 2,10,-1", ("WM", "activeFont"): "Orbitron,9"})
    after = run()
    assert after["Icons", "Theme"] == "Richy" and after["General", "font"].startswith("Inter,10")
    assert after["WM", "activeFont"].startswith("Inter,")
    assert after["Sounds", "Theme"] == "Richy"
    told = (tmp_path / "store.signals").read_text()                          # open programs hear about it
    assert "/KDEPlatformTheme org.kde.KDEPlatformTheme.refreshFonts" in told and "/KIconLoader org.kde.KIconLoader.iconChanged" in told
    assert ("org.kde.kdecoration2", "ButtonsOnLeft") not in after           # nothing else is set up a second time
    (tmp_path / "store/Icons@Theme").write_text("breeze")
    (tmp_path / "store/Sounds@Theme").write_text("ocean")
    again = run()
    assert again["Sounds", "Theme"] == "ocean"
    assert again["Icons", "Theme"] == "breeze"                              # a later choice stays


def test_icons_and_fonts_someone_picked_themselves_are_left_alone(tmp_path):
    after = run_first_login(tmp_path, {("Icons", "Theme"): "Papirus", ("General", "font"): "Comic Neue,11"})()
    assert after["Icons", "Theme"] == "Papirus" and after["General", "font"] == "Comic Neue,11"


def test_someone_who_already_has_the_icons_gets_only_the_sounds(tmp_path):
    run = run_first_login(tmp_path, {("Icons", "Theme"): "WhiteSur-dark", ("Sounds", "Theme"): "ocean"})
    (tmp_path / "state/richy/look-2").touch()
    after = run()
    assert after["Sounds", "Theme"] == "Richy" and after["Icons", "Theme"] == "WhiteSur-dark"


def test_a_sound_theme_someone_picked_is_left_alone(tmp_path):
    assert run_first_login(tmp_path, {("Sounds", "Theme"): "Oxygen"})()["Sounds", "Theme"] == "Oxygen"


def test_a_first_login_sets_everything_whatever_the_theme_brought(tmp_path):
    after = run_first_login(tmp_path, {("Icons", "Theme"): "breeze-dark", ("General", "font"): "Noto Sans,10"}, first=True)()
    assert after["Icons", "Theme"] == "Richy" and after["General", "font"].startswith("Inter,")
    assert after["org.kde.kdecoration2", "ButtonsOnLeft"] == "XIA"


def test_whitesur_never_brings_its_own_icons_into_the_session(tmp_path, monkeypatch):
    run = run_first_login(tmp_path, {}, first=True)
    name = "com.github.vinceliuice.WhiteSur-dark"
    package = tmp_path / "data/plasma/look-and-feel" / name / "contents"
    package.mkdir(parents=True)
    (package / "defaults").write_text("[kdeglobals][General]\nColorScheme=WhiteSurDark\n\n[kdeglobals][Icons]\nTheme=WhiteSur-dark\n\n"
                                      "[plasmarc][Theme]\nname=WhiteSur-dark\n")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    tool = tmp_path / "bin/plasma-apply-lookandfeel"
    tool.write_text(f'''#!/bin/bash
[ "$1" = --list ] && echo {name} && exit
[ "$1" = -a ] && cat "$XDG_DATA_HOME/plasma/look-and-feel/$2/contents/defaults" > "$STORE.laf"
''')
    run()
    assert "Icons Theme /etc/xdg\n" in (tmp_path / "store.writes").read_text()   # else KDE skips it as "already the default"
    applied = (tmp_path / "store.laf").read_text()
    assert "Theme=Richy" in applied and "Theme=WhiteSur" not in applied
    assert "ColorScheme=WhiteSurDark" in applied and "name=WhiteSur-dark" in applied
    assert "Theme=WhiteSur-dark" in (package / "defaults").read_text()       # the installed one is untouched


def test_a_new_users_first_session_already_starts_with_our_icons_and_font():
    cp = configparser.ConfigParser(interpolation=None)
    cp.optionxform = str
    cp.read(ROOT / "pkgs/richy-desktop/data/kdeglobals")
    assert cp["Icons"]["Theme"] == "Richy"
    script = (ROOT / "pkgs/richy-desktop/bin/richy-first-login").read_text()
    for group, key in [("General", k) for k in cp["General"]] + [("WM", "activeFont")]:
        assert f'set_font {group} {key} "{cp[group][key]}"' in script          # the two places agree
    assert ".config/kdeglobals" in (ROOT / "iso/airootfs/usr/local/bin/richy-finish-install").read_text()
