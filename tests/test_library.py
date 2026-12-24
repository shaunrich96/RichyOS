import json
from pathlib import Path
from richy import library
from richy.library import Paths, build_categories, scan_apps, scan_roms, scan_steam, scan_windows


def _manifest(lib: Path, appid: int, name: str):
    apps = lib / "steamapps"
    apps.mkdir(parents=True, exist_ok=True)
    (apps / f"appmanifest_{appid}.acf").write_text(
        f'"AppState"\n{{\n\t"appid"\t\t"{appid}"\n\t"name"\t\t"{name}"\n}}\n')


def test_scan_steam_two_libraries_and_skips_tools(tmp_path):
    root = tmp_path / "Steam"
    second = tmp_path / "mnt" / "SteamLibrary"
    _manifest(root, 10, "Half-Life")
    _manifest(second, 20, "Hades")
    _manifest(root, 30, "Proton 9.0")
    _manifest(root, 40, "Steam Linux Runtime 3.0 (sniper)")
    (root / "steamapps" / "libraryfolders.vdf").write_text(
        '"libraryfolders"\n{\n"0"\n{\n"path"\t"%s"\n}\n"1"\n{\n"path"\t"%s"\n}\n}\n' % (root, second))
    items = scan_steam([root])
    assert [i["title"] for i in items] == ["Hades", "Half-Life"]
    assert items[0]["argv"] == ["steam", "steam://rungameid/20"]


def test_scan_steam_missing_dir_is_empty(tmp_path):
    assert scan_steam([tmp_path / "nope"]) == []


def test_scan_roms_names_with_spaces_and_unicode(tmp_path):
    (tmp_path / "snes").mkdir()
    rom = tmp_path / "snes" / "Pokémon Snap & Co (USA).sfc"
    rom.write_bytes(b"x")
    (tmp_path / "ps1").mkdir()
    (tmp_path / "ps1" / "Game.cue").write_text("x")
    (tmp_path / "ps1" / "Game.bin").write_bytes(b"x")     # track file, must not be listed
    (tmp_path / "snes" / "readme.txt").write_text("x")
    items = scan_roms(tmp_path)
    titles = [(i["title"], i["subtitle"]) for i in items]
    assert ("Pokémon Snap & Co", "Super Nintendo") in titles
    assert ("Game", "PlayStation") in titles
    assert len(items) == 2
    snes = [i for i in items if i["subtitle"] == "Super Nintendo"][0]
    assert snes["argv"] == ["richy-rom", str(rom)]


def test_scan_windows_roundtrip_and_bad_file(tmp_path):
    reg = tmp_path / "windows.json"
    assert scan_windows(reg) == []
    reg.write_text("{not json")
    assert scan_windows(reg) == []
    reg.write_text(json.dumps([{"name": "Cool Game", "exe": "/p/Cool Game/game.exe", "prefix": "cool"}]))
    (item,) = scan_windows(reg)
    assert item["title"] == "Cool Game"
    assert item["argv"] == ["richy-run", "--prefix", "cool", "/p/Cool Game/game.exe"]


def test_scan_apps_skips_hidden(tmp_path):
    (tmp_path / "a.desktop").write_text("[Desktop Entry]\nType=Application\nName=Alpha\nExec=alpha %U\nIcon=alpha\n")
    (tmp_path / "b.desktop").write_text("[Desktop Entry]\nType=Application\nName=Beta\nExec=beta\nNoDisplay=true\n")
    (tmp_path / "c.desktop").write_text("[Desktop Entry]\nType=Application\nName=Gamma\nExec=gamma\nHidden=true\n")
    items = scan_apps([tmp_path])
    assert [i["title"] for i in items] == ["Alpha"]
    assert items[0]["argv"] == ["gio", "launch", str(tmp_path / "a.desktop")]
    assert items[0]["icon"] == "alpha"


