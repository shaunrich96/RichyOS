"""File manager interface: rendering, keyboard/controller navigation, and file operations through the UI."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from richy.files import app as files
from richy.xmb.app import _settle

OUT = Path(os.environ.get("RICHY_RENDER_DIR", "/tmp/richy-render"))
CTRL, SHIFT, ALT = Qt.KeyboardModifier.ControlModifier, Qt.KeyboardModifier.ShiftModifier, Qt.KeyboardModifier.AltModifier


def key(ctx, k, mod=Qt.KeyboardModifier.NoModifier):
    QTest.keyClick(ctx.root, k, mod)
    _settle(100)


def typed(ctx, text):
    for ch in text:
        QTest.keyClick(ctx.root, ch)
    _settle(100)


def selection(ctx):
    return [int(i) for i in ctx.root.property("selection").toVariant()]


def names(ctx):
    return [e["name"] for e in ctx.host.entries]


@pytest.fixture
def ctx(tmp_path, monkeypatch):
    home = tmp_path / "home"
    for d in ("Documents", "Downloads", "Music", "Games/ROMs/snes"):
        (home / d).mkdir(parents=True)
    (home / "Documents/notes.txt").write_text("hello")
    (home / "Documents/Résumé 2026.pdf").write_text("pdf")
    (home / "Documents/Projects").mkdir()
    (home / "Documents/.hidden").write_text("h")
    (home / "Games/ROMs/snes/Pixel Quest.sfc").write_bytes(b"\0" * 2048)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_DATA_HOME", str(home / ".local/share"))
    c = files.create_app(home=home, start=home / "Documents", size=(1180, 720), dry_run=True)
    c.root.show()
    _settle(300)
    yield c
    c.close()


def test_opens_in_the_start_folder_with_places_and_folders_first(ctx):
    OUT.mkdir(exist_ok=True)
    assert ctx.host.path.endswith("Documents")
    assert names(ctx) == ["Projects", "notes.txt", "Résumé 2026.pdf"]
    labels = [p["label"] for p in ctx.host.places]
    assert labels[0] == "Home" and {"Documents", "Downloads", "Music", "ROMs", "Trash", "Computer"} <= set(labels)
    img = ctx.root.grabWindow()
    img.save(str(OUT / "files-browse.png"))
    assert img.pixelColor(8, 8).red() < 20 and img.pixelColor(8, 8).blue() < 40
    neon = sum(1 for x in range(0, 1180, 3) for y in range(0, 720, 3)
               if (c := img.pixelColor(x, y)).red() < 90 and c.green() > 170 and c.blue() > 200)
    assert neon > 40


def test_arrows_move_the_cursor_enter_opens_folders_and_backspace_goes_up(ctx):
    assert ctx.root.property("cur") == 0
    key(ctx, Qt.Key.Key_Down)
    assert ctx.root.property("cur") == 1
    key(ctx, Qt.Key.Key_Up)
    key(ctx, Qt.Key.Key_Up)
    assert ctx.root.property("cur") == 0
    key(ctx, Qt.Key.Key_Return)                                  # controller A on "Projects"
    assert ctx.host.path.endswith("Documents/Projects") and ctx.host.entries == []
    key(ctx, Qt.Key.Key_Backspace)
    assert ctx.host.path.endswith("Documents") and ctx.root.property("cur") == 0


def test_escape_is_back_one_level_and_alt_arrows_walk_the_history(ctx):
    key(ctx, Qt.Key.Key_Escape)                                  # controller B
    assert ctx.host.path.endswith("home")
    key(ctx, Qt.Key.Key_Left, ALT)
    assert ctx.host.path.endswith("Documents")
    key(ctx, Qt.Key.Key_Right, ALT)
    assert ctx.host.path.endswith("home")


def test_enter_on_a_file_hands_it_to_xdg_open(ctx):
    key(ctx, Qt.Key.Key_Down)
    key(ctx, Qt.Key.Key_Return)
    assert ctx.host.launched == [["xdg-open", str(Path(ctx.host.path) / "notes.txt")]]


def test_space_selects_ctrl_a_selects_all_escape_clears(ctx):
    key(ctx, Qt.Key.Key_Space)
    assert selection(ctx) == [0]
    key(ctx, Qt.Key.Key_A, CTRL)
    assert selection(ctx) == [0, 1, 2]
    ctx.root.grabWindow().save(str(OUT / "files-selected.png"))
    key(ctx, Qt.Key.Key_Escape)
    assert selection(ctx) == [] and ctx.host.path.endswith("Documents")


def test_new_folder_prompt_creates_the_folder(ctx):
    key(ctx, Qt.Key.Key_N, CTRL | SHIFT)
    assert ctx.root.property("promptKind") == "newfolder"
    ctx.root.grabWindow().save(str(OUT / "files-prompt.png"))
    typed(ctx, "Saves")
    key(ctx, Qt.Key.Key_Return)
    assert (Path(ctx.host.path) / "Saves").is_dir() and "Saves" in names(ctx)
    assert ctx.root.property("promptKind") == ""


def test_new_folder_with_a_bad_name_keeps_the_prompt_and_explains(ctx):
    key(ctx, Qt.Key.Key_N, CTRL | SHIFT)
    typed(ctx, "a/b")
    key(ctx, Qt.Key.Key_Return)
    assert ctx.root.property("promptKind") == "newfolder" and "/" in ctx.host.lastMessage
    key(ctx, Qt.Key.Key_Escape)
    assert ctx.root.property("promptKind") == ""


def test_f2_renames_with_the_current_name_prefilled(ctx):
    key(ctx, Qt.Key.Key_Down)                                    # notes.txt
    key(ctx, Qt.Key.Key_F2)
    assert ctx.root.property("promptKind") == "rename" and ctx.root.property("promptText") == "notes.txt"
    key(ctx, Qt.Key.Key_A, CTRL)
    typed(ctx, "todo.txt")
    key(ctx, Qt.Key.Key_Return)
    folder = Path(ctx.host.path)
    assert (folder / "todo.txt").read_text() == "hello" and not (folder / "notes.txt").exists()


def test_copy_and_paste_into_another_folder_then_cut_and_paste(ctx):
    home = Path(ctx.host.path).parent
    key(ctx, Qt.Key.Key_Down)                                    # notes.txt
    key(ctx, Qt.Key.Key_C, CTRL)
    assert ctx.host.clipMode == "copy" and ctx.host.clipCount == 1
    ctx.host.go(str(home / "Downloads"))
    key(ctx, Qt.Key.Key_V, CTRL)
    assert (home / "Downloads/notes.txt").read_text() == "hello" and (home / "Documents/notes.txt").exists()
    key(ctx, Qt.Key.Key_X, CTRL)                                 # the cursor is on the pasted copy
    ctx.host.go(str(home / "Music"))
    key(ctx, Qt.Key.Key_V, CTRL)
    assert (home / "Music/notes.txt").exists() and not (home / "Downloads/notes.txt").exists()
    assert ctx.host.clipCount == 0                               # a cut can only be pasted once


def test_delete_moves_to_the_trash_and_restore_brings_it_back(ctx):
    home = Path(ctx.host.path).parent
    key(ctx, Qt.Key.Key_Down)
    key(ctx, Qt.Key.Key_Delete)
    assert not (home / "Documents/notes.txt").exists() and "notes.txt" not in names(ctx)
    assert (home / ".local/share/Trash/files/notes.txt").exists()
    trash = next(p for p in ctx.host.places if p["label"] == "Trash")
    ctx.host.go(trash["path"])
    assert ctx.host.inTrash and names(ctx) == ["notes.txt"]
    ctx.root.grabWindow().save(str(OUT / "files-trash.png"))
    ctx.host.restoreSelected([0])
    assert (home / "Documents/notes.txt").read_text() == "hello" and names(ctx) == []


def test_empty_trash_asks_first(ctx):
    home = Path(ctx.host.path).parent
    key(ctx, Qt.Key.Key_Down)
    key(ctx, Qt.Key.Key_Delete)
    ctx.host.go(next(p["path"] for p in ctx.host.places if p["label"] == "Trash"))
    ctx.host.askEmptyTrash()
    assert ctx.root.property("promptKind") == "empty"
    key(ctx, Qt.Key.Key_Escape)
    assert (home / ".local/share/Trash/files/notes.txt").exists()
    ctx.host.askEmptyTrash()
    key(ctx, Qt.Key.Key_Return)
    assert not list((home / ".local/share/Trash/files").iterdir()) and names(ctx) == []


def test_ctrl_h_shows_hidden_files(ctx):
    assert ".hidden" not in names(ctx)
    key(ctx, Qt.Key.Key_H, CTRL)
    assert ".hidden" in names(ctx)
    key(ctx, Qt.Key.Key_H, CTRL)
    assert ".hidden" not in names(ctx)


def test_left_moves_to_the_places_and_enter_goes_there(ctx):
    key(ctx, Qt.Key.Key_Left)
    assert ctx.root.property("zone") == "places"
    labels = [p["label"] for p in ctx.host.places]
    key(ctx, Qt.Key.Key_Home)
    for _ in range(labels.index("Downloads")):
        key(ctx, Qt.Key.Key_Down)
    ctx.root.grabWindow().save(str(OUT / "files-places.png"))
    key(ctx, Qt.Key.Key_Return)
    assert ctx.host.path.endswith("Downloads") and ctx.root.property("zone") == "list"


def test_sorting_by_size_from_the_header(ctx):
    ctx.host.setSort("size")
    assert names(ctx)[0] == "Projects"                           # folders stay first
    ctx.host.setSort("size")                                     # the same column again reverses
    assert ctx.host.sortReverse is True


def test_the_selection_is_dropped_when_the_listing_is_reordered_so_delete_cannot_hit_another_file(ctx):
    # the selection is a set of row numbers: after a re-sort the same row numbers are different files
    key(ctx, Qt.Key.Key_Down)
    key(ctx, Qt.Key.Key_Space)
    assert len(selection(ctx)) == 1
    chosen = names(ctx)[selection(ctx)[0]]
    ctx.host.setSort("size")
    _settle(100)
    assert selection(ctx) == []
    ctx.host.setSort("name")
    key(ctx, Qt.Key.Key_Space)
    key(ctx, Qt.Key.Key_H, CTRL)                                  # hidden files appear: rows shift again
    _settle(100)
    assert selection(ctx) == [] and chosen in names(ctx)


def test_unreadable_or_missing_places_report_instead_of_navigating(ctx):
    here = ctx.host.path
    ctx.host.go(str(Path(here) / "nope"))
    assert ctx.host.path == here and "does not exist" in ctx.host.lastMessage


def test_typing_a_path_with_ctrl_l(ctx):
    key(ctx, Qt.Key.Key_L, CTRL)
    assert ctx.root.property("pathEditing") is True
    key(ctx, Qt.Key.Key_A, CTRL)
    typed(ctx, "~/Music")
    key(ctx, Qt.Key.Key_Return)
    assert ctx.host.path.endswith("home/Music") and ctx.root.property("pathEditing") is False


def test_start_arguments_accept_uris_and_plain_paths(tmp_path):
    d = tmp_path / "My Games"
    d.mkdir()
    assert files.start_location([f"file://{tmp_path}/My%20Games"], tmp_path) == d
    assert files.start_location([str(d)], tmp_path) == d
    (d / "game.sfc").write_text("rom")
    assert files.start_location([str(d / "game.sfc")], tmp_path) == d          # a file opens its folder
    assert files.start_location([str(tmp_path / "missing")], tmp_path) == Path.home()
    assert files.start_location([], tmp_path) == Path.home()


def test_empty_trash_tells_you_when_something_could_not_be_deleted(ctx, monkeypatch):
    key(ctx, Qt.Key.Key_Down)
    key(ctx, Qt.Key.Key_Delete)
    ctx.host.go(next(p["path"] for p in ctx.host.places if p["label"] == "Trash"))
    import shutil
    real = Path.unlink
    monkeypatch.setattr(Path, "unlink", lambda self, missing_ok=False: (_ for _ in ()).throw(PermissionError(1, "no", str(self)))
                        if self.name == "notes.txt" else real(self, missing_ok=missing_ok))
    ctx.host.emptyTrash()
    assert "could not be deleted" in ctx.host.lastMessage and names(ctx) == ["notes.txt"]


def test_opening_a_rom_from_the_file_manager_puts_it_in_the_recent_row(ctx, monkeypatch):
    from richy import library
    home = Path(ctx.host.path).parent
    env = library.Paths(home=home, steam_roots=[], rom_root=home / "Games/ROMs", windows_registry=home / "w.json",
                        app_dirs=[], vita_root=None, recent_file=home / "state/recent.json")
    monkeypatch.setattr(library.Paths, "default", classmethod(lambda cls: env))
    monkeypatch.setattr(files.subprocess, "Popen", lambda argv, **kw: None)
    ctx.host.dry_run = False
    ctx.host.go(str(home / "Games/ROMs/snes"))
    _settle(100)
    ctx.host.activate(names(ctx).index("Pixel Quest.sfc"))
    cats = library.build_categories(env)
    assert cats[0]["id"] == "recent" and [i["title"] for i in cats[0]["items"]] == ["Pixel Quest"]
    ctx.host.go(str(home / "Documents"))                 # an ordinary document is never added
    _settle(100)
    ctx.host.activate(names(ctx).index("notes.txt"))
    assert [i["title"] for i in library.build_categories(env)[0]["items"]] == ["Pixel Quest"]


def test_a_mega_drive_md_file_starts_the_game_and_a_text_md_file_opens_as_text(tmp_path):
    (tmp_path / "a.md").write_text("# notes")
    (tmp_path / "b.md").write_bytes(bytes(0x100) + b"SEGA MEGA DRIVE ")
    b = files.Host(tmp_path, tmp_path, dry_run=True)
    b.activate(0)
    b.activate(1)
    assert b.launched == [["xdg-open", str(tmp_path / "a.md")], ["richy-rom", str(tmp_path / "b.md")]]
