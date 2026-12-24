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
    content_length = None

    @property
    def content(self):
        return _Stream(b"image bytes")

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

    async def close(self):
        pass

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
    assert providers[-1] is by_type.pop("LibretroProvider")             # needs no key: always there, and asked last
    assert sorted(by_type) == ["IGDBProvider", "MobyGamesProvider", "ScreenScraperProvider", "SteamGridDBProvider",
                               "TheGamesDBProvider"]
    assert len(providers) == 6
    assert (by_type["IGDBProvider"].client_id, by_type["IGDBProvider"].client_secret) == ("cid", "sec")
    assert by_type["TheGamesDBProvider"].api_key == "tgdb"
    assert by_type["SteamGridDBProvider"].api_key == "sgdb"
    assert by_type["MobyGamesProvider"].api_key == "moby"
    ss = by_type["ScreenScraperProvider"]
    assert (ss.dev_id, ss.dev_password, ss.user_id, ss.user_password) == ("d", "dp", "u", "up")
    assert scraper.MetadataManager({"providers": {"igdb": {"enabled": False}, "libretro": {"enabled": False}}}).providers == []
    assert [p.get_name() for p in scraper.MetadataManager({}).providers] == ["libretro"]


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


# ---- what the whole-branch review found: the commands a person types, end to end -----------------------------------

class RoutedResponse:
    status = 200

    def __init__(self, payload):
        self.payload = payload

    async def json(self):
        return self.payload

    async def read(self):
        return self.payload if isinstance(self.payload, bytes) else b"image bytes"

    content_length = None

    @property
    def content(self):
        return _Stream(self.payload if isinstance(self.payload, bytes) else b"image bytes")

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


class RoutedSession:
    """Stands in for an aiohttp session: route(method, url, params, body) -> payload; every call is recorded."""

    def __init__(self, route=lambda *a: {}):
        self.route, self.calls, self.closed = route, [], False

    def _call(self, method, url, params, body):
        self.calls.append((method, str(url), params, body))
        return RoutedResponse(self.route(method, str(url), params, body))

    def get(self, url, params=None, headers=None, **kw):
        return self._call("GET", url, params, None)

    def post(self, url, data=None, headers=None, **kw):
        return self._call("POST", url, params=None, body=data)

    async def close(self):
        self.closed = True

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


def make_snes_rom(tmp_path, name="Zelda.sfc"):
    rom = tmp_path / "Games/ROMs/snes" / name
    rom.parent.mkdir(parents=True, exist_ok=True)
    rom.write_bytes(b"rom bytes")
    return rom


def test_fetch_then_download_puts_the_cover_where_the_dock_reads_it(scraper, tmp_path, monkeypatch):
    """The commands the README tells you to type (fetch, then download) must end with a cover on the ROM's tile."""
    from richy import library
    rom = make_snes_rom(tmp_path)
    cfg = tmp_path / ".config/richy-metadata.json"
    cfg.parent.mkdir(parents=True)
    cfg.write_text('{"providers": {"igdb": {"enabled": true, "client_id": "a", "client_secret": "b"}}}')

    class Igdb(scraper.MetadataProvider):
        def __init__(self, config=None):
            super().__init__(config)

        def get_name(self):
            return "igdb"

        async def search(self, query, system=""):
            return [scraper.GameMetadata(source="igdb", source_id="42", name="Zelda", cover_url="https://cdn.example/zelda.png")]

    monkeypatch.setattr(scraper, "IGDBProvider", Igdb)
    for command in ("fetch", "download"):
        monkeypatch.setattr(sys, "argv", ["richy-metadata", command])
        asyncio.run(scraper.main())
    env = library.Paths.default()
    items = library.scan_roms(env.rom_root, env.metadata_db)
    cover = [i["icon"] for i in items if i["title"] == "Zelda"][0]
    assert cover and Path(cover).is_file() and Path(cover).parent.name == "covers", items
    row = scraper.MetadataCache().get_all()
    assert [p for p, _ in row] == [str(rom)] and row[0][1].local_cover == cover
    with scraper.sqlite3.connect(scraper.MetadataCache().db_path) as conn:
        assert conn.execute("SELECT rom_hash FROM metadata").fetchone()[0], "the stored hash survives the update"


