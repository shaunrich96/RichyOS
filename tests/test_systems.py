from pathlib import Path
import pytest
from richy import systems
from richy.systems import SYSTEMS, detect_system, clean_title


@pytest.mark.parametrize("name,expected", [
    ("a.nes", "nes"), ("a.sfc", "snes"), ("a.smc", "snes"),
    ("a.gen", "genesis"), ("a.z64", "n64"), ("a.n64", "n64"), ("a.v64", "n64"),
    ("a.cue", "ps1"), ("a.pbp", "ps1"),
])
def test_detect_by_extension(tmp_path, name, expected):
    p = tmp_path / name
    p.write_bytes(b"x")
    assert detect_system(p) == expected


def test_markdown_and_music_playlists_are_not_games(tmp_path):
    (tmp_path / "README.md").write_text("# Notes\n" + "text " * 200)
    (tmp_path / "radio.m3u").write_text("#EXTM3U\nhttp://radio.example/stream\nsong.mp3\n")
    (tmp_path / "empty.m3u").write_text("")
    assert [detect_system(tmp_path / n) for n in ("README.md", "radio.m3u", "empty.m3u")] == [None] * 3


def test_mega_drive_dumps_and_disc_playlists_are_still_games(tmp_path):
    (tmp_path / "sonic.md").write_bytes(bytes(0x100) + b"SEGA MEGA DRIVE " + bytes(64))
    (tmp_path / "ff7.m3u").write_text("#EXTM3U\nFF7 (Disc 1).cue\nFF7 (Disc 2).chd\n")
    assert detect_system(tmp_path / "sonic.md") == "genesis" and detect_system(tmp_path / "ff7.m3u") == "ps1"
    folder = tmp_path / "genesis"                      # in a system's own folder the folder decides
    folder.mkdir()
    (folder / "odd.md").write_bytes(b"x")
    assert detect_system(folder / "odd.md") == "genesis"


def test_vita3k_is_called_by_the_name_that_is_installed(monkeypatch):
    for installed, want in (({"vita3k"}, "vita3k"), ({"Vita3K"}, "Vita3K"), (set(), "vita3k")):
        monkeypatch.setattr(systems.shutil, "which", lambda n: n if n in installed else None)
        assert systems.vita3k_bin() == want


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


@pytest.mark.parametrize("name,expected", [
    ("a.gb", "gb"), ("a.gbc", "gbc"), ("a.gba", "gba"), ("a.cso", "psp"),
    ("a.vpk", "vita"), ("a.psvita", "vita"),
])
def test_handheld_extensions(tmp_path, name, expected):
    p = tmp_path / name
    p.write_bytes(b"x")
    assert detect_system(p) == expected


def test_pbp_in_psp_folder_is_psp_but_default_stays_ps1(tmp_path):
    (tmp_path / "psp").mkdir()
    in_psp = tmp_path / "psp" / "eboot.pbp"
    in_psp.write_bytes(b"x")
    loose = tmp_path / "eboot.pbp"
    loose.write_bytes(b"x")
    assert detect_system(in_psp) == "psp"
    assert detect_system(loose) == "ps1"


def test_iso_with_psp_game_dir_is_psp(tmp_path, monkeypatch):
    p = tmp_path / "game.iso"
    p.write_bytes(b"x")
    monkeypatch.setattr(systems, "_has_psp_game", lambda path: True)
    assert detect_system(p) == "psp"


def test_new_systems_registered_with_cores():
    assert SYSTEMS["gb"].cores == ("gambatte_libretro.so",)
    assert SYSTEMS["gbc"].cores == ("gambatte_libretro.so",)
    assert SYSTEMS["gba"].cores == ("mgba_libretro.so",)
    assert SYSTEMS["psp"].cores == () and SYSTEMS["vita"].cores == ()


# ---- GameCube / Wii / Xbox ---------------------------------------------------------------------
GC_MAGIC = bytes.fromhex("C2339F3D")
WII_MAGIC = bytes.fromhex("5D1C9EA3")


def disc_header(kind):
    head = bytearray(0x40)
    head[0:6] = b"GALE01"
    if kind == "gamecube":
        head[0x1C:0x20] = GC_MAGIC
    elif kind == "wii":
        head[0x18:0x1C] = WII_MAGIC
    return bytes(head)


