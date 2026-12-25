"""File manager logic: listing, safe copy/move/rename, freedesktop trash, places."""
import os
from pathlib import Path

import pytest

from richy.files import model
from richy.files.model import FilesError


def touch(p: Path, text="x"):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)
    return p


# ---- listing ------------------------------------------------------------------------------------
def test_folders_come_first_and_names_sort_naturally(tmp_path):
    for n in ("file10.txt", "file2.txt", "File1.txt"):
        touch(tmp_path / n)
    (tmp_path / "zeta").mkdir()
    (tmp_path / "Alpha").mkdir()
    names = [e.name for e in model.list_dir(tmp_path)]
    assert names == ["Alpha", "zeta", "File1.txt", "file2.txt", "file10.txt"]


def test_a_folder_with_superscript_digits_in_a_name_can_still_be_listed(tmp_path):
    for n in ("5²", "10", "2"):
        touch(tmp_path / n)
    assert [e.name for e in model.list_dir(tmp_path)] == ["2", "5²", "10"]


def test_hidden_files_are_filtered_unless_asked_for(tmp_path):
    touch(tmp_path / ".secret")
    touch(tmp_path / "plain")
    assert [e.name for e in model.list_dir(tmp_path)] == ["plain"]
    shown = model.list_dir(tmp_path, show_hidden=True)
    assert {e.name for e in shown} == {".secret", "plain"} and next(e for e in shown if e.name == ".secret").hidden


def test_entries_carry_size_mtime_and_kind(tmp_path):
    f = touch(tmp_path / "pic.png", "12345")
    os.utime(f, (1_700_000_000, 1_700_000_000))
    e = model.list_dir(tmp_path)[0]
    assert (e.size, e.mtime, e.kind, e.is_dir) == (5, 1_700_000_000, "image", False)


@pytest.mark.parametrize("name,kind", [("a.mkv", "video"), ("a.flac", "audio"), ("a.zip", "archive"), ("a.sfc", "rom"),
                                        ("a.iso", "rom"), ("a.exe", "windows"), ("a.apk", "android"),
                                        ("a.txt", "text"), ("a.py", "text"), ("a.bin", "file"), ("noext", "file")])
def test_kind_by_extension(name, kind):
    assert model.kind_of(name) == kind


def test_sorting_by_size_modified_and_kind_keeps_folders_first(tmp_path):
    (tmp_path / "dir").mkdir()
    a, b = touch(tmp_path / "a.txt", "1"), touch(tmp_path / "b.txt", "123")
    os.utime(a, (200, 200))
    os.utime(b, (100, 100))
    assert [e.name for e in model.list_dir(tmp_path, sort="size", reverse=True)] == ["dir", "b.txt", "a.txt"]
    assert [e.name for e in model.list_dir(tmp_path, sort="modified")] == ["dir", "b.txt", "a.txt"]


def test_a_broken_symlink_is_listed_not_fatal(tmp_path):
    os.symlink(tmp_path / "missing", tmp_path / "dangling")
    touch(tmp_path / "real")
    got = {e.name: e for e in model.list_dir(tmp_path)}
    assert got["dangling"].is_link and got["dangling"].size == 0 and not got["dangling"].is_dir


def test_a_symlink_to_a_folder_counts_as_a_folder(tmp_path):
    (tmp_path / "target").mkdir()
    os.symlink(tmp_path / "target", tmp_path / "shortcut")
    assert next(e for e in model.list_dir(tmp_path) if e.name == "shortcut").is_dir


def test_listing_problems_become_plain_errors(tmp_path, monkeypatch):
    with pytest.raises(FilesError, match="does not exist"):
        model.list_dir(tmp_path / "nope")
    touch(tmp_path / "file")
    with pytest.raises(FilesError, match="not a folder"):
        model.list_dir(tmp_path / "file")

    def deny(path):
        raise PermissionError(13, "denied")
    monkeypatch.setattr(os, "scandir", deny)
    with pytest.raises(FilesError, match="permission"):
        model.list_dir(tmp_path)