def test_concurrent_lookups_do_not_close_each_others_network_session(scraper, tmp_path, monkeypatch):
    sessions = []

    class Tracked(RoutedSession):
        def __init__(self, *a, **kw):
            super().__init__()
            sessions.append(self)

    monkeypatch.setattr(scraper, "aiohttp", types.SimpleNamespace(
        ClientSession=Tracked, ClientError=Exception, TCPConnector=lambda **kw: None, ClientTimeout=lambda **kw: None))
    seen = []

    class Slow(scraper.MetadataProvider):
        def get_name(self):
            return "slow"

        async def search(self, query, system=""):
            await asyncio.sleep(0.02)
            seen.append(self.session is not None and not self.session.closed)
            return [scraper.GameMetadata(source="slow", source_id=query, name=query)]

    manager = scraper.MetadataManager({})
    manager.providers = [Slow()]
    roms = [scraper.ROMInfo(path=str(tmp_path / f"g{i}.sfc"), filename=f"g{i}.sfc", extension=".sfc", size=1,
                            md5=f"hash{i}", system="snes", name=f"Game {i}") for i in range(6)]
    got = asyncio.run(manager.fetch_all_metadata(roms))
    assert seen == [True] * 6 and len(got) == 6
    assert all(s.closed for s in sessions), "and every session is closed in the end"


def test_scanner_finds_disc_games_in_the_folder_of_their_system(scraper, tmp_path):
    root = tmp_path / "Games/ROMs"
    for rel in ("ps1/Crash.cue", "ps1/Crash.bin", "ps2/Ico.iso", "gamecube/Wind.iso", "wii/Mario.wbfs", "psp/Kingdom.iso",
                "xbox/Halo.iso", "genesis/Sonic.bin", "nds/Dark.NDS"):
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_bytes(b"x")
    got = sorted((r.system, r.name) for r in scraper.ROMScanner(str(root)).scan())
    assert got == sorted([("ps1", "Crash"), ("ps2", "Ico"), ("gamecube", "Wind"), ("wii", "Mario"), ("psp", "Kingdom"),
                          ("xbox", "Halo"), ("genesis", "Sonic"), ("nds", "Dark")])


def test_covers_from_different_services_or_urls_never_share_a_file(scraper, tmp_path, monkeypatch):
    payloads = {"https://a.example/x.png": b"AAA", "https://b.example/x.png": b"BBB", "https://c.example/y.png": b"CCC"}

    class PerUrl(RoutedSession):
        def get(self, url, **kw):
            return RoutedResponse(payloads[url])

    monkeypatch.setattr(scraper, "aiohttp", types.SimpleNamespace(
        ClientSession=PerUrl, ClientError=Exception, TCPConnector=lambda **kw: None, ClientTimeout=lambda **kw: None))
    dl = scraper.ArtworkDownloader(str(tmp_path / "art"))

    def cover(source, source_id, url):
        meta = scraper.GameMetadata(source=source, source_id=source_id, name="g", cover_url=url)
        return Path(asyncio.run(dl.download_artwork(meta, None)).local_cover)

    one, two = cover("igdb", "500", "https://a.example/x.png"), cover("mobygames", "500", "https://b.example/x.png")
    three = cover("igdb", "", "https://c.example/y.png")
    assert len({one, two, three}) == 3
    assert (one.read_bytes(), two.read_bytes(), three.read_bytes()) == (b"AAA", b"BBB", b"CCC")