def test_build_categories_empty_home(tmp_path):
    env = Paths(home=tmp_path, steam_roots=[tmp_path / "s"], rom_root=tmp_path / "roms",
                windows_registry=tmp_path / "w.json", app_dirs=[tmp_path / "apps"])
    cats = build_categories(env)
    assert [c["id"] for c in cats] == ["games", "windows", "retro", "apps", "settings", "power"]
    assert [c["items"] for c in cats[:4]] == [[], [], [], []]
    assert cats[4]["items"] and cats[5]["items"]
    pick = [i for i in cats[4]["items"] if i["argv"] == ["richy-run", "--pick"]]
    assert pick


def _sfo(entries: dict) -> bytes:
    import struct
    keys, data, idx = b"", b"", []
    for k, v in entries.items():
        raw = v.encode() + b"\0"
        idx.append((len(keys), len(raw), len(data)))
        keys += k.encode() + b"\0"
        data += raw
    kt = 20 + 16 * len(entries)
    dt = kt + len(keys)
    out = b"\0PSF" + struct.pack("<IIII", 0x101, kt, dt, len(entries))
    for ko, ln, do in idx:
        out += struct.pack("<HHIII", ko, 0x204, ln, ln, do)
    return out + keys + data


def test_scan_vita_reads_installed_titles(tmp_path):
    from richy.library import scan_vita
    app = tmp_path / "ux0/app/PCSE00005/sce_sys"
    app.mkdir(parents=True)
    (app / "param.sfo").write_bytes(_sfo({"TITLE_ID": "PCSE00005", "TITLE": "Street Fighter X Tekken"}))
    bare = tmp_path / "ux0/app/PCSA00001"
    bare.mkdir()
    items = scan_vita(tmp_path)
    by_id = {i["id"]: i for i in items}
    assert by_id["vita:PCSE00005"]["title"] == "Street Fighter X Tekken"
    assert by_id["vita:PCSE00005"]["argv"] == ["Vita3K", "--fullscreen", "-r", "PCSE00005"]
    assert by_id["vita:PCSA00001"]["title"] == "PCSA00001"


def test_scan_vita_missing_root_is_empty(tmp_path):
    from richy.library import scan_vita
    assert scan_vita(None) == [] and scan_vita(tmp_path / "nope") == []


def test_scan_roms_lists_gamecube_wii_and_xbox_games(tmp_path):
    for folder, name in (("gamecube", "Wind Waker.gcm"), ("wii", "Mario Galaxy (USA).wbfs"), ("xbox", "Halo.xiso")):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / name).write_bytes(b"x")
    items = {i["title"]: i for i in scan_roms(tmp_path)}
    assert items["Wind Waker"]["subtitle"] == "Nintendo GameCube"
    assert items["Mario Galaxy"]["subtitle"] == "Nintendo Wii"
    assert items["Halo"]["subtitle"] == "Xbox"
    assert items["Halo"]["argv"] == ["richy-rom", str(tmp_path / "xbox" / "Halo.xiso")]


def test_default_app_dirs_include_system_and_user_flatpak_exports():
    from richy.library import Paths
    dirs = {str(d) for d in Paths.default().app_dirs}
    assert "/var/lib/flatpak/exports/share/applications" in dirs
    assert any(d.endswith(".local/share/flatpak/exports/share/applications") for d in dirs)


def test_nds_roms_are_listed_and_get_their_own_folder(tmp_path):
    from richy.library import Paths
    (tmp_path / "ds").mkdir()
    (tmp_path / "ds" / "Pokémon Black (USA).nds").write_bytes(b"x")
    items = scan_roms(tmp_path)
    assert [(i["title"], i["subtitle"]) for i in items] == [("Pokémon Black", "Nintendo DS")]
    env = Paths(home=tmp_path, rom_root=tmp_path / "ROMs")
    env.ensure_dirs()
    assert (tmp_path / "ROMs" / "nds").is_dir()
