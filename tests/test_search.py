import json

import pytest

from richy.search import engine
from richy.search.engine import Index, Recents, calc, fuzzy_score, scan_files


def item(id_, title, sub="", argv=("true",), icon=""):
    return {"id": id_, "title": title, "subtitle": sub, "icon": icon, "argv": list(argv)}


# ---- fuzzy scoring ------------------------------------------------------------------------------
def test_no_match_scores_zero_and_empty_query_scores_zero():
    assert fuzzy_score("zzz", "Firefox") == 0
    assert fuzzy_score("", "Firefox") == 0


def test_exact_beats_prefix_beats_word_start_beats_substring_beats_subsequence():
    s = [fuzzy_score("fire", t) for t in ("Fire", "Firefox", "Mozilla Firefox", "Campfire Tales", "F i r e x")]
    assert s == sorted(s, reverse=True) and len(set(s)) == 5 and s[-1] > 0


def test_matching_is_case_insensitive_and_ignores_accents():
    assert fuzzy_score("POKEMON", "Pokémon Emerald") > 0


def test_subsequence_needs_letters_in_order():
    assert fuzzy_score("ffx", "Firefox") > 0
    assert fuzzy_score("xff", "Firefox") == 0


# ---- the index ----------------------------------------------------------------------------------
def build():
    return Index([
        item("steam:1", "Hades", "Steam"),
        item("app:org.mozilla.firefox.desktop", "Firefox", "Web Browser"),
        item("app:vlc.desktop", "VLC media player", "Play movies"),
        item("rom:/r/Pokemon Emerald.gba", "Pokémon Emerald", "Game Boy Advance"),
        item("rom:/r/Hades Rising.sfc", "Hades Rising", "Super Nintendo"),
        item("set:roms", "Open ROM Folder", "/home/x/Games/ROMs"),
        item("pwr:off", "Shut Down"),
    ])


def test_results_carry_a_kind_taken_from_the_item_id():
    kinds = {r["title"]: r["kind"] for r in build().search("", limit=50)}
    assert kinds["Hades"] == "game" and kinds["Firefox"] == "app" and kinds["Pokémon Emerald"] == "game"
    assert kinds["Open ROM Folder"] == "setting" and kinds["Shut Down"] == "power"


def test_title_match_outranks_subtitle_match():
    idx = Index([item("steam:1", "Hades", "Steam"), item("app:s.desktop", "Steam Link", "Stream games")])
    out = idx.search("steam")
    assert out[0]["title"] == "Steam Link"             # the title says Steam, the other one only its subtitle
    assert any(r["title"] == "Hades" for r in out)      # ...but that one is still found


def test_games_rank_above_apps_on_equal_scores():
    idx = Index([item("app:a.desktop", "Hades Launcher"), item("steam:1", "Hades Launcher")])
    assert [r["kind"] for r in idx.search("hades launcher") if r["kind"] != "web"] == ["game", "app"]


def test_limit_and_stable_order():
    idx = Index([item(f"app:{i}.desktop", f"App {i:02d}") for i in range(30)])
    out = idx.search("app", limit=5)
    assert [r["title"] for r in out[:5]] == [f"App {i:02d}" for i in range(5)]


def test_results_are_launchable_argv_lists():
    r = build().search("firefox")[0]
    assert isinstance(r["argv"], list) and r["title"] == "Firefox"


def test_web_search_is_always_the_last_resort_row_and_url_encodes():
    out = build().search("cats & dogs")
    assert out[-1]["kind"] == "web"
    assert out[-1]["argv"] == ["xdg-open", "https://duckduckgo.com/?q=cats%20%26%20dogs"]


def test_no_web_row_for_empty_query():
    assert all(r["kind"] != "web" for r in build().search(""))


def test_empty_query_shows_recents_first_then_everything_a_pad_can_browse():
    idx = build()
    idx.recents = Recents(None)
    idx.recents.items = [item("app:vlc.desktop", "VLC media player", "Play movies")]
    out = idx.search("")
    assert out[0]["title"] == "VLC media player" and out[0]["kind"] == "app"
    assert len(out) > 3