def test_steamgriddb_supplies_a_portrait_cover_and_encodes_the_search_text(scraper):
    def route(method, url, params, body):
        if "/search/autocomplete/" in url:
            return {"data": [{"id": 7, "name": "AC/DC Game"}]}
        return {"data": [{"url": "https://cdn.example/wide.png", "style": "alternate", "width": 920, "height": 430},
                         {"url": "https://cdn.example/tall.png", "style": "alternate", "width": 600, "height": 900}]}

    provider = scraper.SteamGridDBProvider({"steamgriddb_key": "k"})
    provider.session = RoutedSession(route)
    results = asyncio.run(provider.search("AC/DC? #1", "snes"))
    assert results and results[0].cover_url == "https://cdn.example/tall.png"
    search_url = provider.session.calls[0][1]
    assert search_url.startswith("https://www.steamgriddb.com/api/v2/search/autocomplete/AC%2FDC")
    assert "?" not in search_url and "#" not in search_url


def test_igdb_sends_a_real_search_query_with_the_platform_filter(scraper):
    def route(method, url, params, body):
        return {"access_token": "t", "expires_in": 3600} if "twitch" in url else []

    cases = {"nes": 18, "snes": 19, "nds": 20, "gamecube": 21, "gbc": 22, "gba": 24, "genesis": 29, "gb": 33, "psp": 38}
    for system, platform in cases.items():
        provider = scraper.IGDBProvider({"igdb_client_id": "a", "igdb_client_secret": "b"})
        provider.session = RoutedSession(route)
        asyncio.run(provider.search('Tom "Tiny" Jones', system))
        body = [c[3] for c in provider.session.calls if "api.igdb.com" in c[1]][0]
        assert body.startswith('search "Tom \\"Tiny\\" Jones"; fields '), body
        assert f"where platforms = ({platform});" in body and "where search" not in body, (system, body)
        assert body.rstrip().endswith("limit 20;")


def test_thegamesdb_reads_the_front_boxart_from_the_include_block(scraper):
    reply = {"code": 200, "data": {"count": 1, "games": [{"id": 121, "game_title": "Zelda", "release_date": "1991-04-13"}]},
             "include": {"boxart": {"base_url": {"original": "https://cdn.thegamesdb.net/images/original/", "thumb": "x/"},
                                    "data": {"121": [{"id": 1, "type": "boxart", "side": "back", "filename": "boxart/back/121-1.jpg"},
                                                     {"id": 2, "type": "boxart", "side": "front", "filename": "boxart/front/121-1.jpg"}]}}}}
    provider = scraper.TheGamesDBProvider({"thegamesdb_key": "k"})
    provider.session = RoutedSession(lambda *a: reply)
    results = asyncio.run(provider.search("Zelda", "snes"))
    assert [r.cover_url for r in results] == ["https://cdn.thegamesdb.net/images/original/boxart/front/121-1.jpg"]
    assert provider.session.calls[0][2]["include"] == "boxart"


def test_the_ui_command_starts_the_window_outside_the_event_loop_with_clean_arguments(scraper, monkeypatch):
    calls = []

    def fake_main(argv=None):
        calls.append((argv, asyncio._get_running_loop() is None))

    monkeypatch.setitem(sys.modules, "ui", types.SimpleNamespace(main=fake_main))
    monkeypatch.setattr(sys, "argv", ["richy-metadata", "ui", "--config", "/nope.json"])
    scraper.cli()
    assert calls == [(["--config", "/nope.json"], True)]


def test_installed_launcher_uses_the_synchronous_entry_point():
    assert "cli()" in (PKG / "bin/richy-metadata").read_text()
    assert "asyncio.run(main())" not in (PKG / "bin/richy-metadata").read_text()


