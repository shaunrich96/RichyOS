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


def test_a_system_app_the_user_has_hidden_stays_hidden(tmp_path):
    user, system = tmp_path / "user", tmp_path / "system"
    for d, extra in ((user, "NoDisplay=true\n"), (system, "")):
        d.mkdir()
        (d / "a.desktop").write_text("[Desktop Entry]\nType=Application\nName=Alpha\nExec=alpha\n" + extra)
    assert scan_apps([user, system]) == []
    assert [i["title"] for i in scan_apps([system])] == ["Alpha"]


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
    assert by_id["vita:PCSE00005"]["argv"] == ["vita3k", "--fullscreen", "-r", "PCSE00005"]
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


# ---- cover art from the scraper's cache --------------------------------------------------------------------------

_SCRAPER_SCHEMA = ("CREATE TABLE metadata (rom_path TEXT PRIMARY KEY, rom_hash TEXT, metadata_json TEXT, provider TEXT, "
                   "source_id TEXT, matched_by TEXT, confidence REAL, fetched_at TEXT, updated_at TEXT)")


def scraper_db(path, rows):
    """A cache with the same table the richy-metadata scraper creates; rows are (rom_path, metadata_json)."""
    import sqlite3
    con = sqlite3.connect(path)
    con.execute(_SCRAPER_SCHEMA)
    for rom, js in rows:
        con.execute("INSERT INTO metadata (rom_path, metadata_json) VALUES (?, ?)", (str(rom), js))
    con.commit()
    con.close()


def test_cover_for_returns_the_cover_the_scraper_saved(tmp_path):
    cover = tmp_path / "123_cover.png"
    cover.write_bytes(b"png")
    rom = tmp_path / "ROMs" / "snes" / "Zelda.sfc"
    db = tmp_path / "metadata.db"
    scraper_db(db, [(rom, json.dumps({"name": "Zelda", "local_cover": str(cover)}))])
    assert library.cover_for(db, rom) == str(cover)
    assert library.cover_for(db, tmp_path / "other.sfc") == ""


def test_cover_for_is_empty_for_every_kind_of_bad_cache(tmp_path):
    rom = tmp_path / "Game.nes"
    gone = tmp_path / "gone.png"
    folder = tmp_path / "a_folder"
    folder.mkdir()
    cases = {
        "no file": None,
        "not sqlite": b"this is not a database",
        "cover file missing": json.dumps({"local_cover": str(gone)}),
        "cover is a folder": json.dumps({"local_cover": str(folder)}),
        "cover is a device": json.dumps({"local_cover": "/dev/null"}),
        "cover empty": json.dumps({"local_cover": ""}),
        "cover is a number": json.dumps({"local_cover": 5}),
        "no local_cover": json.dumps({"name": "x"}),
        "json is a list": json.dumps(["a"]),
        "json is null": "null",
        "json is broken": "{not json",
        "json is empty": "",
    }
    for label, content in cases.items():
        db = tmp_path / f"{abs(hash(label))}.db"
        if isinstance(content, bytes):
            db.write_bytes(content)
        elif isinstance(content, str):
            scraper_db(db, [(rom, content)])
        assert library.cover_for(db, rom) == "", label


def test_cover_for_never_creates_or_changes_the_cache(tmp_path):
    rom = tmp_path / "Game.nes"
    missing = tmp_path / "metadata.db"
    assert library.cover_for(missing, rom) == ""
    assert not missing.exists() and list(tmp_path.iterdir()) == []
    cover = tmp_path / "c.png"
    cover.write_bytes(b"png")
    db = tmp_path / "real.db"
    scraper_db(db, [(rom, json.dumps({"local_cover": str(cover)}))])
    before = (db.read_bytes(), db.stat().st_mtime_ns)
    assert library.cover_for(db, rom) == str(cover)
    assert (db.read_bytes(), db.stat().st_mtime_ns) == before
    assert sorted(p.name for p in tmp_path.iterdir()) == ["c.png", "real.db"]


def test_cover_for_does_not_hang_when_the_scraper_has_the_cache_locked(tmp_path):
    import sqlite3, time
    rom = tmp_path / "Game.nes"
    db = tmp_path / "metadata.db"
    scraper_db(db, [(rom, json.dumps({"local_cover": str(tmp_path)}))])
    writer = sqlite3.connect(db, isolation_level=None)
    writer.execute("BEGIN EXCLUSIVE")
    try:
        t0 = time.monotonic()
        assert library.cover_for(db, rom) == ""
        assert time.monotonic() - t0 < 3
    finally:
        writer.execute("ROLLBACK")
        writer.close()


