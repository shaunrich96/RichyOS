import configparser
import re
from pathlib import Path

ROOT = Path(__file__).parent.parent
XMB = ROOT / "pkgs/enrich-shell/enrich/xmb"
DESK = ROOT / "pkgs/enrich-desktop"


def rgb(h):
    h = h.lstrip("#")
    h = h[-6:]                      # ignore any alpha prefix
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def palette_js():
    return (XMB / "Palette.js").read_text()


def test_xmb_palette_is_black_with_blue_accents():
    src = palette_js()
    months = src.split("var MONTHS")[1].split("];")[0]
    for h in re.findall(r"#[0-9a-fA-F]{6}", months):
        r, g, b = rgb(h)
        assert b >= max(r, g), f"{h} is not blue-dominant"
    tints = re.search(r"var TINTS = \{(.*?)\};", src, re.S).group(1)
    for name, h in re.findall(r'(\w+):\s*"(#[0-9a-fA-F]{6})"', tints):
        if name == "power":          # the one warning colour
            continue
        r, g, b = rgb(h)
        assert b >= max(r, g), f"tint {name}={h} is not blue-dominant"


def test_xmb_uses_the_futuristic_fonts_everywhere():
    src = palette_js()
    assert 'DISPLAY_FONT = "Orbitron"' in src and 'BODY_FONT = "Exo 2"' in src
    for qml in XMB.glob("*.qml"):
        for n, line in enumerate(qml.read_text().splitlines(), 1):
            if "font.pixelSize" in line:
                assert "font.family" in line, f"{qml.name}:{n} has no font.family"
        text = qml.read_text()
        if "font.family" in text:
            assert 'import "Palette.js" as Palette' in text, qml.name


def test_color_scheme_is_near_black_with_neon_blue_accent():
    cp = configparser.ConfigParser(interpolation=None, strict=False)
    cp.optionxform = str
    cp.read(DESK / "data/EnrichNeon.colors")
    assert cp["General"]["ColorScheme"] == "EnrichNeon"
    for group in ("Colors:Window", "Colors:View", "Colors:Button"):
        r, g, b = map(int, cp[group]["BackgroundNormal"].split(","))
        assert max(r, g, b) <= 30, group
    r, g, b = map(int, cp["Colors:Window"]["DecorationFocus"].split(","))
    assert b >= 200 and b >= g > r
    r, g, b = map(int, cp["Colors:Selection"]["BackgroundNormal"].split(","))
    assert b >= max(r, g)


def test_first_login_applies_neon_scheme_after_whitesur_black_macos_cursor_and_fonts():
    s = (DESK / "bin/enrich-first-login").read_text()
    assert s.index("plasma-apply-lookandfeel -a") < s.index("plasma-apply-colorscheme EnrichNeon")
    assert "plasma-apply-cursortheme macOS" in s
    assert "Exo 2" in s and "Orbitron" in s


def test_cursor_defaults_everywhere_are_black_macos():
    assert "XCURSOR_THEME=macOS" in (DESK / "data/90-enrich-cursor.conf").read_text()
    idx = configparser.ConfigParser(interpolation=None, strict=False)
    idx.read(DESK / "data/icons-default-index.theme")
    assert idx["Icon Theme"]["Inherits"] == "macOS"
    assert "cursorTheme=macOS" in (DESK / "data/kcminputrc").read_text()


def test_wallpaper_is_black_with_neon_lines():
    svg = (DESK / "data/enrich-wave.svg").read_text().lower()
    assert "#000000" in svg and "#00e5ff" in svg