# ---- names --------------------------------------------------------------------------------------
@pytest.mark.parametrize("name", ["", " ", ".", "..", "a/b", "a\0b", "x" * 256])
def test_invalid_names_are_rejected(name):
    assert model.name_problem(name)


@pytest.mark.parametrize("name", ["notes.txt", ".hidden", "Résumé 2026.pdf", "a b", "日本語", "x" * 255])
def test_ordinary_names_pass(name):
    assert model.name_problem(name) is None


def test_unique_name_numbers_copies(tmp_path):
    assert model.unique_name(tmp_path, "a.txt") == "a.txt"
    touch(tmp_path / "a.txt")
    assert model.unique_name(tmp_path, "a.txt") == "a (copy).txt"
    touch(tmp_path / "a (copy).txt")
    assert model.unique_name(tmp_path, "a.txt") == "a (copy 2).txt"
    (tmp_path / "dir").mkdir()
    assert model.unique_name(tmp_path, "dir") == "dir (copy)"
    touch(tmp_path / "x.tar.gz")
    assert model.unique_name(tmp_path, "x.tar.gz") == "x (copy).tar.gz"


# ---- create and rename --------------------------------------------------------------------------
def test_new_folder_and_its_collisions(tmp_path):
    made = model.new_folder(tmp_path, "Saves")
    assert made.is_dir() and made.name == "Saves"
    with pytest.raises(FilesError, match="already exists"):
        model.new_folder(tmp_path, "Saves")
    with pytest.raises(FilesError):
        model.new_folder(tmp_path, "a/b")


def test_rename_moves_within_the_folder_and_never_overwrites(tmp_path):
    a, b = touch(tmp_path / "a.txt", "A"), touch(tmp_path / "b.txt", "B")
    new = model.rename(a, "c.txt")
    assert new == tmp_path / "c.txt" and new.read_text() == "A" and not a.exists()
    with pytest.raises(FilesError, match="already exists"):
        model.rename(new, "b.txt")
    assert b.read_text() == "B" and new.exists()
    with pytest.raises(FilesError):
        model.rename(new, "../escape")
    assert model.rename(new, "c.txt") == new                  # unchanged name is a no-op, not an error


# ---- copy and move ------------------------------------------------------------------------------
def test_copy_file_keeps_content_and_modification_time(tmp_path):
    src = touch(tmp_path / "src/a.txt", "hello")
    os.utime(src, (1_600_000_000, 1_600_000_000))
    dst = tmp_path / "dst"
    dst.mkdir()
    out = model.copy_into(src, dst)
    assert out.read_text() == "hello" and int(out.stat().st_mtime) == 1_600_000_000 and src.exists()


def test_copy_folder_recursively_preserving_symlinks(tmp_path):
    src = tmp_path / "game"
    touch(src / "data/save.dat", "S")
    os.symlink("data/save.dat", src / "latest")
    dst = tmp_path / "backup"
    dst.mkdir()
    out = model.copy_into(src, dst)
    assert (out / "data/save.dat").read_text() == "S"
    assert (out / "latest").is_symlink() and os.readlink(out / "latest") == "data/save.dat"


def test_copy_never_overwrites_it_makes_a_numbered_copy(tmp_path):
    src = touch(tmp_path / "a.txt", "new")
    d = tmp_path / "d"
    touch(d / "a.txt", "old")
    out = model.copy_into(src, d)
    assert out.name == "a (copy).txt" and (d / "a.txt").read_text() == "old" and out.read_text() == "new"


def test_copying_into_the_same_folder_duplicates(tmp_path):
    src = touch(tmp_path / "a.txt", "1")
    assert model.copy_into(src, tmp_path).name == "a (copy).txt"


