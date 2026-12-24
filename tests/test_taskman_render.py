"""Task manager interface: renders, keyboard/controller navigation, and confirm-before-ending behaviour."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
import subprocess
import time
from pathlib import Path

import psutil
import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from richy.taskman import app as taskman
from richy.xmb.app import _settle

OUT = Path(os.environ.get("RICHY_RENDER_DIR", "/tmp/richy-render"))


@pytest.fixture(scope="module")
def ctx():
    c = taskman.create_app(demo=True, size=(1180, 720))
    c.root.show()
    _settle(300)
    yield c
    c.close()


def key(ctx, k, mod=Qt.KeyboardModifier.NoModifier):
    QTest.keyClick(ctx.root, k, mod)
    _settle(120)


def neon_pixels(img, x0, y0, x1, y1):
    return sum(1 for x in range(x0, x1, 3) for y in range(y0, y1, 3)
               if (c := img.pixelColor(x, y)).red() < 90 and c.green() > 170 and c.blue() > 200)


def test_opens_on_performance_with_live_numbers_and_the_neon_theme(ctx):
    OUT.mkdir(exist_ok=True)
    assert ctx.root.property("tab") == 0
    st = ctx.host.stats
    assert st["core_count"] >= 1 and st["mem_total"] > 0
    img = ctx.root.grabWindow()
    img.save(str(OUT / "taskman-performance.png"))
    assert img.pixelColor(8, 8).red() < 20 and img.pixelColor(8, 8).blue() < 40      # near-black background
    assert neon_pixels(img, 0, 0, 1180, 720) > 60                                     # neon accents are drawn


def test_right_and_left_switch_tabs_and_wrap_within_range(ctx):
    key(ctx, Qt.Key.Key_Right)
    assert ctx.root.property("tab") == 1
    key(ctx, Qt.Key.Key_Right)
    assert ctx.root.property("tab") == 2
    key(ctx, Qt.Key.Key_Right)
    assert ctx.root.property("tab") == 2                                              # stops at the last tab
    key(ctx, Qt.Key.Key_Left)
    key(ctx, Qt.Key.Key_Left)
    assert ctx.root.property("tab") == 0
    key(ctx, Qt.Key.Key_Left)
    assert ctx.root.property("tab") == 0


def test_apps_tab_lists_running_apps_and_down_selects(ctx):
    key(ctx, Qt.Key.Key_Right)
    apps = ctx.host.apps
    assert len(apps) >= 3 and apps[0]["cpu"] >= apps[1]["cpu"]
    assert ctx.root.property("sel") == 0
    key(ctx, Qt.Key.Key_Down)
    assert ctx.root.property("sel") == 1
    key(ctx, Qt.Key.Key_Up)
    key(ctx, Qt.Key.Key_Up)
    assert ctx.root.property("sel") == 0                                              # never below zero
    ctx.root.grabWindow().save(str(OUT / "taskman-apps.png"))


def test_enter_asks_before_ending_and_a_second_enter_ends_politely(ctx):
    ctx.host.ended.clear()
    first = ctx.host.apps[0]
    key(ctx, Qt.Key.Key_Return)                                                       # controller A
    assert ctx.root.property("confirmName") == first["name"] and ctx.host.ended == []
    ctx.root.grabWindow().save(str(OUT / "taskman-confirm.png"))
    key(ctx, Qt.Key.Key_Return)
    assert ctx.host.ended == [("app", first["id"], False)]
    assert ctx.root.property("confirmName") == ""


def test_escape_cancels_the_prompt_without_ending_anything_or_closing(ctx):
    ctx.host.ended.clear()
    key(ctx, Qt.Key.Key_Return)
    assert ctx.root.property("confirmName") != ""
    key(ctx, Qt.Key.Key_Escape)                                                       # controller B
    assert ctx.root.property("confirmName") == "" and ctx.host.ended == []
    assert ctx.root.isVisible() is True


def test_shift_delete_force_quits_after_confirmation(ctx):
    ctx.host.ended.clear()
    target = ctx.host.apps[0]
    key(ctx, Qt.Key.Key_Delete, Qt.KeyboardModifier.ShiftModifier)
    assert ctx.root.property("confirmForce") is True
    key(ctx, Qt.Key.Key_Return)
    assert ctx.host.ended == [("app", target["id"], True)]


def test_processes_tab_shows_pids_and_protects_system_processes(ctx):
    key(ctx, Qt.Key.Key_Right)
    assert ctx.root.property("tab") == 2
    rows = ctx.host.procs
    assert rows and {"pid", "name", "user", "cpuText", "rssText", "protected"} <= rows[0].keys()
    ctx.root.grabWindow().save(str(OUT / "taskman-processes.png"))
    ctx.host.ended.clear()
    prot = next(i for i, r in enumerate(rows) if r["protected"])
    ctx.root.setProperty("sel", prot)
    key(ctx, Qt.Key.Key_Return)
    assert ctx.root.property("confirmName") == ""                                     # no prompt for protected rows
    assert "protected" in ctx.host.lastMessage.lower() and ctx.host.ended == []


def test_clicking_a_column_header_changes_the_sort_order(ctx):
    ctx.host.setSort("rss")
    rss = [r["rss"] for r in ctx.host.procs]
    assert rss == sorted(rss, reverse=True)
    ctx.host.setSort("name")
    names = [r["name"].casefold() for r in ctx.host.procs]
    assert names == sorted(names)
    ctx.host.setSort("cpu")


def test_escape_with_nothing_pending_closes_the_window(ctx):
    key(ctx, Qt.Key.Key_Escape)
    assert ctx.root.isVisible() is False
    ctx.root.show()
    _settle(150)


# ---- the real thing ------------------------------------------------------------------------------
def test_live_host_lists_this_process_and_ends_a_real_child():
    live = taskman.create_app(demo=False, size=(1000, 640))
    child = subprocess.Popen(["sleep", "60"])
    try:
        live.host.refresh()
        live.host.refresh()
        assert any(r["pid"] == os.getpid() for r in live.host.procs)
        row = next(r for r in live.host.procs if r["pid"] == child.pid)
        assert row["protected"] is False
        live.host.endTask(child.pid, False)
        assert child.wait(timeout=5) != 0
        assert "ended" in live.host.lastMessage.lower() or "asked" in live.host.lastMessage.lower()
    finally:
        if child.poll() is None:
            child.kill()
        child.wait()
        live.close()


def test_the_selection_stays_on_the_same_process_when_the_rows_re_sort(tmp_path):
    """Every refresh can re-order the rows; the highlighted row used to stay at its position, so it could jump to another
    program just before you pressed End Task."""
    c = taskman.create_app(demo=True, size=(1180, 720))
    try:
        c.root.show()
        _settle(300)
        key(c, Qt.Key.Key_Right)
        key(c, Qt.Key.Key_Right)                                     # the Processes tab
        pids = [r["pid"] for r in c.host.procs]
        target = 900
        for _ in range(pids.index(target)):
            key(c, Qt.Key.Key_Down)
        assert c.host.procs[c.root.property("sel")]["pid"] == target
        stats, procs, entries = c.host._demo
        busy = taskman.model.Proc(4242, 1, "busy", ["busy"], "me", 999.0, 1024 ** 2, 0.1, 1, 1.0, "running")
        c.host._demo = (stats, [busy] + procs, entries)              # a new CPU hog sorts to the top
        c.host.refresh()
        _settle(200)
        rows = c.host.procs
        assert rows[0]["pid"] == 4242 and rows[c.root.property("sel")]["pid"] == target
        c.host._demo = (stats, [p for p in procs if p.pid != target], entries)     # the process ends: no crash, a row stays selected
        c.host.refresh()
        _settle(200)
        rows = c.host.procs
        assert 0 <= c.root.property("sel") < len(rows)
    finally:
        c.close()