def test_scan_roms_uses_the_scraped_cover_as_the_tile_picture(tmp_path):
    (tmp_path / "snes").mkdir()
    with_art = tmp_path / "snes" / "Zelda.sfc"
    without = tmp_path / "snes" / "Mario.sfc"
    with_art.write_bytes(b"x")
    without.write_bytes(b"x")
    cover = tmp_path / "zelda.png"
    cover.write_bytes(b"png")
    db = tmp_path / "metadata.db"
    scraper_db(db, [(with_art, json.dumps({"local_cover": str(cover)}))])
    icons = {i["title"]: i["icon"] for i in scan_roms(tmp_path, db)}
    assert icons == {"Zelda": str(cover), "Mario": ""}
    assert {i["title"]: i["icon"] for i in scan_roms(tmp_path)} == {"Zelda": "", "Mario": ""}


def test_build_categories_hands_the_scraper_cache_to_the_retro_row(tmp_path):
    rom_root = tmp_path / "ROMs"
    (rom_root / "nes").mkdir(parents=True)
    rom = rom_root / "nes" / "Contra.nes"
    rom.write_bytes(b"x")
    cover = tmp_path / "contra.png"
    cover.write_bytes(b"png")
    db = tmp_path / "metadata.db"
    scraper_db(db, [(rom, json.dumps({"local_cover": str(cover)}))])
    env = Paths(home=tmp_path, rom_root=rom_root, metadata_db=db, app_dirs=[], steam_roots=[],
                windows_registry=tmp_path / "w.json", vita_root=tmp_path / "vita")
    retro = next(c for c in build_categories(env) if c["id"] == "retro")
    assert [i["icon"] for i in retro["items"]] == [str(cover)]
    assert Paths.default().metadata_db.name == "metadata.db"
    assert str(Paths.default().metadata_db).endswith(".local/share/richyos/metadata.db")


# ---- the Recent row ----------------------------------------------------------------------------------------------

def recent_env(tmp_path, names=("Alpha", "Beta", "Gamma")):
    rom_root = tmp_path / "ROMs"
    (rom_root / "nes").mkdir(parents=True, exist_ok=True)
    for n in names:
        (rom_root / "nes" / f"{n}.nes").write_bytes(b"x")
    return Paths(home=tmp_path, rom_root=rom_root, app_dirs=[], steam_roots=[], windows_registry=tmp_path / "w.json",
                 vita_root=tmp_path / "vita", recent_file=tmp_path / "state" / "recent.json")


def rom_argv(env, name):
    return ["richy-rom", str(env.rom_root / "nes" / f"{name}.nes")]


def recent_titles(env):
    cats = build_categories(env)
    rec = [c for c in cats if c["id"] == "recent"]
    return [i["title"] for i in rec[0]["items"]] if rec else None


def test_recent_row_is_absent_until_something_is_launched(tmp_path):
    env = recent_env(tmp_path)
    assert recent_titles(env) is None
    assert [c["id"] for c in build_categories(env)][0] == "games"


def test_launching_puts_the_game_first_in_a_recent_row_without_repeats(tmp_path):
    env = recent_env(tmp_path)
    for name in ("Alpha", "Beta", "Alpha"):
        assert library.remember_launch(env, build_categories(env), rom_argv(env, name)) is True
    cats = build_categories(env)
    assert cats[0]["id"] == "recent" and cats[0]["title"] == "Recent" and cats[0]["icon"] == "recent"
    assert recent_titles(env) == ["Alpha", "Beta"]
    first = cats[0]["items"][0]
    assert first["argv"] == rom_argv(env, "Alpha") and first["subtitle"] == "Nintendo Entertainment System"
    original = next(i for c in cats if c["id"] == "retro" for i in c["items"] if i["title"] == "Alpha")
    assert first == original and first is not original      # a copy, so later edits to one row never touch the other


def test_recent_keeps_the_newest_twelve(tmp_path):
    names = [f"Game{i:02d}" for i in range(14)]
    env = recent_env(tmp_path, names)
    for n in names:
        library.remember_launch(env, build_categories(env), rom_argv(env, n))
    assert recent_titles(env) == [f"Game{i:02d}" for i in range(13, 1, -1)]


def test_settings_power_and_unknown_programs_are_never_remembered(tmp_path):
    env = recent_env(tmp_path)
    cats = build_categories(env)
    for cid in ("settings", "power"):
        argv = next(c for c in cats if c["id"] == cid)["items"][0]["argv"]
        assert library.remember_launch(env, cats, argv) is False
    assert library.remember_launch(env, cats, ["not-in-the-menu"]) is False
    assert not env.recent_file.exists() and recent_titles(env) is None


def test_launching_from_the_recent_row_moves_the_original_to_the_top(tmp_path):
    env = recent_env(tmp_path)
    for name in ("Alpha", "Beta"):
        library.remember_launch(env, build_categories(env), rom_argv(env, name))
    library.remember_launch(env, build_categories(env), build_categories(env)[0]["items"][1]["argv"])   # Alpha, row 2
    assert recent_titles(env) == ["Alpha", "Beta"]


def test_games_that_disappeared_are_not_shown_but_come_back_with_their_file(tmp_path):
    env = recent_env(tmp_path)
    for name in ("Alpha", "Beta"):
        library.remember_launch(env, build_categories(env), rom_argv(env, name))
    (env.rom_root / "nes" / "Beta.nes").unlink()
    assert recent_titles(env) == ["Alpha"]
    (env.rom_root / "nes" / "Beta.nes").write_bytes(b"x")
    assert recent_titles(env) == ["Beta", "Alpha"]


