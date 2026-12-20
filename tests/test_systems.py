from pathlib import Path
import pytest
from arcadia import systems
from arcadia.systems import SYSTEMS, detect_system, clean_title


@pytest.mark.parametrize("name,expected", [
    ("a.nes", "nes"), ("a.sfc", "snes"), ("a.smc", "snes"), ("a.md", "genesis"),
    ("a.gen", "genesis"), ("a.z64", "n64"), ("a.n64", "n64"), ("a.v64", "n64"),
    ("a.cue", "ps1"), ("a.pbp", "ps1"),
])
def test_detect_by_extension(tmp_path, name, expected):
    p = tmp_path / name
    p.write_bytes(b"x")
    assert detect_system(p) == expected


def test_detect_by_parent_dir(tmp_path):
    d = tmp_path / "ps2"
    d.mkdir()
    p = d / "foo.chd"
    p.write_bytes(b"x")
    assert detect_system(p) == "ps2"


def test_iso_sniff(tmp_path, monkeypatch):
    p = tmp_path / "game.iso"
    p.write_bytes(b"x")
    monkeypatch.setattr(systems, "_read_system_cnf", lambda path: "BOOT2 = cdrom0:\\SLUS_123.45;1\r\nVER = 1.00")
    assert detect_system(p) == "ps2"
    monkeypatch.setattr(systems, "_read_system_cnf", lambda path: "BOOT = cdrom:\\SLUS_123.45;1\r\n")
    assert detect_system(p) == "ps1"


def test_size_fallback(tmp_path, monkeypatch):
    monkeypatch.setattr(systems, "_read_system_cnf", lambda path: None)
    big = tmp_path / "big.chd"
    with open(big, "wb") as f:
        f.truncate(900 * 1024 * 1024)
    small = tmp_path / "small.chd"
    with open(small, "wb") as f:
        f.truncate(300 * 1024 * 1024)
    assert detect_system(big) == "ps2"
    assert detect_system(small) == "ps1"


def test_bin_small_is_genesis_large_is_disc(tmp_path, monkeypatch):
    monkeypatch.setattr(systems, "_read_system_cnf", lambda path: None)
    small = tmp_path / "sonic.bin"
    small.write_bytes(b"\0" * 1024)
    big = tmp_path / "disc.bin"
    with open(big, "wb") as f:
        f.truncate(500 * 1024 * 1024)
    assert detect_system(small) == "genesis"
    assert detect_system(big) == "ps1"


def test_unknown_extension_is_none(tmp_path):
    p = tmp_path / "notes.txt"
    p.write_bytes(b"x")
    assert detect_system(p) is None


def test_clean_title():
    assert clean_title("Super Game (USA) [!].sfc") == "Super Game"
    assert clean_title("Zelda_-_Link's Awakening.gen") == "Zelda - Link's Awakening"


def test_ps2_has_no_libretro_core():
    assert SYSTEMS["ps2"].cores == ()
    assert SYSTEMS["n64"].cores == ("mupen64plus_next_libretro.so",)
    assert SYSTEMS["ps1"].cores == ("mednafen_psx_hw_libretro.so", "mednafen_psx_libretro.so")
