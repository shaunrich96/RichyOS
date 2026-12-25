import json
from pathlib import Path
import pytest
from richy.romlaunch import LaunchError, build_command, link_pcsx2_bios, main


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


def core_of(cmd):
    return cmd[cmd.index("--core") + 1]


def test_snes_command_keeps_path_as_one_arg(tmp_path, cores, bios):
    r = rom(tmp_path, "Pokémon Snap & Co (USA).sfc")
    cmd = build_command(r, cores, bios)
    assert cmd == ["richy-player", "--fullscreen", "--system", "snes", "--core", str(cores / "snes9x_libretro.so"), str(r)]


def test_ps1_prefers_hardware_core_then_falls_back(tmp_path, cores, bios):
    r = rom(tmp_path, "game.cue")
    assert core_of(build_command(r, cores, bios)).endswith("mednafen_psx_hw_libretro.so")
    (cores / "mednafen_psx_hw_libretro.so").unlink()
    assert core_of(build_command(r, cores, bios)).endswith("mednafen_psx_libretro.so")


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
    monkeypatch.setenv("RICHY_LIBRETRO_DIR", str(cores))
    monkeypatch.setenv("RICHY_BIOS_DIR", str(bios))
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
    assert core_of(gb).endswith("gambatte_libretro.so") and core_of(gbc).endswith("gambatte_libretro.so")
    assert core_of(gba).endswith("mgba_libretro.so")


def test_psp_uses_standalone_ppsspp(tmp_path, cores, bios, monkeypatch):
    from richy import romlaunch
    monkeypatch.setattr(romlaunch.shutil, "which", lambda n: "/usr/bin/ppsspp" if n == "ppsspp" else None)
    p = rom(tmp_path, "My Game.cso")
    assert build_command(p, cores, bios) == ["ppsspp", "--fullscreen", str(p)]


def test_psp_falls_back_to_ppssppsdl_name(tmp_path, cores, bios, monkeypatch):
    from richy import romlaunch
    monkeypatch.setattr(romlaunch.shutil, "which", lambda n: None)
    assert build_command(rom(tmp_path, "x.cso"), cores, bios)[0] == "PPSSPPSDL"


def test_vita_launcher_file_runs_title_id(tmp_path, cores, bios):
    p = tmp_path / "Game.psvita"
    p.write_text("\nPCSE00005\n")
    assert build_command(p, cores, bios) == ["vita3k", "--fullscreen", "-r", "PCSE00005"]


def test_vita_launcher_file_without_id_is_readable_error(tmp_path, cores, bios):
    p = tmp_path / "Game.psvita"
    p.write_text("not a title id\n")
    with pytest.raises(LaunchError, match="title ID"):
        build_command(p, cores, bios)


def test_vpk_opens_vita3k_installer(tmp_path, cores, bios):
    p = rom(tmp_path, "Game.vpk")
    assert build_command(p, cores, bios) == ["vita3k", str(p)]


# ---- GameCube / Wii (Dolphin) and Xbox (xemu) ----------------------------------------------------
def test_gamecube_and_wii_use_dolphin_batch_mode_fullscreen_without_any_bios(tmp_path, cores, bios):
    for name in ("g.gcm", "w.wbfs"):
        cmd = build_command(rom(tmp_path, name), cores, bios)
        assert cmd == ["dolphin-emu", "--batch", f"--exec={tmp_path / name}",
                       "--config=Dolphin.Display.Fullscreen=True", "--config=Dolphin.Interface.ConfirmStop=False"]


def make_xbox_bios(bios, mcpx="mcpx_1.0.bin", flash="Complex_4627.bin", hdd="xbox_hdd.qcow2"):
    d = bios / "xbox"
    d.mkdir(exist_ok=True)
    if mcpx:
        (d / mcpx).write_bytes(b"\0" * 512)
    if flash:
        (d / flash).write_bytes(b"\0" * 262144)
    if hdd:
        (d / hdd).write_bytes(b"QFI\xfb")
    return d


def test_find_xbox_firmware_by_size_and_name_ignores_eeprom(tmp_path):
    from richy.romlaunch import find_xbox_firmware
    d = make_xbox_bios(tmp_path)
    (d / "eeprom.bin").write_bytes(b"\0" * 256)
    fw = find_xbox_firmware(d)
    assert fw == {"bootrom_path": str(d / "mcpx_1.0.bin"), "flashrom_path": str(d / "Complex_4627.bin"),
                  "hdd_path": str(d / "xbox_hdd.qcow2")}