def test_a_folder_cannot_be_copied_or_moved_into_itself(tmp_path):
    d = tmp_path / "d"
    (d / "inner").mkdir(parents=True)
    for op in (model.copy_into, model.move_into):
        with pytest.raises(FilesError, match="into itself"):
            op(d, d)
        with pytest.raises(FilesError, match="into itself"):
            op(d, d / "inner")
    assert (d / "inner").is_dir()


def test_a_look_alike_sibling_is_not_mistaken_for_a_descendant(tmp_path):
    (tmp_path / "game").mkdir()
    (tmp_path / "game2").mkdir()
    out = model.copy_into(tmp_path / "game", tmp_path / "game2")
    assert out == tmp_path / "game2/game"


def test_move_relocates_and_renames_on_collision(tmp_path):
    src = touch(tmp_path / "a.txt", "mine")
    d = tmp_path / "d"
    touch(d / "a.txt", "theirs")
    out = model.move_into(src, d)
    assert out.name == "a (copy).txt" and out.read_text() == "mine" and not src.exists()
    assert (d / "a.txt").read_text() == "theirs"


def test_moving_into_the_same_folder_changes_nothing(tmp_path):
    src = touch(tmp_path / "a.txt")
    assert model.move_into(src, tmp_path) == src and src.exists()


def test_missing_source_is_a_plain_error(tmp_path):
    with pytest.raises(FilesError, match="no longer exists"):
        model.copy_into(tmp_path / "gone", tmp_path)


def test_paste_continues_after_a_failure_and_reports_it(tmp_path):
    ok = touch(tmp_path / "ok.txt", "1")
    dst = tmp_path / "dst"
    dst.mkdir()
    res = model.paste([tmp_path / "gone", ok], "copy", dst)
    assert [p.name for p in res.done] == ["ok.txt"] and len(res.errors) == 1 and "gone" in res.errors[0]
    res = model.paste([ok], "cut", dst)
    assert [p.name for p in res.done] == ["ok (copy).txt"] and not ok.exists()
    with pytest.raises(ValueError):
        model.paste([ok], "teleport", dst)


# ---- trash --------------------------------------------------------------------------------------
@pytest.fixture
def home(tmp_path, monkeypatch):
    h = tmp_path / "home"
    h.mkdir()
    monkeypatch.setenv("HOME", str(h))
    monkeypatch.setenv("XDG_DATA_HOME", str(h / ".local/share"))
    return h


def test_trash_follows_the_freedesktop_layout(home):
    f = touch(home / "Documents/My Notes.txt", "n")
    model.trash(f)
    t = home / ".local/share/Trash"
    assert (t / "files/My Notes.txt").read_text() == "n" and not f.exists()
    info = (t / "info/My Notes.txt.trashinfo").read_text().splitlines()
    assert info[0] == "[Trash Info]"
    assert f"Path={home}/Documents/My%20Notes.txt" in info
    assert any(line.startswith("DeletionDate=20") and len(line) == len("DeletionDate=2026-01-01T00:00:00") for line in info)


def test_a_move_that_copied_but_could_not_remove_the_original_leaves_no_orphan_copy_in_the_trash(home, monkeypatch):
    # e.g. a read-only folder or USB stick: the rename fails, shutil falls back to copy and then cannot delete the source
    import shutil
    f = touch(home / "usb/big.bin", "data")

    def copy_then_fail(src, dst):
        shutil.copy2(src, dst)
        raise PermissionError(1, "Operation not permitted", src)
    monkeypatch.setattr(shutil, "move", copy_then_fail)
    with pytest.raises(FilesError):
        model.trash(f)
    t = home / ".local/share/Trash"
    assert f.read_text() == "data"                                   # the original is untouched
    assert list((t / "files").iterdir()) == [] and list((t / "info").iterdir()) == []


