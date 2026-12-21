import json
from pathlib import Path
import pytest
from enrich.romlaunch import LaunchError, build_command, link_pcsx2_bios, main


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
    assert cmd == ["enrich-player", "--fullscreen", "--core", str(cores / "snes9x_libretro.so"), str(r)]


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
    monkeypatch.setenv("ENRICH_LIBRETRO_DIR", str(cores))
    monkeypatch.setenv("ENRICH_BIOS_DIR", str(bios))
    r = rom(tmp_path, "a.nes")
    assert main(["--dry-run", str(r)]) == 0
    assert json.loads(capsys.readouterr().out)[-1] == str(r)
    assert main(["--dry-run", str(rom(tmp_path, "x.txt"))]) == 1
    assert "know how to open" in capsys.readouterr().err


def test_game_boy_family_uses_gambatte_and_gba_uses_mgba(tmp_path, cores, bios):
    for n in ("gambatte_libretro.so", "mgba_libretro.so"):
        (cores / n).write_bytes(b"")
    gb = build_command(rom(tmp_path, "a.gb"), cores, bios)
    gbc = build_command(rom(tmp_path, "b.gbc"), cores, bios)
    gba = build_command(rom(tmp_path, "c.gba"), cores, bios)
    assert gb[3].endswith("gambatte_libretro.so") and gbc[3].endswith("gambatte_libretro.so")
    assert gba[3].endswith("mgba_libretro.so")


def test_psp_uses_standalone_ppsspp(tmp_path, cores, bios, monkeypatch):
    from enrich import romlaunch
    monkeypatch.setattr(romlaunch.shutil, "which", lambda n: "/usr/bin/ppsspp" if n == "ppsspp" else None)
    p = rom(tmp_path, "My Game.cso")
    assert build_command(p, cores, bios) == ["ppsspp", "--fullscreen", str(p)]


def test_psp_falls_back_to_ppssppsdl_name(tmp_path, cores, bios, monkeypatch):
    from enrich import romlaunch
    monkeypatch.setattr(romlaunch.shutil, "which", lambda n: None)
    assert build_command(rom(tmp_path, "x.cso"), cores, bios)[0] == "PPSSPPSDL"


def test_vita_launcher_file_runs_title_id(tmp_path, cores, bios):
    p = tmp_path / "Game.psvita"
    p.write_text("\nPCSE00005\n")
    assert build_command(p, cores, bios) == ["Vita3K", "--fullscreen", "-r", "PCSE00005"]


def test_vita_launcher_file_without_id_is_readable_error(tmp_path, cores, bios):
    p = tmp_path / "Game.psvita"
    p.write_text("not a title id\n")
    with pytest.raises(LaunchError, match="title ID"):
        build_command(p, cores, bios)


def test_vpk_opens_vita3k_installer(tmp_path, cores, bios):
    p = rom(tmp_path, "Game.vpk")
    assert build_command(p, cores, bios) == ["Vita3K", str(p)]
