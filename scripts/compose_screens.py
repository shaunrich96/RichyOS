"""Composite the transparent dock renders over a sample wallpaper so they can be viewed as images."""
import os, sys
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from pathlib import Path
from PySide6.QtGui import QGuiApplication, QImage, QPainter, QLinearGradient, QColor

app = QGuiApplication([])
src = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/arcadia-render")
for name in ("dock", "dock-popup"):
    fg = QImage(str(src / f"{name}.png"))
    bg = QImage(fg.size(), QImage.Format.Format_ARGB32)
    p = QPainter(bg)
    g = QLinearGradient(0, 0, fg.width(), fg.height())
    g.setColorAt(0, QColor("#3b5fa8")); g.setColorAt(0.5, QColor("#7a4fa0")); g.setColorAt(1, QColor("#e08a5a"))
    p.fillRect(bg.rect(), g)
    p.fillRect(0, 0, fg.width(), 28, QColor(255, 255, 255, 60))         # fake top bar
    p.drawImage(0, 0, fg)
    p.end()
    bg.save(str(src / f"{name}-on-desktop.png"))
print("ok")