def test_two_files_with_the_same_name_can_both_be_trashed(home):
    model.trash(touch(home / "a/x.txt", "1"))
    model.trash(touch(home / "b/x.txt", "2"))
    names = sorted(p.name for p in (home / ".local/share/Trash/files").iterdir())
    assert len(names) == 2 and "x.txt" in names
    assert len(list((home / ".local/share/Trash/info").iterdir())) == 2


def test_trashing_a_symlink_leaves_its_target_alone(home):
    target = touch(home / "real.txt", "keep")
    os.symlink(target, home / "link")
    model.trash(home / "link")
    assert target.read_text() == "keep" and not (home / "link").is_symlink()
    assert (home / ".local/share/Trash/files/link").is_symlink()


def test_trash_refuses_home_root_and_the_trash_itself(home):
    for p in (home, Path("/"), home / ".local/share/Trash"):
        (home / ".local/share/Trash").mkdir(parents=True, exist_ok=True)
        with pytest.raises(FilesError, match="cannot be moved to the trash"):
            model.trash(p)
    assert home.exists()


def test_list_and_restore_from_trash(home):
    f = touch(home / "Docs/a.txt", "A")
    model.trash(f)
    items = model.list_trash()
    assert [i.name for i in items] == ["a.txt"] and items[0].original == f and items[0].deleted.startswith("20")
    back = model.restore(items[0])
    assert back == f and f.read_text() == "A" and model.list_trash() == []
    assert not list((home / ".local/share/Trash/info").iterdir())


def test_restore_recreates_missing_folders_and_never_overwrites(home):
    f = touch(home / "gone/a.txt", "old")
    model.trash(f)
    (home / "gone").rmdir()
    assert model.restore(model.list_trash()[0]) == f
    model.trash(f)
    touch(f, "new occupant")
    back = model.restore(model.list_trash()[0])
    assert back.name == "a (copy).txt" and f.read_text() == "new occupant" and back.read_text() == "old"


def test_empty_trash_removes_everything_for_good(home):
    model.trash(touch(home / "a.txt"))
    d = home / "dir"
    touch(d / "deep/x")
    model.trash(d)
    assert model.empty_trash() == 2
    t = home / ".local/share/Trash"
    assert not list((t / "files").iterdir()) and not list((t / "info").iterdir())
    assert model.empty_trash() == 0


def test_trash_listing_ignores_info_without_a_file_and_the_reverse(home):
    t = home / ".local/share/Trash"
    (t / "files").mkdir(parents=True)
    (t / "info").mkdir()
    (t / "info/orphan.trashinfo").write_text("[Trash Info]\nPath=/x\nDeletionDate=2026-01-01T00:00:00\n")
    touch(t / "files/stray.txt")
    names = [i.name for i in model.list_trash()]
    assert names == ["stray.txt"]                       # a file with no record is still shown, restorable only by hand
    assert model.list_trash()[0].original is None
    with pytest.raises(FilesError, match="original location"):
        model.restore(model.list_trash()[0])


# ---- places and locations -----------------------------------------------------------------------
def test_places_list_existing_folders_drives_trash_and_computer(home):
    for d in ("Documents", "Downloads", "Music", "Games/ROMs"):
        (home / d).mkdir(parents=True)
    drives = [model.Drive("Backup", Path("/run/media/me/Backup"))]
    got = model.places(home, drives, rom_root=home / "Games/ROMs")
    labels = [p.label for p in got]
    assert labels == ["Home", "Documents", "Downloads", "Music", "ROMs", "Backup", "Trash", "Computer"]
    assert next(p for p in got if p.label == "Backup").path == Path("/run/media/me/Backup")
    assert next(p for p in got if p.label == "Trash").path == home / ".local/share/Trash/files"


def test_drives_come_from_removable_mount_points():
    mounts = ["/", "/boot", "/run/media/me/USB STICK", "/media/data", "/mnt/disk", "/home", "/run/user/1000"]
    got = model.drives_from_mounts(mounts)
    assert [(d.label, str(d.path)) for d in got] == [("USB STICK", "/run/media/me/USB STICK"),
                                                       ("data", "/media/data"), ("disk", "/mnt/disk")]


