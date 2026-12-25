"""Composite the transparent dock renders over a sample wallpaper so they can be viewed as images."""
import os, sys
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from pathlib import Path
from PySide6.QtGui import QGuiApplication, QImage, QPainter, QColor
from PySide6.QtSvg import QSvgRenderer

WALLPAPER = Path(__file__).parent.parent / "pkgs/richy-desktop/data/richy-wave.svg"
app = QGuiApplication([])
src = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/richy-render")
for name in ("dock", "dock-popup", "covers-list"):
    fg = QImage(str(src / f"{name}.png"))
    bg = QImage(fg.size(), QImage.Format.Format_ARGB32)
    p = QPainter(bg)
    QSvgRenderer(str(WALLPAPER)).render(p)                              # the real RichyOS wallpaper
    p.fillRect(0, 0, fg.width(), 28, QColor(255, 255, 255, 30))         # fake top bar
    p.drawImage(0, 0, fg)
    p.end()
    bg.save(str(src / f"{name}-on-desktop.png"))
print("ok")
