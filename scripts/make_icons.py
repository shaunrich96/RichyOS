"""Draw the RichyOS icon theme ("Richy"): original macOS-style icons, written as plain SVG files.

    python scripts/make_icons.py            # rewrites pkgs/richy-shell/icons/Richy

Everything is drawn here from basic shapes, so the set is ours to ship under the project's licence. Only gradients, paths and
opacity are used: Qt's SVG renderer (Plasma and our own windows) ignores filters, masks and clip paths.
Icons live on a 128 x 128 canvas; an app icon's body is the 114 px rounded square in the middle, with room for its shadow.
"""
import os
import sys
from pathlib import Path

OUT = Path(__file__).parent.parent / "pkgs/richy-shell/icons/Richy"

# Other names the same picture answers to. Only app icons: names Plasma also draws as small one-colour symbols stay WhiteSur's.
ALIASES = {
    "richy-games": ["applications-games"],
    "richy-settings": ["systemsettings", "preferences-system"],
    "richy-power": ["richy-shutdown"],
    "richy-files": ["system-file-manager", "org.kde.dolphin"],
    "richy-taskman": ["utilities-system-monitor"],
    "richy-terminal": ["utilities-terminal", "org.kde.konsole"],
    "richy-editor": ["accessories-text-editor", "kate", "org.kde.kate"],
    "richy-web": ["internet-web-browser"],
    "richy-calculator": ["accessories-calculator"],
    "richy-screenshot": ["spectacle", "org.kde.spectacle"],
}

INDEX = """[Icon Theme]
Name=Richy
Comment=RichyOS macOS-style icons (everything not drawn here comes from WhiteSur)
Inherits=WhiteSur-dark,breeze-dark,hicolor
Example=richy-games
Directories=custom,apps,files

# Your own icons win over ours: put <icon name>.png or .svg in ~/.local/share/icons/Richy/custom/
[custom]
Size=128
MinSize=8
MaxSize=1024
Type=Scalable
Context=Applications

[apps]
Size=128
MinSize=8
MaxSize=1024
Type=Scalable
Context=Applications

[files]
Size=128
MinSize=8
MaxSize=1024
Type=Scalable
Context=MimeTypes
"""


# ---- building blocks -----------------------------------------------------------------------------
def n(v):
    return f"{v:.2f}".rstrip("0").rstrip(".")


def grad(id_, *stops, x1=0, y1=0, x2=0, y2=1):
    """A linear gradient over the shape it fills; a stop is (offset, colour) or (offset, colour, opacity)."""
    body = "".join(f'<stop offset="{s[0]}" stop-color="{s[1]}"' + (f' stop-opacity="{s[2]}"' if len(s) > 2 else "") + "/>"
                   for s in stops)
    return f'<linearGradient id="{id_}" x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}">{body}</linearGradient>'


def squircle(x, y, w, h, r):
    """A rounded rectangle whose corners ease into the sides."""
    e, k = r * 1.32, r * 1.32 * 0.34
    x2, y2 = x + w, y + h
    pts = [("M", x + e, y), ("L", x2 - e, y), ("C", x2 - k, y, x2, y + k, x2, y + e), ("L", x2, y2 - e),
           ("C", x2, y2 - k, x2 - k, y2, x2 - e, y2), ("L", x + e, y2), ("C", x + k, y2, x, y2 - k, x, y2 - e),
           ("L", x, y + e), ("C", x, y + k, x + k, y, x + e, y)]
    return "".join(p[0] + " ".join(n(v) for v in p[1:]) for p in pts) + "z"


def rect(x, y, w, h, r, fill, extra=""):
    return f'<rect x="{n(x)}" y="{n(y)}" width="{n(w)}" height="{n(h)}" rx="{n(r)}" fill="{fill}" {extra}/>'


def circle(x, y, r, fill, extra=""):
    return f'<circle cx="{n(x)}" cy="{n(y)}" r="{n(r)}" fill="{fill}" {extra}/>'


def path(d, fill="none", extra=""):
    return f'<path d="{d}" fill="{fill}" {extra}/>'


def line(d, colour, width, extra=""):
    return path(d, "none", f'stroke="{colour}" stroke-width="{n(width)}" stroke-linecap="round" stroke-linejoin="round" {extra}')