def test_parse_location_handles_uris_tilde_and_relative_paths(home):
    assert model.parse_location("file:///home/x/My%20Dir", home) == Path("/home/x/My Dir")
    assert model.parse_location("~/Games", home) == home / "Games"
    assert model.parse_location("", home) == home
    assert model.parse_location("sub/dir", home) == home / "sub/dir"
    assert model.parse_location("/etc", home) == Path("/etc")
    assert model.parse_location("trash:///", home) == home / ".local/share/Trash/files"


def test_mounts_text_is_decoded_including_escaped_spaces():
    text = "/dev/sdb1 /run/media/me/USB\\040STICK vfat rw 0 0\n/dev/sda2 / ext4 rw 0 0\nbad line\n"
    assert model.parse_mounts(text) == ["/run/media/me/USB STICK", "/"]


def test_open_argv_hands_files_to_xdg_open(tmp_path):
    f = touch(tmp_path / "Game ROM.sfc")
    assert model.open_argv(f) == ["xdg-open", str(f)]


# ---- fixes for the deferred minors ----------------------------------------------------------------------------------
def test_a_file_whose_name_is_not_valid_utf8_can_be_trashed_listed_and_restored(home):
    raw = os.fsencode(home) + b"/Docs/bad\xff name.txt"
    os.makedirs(os.path.dirname(raw), exist_ok=True)
    with open(raw, "wb") as f:
        f.write(b"data")
    original = Path(os.fsdecode(raw))
    model.trash(original)
    assert not os.path.lexists(raw)
    items = model.list_trash()
    assert len(items) == 1 and items[0].original == original
    back = model.restore(items[0])
    assert os.fsencode(back) == raw and open(raw, "rb").read() == b"data"


def test_a_copy_that_fails_part_way_leaves_no_half_file_under_the_final_name(home, monkeypatch):
    import shutil
    src = touch(home / "a/big.bin", "payload")
    dest = home / "b"
    dest.mkdir()

    def write_some_then_fail(s, d, **kw):
        Path(d).write_text("pay")                       # a full disk: part of the file is written, then the write fails
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(shutil, "copy2", write_some_then_fail)
    with pytest.raises(FilesError, match="No space left"):
        model.copy_into(src, dest)
    assert list(dest.iterdir()) == [] and src.read_text() == "payload"


def test_empty_trash_keeps_what_it_could_not_delete_and_says_so(home, monkeypatch):
    model.trash(touch(home / "ok.txt"))
    model.trash(touch(home / "stuck.txt"))
    real_unlink = Path.unlink

    def unlink(self, missing_ok=False):
        if self.name == "stuck.txt":
            raise PermissionError(1, "Operation not permitted", str(self))
        return real_unlink(self, missing_ok=missing_ok)
    monkeypatch.setattr(Path, "unlink", unlink)
    problems = []
    assert model.empty_trash(problems) == 1                           # only the one that really went counts
    t = home / ".local/share/Trash"
    assert [p.name for p in (t / "files").iterdir()] == ["stuck.txt"]
    assert [p.name for p in (t / "info").iterdir()] == ["stuck.txt.trashinfo"]   # it can still be restored
    assert len(problems) == 1 and "stuck.txt" in problems[0]
    assert [i.name for i in model.list_trash()] == ["stuck.txt"]


def test_empty_trash_keeps_a_folder_it_could_not_remove(home, monkeypatch):
    d = home / "stuck"
    touch(d / "x")
    model.trash(d)
    import shutil
    monkeypatch.setattr(shutil, "rmtree", lambda *a, **kw: None)     # the removal silently does nothing
    problems = []
    assert model.empty_trash(problems) == 0 and len(problems) == 1
    assert [i.name for i in model.list_trash()] == ["stuck"]