# ---- calculator ---------------------------------------------------------------------------------
@pytest.mark.parametrize("q,want", [("2+2", "4"), ("(3*4)/5", "2.4"), ("2**10", "1024"), ("sqrt(16)", "4"),
                                    ("10 % 3", "1"), ("1/3", "0.333333333333"), ("-5 + 2", "-3"),
                                    ("pi*2", "6.28318530718")])
def test_calc_evaluates_arithmetic(q, want):
    assert calc(q) == want


@pytest.mark.parametrize("q", ["abc", "__import__('os').system('id')", "open('/etc/passwd')", "1/0",
                               "9**9**9", "2 +", "", "x=1", "[1,2]", "(lambda: 1)()", "'a'*9"])
def test_calc_refuses_everything_that_is_not_plain_maths(q):
    assert calc(q) is None


def test_calc_result_comes_first_and_copies_to_the_clipboard():
    out = build().search("12*12")
    assert out[0]["kind"] == "calc" and out[0]["title"] == "144"
    assert out[0]["argv"] == ["wl-copy", "144"]


def test_a_plain_number_is_not_a_calculation():
    assert all(r["kind"] != "calc" for r in build().search("2048"))


# ---- files --------------------------------------------------------------------------------------
def test_scan_files_lists_visible_files_with_open_commands(tmp_path):
    (tmp_path / "Docs").mkdir()
    (tmp_path / "Docs" / "Resume 2026.pdf").write_text("x")
    (tmp_path / "Docs" / ".hidden").write_text("x")
    (tmp_path / ".cache").mkdir()
    (tmp_path / ".cache" / "junk.txt").write_text("x")
    items = scan_files([tmp_path])
    assert [i["title"] for i in items] == ["Resume 2026.pdf"]
    assert items[0]["argv"] == ["xdg-open", str(tmp_path / "Docs" / "Resume 2026.pdf")]
    assert items[0]["id"].startswith("file:") and items[0]["subtitle"] == str(tmp_path / "Docs")


def test_scan_files_respects_depth_and_count_limits(tmp_path):
    deep = tmp_path
    for n in range(6):
        deep = deep / f"d{n}"
    deep.mkdir(parents=True)
    (deep / "too-deep.txt").write_text("x")
    for i in range(10):
        (tmp_path / f"f{i}.txt").write_text("x")
    names = {i["title"] for i in scan_files([tmp_path], max_depth=3, limit=4)}
    assert "too-deep.txt" not in names and len(names) == 4


def test_scan_files_survives_missing_roots_and_unreadable_dirs(tmp_path):
    assert scan_files([tmp_path / "nope"]) == []


def test_files_are_found_by_name_but_rank_below_apps_and_games():
    idx = Index([item("file:/h/Hades notes.txt", "Hades notes.txt", "/h"), item("steam:1", "Hades")])
    assert [r["kind"] for r in idx.search("hades")][:2] == ["game", "file"]


# ---- recents ------------------------------------------------------------------------------------
def test_recents_remember_launches_most_recent_first_without_duplicates(tmp_path):
    path = tmp_path / "recent.json"
    r = Recents(path, keep=3)
    for n in ("A", "B", "A", "C", "D"):
        r.add(item(f"app:{n}", n))
    assert [i["title"] for i in r.items] == ["D", "C", "A"]
    assert [i["title"] for i in Recents(path, keep=3).items] == ["D", "C", "A"]      # persisted


def test_recents_ignore_calculator_web_and_a_corrupt_file(tmp_path):
    path = tmp_path / "recent.json"
    path.write_text("{not json")
    r = Recents(path)
    assert r.items == []
    r.add({"id": "calc", "title": "4", "argv": ["wl-copy", "4"], "kind": "calc"})
    r.add({"id": "web", "title": "x", "argv": ["xdg-open", "u"], "kind": "web"})
    assert r.items == []


def test_recent_launches_rank_higher_for_the_same_text():
    idx = Index([item("app:a.desktop", "Terminal One"), item("app:b.desktop", "Terminal Two")])
    idx.recents = Recents(None)
    idx.recents.items = [item("app:b.desktop", "Terminal Two")]
    assert idx.search("terminal")[0]["title"] == "Terminal Two"


