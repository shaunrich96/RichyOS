import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
from arcadia.xmb import app as xmb  # noqa: E402

OUT = Path(os.environ.get("ARCADIA_RENDER_DIR", "/tmp/arcadia-render"))


@pytest.fixture(scope="module")
def ctx():
    c = xmb.create_app(demo=True, size=(1280, 720))
    yield c
    c.close()


def alpha(img, x, y):
    return img.pixelColor(x, y).alpha()


def distinct_colors(img):
    small = img.scaled(160, 90)
    return len({small.pixel(x, y) for x in range(160) for y in range(90)})


def test_dock_is_transparent_overlay_with_icons(ctx):
    OUT.mkdir(exist_ok=True)
    img = xmb.render(ctx, mode="dock", popup=False)
    img.save(str(OUT / "dock.png"))
    assert (img.width(), img.height()) == (1280, 720)
    assert alpha(img, 5, 5) == 0                      # desktop shows through
    assert alpha(img, 640, 720 - 40) > 0              # the dock itself
    assert alpha(img, 640, 720 - 220) == 0            # nothing above it until a list opens


def test_dock_popup_lists_items_above_dock(ctx):
    img = xmb.render(ctx, mode="dock", popup=True, cat=2)
    img.save(str(OUT / "dock-popup.png"))
    assert alpha(img, 640, 720 - 220) > 0
    assert ctx.root.property("popupOpen") is True


def test_full_xmb_is_opaque_and_colourful(ctx):
    img = xmb.render(ctx, mode="full", popup=False, cat=1)
    img.save(str(OUT / "full.png"))
    assert alpha(img, 5, 5) == 255
    assert distinct_colors(img) > 80


def test_launch_goes_through_host_with_argv_list(ctx):
    ctx.host.launched.clear()
    ctx.root.launchItem(ctx.host.categories[2]["items"][0])
    assert ctx.host.launched and isinstance(ctx.host.launched[0], list)
    assert ctx.host.launched[0][0] == "arcadia-rom"


def test_dock_icons_magnify_under_the_pointer(ctx):
    from PySide6.QtCore import QObject, QPoint
    from PySide6.QtTest import QTest
    root = ctx.root
    root.setProperty("mode", "dock")
    root.setProperty("popupOpen", False)
    dock = root.findChild(QObject, "dock")
    assert dock is not None
    xmb._settle(100)
    assert dock.property("peakScale") == 1
    QTest.mouseMove(root, QPoint(int(dock.property("x")) + 120, 720 - 50))
    xmb._settle(300)
    assert dock.property("peakScale") > 1.4
    QTest.mouseMove(root, QPoint(5, 5))
    xmb._settle(300)
    assert dock.property("peakScale") == 1
