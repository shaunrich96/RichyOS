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


# ---- on-screen keyboard: everything the pad can send is arrows, Enter, Esc and Tab (the X button) ------------------
def fresh_search(ctx):
    if ctx.root.isVisible():
        ctx.host.toggleRequested.emit()
        _settle(150)
    ctx.host.toggleRequested.emit()
    _settle(250)
    assert ctx.root.isVisible() is True


def test_x_opens_and_closes_the_on_screen_keyboard_and_a_fresh_search_starts_without_it(ctx):
    fresh_search(ctx)
    assert ctx.root.property("osk") is False
    key(ctx, Qt.Key.Key_Tab)
    assert ctx.root.property("osk") is True
    search.render(ctx).save(str(OUT / "search-keyboard.png"))
    key(ctx, Qt.Key.Key_Tab)
    assert ctx.root.property("osk") is False
    key(ctx, Qt.Key.Key_Tab)
    fresh_search(ctx)                                   # closed and opened again: the keyboard is not left over
    assert ctx.root.property("osk") is False


def test_the_pad_can_type_a_letter_and_the_results_follow(ctx):
    fresh_search(ctx)
    key(ctx, Qt.Key.Key_Tab)
    # the cursor starts on the first key; walk to "f" (third row, fourth key) with the D-pad and press A
    for k in (Qt.Key.Key_Down, Qt.Key.Key_Down, Qt.Key.Key_Right, Qt.Key.Key_Right, Qt.Key.Key_Right):
        key(ctx, k)
    assert ctx.root.property("oskCurrent") == "f"
    key(ctx, Qt.Key.Key_Return)
    assert ctx.root.property("queryText") == "f"
    assert all("f" in (r["title"] + r["subtitle"]).lower() for r in ctx.host.results)      # filtered by what was typed


def test_the_keyboard_can_spell_firefox_so_a_pad_alone_finds_it(ctx):
    fresh_search(ctx)
    key(ctx, Qt.Key.Key_Tab)
    for ch in "firefox":
        steer_to(ctx, ch)
        key(ctx, Qt.Key.Key_Return)
    assert ctx.root.property("queryText") == "firefox"
    assert ctx.host.results[0]["title"] == "Firefox"


def osk_rows(ctx):
    rows = ctx.root.property("oskRows")
    return rows.toVariant() if hasattr(rows, "toVariant") else rows


def steer_to(ctx, ch):
    """Move the keyboard cursor to the key `ch` using only the four arrow keys (what the D-pad sends)."""
    rows = osk_rows(ctx)
    want = next((r, c) for r, row in enumerate(rows) for c, k in enumerate(row) if k == ch)
    for _ in range(12):
        r, c = ctx.root.property("oskRow"), ctx.root.property("oskCol")
        if (r, c) == want:
            return
        if r < want[0]:
            key(ctx, Qt.Key.Key_Down)
        elif r > want[0]:
            key(ctx, Qt.Key.Key_Up)
        else:
            key(ctx, Qt.Key.Key_Right if c < want[1] else Qt.Key.Key_Left)
    raise AssertionError(f"could not reach {ch!r}")


def test_space_backspace_and_clear_keys_edit_the_text(ctx):
    fresh_search(ctx)
    key(ctx, Qt.Key.Key_Tab)
    for ch in "ab":
        steer_to(ctx, ch)
        key(ctx, Qt.Key.Key_Return)
    steer_to(ctx, "space")
    key(ctx, Qt.Key.Key_Return)
    assert ctx.root.property("queryText") == "ab "
    steer_to(ctx, "\u232b")
    key(ctx, Qt.Key.Key_Return)
    assert ctx.root.property("queryText") == "ab"
    steer_to(ctx, "clear")
    key(ctx, Qt.Key.Key_Return)
    assert ctx.root.property("queryText") == ""


def test_the_cursor_wraps_sideways_and_stops_at_the_top_and_bottom_rows(ctx):
    fresh_search(ctx)
    key(ctx, Qt.Key.Key_Tab)
    assert (ctx.root.property("oskRow"), ctx.root.property("oskCol")) == (0, 0)
    key(ctx, Qt.Key.Key_Left)                           # wraps to the end of the row
    assert ctx.root.property("oskCol") == 9
    key(ctx, Qt.Key.Key_Right)
    assert ctx.root.property("oskCol") == 0
    key(ctx, Qt.Key.Key_Up)
    assert ctx.root.property("oskRow") == 0
    for _ in range(10):
        key(ctx, Qt.Key.Key_Down)
    assert ctx.root.property("oskRow") == len(osk_rows(ctx)) - 1
    assert ctx.root.property("oskCol") < len(osk_rows(ctx)[ctx.root.property("oskRow")])


def test_while_the_keyboard_is_up_enter_types_and_does_not_launch_a_result(ctx):
    fresh_search(ctx)
    ctx.host.launched.clear()
    key(ctx, Qt.Key.Key_Tab)
    key(ctx, Qt.Key.Key_Return)
    assert ctx.host.launched == [] and ctx.root.isVisible() is True and ctx.root.property("queryText") == "1"


def test_closing_the_keyboard_gives_up_and_down_back_to_the_results_and_escape_steps_back_in_two_stages(ctx):
    fresh_search(ctx)
    key(ctx, Qt.Key.Key_Tab)
    key(ctx, Qt.Key.Key_Escape)                         # B: first leave the keyboard ...
    assert ctx.root.property("osk") is False and ctx.root.isVisible() is True
    key(ctx, Qt.Key.Key_Down)
    assert ctx.root.property("sel") == 1                # ... then Up/Down move through the results again
    key(ctx, Qt.Key.Key_Escape)                         # ... and a second B closes the search
    assert ctx.root.isVisible() is False


def test_typing_on_a_real_keyboard_takes_over_from_the_on_screen_one(ctx):
    fresh_search(ctx)
    key(ctx, Qt.Key.Key_Tab)
    type_text(ctx, "vlc")
    assert ctx.root.property("queryText") == "vlc"
    assert ctx.root.property("osk") is False             # so a real Enter launches instead of typing a key
    ctx.host.launched.clear()
    key(ctx, Qt.Key.Key_Return)
    assert ctx.host.launched and ctx.root.isVisible() is False


def test_the_whole_panel_with_the_keyboard_up_fits_on_a_720p_screen(ctx):
    from PySide6.QtCore import QObject
    fresh_search(ctx)
    panel = ctx.root.findChild(QObject, "panel")
    assert len(ctx.host.results) >= 9                       # the empty query lists the most rows: the worst case
    key(ctx, Qt.Key.Key_Tab)
    _settle(150)
    assert panel.property("y") + panel.property("height") <= ctx.root.property("height") - 10
    key(ctx, Qt.Key.Key_Tab)
    assert panel.property("y") + panel.property("height") <= ctx.root.property("height")


def test_result_rows_beyond_the_shortened_list_do_not_show_through_the_keyboard(ctx):
    """With the keyboard up only 3 rows show; the 4th delegate must not paint over the keys (it did)."""
    from PySide6.QtCore import QObject
    fresh_search(ctx)
    key(ctx, Qt.Key.Key_Tab)
    img = search.render(ctx)
    lst = ctx.root.findChild(QObject, "list")
    assert lst.property("clip") is True
    # the strip between the 3rd row and the first key row shows only the panel colour, no row text
    y = int(101 + lst.property("y") + lst.property("height")) + 4
    strip = {img.pixelColor(x, y).name() for x in range(280, 420, 3)}
    assert len(strip) <= 2
