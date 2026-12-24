"""The game-art scraper brought over from the other RichyOS repo: it must install, find the ROMs, use the API keys it
documents, keep downloads inside its folder, and hand cover art to the dock."""
import asyncio
import importlib.util
import os
import py_compile
import subprocess
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
PKG = ROOT / "pkgs/richy-metadata"
SCRAPER, WINDOW = PKG / "scraper/metadata.py", PKG / "ui/__init__.py"


class FakeResponse:
    status = 200

    async def read(self):
        return b"image bytes"

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


class FakeSession:
    def __init__(self, *a, **kw):
        pass

    def get(self, url, **kw):
        return FakeResponse()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


def fake_aiohttp():
    class ClientError(Exception):
        pass
    return types.SimpleNamespace(ClientSession=FakeSession, ClientError=ClientError, TCPConnector=lambda **kw: None,
                                 ClientTimeout=lambda **kw: None)


@pytest.fixture
def scraper(tmp_path, monkeypatch):
    """The ported scraper module, loaded with a stand-in for aiohttp and a private HOME (so its cache lands in tmp)."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setitem(sys.modules, "aiohttp", fake_aiohttp())
    spec = importlib.util.spec_from_file_location("richy_scraper_under_test", SCRAPER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_scraper_and_window_compile(tmp_path):
    for f in (SCRAPER, WINDOW):
        py_compile.compile(str(f), cfile=str(tmp_path / (f.parent.name + ".pyc")), doraise=True)


def test_documented_config_reaches_the_providers_and_each_is_used_once(scraper):
    cfg = {"providers": {
        "igdb": {"enabled": True, "client_id": "cid", "client_secret": "sec"},
        "thegamesdb": {"enabled": True, "key": "tgdb"},
        "steamgriddb": {"enabled": True, "key": "sgdb"},
        "mobygames": {"enabled": True, "key": "moby"},
        "screenscraper": {"enabled": True, "dev_id": "d", "dev_password": "dp", "user_id": "u", "user_password": "up"},
    }}
    providers = scraper.MetadataManager(cfg).providers
    by_type = {type(p).__name__: p for p in providers}
    assert sorted(by_type) == ["IGDBProvider", "MobyGamesProvider", "ScreenScraperProvider", "SteamGridDBProvider",
                               "TheGamesDBProvider"]
    assert len(providers) == 5
    assert (by_type["IGDBProvider"].client_id, by_type["IGDBProvider"].client_secret) == ("cid", "sec")
    assert by_type["TheGamesDBProvider"].api_key == "tgdb"
    assert by_type["SteamGridDBProvider"].api_key == "sgdb"
    assert by_type["MobyGamesProvider"].api_key == "moby"
    ss = by_type["ScreenScraperProvider"]
    assert (ss.dev_id, ss.dev_password, ss.user_id, ss.user_password) == ("d", "dp", "u", "up")
    assert scraper.MetadataManager({"providers": {"igdb": {"enabled": False}}}).providers == []
    assert scraper.MetadataManager({}).providers == []


def test_scanner_looks_in_the_roms_folder_the_dock_uses(scraper, tmp_path, capsys, monkeypatch):
    rom = tmp_path / "Games/ROMs/nds/Pokemon Black (USA).nds"
    rom.parent.mkdir(parents=True)
    rom.write_bytes(b"x")
    assert scraper.ROMScanner().roms_dir == tmp_path / "Games/ROMs"
    assert [(r.system, r.path) for r in scraper.ROMScanner().scan()] == [("nds", str(rom))]
    monkeypatch.setattr(sys, "argv", ["richy-metadata", "scan"])
    asyncio.run(scraper.main())
    assert "Found 1 ROMs" in capsys.readouterr().out


def test_cover_saved_by_the_scraper_shows_up_on_the_dock_tile(scraper, tmp_path):
    from richy import library
    rom = tmp_path / "Games/ROMs/snes/Zelda.sfc"
    cover = tmp_path / "zelda.png"
    cover.write_bytes(b"png")
    meta = scraper.GameMetadata(source="igdb", source_id="42", name="Zelda", local_cover=str(cover))
    cache = scraper.MetadataCache()
    cache.set(str(rom), "", meta)
    assert cache.db_path == library.Paths.default().metadata_db          # the two sides agree on where the cache lives
    assert library.cover_for(cache.db_path, rom) == str(cover)


@pytest.mark.parametrize("game_id", ["../../evil", "a/b", "", "..", "x" * 500, "/etc/passwd", "ok\x00bad"])
@pytest.mark.parametrize("url", ["https://cdn.example/x/pic.png", "https://cdn.example/pic.png?a=/../..",
                                 "https://cdn.example/pic.evil/../..", "https://cdn.example/noext", "https://cdn.example/a.PNG"])
def test_downloaded_art_always_lands_inside_the_covers_folder(scraper, tmp_path, monkeypatch, game_id, url):
    monkeypatch.setattr(scraper, "aiohttp", fake_aiohttp())
    art = tmp_path / "art"
    dl = scraper.ArtworkDownloader(str(art))
    before = {p for p in tmp_path.rglob("*")}
    got = asyncio.run(dl._download(url, "covers", game_id, "cover"))
    assert got, (game_id, url)
    path = Path(got)
    assert path.is_file() and path.resolve().parent == (art / "covers").resolve()
    assert len(path.name.encode()) < 200
    created = {p for p in tmp_path.rglob("*")} - before
    assert all(str(p).startswith(str(art)) for p in created), created


def test_the_ui_command_finds_the_window_where_the_package_installs_it():
    import ast
    tree = ast.parse(SCRAPER.read_text())
    modules = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert not any(m and m.startswith("richy_metadata") for m in modules), modules


def test_window_module_imports_and_exposes_main(scraper, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6")
    monkeypatch.syspath_prepend(str(SCRAPER.parent))        # installed, the window finds the scraper in ../src by itself
    spec = importlib.util.spec_from_file_location("richy_ui_under_test", WINDOW)
    mod = importlib.util.module_from_spec(spec)
    for name in ("metadata",):
        monkeypatch.delitem(sys.modules, name, raising=False)
    spec.loader.exec_module(mod)
    monkeypatch.delitem(sys.modules, "metadata", raising=False)
    assert callable(mod.main)


def test_package_installs_both_commands_the_modules_and_the_launcher(tmp_path):
    from tests.test_packaging import pkg_build
    pkg, meta = pkg_build(PKG, tmp_path)
    for rel in ("usr/bin/richy-metadata", "usr/bin/richy-metadata-ui", "usr/lib/richy-metadata/src/metadata.py",
                "usr/lib/richy-metadata/ui/__init__.py", "usr/share/applications/richy-metadata-ui.desktop"):
        assert (pkg / rel).is_file(), rel
    for b in ("usr/bin/richy-metadata", "usr/bin/richy-metadata-ui"):
        assert os.access(pkg / b, os.X_OK), b
        text = (pkg / b).read_text()
        assert text.startswith("#!/usr/bin/env python3")
        py_compile.compile(str(pkg / b), cfile=str(tmp_path / "x.pyc"), doraise=True)
        assert "/usr/lib/richy-metadata" in text
    assert not list(pkg.rglob("__pycache__"))
    deps = meta["DEPENDS"].split()
    assert "pyside6" in deps and "python-aiohttp" in deps and "python-pyside6" not in deps
    assert "python-requests" not in deps          # nothing in the scraper imports it


def test_installed_command_runs_the_scraper_from_the_install_layout(tmp_path):
    from tests.test_packaging import pkg_build
    pkg, _ = pkg_build(PKG, tmp_path)
    stub = tmp_path / "stub"
    stub.mkdir()
    (stub / "aiohttp.py").write_text("class ClientSession: pass\nclass ClientError(Exception): pass\n"
                                     "TCPConnector = ClientTimeout = lambda **kw: None\n")
    text = (pkg / "usr/bin/richy-metadata").read_text().replace("/usr/lib/richy-metadata", str(pkg / "usr/lib/richy-metadata"))
    script = tmp_path / "richy-metadata"
    script.write_text(text)
    home = tmp_path / "home"
    (home / "Games/ROMs/nes").mkdir(parents=True)
    (home / "Games/ROMs/nes/Contra.nes").write_bytes(b"x")
    out = subprocess.run([sys.executable, str(script), "scan"], capture_output=True, text=True,
                         env={"HOME": str(home), "PYTHONPATH": str(stub), "PATH": os.environ["PATH"]}, cwd=tmp_path)
    assert out.returncode == 0, out.stderr
    assert "Found 1 ROMs" in out.stdout


def test_desktop_package_pulls_in_the_scraper():
    out = subprocess.run(["bash", "-c", 'source "$1"; echo "${depends[*]}"', "bash", str(ROOT / "pkgs/richy-desktop/PKGBUILD")],
                         capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    assert "richy-metadata" in out.stdout.split()


def test_scraper_source_is_tracked_and_not_in_a_folder_makepkg_wipes():
    # makepkg -c deletes $startdir/src after a build and .gitignore skips it, so the scraper must not live there
    assert not (PKG / "src").exists() or not any((PKG / "src").iterdir())
    if (ROOT / ".git").exists():
        for rel in ("pkgs/richy-metadata/scraper/metadata.py", "pkgs/richy-metadata/ui/__init__.py"):
            ignored = subprocess.run(["git", "check-ignore", "-q", rel], cwd=ROOT).returncode
            assert ignored == 1, f"{rel} is ignored by .gitignore, so it would never be committed"