# ---- building from the real library -------------------------------------------------------------
def test_build_index_covers_games_apps_roms_settings_and_files(tmp_path):
    from richy import library
    rom_root = tmp_path / "ROMs"
    (rom_root / "gba").mkdir(parents=True)
    (rom_root / "gba" / "Sample Game.gba").write_bytes(b"\0" * 64)
    apps = tmp_path / "apps"
    apps.mkdir()
    (apps / "term.desktop").write_text("[Desktop Entry]\nType=Application\nName=Terminal\nExec=term\n")
    docs = tmp_path / "Documents"
    docs.mkdir()
    (docs / "taxes.ods").write_text("x")
    env = library.Paths(home=tmp_path, steam_roots=[], rom_root=rom_root,
                        windows_registry=tmp_path / "w.json", app_dirs=[apps], vita_root=None)
    idx = engine.build_index(env, file_roots=[docs], recents_path=tmp_path / "r.json")
    found = {r["title"]: r["kind"] for r in idx.search("", limit=500)}
    assert found["Terminal"] == "app" and found["Sample Game"] == "game"
    assert {r["title"] for r in idx.search("taxes")} >= {"taxes.ods"}
    assert any(r["kind"] == "power" for r in idx.search("shut"))


def test_a_launched_game_is_listed_once_in_search_not_again_from_the_recent_row(tmp_path):
    from richy import library
    rom_root = tmp_path / "ROMs"
    (rom_root / "snes").mkdir(parents=True)
    (rom_root / "snes" / "Zelda Quest.sfc").write_bytes(b"x")
    env = library.Paths(home=tmp_path, steam_roots=[], rom_root=rom_root, windows_registry=tmp_path / "w.json", app_dirs=[],
                        vita_root=None, recent_file=tmp_path / "state" / "recent.json")
    argv = ["richy-rom", str(rom_root / "snes" / "Zelda Quest.sfc")]
    assert library.remember_launch(env, library.build_categories(env), argv)
    assert library.build_categories(env)[0]["id"] == "recent"
    idx = engine.build_index(env, file_roots=[], recents_path=tmp_path / "r.json")
    assert [r["title"] for r in idx.search("zelda") if r["kind"] == "game"] == ["Zelda Quest"]
    assert [r["title"] for r in idx.search("", limit=500)].count("Zelda Quest") == 1


def _rom_env(tmp_path):
    from richy import library
    rom_root = tmp_path / "ROMs"
    (rom_root / "snes").mkdir(parents=True)
    (rom_root / "snes" / "Zelda Quest.sfc").write_bytes(b"x")
    return library.Paths(home=tmp_path, steam_roots=[], rom_root=rom_root, windows_registry=tmp_path / "w.json",
                         app_dirs=[], vita_root=None, recent_file=tmp_path / "state" / "recent.json")


def test_a_game_started_from_search_shows_up_in_the_recent_row(tmp_path, monkeypatch):
    from richy import library
    from richy.search import app as search_app
    env = _rom_env(tmp_path)
    monkeypatch.setattr(library.Paths, "default", classmethod(lambda cls: env))
    monkeypatch.setattr(search_app.subprocess, "Popen", lambda argv, **kw: None)
    host = search_app.Host(index=engine.build_index(env, file_roots=[], recents_path=tmp_path / "r.json"))
    host.query("zelda")
    host.activate(0)
    assert library.build_categories(env)[0]["id"] == "recent"
    assert [i["title"] for i in library.build_categories(env)[0]["items"]] == ["Zelda Quest"]


def test_a_program_that_fails_to_start_from_search_is_not_remembered(tmp_path, monkeypatch):
    from richy import library
    from richy.search import app as search_app
    env = _rom_env(tmp_path)
    monkeypatch.setattr(library.Paths, "default", classmethod(lambda cls: env))

    def fail(argv, **kw):
        raise OSError("no such program")
    monkeypatch.setattr(search_app.subprocess, "Popen", fail)
    host = search_app.Host(index=engine.build_index(env, file_roots=[], recents_path=tmp_path / "r.json"))
    host.query("zelda")
    host.activate(0)
    assert library.build_categories(env)[0]["id"] != "recent"
