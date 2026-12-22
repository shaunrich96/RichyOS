import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from pathlib import Path

import pytest
from PySide6.QtCore import Qt

pytest.importorskip("PySide6")
from richy.search import app as search  # noqa: E402
from richy.xmb.app import _settle  # noqa: E402

OUT = Path(os.environ.get("RICHY_RENDER_DIR", "/tmp/richy-render"))


@pytest.fixture(scope="module")
def ctx():
    c = search.create_app(demo=True, size=(1280, 720))
    yield c
    c.close()


def type_text(ctx, text):
    from PySide6.QtTest import QTest
    from PySide6.QtCore import Qt
    for ch in text:
        QTest.keyClick(ctx.root, ch)
    _settle(120)


def key(ctx, k):
    from PySide6.QtTest import QTest
    QTest.keyClick(ctx.root, k)
    _settle(80)


def test_overlay_is_hidden_until_toggled_then_shows_suggestions_for_pad_browsing(ctx):
    OUT.mkdir(exist_ok=True)
    assert ctx.root.isVisible() is False
    ctx.host.toggleRequested.emit()
    _settle(300)
    assert ctx.root.isVisible() is True
    assert len(ctx.host.results) >= 5                 # empty query = browsable list, no keyboard needed
    img = search.render(ctx)
    img.save(str(OUT / "search-empty.png"))
    # dimmed scrim over the desktop + a lit panel in the middle
    assert 0 < img.pixelColor(5, 5).alpha() < 255
    assert img.pixelColor(640, 180).alpha() > 230


def test_typing_filters_and_shows_the_neon_selection(ctx):
    type_text(ctx, "fire")
    assert ctx.host.results[0]["title"] == "Firefox"
    img = search.render(ctx)
    img.save(str(OUT / "search-typing.png"))
    selected_row = [img.pixelColor(x, y) for x in range(262, 1018, 2) for y in range(184, 240, 2)]
    assert any(c.red() < 60 and c.green() > 200 and c.blue() > 220 for c in selected_row)   # neon cyan accent


def test_down_then_enter_launches_the_selected_result_and_closes(ctx):
    ctx.host.launched.clear()
    ctx.root.setProperty("sel", 0)
    key(ctx, Qt.Key.Key_Down)
    assert ctx.root.property("sel") == 1
    key(ctx, Qt.Key.Key_Return)                          # the controller A button
    assert ctx.host.launched and isinstance(ctx.host.launched[0], list)
    assert ctx.root.isVisible() is False


def test_escape_closes_without_launching(ctx):
    ctx.host.launched.clear()
    ctx.host.toggleRequested.emit()
    _settle(200)
    assert ctx.root.isVisible() is True
    key(ctx, Qt.Key.Key_Escape)                          # the controller B button
    assert ctx.root.isVisible() is False and ctx.host.launched == []


def test_calculator_row_renders_first(ctx):
    ctx.host.toggleRequested.emit()
    _settle(200)
    type_text(ctx, "6*7")
    assert ctx.host.results[0]["title"] == "42"
    search.render(ctx).save(str(OUT / "search-calc.png"))
    key(ctx, Qt.Key.Key_Escape)


def test_open_resets_text_and_selection(ctx):
    ctx.host.toggleRequested.emit()
    _settle(200)
    assert ctx.root.property("sel") == 0
    assert ctx.root.property("queryText") == ""
    key(ctx, Qt.Key.Key_Escape)