WINDOW_DRIVER = r'''
import asyncio, importlib.util, json, os, sqlite3, sys, types
from pathlib import Path
home, scraper_path, window_path = sys.argv[1:4]
os.environ["HOME"] = home
os.environ["QT_QPA_PLATFORM"] = "offscreen"


class _S:
    async def iter_chunked(self, n):
        yield b"image bytes"


class Resp:
    status = 200
    content_length = None
    content = _S()
    async def read(self): return b"image bytes"
    async def __aenter__(self): return self
    async def __aexit__(self, *e): return False


class Sess:
    def __init__(self, *a, **k): pass
    def get(self, url, **kw): return Resp()
    async def __aenter__(self): return self
    async def __aexit__(self, *e): return False


sys.modules["aiohttp"] = types.SimpleNamespace(ClientSession=Sess, ClientError=Exception, TCPConnector=lambda **k: None,
                                               ClientTimeout=lambda **k: None)
def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod
m = load("metadata", scraper_path)
ui = load("richy_ui", window_path)
from PySide6.QtWidgets import QApplication
app = QApplication([])
out = {}

rom_path = str(Path(home) / "Games/ROMs/snes/Zelda.sfc")
meta = m.GameMetadata(source="igdb", source_id="42", name="Zelda", cover_url="https://cdn.example/z.png", matched_rom_path=rom_path)
m.MetadataCache().set(rom_path, "hash1", meta)
rom = m.ROMInfo(path=rom_path, filename="Zelda.sfc", extension=".sfc", size=1, md5="hash1", system="snes", name="Zelda")

out["args"] = [vars(ui.parse_args([])), vars(ui.parse_args(["--config", "/x.json"]))]

win = ui.MainWindow({})
win.roms = [rom]
win._display_metadata(meta)
out["subtitle"] = win.game_subtitle.text()

done = []
worker = ui.ArtworkDownloadWorker({rom_path: meta})
worker.finished.connect(lambda: done.append(1))
worker.run()
cached = m.MetadataCache().get(rom_path)
out["cover_saved"] = bool(cached.local_cover) and Path(cached.local_cover).is_file()
out["finished_after_download"] = len(done)

async def boom(self, *a, **k): raise RuntimeError("network down")
m.ArtworkDownloader.download_artwork = boom
worker2 = ui.ArtworkDownloadWorker({rom_path: meta})
done2 = []
worker2.finished.connect(lambda: done2.append(1))
worker2.run()
out["finished_after_failure"] = len(done2)

dlg = ui.MetadataEditorDialog(cached, None)
dlg.name_edit.setText("Zelda II")
dlg._save()
with sqlite3.connect(m.MetadataCache().db_path) as conn:
    row = conn.execute("SELECT rom_hash, metadata_json FROM metadata WHERE rom_path = ?", (rom_path,)).fetchone()
out["edit"] = [row[0], json.loads(row[1])["name"], json.loads(row[1])["local_cover"] == cached.local_cover]

# ---- pictures the user chooses, the provider box and Refresh
import time
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QDialog
png = Path(home) / "pic.png"
QImage(8, 8, QImage.Format_RGB32).save(str(png))
class PngStream:
    async def iter_chunked(self, n): yield png.read_bytes()
Resp.content = PngStream()
def until(ready):
    end = time.time() + 20
    while not ready() and time.time() < end:
        app.processEvents()
        time.sleep(0.01)
    assert ready()
def saved(): return m.MetadataCache().get(rom_path)

ed = ui.MetadataEditorDialog(saved(), None)
ed.cover_url_edit.setText("https://cdn.example/mine.png")
ed._download_cover()
until(ed.save_btn.isEnabled)
before = saved().cover_url
ed._save()
out["editor_url"] = ["before save" if before != "https://cdn.example/mine.png" else "too early", saved().cover_url,
                     Path(saved().local_cover).is_file()]

win._filter_roms()
win.rom_list.setCurrentRow(0)
win.current_metadata[rom_path] = saved()
def pick(art):
    class Picker:
        def __init__(self, *a): pass
        def exec(self): return QDialog.Accepted
        def get_selected(self): return art
    ui.ArtworkPickerDialog = Picker
    win.statusBar().showMessage("")
    win._manage_artwork()
    until(lambda: win.statusBar().currentMessage().startswith(("Picture saved", "Could not")))
pick({"url": "https://cdn.example/alt.png", "source": "igdb"})
out["picked"] = [saved().cover_url, Path(saved().local_cover).is_file()]
Resp.status = 404
pick({"url": "https://cdn.example/gone.png", "source": "igdb"})
Resp.status = 200
out["failed_pick_keeps"] = saved().cover_url == "https://cdn.example/alt.png" and Path(saved().local_cover).is_file()

win.provider_filter.setCurrentText("MobyGames")
win._refresh_metadata()
out["no_key"] = win.statusBar().currentMessage()
class Moby(m.MetadataProvider):
    def get_name(self): return "mobygames"
    async def search(self, query, system=""):
        return [m.GameMetadata(source="mobygames", source_id="7", name="Zelda", description="Fresh details")]
async def aclose(self): pass
Sess.close = aclose
out["asked"] = []
real = m.MetadataManager.fetch_all_metadata
async def spy(self, roms, provider="", force=False):
    out["asked"].append([provider, force])
    return await real(self, roms, provider, force)
m.MetadataManager.fetch_all_metadata = spy
m.MetadataManager._init_providers = lambda self: self.providers.append(Moby({}))
m.ArtworkDownloader.download_artwork = lambda self, meta: asyncio.sleep(0)
win.metadata_manager = m.MetadataManager({})
ui.FetchWorker([rom], {}, "mobygames").run()
win._refresh_metadata()
until(win.refresh_btn.isEnabled)
out["refreshed"] = [win.desc_label.text(), saved().description, bool(saved().local_cover)]
print("RESULT " + json.dumps(out))
'''


