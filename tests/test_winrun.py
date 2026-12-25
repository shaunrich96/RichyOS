import json
from pathlib import Path
import pytest
from richy import winrun


def make_proton(root: Path, name: str) -> Path:
    d = root / name
    d.mkdir(parents=True)
    (d / "proton").write_text("#!/bin/sh\n")
    return d


def test_find_proton_picks_newest_by_name(tmp_path):
    make_proton(tmp_path, "GE-Proton9-4")
    newest = make_proton(tmp_path, "GE-Proton10-12")
    (tmp_path / "not-proton").mkdir()
    assert winrun.find_proton([tmp_path]) == newest
    assert winrun.find_proton([tmp_path / "nowhere"]) is None


def test_prefix_for_is_filesystem_safe(tmp_path):
    p = winrun.prefix_for("Cool Game: Remastered/2!", tmp_path)
    assert p.parent == tmp_path and "/" not in p.name and ":" not in p.name and p.name


@pytest.mark.parametrize("name,expected", [
    ("setup.exe", True), ("Install_Game.exe", True), ("game_installer.exe", True), ("thing.msi", True),
    ("game.exe", False), ("unins000.exe", False),
])
def test_is_installer(name, expected):
    assert winrun.is_installer(Path(name)) is expected


def test_build_command_exe_with_spaces(tmp_path):
    exe = tmp_path / "My Game (1)" / "game é.exe"
    argv, env = winrun.build_command(exe, tmp_path / "pfx", tmp_path / "GE-Proton10-1")
    assert argv == ["umu-run", str(exe)]
    assert env["WINEPREFIX"] == str(tmp_path / "pfx")
    assert env["PROTONPATH"] == str(tmp_path / "GE-Proton10-1")
    assert env["GAMEID"] == "umu-default"


def test_build_command_msi_and_no_local_proton(tmp_path):
    argv, env = winrun.build_command(tmp_path / "a.msi", tmp_path / "pfx", None)
    assert argv == ["umu-run", "msiexec", "/i", str(tmp_path / "a.msi")]
    assert env["PROTONPATH"] == "GE-Proton"          # umu downloads the latest GE-Proton


def _installed(prefix: Path, folder: str, files: dict):
    for name, size in files.items():
        f = prefix / "drive_c" / "Program Files" / folder / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(b"\0" * size)


def test_register_new_programs(tmp_path):
    prefix, reg = tmp_path / "pfx-cool", tmp_path / "windows.json"
    _installed(prefix, "Old App", {"old.exe": 10})
    before = winrun.list_exes(prefix)
    _installed(prefix, "Cool Game", {"cool.exe": 5000, "unins000.exe": 9000, "crashreporter.exe": 100,
                                     "tools/helper.exe": 50})
    new = winrun.register_new_programs(prefix, before, reg)
    assert [e["name"] for e in new] == ["Cool Game"]
    saved = json.loads(reg.read_text())
    assert saved[0]["exe"].endswith("Cool Game/cool.exe") and saved[0]["prefix"] == "pfx-cool"
    assert winrun.register_new_programs(prefix, winrun.list_exes(prefix) - {Path(saved[0]["exe"])}, reg) == []  # no dupes


def test_the_packaged_proton_is_looked_for_where_arch_puts_it():
    source = Path(winrun.__file__).read_text()
    assert "/usr/share/steam/compatibilitytools.d" in source and "compatibility_tools.d" not in source


def test_wines_own_programs_are_not_registered_as_installed(tmp_path):
    prefix, reg = tmp_path / "pfx-new", tmp_path / "windows.json"
    before = winrun.list_exes(prefix)
    for folder, exe in (("Internet Explorer", "iexplore.exe"), ("Windows Media Player", "wmplayer.exe"),
                        ("Windows NT", "wordpad.exe"), ("Common Files", "x.exe"), ("Cool Game", "cool.exe")):
        _installed(prefix, folder, {exe: 100})
    assert [e["name"] for e in winrun.register_new_programs(prefix, before, reg)] == ["Cool Game"]


def test_main_dry_run(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("RICHY_DATA_DIR", str(tmp_path))
    exe = tmp_path / "dl" / "Cool Setup.exe"
    exe.parent.mkdir()
    exe.write_bytes(b"MZ")
    assert winrun.main(["--dry-run", str(exe)]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["argv"][-1] == str(exe) and out["cwd"] == str(exe.parent)
    assert out["env"]["WINEPREFIX"].startswith(str(tmp_path / "prefixes"))


def test_main_no_args_prints_usage_and_missing_file(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("RICHY_DATA_DIR", str(tmp_path))
    assert winrun.main([]) == 2
    assert winrun.main([str(tmp_path / "nope.exe")]) == 1
    assert "not found" in capsys.readouterr().err.lower()


def _prefix_of(capsys, exe):
    assert winrun.main(["--dry-run", str(exe)]) == 0
    return Path(json.loads(capsys.readouterr().out)["env"]["WINEPREFIX"]).name


def _exe(root: Path, *parts):
    p = root.joinpath(*parts)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"MZ")
    return p


def test_two_installers_called_setup_get_their_own_prefixes(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("RICHY_DATA_DIR", str(tmp_path / "data"))
    a = _prefix_of(capsys, _exe(tmp_path, "dl", "Hades", "setup.exe"))
    b = _prefix_of(capsys, _exe(tmp_path, "dl", "Celeste", "setup.exe"))
    assert a != b and "Hades" in a and "Celeste" in b


def test_programs_with_names_in_other_scripts_get_their_own_prefixes(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("RICHY_DATA_DIR", str(tmp_path / "data"))
    names = {_prefix_of(capsys, _exe(tmp_path, "dl", f"{n}.exe")) for n in ("ゲーム", "Игра", "游戏")}
    assert len(names) == 3 and "default" not in names
    again = _prefix_of(capsys, tmp_path / "dl" / "Игра.exe")
    assert again in names                                                # the same program always maps to the same prefix


def test_an_ordinary_program_keeps_its_plain_prefix_name(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("RICHY_DATA_DIR", str(tmp_path / "data"))
    assert _prefix_of(capsys, _exe(tmp_path, "dl", "Cool Game.exe")) == "Cool-Game"


def test_a_relative_exe_path_is_made_absolute_before_the_launch_and_before_it_is_saved(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("RICHY_DATA_DIR", str(tmp_path / "data"))
    exe = _exe(tmp_path, "games", "foo.exe")
    monkeypatch.chdir(tmp_path)
    assert winrun.main(["--dry-run", "games/foo.exe"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["argv"][-1] == str(exe) and out["cwd"] == str(exe.parent)
    calls = []
    monkeypatch.setattr(winrun.shutil, "which", lambda name: "/usr/bin/umu-run")
    monkeypatch.setattr(winrun.subprocess, "run", lambda cmd, **kw: calls.append((cmd, kw)) or type("R", (), {"returncode": 0})())
    assert winrun.main(["./games/foo.exe"]) == 0
    assert calls[0][0][-1] == str(exe)
    saved = json.loads((tmp_path / "data" / "windows.json").read_text())
    assert saved[0]["exe"] == str(exe)
