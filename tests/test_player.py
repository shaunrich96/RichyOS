import os
import struct
import subprocess
import sys
import zipfile
from pathlib import Path
import pytest
from richy.player.core import Player
from richy.player.main import main

SHELL = Path(__file__).parent.parent / "pkgs/richy-shell"


def make(tmp_path, fakecore, data=b"H", name="a.fake", **kw):
    rom = tmp_path / name
    rom.write_bytes(data)
    p = Player(fakecore, str(rom), headless=True, capture=True,
               save_dir=tmp_path / "saves", system_dir=tmp_path / "sys", **kw)
    return p, rom


def px(p):
    v = struct.unpack_from("<I", p.last_frame, 0)[0]
    return (v >> 16) & 255, (v >> 8) & 255, v & 255


def test_runs_n_frames(tmp_path, fakecore):
    p, _ = make(tmp_path, fakecore, max_frames=30)
    assert p.run() == 0
    assert p.frames == 30
    assert p.last_size == (64, 48)
    r, g, b = px(p)
    assert (r, g, b) == (29 * 4, ord("H"), 0x70)   # b: core option default "7" * 16


def test_a_core_that_logs_without_asking_does_not_crash(tmp_path, fakecore):
    """The N64 core calls the log function unconditionally: without one it jumps to address zero."""
    rom = tmp_path / "a.fake"
    rom.write_bytes(b"H")
    env = {**os.environ, "FAKECORE_LOG": "1", "PYTHONPATH": str(SHELL), "HOME": str(tmp_path)}
    r = subprocess.run([sys.executable, "-m", "richy.player.main", "--core", fakecore, "--system", "n64",
                        "--headless", "--frames", "3", str(rom)], env=env, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    assert "something is wrong" in r.stderr              # errors help when a game won't start
    assert "loading" not in r.stderr                     # chatter does not


def test_input_a_button_reaches_core(tmp_path, fakecore):
    p, _ = make(tmp_path, fakecore)
    p.open()
    p.inputs.press(8, True)       # RETRO_DEVICE_ID_JOYPAD_A
    p.step()
    assert px(p)[0] == 255
    p.close()


def test_state_roundtrip(tmp_path, fakecore):
    p, _ = make(tmp_path, fakecore)
    p.open()
    for _ in range(10):
        p.step()
    state = p.core.save_state()
    for _ in range(5):
        p.step()
    assert p.core.load_state(state)
    assert int.from_bytes(p.core.save_state()[:4], "little") == 10
    p.close()


def test_sram_persisted_between_runs(tmp_path, fakecore):
    p, _ = make(tmp_path, fakecore, max_frames=7)
    p.run()
    srm = tmp_path / "saves" / "a.srm"
    assert srm.read_bytes()[0] == 7 and len(srm.read_bytes()) == 1024
    p2, _ = make(tmp_path, fakecore, max_frames=5)
    p2.run()
    assert srm.read_bytes()[0] == 12


def test_audio_is_queued(tmp_path, fakecore):
    p, _ = make(tmp_path, fakecore, max_frames=4)
    p.run()
    assert p.audio.total_frames == 735 * 4


def test_core_with_no_audio_is_fine(tmp_path, fakecore, monkeypatch):
    monkeypatch.setenv("FAKECORE_SILENT", "1")
    p, _ = make(tmp_path, fakecore, max_frames=3)
    assert p.run() == 0
    assert p.audio.total_frames == 0


def test_zip_rom_is_extracted_for_core_without_zip_support(tmp_path, fakecore):
    z = tmp_path / "game.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("inner name.fake", b"Z")
    p = Player(fakecore, str(z), headless=True, capture=True, max_frames=2,
               save_dir=tmp_path / "s", system_dir=tmp_path / "y")
    assert p.run() == 0
    assert px(p)[1] == ord("Z")


def test_missing_core_message(tmp_path, capsys):
    rc = main(["--core", str(tmp_path / "nope_libretro.so"), str(tmp_path / "x.fake"), "--headless"])
    assert rc == 2
    assert "core" in capsys.readouterr().err.lower()


def test_missing_rom_message(tmp_path, fakecore, capsys):
    rc = main(["--core", fakecore, str(tmp_path / "nope.fake"), "--headless", "--frames", "1"])
    assert rc == 2
    assert "rom" in capsys.readouterr().err.lower()


def test_main_runs_rom_with_spaces_and_unicode(tmp_path, fakecore):
    rom = tmp_path / "Pokémon & Co (USA).fake"
    rom.write_bytes(b"x")
    assert main(["--core", fakecore, str(rom), "--headless", "--frames", "3",
                 "--save-dir", str(tmp_path / "s"), "--system-dir", str(tmp_path / "y")]) == 0


def _pad_event(button):
    import sdl2
    ev = sdl2.SDL_Event()
    ev.type = sdl2.SDL_CONTROLLERBUTTONDOWN
    ev.cbutton.button = button
    ev.cbutton.which = 7
    sdl2.SDL_PushEvent(ev)


def test_pad_hotkeys_map_guide_and_select_combos():
    import sdl2
    from richy.player.inputs import pad_hotkey
    b = sdl2
    assert pad_hotkey(b.SDL_CONTROLLER_BUTTON_GUIDE, False) == "quit"
    assert pad_hotkey(b.SDL_CONTROLLER_BUTTON_START, True) == "quit"
    assert pad_hotkey(b.SDL_CONTROLLER_BUTTON_START, False) is None       # plain Start is the game's Start
    assert pad_hotkey(b.SDL_CONTROLLER_BUTTON_RIGHTSHOULDER, True) == "save"
    assert pad_hotkey(b.SDL_CONTROLLER_BUTTON_LEFTSHOULDER, True) == "load"
    assert pad_hotkey(b.SDL_CONTROLLER_BUTTON_RIGHTSHOULDER, False) is None


def test_a_controller_can_quit_the_player_with_guide(tmp_path, fakecore):
    import sdl2
    p, _ = make(tmp_path, fakecore)
    p.open()
    _pad_event(sdl2.SDL_CONTROLLER_BUTTON_GUIDE)
    assert p.step() is False
    p.close()


def test_a_controller_can_save_load_and_quit_with_select_combos(tmp_path, fakecore):
    import sdl2
    p, _ = make(tmp_path, fakecore)
    p.open()
    p.inputs.back_held = lambda which: True          # Select/Back is held on the pad
    p.step()
    _pad_event(sdl2.SDL_CONTROLLER_BUTTON_RIGHTSHOULDER)
    p.step()
    assert p._state_file().exists()
    _pad_event(sdl2.SDL_CONTROLLER_BUTTON_START)
    assert p.step() is False
    p.close()


def test_achievements_are_told_about_the_unpacked_rom_not_the_zip(tmp_path, fakecore):
    z = tmp_path / "game.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("inner.fake", b"Z")

    class Hook:
        seen = None

        def attach(self, lib, rom_path=None):
            with open(rom_path, "rb") as f:
                Hook.seen = f.read()

        def close(self):
            pass
    p = Player(fakecore, str(z), headless=True, capture=True, save_dir=tmp_path / "s", system_dir=tmp_path / "y",
               achievements=Hook())
    p.open()
    p.close()
    assert Hook.seen == b"Z"


def test_a_corrupt_zip_is_a_readable_message_not_a_traceback(tmp_path, fakecore, capsys):
    z = tmp_path / "broken game.zip"
    z.write_bytes(b"this is not a zip file")
    rc = main(["--core", fakecore, str(z), "--headless", "--frames", "1", "--save-dir", str(tmp_path / "s")])
    err = capsys.readouterr().err
    assert rc != 0 and "broken game.zip" in err and "Traceback" not in err


def test_an_unreadable_rom_is_a_readable_message(tmp_path, fakecore, capsys, monkeypatch):
    from pathlib import Path
    rom = tmp_path / "locked.fake"
    rom.write_bytes(b"x")

    def deny(self):
        raise PermissionError(13, "Permission denied", str(self))
    monkeypatch.setattr(Path, "read_bytes", deny)
    rc = main(["--core", fakecore, str(rom), "--headless", "--frames", "1", "--save-dir", str(tmp_path / "s")])
    assert rc != 0 and "locked.fake" in capsys.readouterr().err


def test_a_zipped_disc_image_is_extracted_whole_so_its_cue_sheet_finds_its_tracks(tmp_path, fakecore):
    z = tmp_path / "disc.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("disc.fake", b"Z")
        zf.writestr("disc (Track 01).bin", b"track")
    p = Player(fakecore, str(z), headless=True, capture=True, save_dir=tmp_path / "s", system_dir=tmp_path / "y")
    p.open()
    assert sorted(f.name for f in p._tmpdir.iterdir()) == ["disc (Track 01).bin", "disc.fake"]
    p.close()


def test_a_rom_that_fails_to_open_leaves_no_temp_folder_behind(tmp_path, fakecore, monkeypatch):
    import tempfile
    from richy.player.core import PlayerError
    monkeypatch.setenv("TMPDIR", str(tmp_path / "tmp"))
    (tmp_path / "tmp").mkdir()
    monkeypatch.setattr(tempfile, "tempdir", None)
    z = tmp_path / "game.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("game.fake", b"x")
    p = Player(fakecore, str(z), headless=True, save_dir=tmp_path / "s", system_dir=tmp_path / "y")

    def no_window(av):
        raise PlayerError("cannot create a window", 3)
    monkeypatch.setattr(p, "_open_window", no_window)
    with pytest.raises(PlayerError):
        p.run()
    assert list((tmp_path / "tmp").iterdir()) == []


def test_saves_of_different_systems_with_the_same_game_name_do_not_overwrite_each_other(tmp_path, fakecore):
    nes, gb = tmp_path / "nes" / "Tetris.fake", tmp_path / "gb" / "Tetris.fake"
    for rom in (nes, gb):
        rom.parent.mkdir()
        rom.write_bytes(b"x")
    saves = tmp_path / "saves"
    Player(fakecore, str(nes), headless=True, max_frames=7, save_dir=saves, system_dir=tmp_path / "y",
           system="nes").run()
    Player(fakecore, str(gb), headless=True, max_frames=5, save_dir=saves, system_dir=tmp_path / "y",
           system="gb").run()
    assert (saves / "nes/Tetris.srm").read_bytes()[0] == 7        # the Game Boy run did not load or replace it
    assert (saves / "gb/Tetris.srm").read_bytes()[0] == 5


def test_a_failed_sram_write_keeps_the_previous_save(tmp_path, fakecore, monkeypatch):
    import os
    p, _ = make(tmp_path, fakecore, max_frames=3)
    (tmp_path / "saves").mkdir()
    (tmp_path / "saves" / "a.srm").write_bytes(b"GOOD" * 256)
    p.open()
    p.step()
    monkeypatch.setattr(os, "replace", lambda *a: (_ for _ in ()).throw(OSError("disk full")))
    with pytest.raises(OSError):
        p._write_sram()
    assert (tmp_path / "saves" / "a.srm").read_bytes() == b"GOOD" * 256
    assert not list((tmp_path / "saves").glob("*.tmp"))
    monkeypatch.undo()
    p.close()


def test_loading_a_save_state_tells_the_achievements_to_reset(tmp_path, fakecore):
    class Hook:
        def __init__(self):
            self.calls = []

        def attach(self, lib, rom_path=None):
            self.calls.append("attach")

        def frame(self):
            pass

        def reset(self):
            self.calls.append("reset")

        def close(self):
            pass
    from richy.player.core import Player
    rom = tmp_path / "a.nes"
    rom.write_bytes(b"x" * 64)
    hook = Player(fakecore, rom, headless=True, save_dir=tmp_path / "saves", system_dir=tmp_path / "bios")
    hook.achievements = h = Hook()
    hook.open()
    try:
        hook.step()
        hook.load_state_file()                       # no state saved yet: nothing was loaded, nothing to reset
        assert h.calls == ["attach"]
        hook.save_state_file()
        hook.step()
        hook.load_state_file()
        assert h.calls == ["attach", "reset"]
    finally:
        hook.close()


# ---- more than one player: controller N is port N --------------------------------------------------------------

@pytest.fixture
def two_pads(monkeypatch):
    """Two fake controllers ('c1', 'c2') whose pressed buttons and stick positions the test sets."""
    import collections
    import sdl2
    from richy.player import inputs as inp
    held, sticks = set(), {}
    monkeypatch.setattr(sdl2, "SDL_GetKeyboardState", lambda _n: collections.defaultdict(int))
    monkeypatch.setattr(sdl2, "SDL_GameControllerGetButton", lambda c, b: 1 if (c, b) in held else 0)
    monkeypatch.setattr(sdl2, "SDL_GameControllerGetAxis", lambda c, a: sticks.get((c, a), 0))
    i = inp.Inputs()
    i.controllers = {7: "c1", 9: "c2"}
    return i, held, sticks, sdl2


def test_the_second_controller_is_player_two_and_the_first_stays_player_one(two_pads):
    from richy.player import libretro as L
    i, held, sticks, sdl2 = two_pads
    held.add(("c1", sdl2.SDL_CONTROLLER_BUTTON_A))                    # bottom face button = RetroPad B
    held.add(("c2", sdl2.SDL_CONTROLLER_BUTTON_START))
    i.poll()
    assert i.state(0, L.DEVICE_JOYPAD, 0, L.PAD_B) == 1 and i.state(1, L.DEVICE_JOYPAD, 0, L.PAD_B) == 0
    assert i.state(1, L.DEVICE_JOYPAD, 0, L.PAD_START) == 1 and i.state(0, L.DEVICE_JOYPAD, 0, L.PAD_START) == 0


def test_each_player_has_their_own_stick(two_pads):
    from richy.player import libretro as L
    i, held, sticks, sdl2 = two_pads
    sticks[("c2", sdl2.SDL_CONTROLLER_AXIS_LEFTX)] = 20000
    i.poll()
    assert i.state(1, L.DEVICE_ANALOG, 0, 0) == 20000 and i.state(0, L.DEVICE_ANALOG, 0, 0) == 0
    assert i.state(1, L.DEVICE_JOYPAD, 0, L.PAD_RIGHT) == 1 and i.state(0, L.DEVICE_JOYPAD, 0, L.PAD_RIGHT) == 0


def test_one_controller_still_plays_alone_and_a_port_with_nobody_reads_nothing(two_pads):
    from richy.player import libretro as L
    i, held, sticks, sdl2 = two_pads
    i.controllers = {7: "c1"}
    held.add(("c1", sdl2.SDL_CONTROLLER_BUTTON_A))
    i.poll()
    assert i.state(0, L.DEVICE_JOYPAD, 0, L.PAD_B) == 1
    assert [i.state(p, L.DEVICE_JOYPAD, 0, L.PAD_B) for p in (1, 2, 7, 8, 99, -1)] == [0] * 6


def test_the_keyboard_is_player_one_only(two_pads, monkeypatch):
    import collections
    from richy.player import libretro as L
    i, held, sticks, sdl2 = two_pads
    down = collections.defaultdict(int)
    down[sdl2.SDL_SCANCODE_RIGHT] = 1
    monkeypatch.setattr(sdl2, "SDL_GetKeyboardState", lambda _n: down)
    i.poll()
    assert i.state(0, L.DEVICE_JOYPAD, 0, L.PAD_RIGHT) == 1 and i.state(1, L.DEVICE_JOYPAD, 0, L.PAD_RIGHT) == 0
    assert i.state(0, L.DEVICE_ANALOG, 0, 0) == 32767 and i.state(1, L.DEVICE_ANALOG, 0, 0) == 0