def test_the_metadata_window_actions_work(tmp_path):
    """Show a game, download its art, close the editor with Save: each of these used to raise (run apart from the other
    tests because Qt allows one application object per process)."""
    pytest.importorskip("PySide6")
    driver = tmp_path / "driver.py"
    driver.write_text(WINDOW_DRIVER)
    home = tmp_path / "home"
    home.mkdir()
    r = subprocess.run([sys.executable, str(driver), str(home), str(SCRAPER), str(WINDOW)], capture_output=True, text=True,
                       cwd=tmp_path, env={**os.environ, "PYTHONPATH": ""}, timeout=120)
    assert r.returncode == 0, r.stderr[-3000:]
    import json
    out = json.loads([line for line in r.stdout.splitlines() if line.startswith("RESULT ")][0][7:])
    assert out["args"][0]["config"].endswith("richy-metadata.json") and out["args"][1]["config"] == "/x.json"
    assert "SNES" in out["subtitle"]
    assert out["cover_saved"] is True and out["finished_after_download"] == 1
    assert out["finished_after_failure"] == 1
    assert out["edit"] == ["hash1", "Zelda II", True]
    assert out["editor_url"] == ["before save", "https://cdn.example/mine.png", True]
    assert out["picked"] == ["https://cdn.example/alt.png", True]
    assert out["failed_pick_keeps"] is True
    assert out["asked"] == [["mobygames", False], ["mobygames", True]]
    assert out["refreshed"] == ["Fresh details", "Fresh details", True]
    assert "no key" in out["no_key"]


# ---- review minors: logos, big disc images, runaway downloads -------------------------------------------------------

class _Stream:
    def __init__(self, data):
        self.data = data

    async def iter_chunked(self, n):
        for i in range(0, len(self.data), n):
            yield self.data[i:i + n]


class _SizedResponse:
    status = 200

    def __init__(self, data, declared=None):
        self.content, self.content_length = _Stream(data), declared

    async def read(self):
        return self.content.data

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


