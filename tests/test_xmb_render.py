import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
from richy.xmb import app as xmb  # noqa: E402

OUT = Path(os.environ.get("RICHY_RENDER_DIR", "/tmp/richy-render"))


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
    assert ctx.host.launched[0][0] == "richy-rom"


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


def _host_with_env(monkeypatch, env, started):
    from richy import library
    monkeypatch.setattr(library.Paths, "default", classmethod(lambda cls: env))
    monkeypatch.setattr(xmb.windows, "running_items", lambda: [])
    monkeypatch.setattr(xmb.subprocess, "Popen", lambda argv, **kw: started.append(argv))
    return xmb.Host(demo=False)


def test_launching_from_the_dock_is_remembered_but_the_demo_never_touches_disk(tmp_path, monkeypatch):
    from tests.test_library import recent_env, rom_argv
    env = recent_env(tmp_path)
    started = []
    host = _host_with_env(monkeypatch, env, started)
    host.launch(rom_argv(env, "Beta"))
    assert started == [rom_argv(env, "Beta")]
    host.reload()
    assert host.categories[0]["id"] == "recent" and [i["title"] for i in host.categories[0]["items"]] == ["Beta"]
    demo = xmb.Host(demo=True)
    demo.launch(["richy-rom", "Pixel Quest"])
    assert not (tmp_path / "state").exists() or [p.name for p in (tmp_path / "state").iterdir()] == ["recent.json"]
    assert demo.categories[0]["id"] != "recent"


def test_a_program_that_fails_to_start_is_not_remembered(tmp_path, monkeypatch):
    from tests.test_library import recent_env, rom_argv
    env = recent_env(tmp_path)
    host = _host_with_env(monkeypatch, env, [])

    def boom(argv, **kw):
        raise OSError("no such program")
    monkeypatch.setattr(xmb.subprocess, "Popen", boom)
    host.launch(rom_argv(env, "Beta"))
    assert not env.recent_file.exists()


def test_recent_row_has_its_own_icon_and_renders():
    assert (Path(xmb.__file__).parent / "assets" / "recent.svg").is_file()
    c = xmb.create_app(demo=True, size=(1280, 720))
    try:
        recent = {"id": "recent", "title": "Recent", "icon": "recent",
                  "items": [{"id": "rom:x", "title": "Pixel Quest", "subtitle": "NES", "icon": "", "argv": ["richy-rom", "x"]}]}
        c.host._cats = [recent] + c.host._cats
        c.host.categoriesChanged.emit()
        img = xmb.render(c, mode="full", cat=0)
        assert distinct_colors(img) > 60
    finally:
        c.close()


def _live_dock(tmp_path, monkeypatch):
    from tests.test_library import recent_env
    from richy import library
    env = recent_env(tmp_path)
    monkeypatch.setattr(library.Paths, "default", classmethod(lambda cls: env))
    monkeypatch.setattr(xmb.windows, "running_items", lambda: [])
    monkeypatch.setattr(xmb.subprocess, "Popen", lambda argv, **kw: None)
    return env, xmb.create_app(demo=False, size=(1280, 720))


def _open_category_id(c):
    return c.host.categories[c.root.property("cat")]["id"]


def test_clicking_a_category_right_after_the_first_launch_still_opens_that_category(tmp_path, monkeypatch):
    """The first launch adds the Recent row in front, which shifts every other category by one position."""
    from tests.test_library import rom_argv
    env, c = _live_dock(tmp_path, monkeypatch)
    try:
        ids = [cat["id"] for cat in c.host.categories]
        assert "recent" not in ids and "retro" in ids
        clicked = ids.index("retro")
        c.host.launch(rom_argv(env, "Beta"))
        c.root.openCategory(clicked, 100)
        assert [cat["id"] for cat in c.host.categories][0] == "recent"
        assert _open_category_id(c) == "retro"
    finally:
        c.close()


def test_a_background_reload_keeps_the_open_category_open(tmp_path, monkeypatch):
    from tests.test_library import rom_argv
    env, c = _live_dock(tmp_path, monkeypatch)
    try:
        c.root.openCategory([cat["id"] for cat in c.host.categories].index("retro"), 100)
        assert _open_category_id(c) == "retro"
        c.host.launch(rom_argv(env, "Beta"))
        c.host.reload()                       # what the once-a-minute timer does
        assert c.host.categories[0]["id"] == "recent" and _open_category_id(c) == "retro"
    finally:
        c.close()


def test_starting_the_xmb_again_toggles_the_running_one_instead_of_taking_over_its_socket(monkeypatch):
    """"RichyOS XMB" in the Apps tab starts a plain `richy-xmb`; it used to open a second dock and steal the first one's socket."""
    from PySide6.QtNetwork import QLocalServer
    name = f"richy-xmb-test-{os.getpid()}"
    monkeypatch.setattr(xmb, "SERVER_NAME", name)
    QLocalServer.removeServer(name)
    server = QLocalServer()
    assert server.listen(name)
    got = []
    server.newConnection.connect(lambda: got.append(server.nextPendingConnection()))
    monkeypatch.setattr(xmb, "create_app", lambda **kw: pytest.fail("a second dock was started"))
    try:
        for argv in ([], ["--fullscreen"], ["--toggle"]):
            assert xmb.main(argv) == 0, argv          # the connection completes in the kernel; our server reads it later
        xmb._settle(200)
        assert len(got) == 3
    finally:
        server.close()