def soft(shape, dy=1.0, steps=((3, .07), (1.8, .09), (.8, .12))):
    """A soft shadow for a path: a few widening, faint outlines under it."""
    return f'<g transform="translate(0 {n(dy)})">' + "".join(
        path(shape, "#000", f'fill-opacity="{o}" stroke="#000" stroke-opacity="{o}" stroke-width="{n(w * 2)}" stroke-linejoin="round"')
        for w, o in steps) + "</g>"


def svg(defs, body):
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128" width="128" height="128">'
            f"<defs>{defs}</defs>{body}</svg>\n").replace(" />", "/>")


def app(top, bottom, body, defs="", mid=None, rim=.55):
    """An app icon: shadow, coloured body, a lit upper edge, then its picture."""
    shape = squircle(7, 6, 114, 114, 27)
    stops = [(0, top)] + ([(.5, mid)] if mid else []) + [(1, bottom)]
    d = (grad("bg", *stops) + grad("rim", (0, "#fff", rim), (.35, "#fff", .08), (1, "#fff", .14))
         + grad("obj", (0, "#ffffff"), (1, "#d9e3f2")) + defs)
    return svg(d, soft(shape, 1.6, ((3.4, .05), (2, .08), (.8, .12))) + path(shape, "url(#bg)")
               + path(squircle(7.8, 6.8, 112.4, 112.4, 26.4), "none", 'stroke="url(#rim)" stroke-width="1.6"') + body)


# ---- app icons -----------------------------------------------------------------------------------
def games():
    pad = ("M43 41C50 39 54 43 64 43S78 39 85 41C97 44 104 62 106 78C107 89 101 94 94 91C87 88 83 78 77 78H51"
           "C45 78 41 88 34 91C27 94 21 89 22 78C24 62 31 44 43 41z")
    btn = "".join(circle(x, y, 3.7, c) for x, y, c in
                  ((84, 51.5, "#ffb020"), (91, 58.5, "#ff4d6d"), (84, 65.5, "#1fc46b"), (77, 58.5, "#2f7bff")))
    return app("#5aa9ff", "#2b2fd6", soft(pad, 3) + path(pad, "url(#obj)")
               + line("M44 51.5V65.5M37 58.5H51", "#3c4a66", 6) + btn
               + rect(58, 52, 12, 3.4, 1.7, "#9fb0cb"), mid="#3a6bf5")


def windows():
    win = squircle(23, 31, 82, 66, 9)
    return app("#7fe3ff", "#0a78e8", soft(win, 3) + path(win, "#f7faff")
               + path("M23 47V42.9C23 35 27 31 34.9 31H93.1C101 31 105 35 105 42.9V47z", "url(#bar)")
               + circle(32, 39.3, 2.9, "#ff5f57") + circle(41, 39.3, 2.9, "#febc2e") + circle(50, 39.3, 2.9, "#28c840")
               + path("M55 58.5V83.5C55 86 57.6 87.4 59.7 86.1L79.5 73.8C81.5 72.5 81.5 69.5 79.5 68.2L59.7 55.9C57.6 54.6 55 56 55 58.5z",
                      "url(#play)"),
               grad("bar", (0, "#e9eff8"), (1, "#cfd9e8")) + grad("play", (0, "#27c1ff"), (1, "#0a63e6")), mid="#22adf8")


def retro():
    body = squircle(38, 19, 52, 88, 8)
    dots = "".join(line(f"M{x} 98L{x + 4} 91", "#a9b3c6", 2.2) for x in (69, 74.5, 80))
    return app("#c78bff", "#5a22c9", soft(body, 3) + path(body, "url(#obj)")
               + rect(43.5, 25, 41, 35, 4, "#4a4f63") + rect(48.5, 29, 31, 27, 2, "url(#lcd)")
               + "".join(rect(x, y, w, 3.6, .4, "#15383a") for x, y, w in
                         ((60.4, 34, 7.2), (56.8, 37.6, 14.4), (53.2, 41.2, 21.6), (53.2, 44.8, 3.6), (60.4, 44.8, 7.2), (71.2, 44.8, 3.6)))
               + line("M53 69V81M47 75H59", "#39405a", 5.4) + circle(81, 71.5, 4.2, "#ff3b78") + circle(71.5, 77.5, 4.2, "#ff3b78") + dots,
               grad("lcd", (0, "#a6f5dc"), (1, "#4fd3c0")), mid="#8d4df0")