def _serve(scraper, monkeypatch, data, declared=None):
    class Session:
        def __init__(self, *a, **k):
            pass

        def get(self, url, **kw):
            return _SizedResponse(data, declared)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *e):
            return False

    monkeypatch.setattr(scraper, "aiohttp", types.SimpleNamespace(
        ClientSession=Session, ClientError=Exception, TCPConnector=lambda **kw: None, ClientTimeout=lambda **kw: None))


def test_a_game_with_a_logo_downloads_without_crashing_and_keeps_the_logo(scraper, tmp_path, monkeypatch):
    _serve(scraper, monkeypatch, b"PNGDATA")
    dl = scraper.ArtworkDownloader(str(tmp_path / "art"))
    meta = scraper.GameMetadata(source="igdb", source_id="9", name="g", alternative_logos=[{"url": "https://x.example/l.png"}])
    done = asyncio.run(dl.download_artwork(meta, None))
    assert Path(done.local_logo).read_bytes() == b"PNGDATA" and Path(done.local_logo).parent.name == "logos"
    assert scraper.GameMetadata.from_dict(done.to_dict()).local_logo == done.local_logo
    assert scraper.GameMetadata.from_dict({"source": "igdb", "source_id": "1", "name": "old row"}).local_logo == ""


def test_a_picture_bigger_than_the_limit_is_refused_and_leaves_no_half_file(scraper, tmp_path, monkeypatch):
    monkeypatch.setattr(scraper, "MAX_ARTWORK_BYTES", 1000)
    dl = scraper.ArtworkDownloader(str(tmp_path / "art"))
    meta = lambda: scraper.GameMetadata(source="igdb", source_id="5", name="g", cover_url="https://x.example/c.png")
    _serve(scraper, monkeypatch, b"x" * 400)
    assert Path(asyncio.run(dl.download_artwork(meta(), None)).local_cover).stat().st_size == 400      # under the limit: kept
    for declared in (10 ** 9, None):                    # it says it is huge, or it just never stops
        _serve(scraper, monkeypatch, b"y" * 5000, declared)
        other = scraper.GameMetadata(source="igdb", source_id="6", name="g", cover_url=f"https://x.example/{declared}.png")
        assert asyncio.run(dl.download_artwork(other, None)).local_cover == ""
    assert sorted(p.name for p in (tmp_path / "art" / "covers").iterdir()) == [p.name for p in (tmp_path / "art" / "covers").glob("igdb-5_*")]


def test_a_big_disc_image_is_fingerprinted_from_its_ends_instead_of_read_whole(scraper, tmp_path, monkeypatch):
    import builtins
    folder = tmp_path / "Games" / "ROMs" / "ps2"
    folder.mkdir(parents=True)
    big, other = folder / "Big.iso", folder / "Other.iso"
    for p, tail in ((big, b"A"), (other, b"B")):
        with open(p, "wb") as f:
            f.truncate(300 * 1024 * 1024)               # a sparse 300 MiB disc image
            f.seek(-1, 2)
            f.write(tail)
    read = {"bytes": 0}
    real_open = builtins.open

    class Counting:
        def __init__(self, f):
            self.f = f

        def read(self, n=-1):
            data = self.f.read(n)
            read["bytes"] += len(data)
            return data

        def __getattr__(self, name):
            return getattr(self.f, name)

        def __enter__(self):
            self.f.__enter__()
            return self

        def __exit__(self, *exc):
            return self.f.__exit__(*exc)

    def counting(path, mode="r", *a, **k):
        f = real_open(path, mode, *a, **k)
        return Counting(f) if str(path).endswith(".iso") and "b" in mode else f

    monkeypatch.setattr(builtins, "open", counting)
    roms = scraper.ROMScanner(str(tmp_path / "Games" / "ROMs")).scan()
    assert len(roms) == 2 and read["bytes"] < 80 * 1024 * 1024, read           # not 2 x 2 x 300 MiB
    by_name = {r.filename: r for r in roms}
    assert by_name["Big.iso"].md5 and by_name["Big.iso"].md5 != by_name["Other.iso"].md5     # still tells the games apart


