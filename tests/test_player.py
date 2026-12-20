import struct
import zipfile
import pytest
from arcadia.player.core import Player
from arcadia.player.main import main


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
