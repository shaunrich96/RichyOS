import json
from pathlib import Path
import pytest
from arcadia.romlaunch import LaunchError, build_command, link_pcsx2_bios, main


@pytest.fixture
def cores(tmp_path):
    d = tmp_path / "libretro"
    d.mkdir()
    for n in ("nestopia_libretro.so", "snes9x_libretro.so", "mupen64plus_next_libretro.so",
              "genesis_plus_gx_libretro.so", "mednafen_psx_hw_libretro.so", "mednafen_psx_libretro.so"):
        (d / n).write_bytes(b"")
    return d


@pytest.fixture
def bios(tmp_path):
    d = tmp_path / "BIOS"
    (d / "ps2").mkdir(parents=True)
    (d / "scph5501.bin").write_bytes(b"x")
    (d / "ps2" / "ps2-bios.bin").write_bytes(b"\0" * (4 * 1024 * 1024))
    return d


def rom(tmp_path, name):
    p = tmp_path / name
    p.write_bytes(b"x")
    return p


def test_snes_command_keeps_path_as_one_arg(tmp_path, cores, bios):
    r = rom(tmp_path, "Pokémon Snap & Co (USA).sfc")
    cmd = build_command(r, cores, bios)
    assert cmd == ["arcadia-player", "--fullscreen", "--core", str(cores / "snes9x_libretro.so"), str(r)]


def test_ps1_prefers_hardware_core_then_falls_back(tmp_path, cores, bios):
    r = rom(tmp_path, "game.cue")
    assert build_command(r, cores, bios)[3].endswith("mednafen_psx_hw_libretro.so")
    (cores / "mednafen_psx_hw_libretro.so").unlink()
    assert build_command(r, cores, bios)[3].endswith("mednafen_psx_libretro.so")


def test_ps1_without_bios_is_a_readable_error(tmp_path, cores):
    empty = tmp_path / "nobios"
    empty.mkdir()
    with pytest.raises(LaunchError, match="BIOS"):
        build_command(rom(tmp_path, "game.cue"), cores, empty)


def test_ps2_uses_pcsx2(tmp_path, cores, bios):
    d = tmp_path / "ps2"
    d.mkdir()
    r = rom(d, "Game (USA).chd")
    assert build_command(r, cores, bios) == ["pcsx2-qt", "-batch", "-fullscreen", "--", str(r)]


def test_ps2_without_bios_is_a_readable_error(tmp_path, cores):
    d = tmp_path / "ps2"
    d.mkdir()
    with pytest.raises(LaunchError, match="BIOS"):
        build_command(rom(d, "g.chd"), cores, tmp_path / "none")


def test_missing_core_names_the_core(tmp_path, bios):
    with pytest.raises(LaunchError, match="nestopia_libretro.so"):
        build_command(rom(tmp_path, "a.nes"), tmp_path / "empty", bios)


def test_unknown_file_type(tmp_path, cores, bios):
    with pytest.raises(LaunchError, match="know how to open"):
        build_command(rom(tmp_path, "notes.txt"), cores, bios)


def test_link_pcsx2_bios_creates_symlink(tmp_path, bios):
    cfg = tmp_path / "cfg"
    link_pcsx2_bios(bios / "ps2", cfg)
    assert (cfg / "PCSX2" / "bios").is_symlink()
    assert (cfg / "PCSX2" / "bios").resolve() == (bios / "ps2").resolve()
    link_pcsx2_bios(bios / "ps2", cfg)       # idempotent


def test_main_dry_run_prints_json_and_errors_return_1(tmp_path, cores, bios, capsys, monkeypatch):
    monkeypatch.setenv("ARCADIA_LIBRETRO_DIR", str(cores))
    monkeypatch.setenv("ARCADIA_BIOS_DIR", str(bios))
    r = rom(tmp_path, "a.nes")
    assert main(["--dry-run", str(r)]) == 0
    assert json.loads(capsys.readouterr().out)[-1] == str(r)
    assert main(["--dry-run", str(rom(tmp_path, "x.txt"))]) == 1
    assert "know how to open" in capsys.readouterr().err
