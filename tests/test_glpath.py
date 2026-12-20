import struct
import pytest
from arcadia.player.core import Player, PlayerError
from arcadia.player.video import letterbox


def test_letterbox_pillarboxes_4_3_in_16_9():
    assert letterbox(1920, 1080, 4 / 3) == (240, 0, 1440, 1080)


def test_letterbox_letterboxes_wide_content_in_tall_window():
    x, y, w, h = letterbox(800, 1000, 16 / 9)
    assert (x, w) == (0, 800) and y == (1000 - h) // 2 and abs(h - 450) <= 1


def test_hw_core_draws_into_our_framebuffer(tmp_path, fakecore, monkeypatch):
    monkeypatch.setenv("FAKECORE_HW", "1")
    monkeypatch.setenv("SDL_VIDEODRIVER", "offscreen")
    rom = tmp_path / "a.fake"
    rom.write_bytes(b"x")
    p = Player(fakecore, str(rom), headless=True, max_frames=1, save_dir=tmp_path / "s", system_dir=tmp_path / "y")
    try:
        p.open()
    except PlayerError as e:
        pytest.skip(f"no OpenGL context available in this environment: {e}")
    try:
        assert p.hw is not None, "core's SET_HW_RENDER request was refused"
        assert p.step()
        r, g, b, a = p.video.read_pixel(32, 24)
        assert (r, g, b) == (0, 255, 0)
        assert p.video.gl_error() == 0
    finally:
        p.close()