def test_the_launcher_icon_is_one_the_package_installs(tmp_path):
    """Icon=richy-metadata named an icon nothing installed, so the menu showed a blank square."""
    from tests.test_packaging import pkg_build
    icon = [l.split("=", 1)[1] for l in (PKG / "richy-metadata-ui.desktop").read_text().splitlines() if l.startswith("Icon=")][0]
    pkg, _ = pkg_build(PKG, tmp_path)
    svg = pkg / f"usr/share/icons/hicolor/scalable/apps/{icon}.svg"
    assert svg.is_file(), icon
    import xml.etree.ElementTree as ET
    root = ET.parse(svg).getroot()                      # a real, well-formed picture
    assert root.tag.endswith("svg") and root.get("viewBox")


def test_a_rom_moved_to_another_folder_keeps_its_cover_on_the_dock(scraper, tmp_path):
    """The scraper finds a moved ROM again by its hash; the dock looks covers up by path, so the row must follow the file."""
    from richy import library
    old, new = tmp_path / "Games/ROMs/snes/Zelda.sfc", tmp_path / "Games/ROMs/snes/RPG/Zelda.sfc"
    old.parent.mkdir(parents=True)
    old.write_bytes(b"rom")
    cover = tmp_path / "zelda.png"
    cover.write_bytes(b"png")
    cache = scraper.MetadataCache()
    cache.set(str(old), "h1", scraper.GameMetadata(source="igdb", source_id="42", name="Zelda", local_cover=str(cover)))
    new.parent.mkdir(parents=True)
    old.rename(new)
    assert cache.get(str(new), "h1").name == "Zelda"                      # found by hash, as before
    assert library.cover_for(cache.db_path, new) == str(cover)            # and now the dock finds it by the new path
    assert [p for p, _ in cache.get_all()] == [str(new)]                  # one row, not a stale one plus a new one


def test_a_copy_of_a_rom_gets_its_own_row_and_the_original_keeps_its_cover(scraper, tmp_path):
    from richy import library
    a, b = tmp_path / "Games/ROMs/snes/Zelda.sfc", tmp_path / "Games/ROMs/snes/Zelda copy.sfc"
    a.parent.mkdir(parents=True)
    a.write_bytes(b"rom")
    b.write_bytes(b"rom")
    cover = tmp_path / "zelda.png"
    cover.write_bytes(b"png")
    cache = scraper.MetadataCache()
    cache.set(str(a), "h1", scraper.GameMetadata(source="igdb", source_id="42", name="Zelda", local_cover=str(cover)))
    assert cache.get(str(b), "h1").name == "Zelda"
    assert library.cover_for(cache.db_path, a) == str(cover) and library.cover_for(cache.db_path, b) == str(cover)
    assert sorted(p for p, _ in cache.get_all()) == sorted([str(a), str(b)])


def test_looking_a_rom_up_by_hash_never_overwrites_another_roms_row(scraper, tmp_path):
    a, b = tmp_path / "a.sfc", tmp_path / "b.sfc"
    b.write_bytes(b"rom")
    cache = scraper.MetadataCache()
    cache.set(str(a), "h1", scraper.GameMetadata(source="igdb", source_id="1", name="A"))        # a.sfc is gone
    cache.set(str(b), "h1", scraper.GameMetadata(source="igdb", source_id="2", name="B"))        # b.sfc has its own row
    assert cache.get(str(b), "h1").name == "B"                                         # its own row wins over a stale one
    assert {p: m.name for p, m in cache.get_all()} == {str(a): "A", str(b): "B"}