def put(path, data, at=0, size=None):
    with open(path, "wb") as f:
        f.truncate(size or (at + len(data)))
        f.seek(at)
        f.write(data)
    return path


@pytest.mark.parametrize("name,expected", [("a.gcm", "gamecube"), ("a.wbfs", "wii"), ("a.wad", "wii"),
                                           ("a.xiso", "xbox")])
def test_unambiguous_extensions(tmp_path, name, expected):
    p = tmp_path / name
    p.write_bytes(b"x")
    assert detect_system(p) == expected


def test_iso_with_gamecube_or_wii_header_magic(tmp_path):
    assert detect_system(put(tmp_path / "gc.iso", disc_header("gamecube"))) == "gamecube"
    assert detect_system(put(tmp_path / "wii.iso", disc_header("wii"))) == "wii"


def test_iso_with_xdvdfs_signature_is_xbox_at_either_known_offset(tmp_path):
    sig = b"MICROSOFT*XBOX*MEDIA"
    assert detect_system(put(tmp_path / "trimmed.iso", sig, at=0x10000)) == "xbox"
    assert detect_system(put(tmp_path / "redump.iso", sig, at=0x18310000)) == "xbox"


def test_dolphin_sniff_beats_the_ps2_size_fallback(tmp_path, monkeypatch):
    monkeypatch.setattr(systems, "_read_system_cnf", lambda path: None)
    big = put(tmp_path / "big.iso", disc_header("wii"), size=1200 * 1024 * 1024)
    assert detect_system(big) == "wii"


def test_compressed_dolphin_formats_are_read_through_their_wrappers(tmp_path):
    rvz = put(tmp_path / "w.rvz", b"RVZ\x01" + b"\0" * 0x54 + disc_header("wii"))
    wia = put(tmp_path / "g.wia", b"WIA\x01" + b"\0" * 0x54 + disc_header("gamecube"))
    ciso = put(tmp_path / "c.ciso", b"CISO", size=0x8000 + 0x40)
    put(ciso, disc_header("gamecube"), at=0x8000, size=0x8000 + 0x40)
    with open(ciso, "r+b") as f:
        f.write(b"CISO")
    assert detect_system(rvz) == "wii"
    assert detect_system(wia) == "gamecube"
    assert detect_system(ciso) == "gamecube"


def test_unreadable_compressed_formats_fall_back_to_folder_hint_then_a_default(tmp_path):
    d = tmp_path / "wii"
    d.mkdir()
    assert detect_system(put(d / "x.gcz", b"junk")) == "wii"
    assert detect_system(put(tmp_path / "y.gcz", b"junk")) == "gamecube"
    assert detect_system(put(tmp_path / "z.rvz", b"junk")) == "wii"


@pytest.mark.parametrize("folder,expected", [("GameCube", "gamecube"), ("gc", "gamecube"), ("ngc", "gamecube"),
                                             ("Wii", "wii"), ("xbox", "xbox"), ("Original Xbox", "xbox")])
def test_folder_names_pick_the_system(tmp_path, folder, expected):
    d = tmp_path / folder
    d.mkdir()
    assert detect_system(put(d / "game.chd", b"x")) == expected


def test_new_systems_use_standalone_emulators():
    for sid in ("gamecube", "wii", "xbox"):
        assert SYSTEMS[sid].cores == ()
    assert SYSTEMS["xbox"].name == "Xbox" and SYSTEMS["wii"].name == "Nintendo Wii"
    assert SYSTEMS["gamecube"].name == "Nintendo GameCube"


def test_the_xbox_360_is_not_pretended():
    assert "xbox360" not in SYSTEMS and detect_system(Path("game.xex")) is None


def test_nintendo_ds_is_detected_by_extension_even_in_another_systems_folder(tmp_path):
    p = tmp_path / "Mario Kart DS (USA).nds"
    p.write_bytes(b"x")
    assert detect_system(p) == "nds"
    assert SYSTEMS["nds"].name == "Nintendo DS" and SYSTEMS["nds"].cores == ()
    other = tmp_path / "psp"          # the extension wins over a folder named for another system
    other.mkdir()
    (other / "Game.nds").write_bytes(b"x")
    assert detect_system(other / "Game.nds") == "nds"