def test_a_bad_history_file_never_breaks_the_menu_or_launching(tmp_path):
    env = recent_env(tmp_path)
    env.recent_file.parent.mkdir(parents=True)
    for junk in ("", "{not json", "[]", '{"recent": 5}', '{"recent": [1, null, {"a": 1}]}', "\x00\x01"):
        env.recent_file.write_text(junk)
        assert recent_titles(env) is None
        assert library.remember_launch(env, build_categories(env), rom_argv(env, "Alpha")) is True
        assert recent_titles(env) == ["Alpha"]


def test_an_unwritable_history_location_is_not_an_error(tmp_path):
    env = recent_env(tmp_path)
    blocker = tmp_path / "state"
    blocker.write_text("a file where the folder should be")
    assert library.remember_launch(env, build_categories(env), rom_argv(env, "Alpha")) is False
    env.recent_file = None
    assert library.remember_launch(env, build_categories(env), rom_argv(env, "Alpha")) is False
    assert recent_titles(env) is None
    assert Paths.default().recent_file.name == "recent.json"
    assert str(Paths.default().recent_file).endswith(".local/share/richy/recent.json")


def test_remembering_leaves_no_temp_files_behind(tmp_path):
    env = recent_env(tmp_path)
    library.remember_launch(env, build_categories(env), rom_argv(env, "Alpha"))
    assert [p.name for p in env.recent_file.parent.iterdir()] == ["recent.json"]


def test_a_vita_game_is_listed_once_when_it_is_both_installed_and_has_a_launcher_file(tmp_path):
    env = recent_env(tmp_path)
    (env.rom_root / "vita").mkdir()
    (env.rom_root / "vita" / "Game.psvita").write_text("PCSE00005\n")
    (env.rom_root / "vita" / "Other.psvita").write_text("PCSE00099\n")
    (env.vita_root / "ux0/app/PCSE00005").mkdir(parents=True)
    (env.vita_root / "ux0/app/PCSG00001").mkdir(parents=True)
    retro = next(c for c in build_categories(env) if c["id"] == "retro")["items"]
    vita = [i for i in retro if i["subtitle"] == "PlayStation Vita"]
    ids = sorted(i["id"] for i in vita)
    assert ids == sorted([f"rom:{env.rom_root}/vita/Other.psvita", "vita:PCSE00005", "vita:PCSG00001"]), ids


def test_a_moved_rom_keeps_its_cover_when_the_old_path_is_gone_and_the_name_is_unambiguous(tmp_path):
    (tmp_path / "snes/RPGs").mkdir(parents=True)
    moved = tmp_path / "snes/RPGs/Zelda.sfc"
    moved.write_bytes(b"x")
    other = tmp_path / "snes/Mario.sfc"
    other.write_bytes(b"x")
    cover = tmp_path / "zelda.png"
    cover.write_bytes(b"png")
    old = tmp_path / "snes/Zelda.sfc"                      # where the scraper found it; it no longer exists there
    db = tmp_path / "metadata.db"
    scraper_db(db, [(old, json.dumps({"local_cover": str(cover)}))])
    assert {i["title"]: i["icon"] for i in scan_roms(tmp_path, db)} == {"Zelda": str(cover), "Mario": ""}


def test_two_dead_rows_with_one_name_and_different_covers_are_not_guessed_between(tmp_path):
    (tmp_path / "snes/new").mkdir(parents=True)
    (tmp_path / "snes/new/Zelda.sfc").write_bytes(b"x")
    a, b = tmp_path / "a.png", tmp_path / "b.png"
    a.write_bytes(b"1")
    b.write_bytes(b"2")
    db = tmp_path / "metadata.db"
    scraper_db(db, [(tmp_path / "snes/x/Zelda.sfc", json.dumps({"local_cover": str(a)})),
                    (tmp_path / "snes/y/Zelda.sfc", json.dumps({"local_cover": str(b)}))])
    assert [i["icon"] for i in scan_roms(tmp_path, db)] == [""]


def test_a_cover_row_for_a_rom_that_still_exists_is_never_lent_to_another_folder(tmp_path):
    (tmp_path / "snes/a").mkdir(parents=True)
    (tmp_path / "snes/b").mkdir(parents=True)
    first, second = tmp_path / "snes/a/Zelda.sfc", tmp_path / "snes/b/Zelda.sfc"
    first.write_bytes(b"x")
    second.write_bytes(b"y")
    cover = tmp_path / "z.png"
    cover.write_bytes(b"png")
    db = tmp_path / "metadata.db"
    scraper_db(db, [(first, json.dumps({"local_cover": str(cover)}))])
    icons = {str(i["argv"][1]): i["icon"] for i in scan_roms(tmp_path, db)}
    assert icons == {str(first): str(cover), str(second): ""}