def test_a_different_rom_saved_over_the_same_file_name_is_not_given_the_old_games_metadata(scraper, tmp_path):
    rom = tmp_path / "Game.sfc"
    rom.write_bytes(b"new")
    cache = scraper.MetadataCache()
    cache.set(str(rom), "old-hash", scraper.GameMetadata(source="igdb", source_id="1", name="Old Game"))
    assert cache.get(str(rom), "new-hash") is None                   # new content: look it up again
    assert cache.get(str(rom), "old-hash").name == "Old Game"
    assert cache.get(str(rom)).name == "Old Game"                    # a path-only lookup (the dock) still works


# ---- which provider, and looking a game up again ----------------------------------------------------------------------

def _provider(scraper, name, asked, found=True):
    class P(scraper.MetadataProvider):
        def get_name(self):
            return name

        async def search(self, query, system=""):
            asked.append(name)
            return [scraper.GameMetadata(source=name, source_id="1", name="Zelda", description=f"from {name}")] if found else []
    return P()


def test_a_named_provider_is_the_only_one_asked_and_refresh_goes_past_the_saved_copy(scraper, tmp_path):
    asked, manager = [], scraper.MetadataManager({})
    manager.providers = [_provider(scraper, "igdb", asked), _provider(scraper, "mobygames", asked)]
    rom = scraper.ROMInfo(path=str(make_snes_rom(tmp_path)), filename="Zelda.sfc", extension=".sfc", size=1, md5="h",
                          system="snes", name="Zelda")

    def fetch(*a, **kw):
        asked.clear()
        return asyncio.run(manager.fetch_metadata(rom, *a, **kw)).source, list(asked)
    assert fetch() == ("igdb", ["igdb"])
    assert fetch() == ("igdb", [])                                      # saved
    assert fetch("MobyGames") == ("mobygames", ["mobygames"])           # saved, but from another provider
    assert fetch(force=True) == ("igdb", ["igdb"])
    manager.providers = [_provider(scraper, "igdb", asked, found=False)]
    assert fetch(force=True) == ("igdb", ["igdb"])                      # nothing online: the saved details are kept


def test_fetch_command_honours_rom_and_provider(scraper, tmp_path, monkeypatch, capsys):
    zelda = make_snes_rom(tmp_path)
    make_snes_rom(tmp_path, "Metroid.sfc").write_bytes(b"other")
    asked = []
    monkeypatch.setattr(scraper.MetadataManager, "_init_providers", lambda self: self.providers.extend(
        [_provider(scraper, "igdb", asked), _provider(scraper, "mobygames", asked)]))

    def run(*args):
        monkeypatch.setattr(sys, "argv", ["richy-metadata", *args])
        asyncio.run(scraper.main())
    run("fetch", "--rom", str(zelda), "--provider", "mobygames")
    assert asked == ["mobygames"]
    assert [(p, m.source) for p, m in scraper.MetadataCache().get_all()] == [(str(zelda), "mobygames")]
    for bad in (["--provider", "nope"], ["--rom", str(tmp_path / "missing.sfc")]):
        with pytest.raises(SystemExit) as e:
            run("fetch", *bad)
        assert "richy-metadata:" in str(e.value)


def test_mobygames_is_asked_for_the_platform_by_number(scraper):
    p = scraper.MobyGamesProvider({"mobygames_key": "k"})
    p.session = RoutedSession(lambda *a: {"games": []})
    asyncio.run(p.search("Zelda", "snes"))
    assert p.session.calls[0][2]["platform"] == 15
    assert set(p.PLATFORM_IDS) == set(scraper.ROMScanner.SYSTEM_EXTS)


def test_the_scanner_accepts_every_kind_of_file_the_dock_shows(scraper):
    from richy.systems import SYSTEMS
    for s in SYSTEMS.values():
        assert set(s.exts) | {".zip"} <= set(scraper.ROMScanner.SYSTEM_EXTS[s.id]), s.id
    assert ".chd" in scraper.ROMScanner.SYSTEM_EXTS["ps1"] and ".rvz" in scraper.ROMScanner.SYSTEM_EXTS["wii"]