def apps():
    colours = (("#ff8a7a", "#f0364f"), ("#ffd25e", "#ff9500"), ("#8df09a", "#1fb85a"),
               ("#7ae7ff", "#0aa5e8"), ("#8fb6ff", "#2f5cf0"), ("#d9a2ff", "#8a3ff0"),
               ("#ffa3cf", "#f0398d"), ("#eef3fb", "#aab8cf"), ("#86f7ea", "#12b5ae"))
    defs = "".join(grad(f"c{i}", (0, a), (1, b)) for i, (a, b) in enumerate(colours))
    tiles = ""
    for i in range(9):
        t = squircle(26 + i % 3 * 27, 25 + i // 3 * 27, 22, 22, 6)
        tiles += soft(t, 1.4, ((1.4, .10), (.6, .16))) + path(t, f"url(#c{i})")
    return app("#33456b", "#0b1226", tiles, defs, rim=.4)


def gear(cx, cy, teeth, outer, inner, half):
    """The outline of a gear; `half` is half a tooth's width as a share of one tooth's turn."""
    from math import cos, pi, sin
    pts = []
    for i in range(teeth):
        a = 2 * pi * i / teeth
        step = 2 * pi / teeth
        for r, off in ((inner, -half * 1.35), (outer, -half * .85), (outer, half * .85), (inner, half * 1.35)):
            pts.append((cx + r * sin(a + off * step), cy - r * cos(a + off * step)))
    return "M" + "L".join(f"{n(x)} {n(y)}" for x, y in pts) + "z"


def settings():
    g = gear(64, 63, 12, 42, 34.5, .25)
    ring = 'stroke="url(#metal)" stroke-width="3" stroke-linejoin="round"'
    return app("#8794ab", "#2d3648", soft(g, 2.5) + path(g, "url(#metal)", ring) + circle(64, 63, 28, "#39445a")
               + "".join(f'<g transform="rotate({a} 64 63)">' + rect(60.6, 36, 6.8, 22, 2, "url(#metal2)") + "</g>" for a in range(0, 360, 60))
               + circle(64, 63, 12.5, "#e8edf6") + circle(64, 63, 6, "#00c2e6"),
               grad("metal", (0, "#ffffff"), (1, "#b4bfd1")) + grad("metal2", (0, "#eef2f8"), (1, "#cfd7e4")), mid="#56627a")


def power(top="#ff8696", mid="#fa3a5c", bottom="#c2103f"):
    sym = "M64 32V62M45.5 42.5A29 29 0 1 0 82.5 42.5"
    return app(top, bottom, line(sym, "#000", 11, 'stroke-opacity=".12" transform="translate(0 2.5)"') + line(sym, "#fff", 9), mid=mid)


def running():
    back, front = squircle(41, 27, 62, 48, 8), squircle(25, 47, 62, 48, 8)
    def bar(x, y):
        return "".join(circle(x + 9 + i * 8, y + 7.5, 2.5, c) for i, c in enumerate(("#ff5f57", "#febc2e", "#28c840")))
    return app("#5ff0dd", "#067a9c", soft(back, 2) + path(back, "#c9eef5") + bar(41, 27) + soft(front, 2.5) + path(front, "url(#obj)") + bar(25, 47)
               + line("M35 79H44L49 68L57 87L62 79H76", "#0a9fbf", 4), mid="#1bbccd")


def recent():
    from math import cos, pi, sin
    ticks = "".join(line(f"M{n(64 + 35 * sin(a))} {n(63 - 35 * cos(a))}L{n(64 + r * sin(a))} {n(63 - r * cos(a))}", "#33405c", w)
                    for i in range(12) for a in [pi * i / 6] for r, w in [(29.5, 3) if i % 3 == 0 else (32, 1.8)])
    face = "M64 22A41 41 0 1 1 63.9 22z"
    return app("#4b5b80", "#10172b", soft(face, 2.5) + circle(64, 63, 41, "url(#obj)") + ticks
               + line("M64 63V40", "#1b2438", 5) + line("M64 63L78 71", "#1b2438", 5)
               + line("M64 70V34", "#00b8e6", 1.8, 'transform="rotate(222 64 63)"') + circle(64, 63, 3.6, "#00b8e6"), mid="#26324f")


def sleep():
    moon = "M57 30A35 35 0 1 0 98 78A31 31 0 0 1 57 30z"
    def star(x, y, s):
        return path(f"M{x} {y - s}Q{x} {y} {x + s} {y}Q{x} {y} {x} {y + s}Q{x} {y} {x - s} {y}Q{x} {y} {x} {y - s}z", "#fff")
    return app("#6f78ff", "#1b1663", soft(moon, 2.5) + path(moon, "url(#moon)") + star(83, 39, 8) + star(95, 56, 5),
               grad("moon", (0, "#fffbe8"), (1, "#ffd772")), mid="#3d3bbd")


def logout():
    door = squircle(31, 30, 42, 66, 8)
    return app("#ffc766", "#ee6a0c", soft(door, 2.5) + path(door, "url(#obj)") + circle(64, 64, 3.2, "#c9781f")
               + line("M71 63H99M89 52L100 63L89 74", "#000", 9.5, 'stroke-opacity=".16" transform="translate(0 2.5)"')
               + line("M71 63H99M89 52L100 63L89 74", "#ee7a14", 13) + line("M71 63H99M89 52L100 63L89 74", "#fff", 7.5), mid="#ff9a2e")


def restart():
    arc = "M88 47A29 29 0 1 0 93 65"
    head = "M94 31V52H73z"
    white = line(arc, "#fff", 9) + path(head, "#fff", 'stroke="#fff" stroke-width="4" stroke-linejoin="round"')
    dark = (line(arc, "#000", 11, 'stroke-opacity=".12" transform="translate(0 2.5)"'))
    return app("#86f09b", "#0f9d4c", dark + white, mid="#35cc6b")


def xmb():
    wave = "M8 76C30 58 48 96 72 80S106 62 120 72"
    tiles = "".join(path(squircle(x, 63 - s / 2 - 9, s, s, s * .25), "#fff", f'fill-opacity="{o}"')
                    for x, s, o in ((19, 18, .55), (45, 38, 1), (91, 18, .55)))
    glyph = line("M64 45V63M55 54H73", "#0a5fd0", 5.5)
    return app("#1467e0", "#02040c", line(wave, "#00e5ff", 7, 'stroke-opacity=".18"') + line(wave, "#7df3ff", 2)
               + line("M8 88C34 74 56 104 80 90S108 80 120 84", "#00e5ff", 1.6, 'stroke-opacity=".55"') + tiles + glyph, mid="#0a2c78")


def files():
    back = "M26 42C26 37 29 34 34 34H52C55 34 56.5 35 58.5 37L62 40.5H94C99 40.5 102 43.5 102 48.5V84H26z"
    front = squircle(22, 50, 84, 46, 8)
    return app("#fafdff", "#bcd4f2", soft(back, 2) + path(back, "#1a86e8") + rect(33, 44, 62, 20, 3, "#ffffff")
               + soft(front, 1.5, ((1.6, .06), (.8, .1))) + path(front, "url(#fold)")
               + line("M50 82H78", "#fff", 4.5, 'stroke-opacity=".75"'), grad("fold", (0, "#6fd0ff"), (1, "#1a8df0")), mid="#e3eefb")


def search():
    lens = "M57 28A28 28 0 1 1 56.9 28z"
    return app("#f7faff", "#c3cede", line("M78 77L96 95", "#000", 15, 'stroke-opacity=".12" transform="translate(0 2.5)"')
               + line("M78 77L96 95", "#3a465e", 12) + soft(lens, 2.5) + circle(57, 56, 28, "url(#glass)", 'stroke="#46536e" stroke-width="7"')
               + line("M42 53A16 16 0 0 1 53 41", "#fff", 5, 'stroke-opacity=".9"'), grad("glass", (0, "#b9f4ff"), (1, "#17b1f0")), mid="#e2e9f3")


def taskman():
    screen = squircle(20, 26, 88, 74, 12)
    grid = "".join(line(f"M27 {y}H101", "#1c3a55", 1.2) for y in (45, 63, 81))
    wave = "M27 66H42L49 50L59 86L70 38L79 72L84 63H101"
    return app("#5d6b86", "#1a2233", soft(screen, 2) + path(screen, "url(#scr)") + grid
               + line(wave, "#00e5ff", 9, 'stroke-opacity=".18"') + line(wave, "#3df0ff", 4), grad("scr", (0, "#0d2135"), (1, "#040a14")), mid="#364259")


def android():
    phone = squircle(40, 18, 48, 90, 10)
    return app("#9df5a6", "#0c9a57", soft(phone, 3) + path(phone, "#172033") + path(squircle(43.5, 21.5, 41, 83, 7.5), "url(#scr)")
               + rect(57, 25, 14, 3.6, 1.8, "#172033") + line("M64 45V71M53 61L64 72L75 61", "#fff", 6.5) + line("M52 84H76", "#fff", 6.5),
               grad("scr", (0, "#36d982"), (1, "#0a8f7a")), mid="#3ccf78")


def trophy():
    cup = "M43 28H85V50C85 64 76 73 64 73S43 64 43 50z"
    ears = "M43 35H31C31 50 36 57 46 58M85 35H97C97 50 92 57 82 58"
    return app("#ffe28a", "#ee7f0a", line(ears, "#000", 6, 'stroke-opacity=".12" transform="translate(0 2.5)"') + line(ears, "#fff", 5.5)
               + soft(cup + "M60 70H68V86H60zM46 86H82V97H46z", 2.5) + path(cup, "url(#obj)") + rect(60, 70, 8, 18, 1, "#e6ecf6")
               + rect(46, 86, 36, 11, 4, "url(#obj)")
               + path("M64 36L67.6 44.2L76.5 45L69.8 50.9L71.8 59.6L64 55L56.2 59.6L58.2 50.9L51.5 45L60.4 44.2z", "#ff9d1c"), mid="#ffb52e")


def metadata():
    back, front = squircle(48, 24, 46, 64, 7), squircle(31, 33, 50, 68, 7)
    return app("#ff9fd0", "#a01fd0", f'<g transform="rotate(9 71 56)">{soft(back, 2)}{path(back, "#ffd9ec")}</g>' + soft(front, 2.5) + path(front, "#fff")
               + path(squircle(35.5, 37.5, 41, 46, 4.5), "url(#sky)") + circle(65, 49, 5, "#fff6c9")
               + path("M35.5 77L48 61L57 71L64 64L76.5 77V78C76.5 81.5 74.5 83.5 70.6 83.5H41.4C37.5 83.5 35.5 81.5 35.5 78z", "#2a1b6e")
               + rect(37, 89, 28, 4.4, 2.2, "#c7b7df"), grad("sky", (0, "#6a5cff"), (1, "#ff8ac2")), mid="#e44fc0")


def terminal():
    return app("#4a5266", "#07090f", path(squircle(13, 12, 102, 102, 22), "url(#scr)") + line("M33 42L50 56L33 70", "#00e5ff", 7.5)
               + line("M59 72H85", "#fff", 7.5), grad("scr", (0, "#1d2433"), (1, "#05070c")), mid="#232a3a")


def editor():
    page = squircle(27, 22, 66, 84, 8)
    pencil = '<g transform="rotate(42 86 72)">' + "{}</g>"
    pen = path("M80 36H92V90L86 102L80 90z", "url(#pen)") + rect(80, 30, 12, 8, 3, "#ff7d8f") + rect(80, 38, 12, 4, 0, "#c9d1de")
    pen += path("M80 90H92L86 102z", "#ffe0b0") + path("M83.6 97.2H88.4L86 102z", "#2a3246")
    return app("#ffe27a", "#f59a0b", soft(page, 2.5) + path(page, "#fff")
               + "".join(line(f"M38 {y}H{x}", "#c2ccdb", 4) for y, x in ((40, 80), (54, 74), (68, 62), (82, 52)))
               + pencil.format(soft("M80 32H92V90L86 102L80 90z", 1.5, ((1.6, .08), (.7, .1))) + pen),
               grad("pen", (0, "#ffb02e"), (.5, "#ffd76a"), (1, "#f08c00"), x2=1, y2=0), mid="#ffc233")


def web():
    globe = "M64 21A42 42 0 1 1 63.9 21z"
    lines = "M22 63H106M64 21V105M64 21C40 42 40 84 64 105M64 21C88 42 88 84 64 105M29 42C48 51 80 51 99 42M29 84C48 75 80 75 99 84"
    return app("#f9fcff", "#c5d5ea", soft(globe, 2.5) + circle(64, 63, 42, "url(#sea)") + line(lines, "#fff", 2.8, 'stroke-opacity=".85"'),
               grad("sea", (0, "#45dcff"), (1, "#1552e0")), mid="#e4edf8")


def calculator():
    keys = ""
    for i in range(12):
        x, y = 34 + i % 4 * 16.6, 52 + i // 4 * 16.6
        keys += rect(x, y, 13, 13, 4, "url(#hot)" if i % 4 == 3 else "#e4e9f2" if i > 3 else "#9aa6bb")
    return app("#6a7488", "#1b202c", rect(34, 27, 62.8, 18, 5, "#0a1018") + rect(77, 32.5, 14, 7, 1.5, "#00e5ff") + keys,
               grad("hot", (0, "#ffbf52"), (1, "#ff8a00")), mid="#3b4353")


def screenshot():
    cam = "M30 45C30 41 33 38 37 38H45L49 31C50 29 51.5 28.5 53 28.5H75C76.5 28.5 78 29 79 31L83 38H91C95 38 98 41 98 45V84C98 89 95 92 91 92H37C33 92 30 89 30 84z"
    return app("#8ff0ff", "#1172d8", soft(cam, 2.5) + path(cam, "url(#obj)") + circle(64, 64, 20, "#27324a") + circle(64, 64, 14.5, "url(#lens)")
               + circle(59, 59, 4, "#fff", 'fill-opacity=".85"') + circle(89, 47, 3, "#ff5f57"), grad("lens", (0, "#7ae7ff"), (1, "#3b2fd0")), mid="#34aef0")


# ---- the Files window ----------------------------------------------------------------------------
def folder(glyph="", colours=("#7ad6ff", "#1f93f2"), back="#157ad6"):
    b = "M12 34C12 27.5 16 24 22 24H46C49.5 24 51.5 25 54 27.5L59 32.5H106C112 32.5 116 36.5 116 42.5V92H12z"
    f = squircle(8, 41, 112, 65, 9)
    return svg(grad("fold", (0, colours[0]), (1, colours[1])), soft(b, 2) + path(b, back) + soft(f, 1.5, ((2, .06), (1, .08)))
               + path(f, "url(#fold)") + line("M19 42.4H109", "#fff", 1.4, 'stroke-opacity=".55"') + glyph)


INK = "#0d62b8"


def ink(d, width=5.5):
    return line(d, INK, width)


def page(colours, glyph):
    sheet = "M28 18C28 13 31 10 36 10H77L102 35V110C102 115 99 118 94 118H36C31 118 28 115 28 110z"
    return svg(grad("sheet", (0, "#ffffff"), (1, "#e6ecf5")) + grad("c", (0, colours[0]), (1, colours[1])),
               soft(sheet, 1.5) + path(sheet, "url(#sheet)") + path("M77 10L102 35H84C79 35 77 33 77 28z", "#c3cedd") + glyph)


def kinds():
    c = "url(#c)"
    pad = "M49 60C54 58.5 57 61 65 61S76 58.5 81 60C89 62 92 73 93 83C94 91 89 94 84 91C80 89 77 84 74 84H56C53 84 50 89 46 91C41 94 36 91 37 83C38 73 41 62 49 60z"
    return {
        "folder": folder(),
        "image": page(("#5fd8ff", "#1773f0"), path(squircle(39, 50, 52, 46, 7), c) + circle(76, 63, 5, "#fff3b0")
                      + path("M39 88L54 68L66 81L74 73L91 90C90 94 87 96 82 96H48C42 96 39 93 39 88z", "#0b3f9e")),
        "video": page(("#b08bff", "#6a2cf0"), path(squircle(39, 52, 52, 42, 8), c)
                      + path("M59 63.5V82.5L75 73z", "#fff", 'stroke="#fff" stroke-width="3" stroke-linejoin="round"')),
        "audio": page(("#ff8fb0", "#f5305e"), line("M56 88V58L82 52V82", "#f5305e", 6) + circle(50, 88, 8, c) + circle(76, 82, 8, c)),
        "rom": page(("#8fa4ff", "#3d3be0"), path(pad, c) + line("M52 67V77M47 72H57", "#fff", 3.6) + circle(76, 69, 2.8, "#fff") + circle(82, 75, 2.8, "#fff")),
        "windows": page(("#45cfff", "#0a78e8"), path(squircle(38, 52, 54, 44, 7), c) + path(squircle(42, 63, 46, 29, 4), "#fff")
                        + "".join(circle(46 + i * 6, 57.5, 1.9, "#fff") for i in range(3)) + path("M59 70V85L72 77.5z", "#0a78e8")),
        "archive": page(("#ffd25e", "#f08c00"), "".join(rect(58 if i % 2 else 66, 12 + i * 8, 8, 7, 1.5, c) for i in range(7))
                        + rect(56, 70, 20, 28, 6, c) + rect(61.5, 83, 9, 9, 3, "#fff")),
        "android": page(("#6fe89a", "#0c9a57"), path(squircle(49, 48, 32, 52, 7), c) + line("M65 60V78M58 72L65 79L72 72M58 88H72", "#fff", 4)),
        "text": page(("#8795ad", "#4f5d76"), "".join(line(f"M42 {y}H{x}", "#8795ad", 4.5) for y, x in ((52, 88), (65, 84), (78, 88), (91, 68)))),
        "file": page(("#b9c5d6", "#8795ad"), path(squircle(49, 60, 32, 32, 8), c, 'fill-opacity=".55"')),
    }


def drive():
    b = squircle(14, 34, 100, 62, 12)
    return svg(grad("m", (0, "#f7f9fc"), (1, "#aab5c6")), soft(b, 2) + path(b, "url(#m)") + line("M15 74H113", "#8693a8", 1.6)
               + circle(100, 85, 3.6, "#00d0f0") + line("M27 85H62", "#8693a8", 3.5))


def trash():
    b = "M30 36H98L91 108C90.6 113 87 116 82 116H46C41 116 37.4 113 37 108z"
    return svg(grad("m", (0, "#eef3fa"), (1, "#a4b0c3")), soft(b, 1.5) + path(b, "url(#m)")
               + "".join(line(d, "#7a879d", 4) for d in ("M50 52L53 100", "M64 52V100", "M78 52L75 100"))
               + rect(22, 24, 84, 13, 6.5, "#dfe6f0") + line("M23.5 36.5H104.5", "#8693a8", 1.4) + line("M51 22C51 14 55 12 64 12S77 14 77 22", "#c3cedd", 6))


def computer():
    b = squircle(10, 18, 108, 74, 9)
    return svg(grad("m", (0, "#dfe6f0"), (1, "#a4b0c3")) + grad("s", (0, "#0e3a86"), (1, "#02040c")),
               soft(b, 2) + path("M52 92H76L80 110H48z", "#93a0b5") + rect(39, 108, 50, 6, 3, "#cbd5e3") + path(b, "url(#m)")
               + path(squircle(15, 23, 98, 58, 5), "url(#s)") + line("M16 62C38 48 58 74 78 62S104 52 112 56", "#00e5ff", 2.6))


def places():
    return {
        "home": folder(ink("M46 73L64 57L82 73M51 70V90H77V70")),
        "desktop": folder(ink("M44 60H84V83H44zM56 92H72")),
        "documents": folder(ink("M50 58H78M50 70H78M50 82H68")),
        "downloads": folder(ink("M64 56V84M52 73L64 85L76 73M50 94H78")),
        "pictures": folder(ink("M44 58H84V91H44zM46 87L58 74L68 84L74 78L83 87")),
        "music": folder(ink("M56 86V60L78 55V81") + circle(51.5, 86, 6, INK) + circle(73.5, 81, 6, INK)),
        "videos": folder(ink("M44 59H84V90H44z") + path("M58 66V83L73 74.5z", INK)),
        "games": folder(ink("M50 74H62M56 68V80") + circle(74, 80, 4.2, INK) + circle(83, 71, 4.2, INK)),
        "drive": drive(), "trash": trash(), "computer": computer(),
    }


def build():
    """{relative path: SVG text}, the whole theme except aliases and index.theme."""
    out = {f"apps/richy-{f.__name__}.svg": f() for f in (games, windows, retro, apps, settings, power, running, recent, sleep, logout, restart, xmb,
                                                       files, search, taskman, android, trophy, metadata, terminal, editor, web,
                                                       calculator, screenshot)}
    out.update({f"files/richy-kind-{k}.svg": v for k, v in kinds().items()})
    out.update({f"files/richy-place-{k}.svg": v for k, v in places().items()})
    return out


def main(out=OUT):
    out = Path(out)
    for old in out.glob("*/*.svg"):
        old.unlink()
    for rel, text in build().items():
        (out / rel).parent.mkdir(parents=True, exist_ok=True)
        (out / rel).write_text(text)
    for name, others in ALIASES.items():
        for other in others:
            os.symlink(f"{name}.svg", out / "apps" / f"{other}.svg")
    (out / "index.theme").write_text(INDEX)


if __name__ == "__main__":
    main(*sys.argv[1:2])