def test_find_xbox_firmware_reports_nothing_for_an_empty_or_missing_folder(tmp_path):
    from richy.romlaunch import find_xbox_firmware
    assert find_xbox_firmware(tmp_path / "nope") == {}
    (tmp_path / "xbox").mkdir()
    assert find_xbox_firmware(tmp_path / "xbox") == {}


def test_xbox_without_firmware_names_exactly_the_missing_pieces(tmp_path, cores, bios):
    make_xbox_bios(bios, mcpx=None, hdd=None)                     # only the flash BIOS is present
    with pytest.raises(LaunchError) as e:
        build_command(rom(tmp_path, "halo.xiso"), cores, bios)
    msg = str(e.value)
    assert "MCPX boot ROM" in msg and "hard disk image" in msg and "flash BIOS" not in msg
    assert str(bios / "xbox") in msg


def test_xbox_with_no_firmware_folder_at_all_lists_all_three(tmp_path, cores, bios):
    with pytest.raises(LaunchError) as e:
        build_command(rom(tmp_path, "halo.xiso"), cores, bios)
    assert all(w in str(e.value) for w in ("MCPX boot ROM", "flash BIOS", "hard disk image"))


def test_xbox_with_firmware_uses_native_xemu_when_installed(tmp_path, cores, bios, monkeypatch):
    make_xbox_bios(bios)
    monkeypatch.setattr("shutil.which", lambda n: "/usr/bin/xemu" if n == "xemu" else None)
    r = rom(tmp_path, "halo.xiso")
    assert build_command(r, cores, bios) == ["xemu", "-full-screen", "-dvd_path", str(r)]


def test_xbox_falls_back_to_the_flatpak_build(tmp_path, cores, bios, monkeypatch):
    make_xbox_bios(bios)
    monkeypatch.setattr("shutil.which", lambda n: None)
    r = rom(tmp_path, "halo.xiso")
    assert build_command(r, cores, bios) == ["flatpak", "run", "app.xemu.xemu", "-full-screen", "-dvd_path", str(r)]


def test_ensure_xemu_config_creates_and_updates_the_files_section(tmp_path):
    from richy.romlaunch import ensure_xemu_config
    fw = {"bootrom_path": "/b/mcpx.bin", "flashrom_path": "/b/flash.bin", "hdd_path": "/b/hdd.qcow2"}
    toml = tmp_path / "data" / "xemu.toml"
    ensure_xemu_config(toml, fw)
    import tomllib
    assert tomllib.loads(toml.read_text())["sys"]["files"] == fw
    toml.write_text("[display]\nrenderer = 'VULKAN'\n\n[sys.files]\nhdd_path = '/old.qcow2'\nkeep = 'me'\n\n[audio]\nvolume = 1\n")
    ensure_xemu_config(toml, fw)
    ensure_xemu_config(toml, fw)                                           # idempotent
    data = tomllib.loads(toml.read_text())
    assert data["sys"]["files"] == {**fw, "keep": "me"}
    assert data["display"]["renderer"] == "VULKAN" and data["audio"]["volume"] == 1


def test_main_prepares_xemu_config_before_exec(tmp_path, cores, bios, monkeypatch):
    make_xbox_bios(bios)
    monkeypatch.setenv("RICHY_BIOS_DIR", str(bios))
    monkeypatch.setenv("RICHY_LIBRETRO_DIR", str(cores))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setattr("shutil.which", lambda n: "/usr/bin/xemu" if n == "xemu" else None)
    r = rom(tmp_path, "halo.xiso")
    assert main([str(r), "--dry-run"]) == 0
    assert (tmp_path / "home/.local/share/xemu/xemu/xemu.toml").exists()


def test_nintendo_ds_uses_standalone_melonds_fullscreen_with_the_rom_as_the_last_argument(tmp_path, cores, bios, monkeypatch):
    from richy import romlaunch
    p = rom(tmp_path, "-Weird name (Europe).nds")
    monkeypatch.setattr(romlaunch.shutil, "which", lambda n: "/usr/bin/melonDS" if n == "melonDS" else None)
    assert build_command(p, cores, bios) == ["melonDS", "-f", str(p)]
    monkeypatch.setattr(romlaunch.shutil, "which", lambda n: "/usr/bin/melonds" if n == "melonds" else None)
    assert build_command(p, cores, bios) == ["melonds", "-f", str(p)]
    monkeypatch.setattr(romlaunch.shutil, "which", lambda n: None)
    assert build_command(p, cores, bios) == ["melonDS", "-f", str(p)]
