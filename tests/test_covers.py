"""Covers that arrive by themselves: names, a lookup against a real (local) web server, and what the dock shows."""
import asyncio
import importlib.util
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
pytest.importorskip("aiohttp")
ROOT = Path(__file__).parent.parent
OUT = Path(os.environ.get("RICHY_RENDER_DIR", "/tmp/richy-render"))
PNG = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010806000000"
                    "1f15c4890000000d49444154789c6360606060000000050001a5f645400000000049454e44ae426082")


@pytest.fixture
def scraper(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    spec = importlib.util.spec_from_file_location("richy_scraper_covers", ROOT / "pkgs/richy-metadata/scraper/metadata.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.LibretroProvider.REGIONS = mod.LibretroProvider.REGIONS[:3]
    return mod


@pytest.fixture
def server(scraper, monkeypatch):
    """A stand-in for the box art server. `pictures` maps a path to its bytes; `asked` lists (method, path)."""
    class Handler(BaseHTTPRequestHandler):
        def answer(self):
            path = unquote(self.path)
            srv.asked.append((self.command, path))
            body = srv.pictures.get(path)
            self.send_response(srv.broken or (200 if body else 404))
            self.send_header("Content-Type", "image/png" if body and body.startswith(b"\x89PNG") else "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body or b"")))
            self.end_headers()
            if self.command == "GET" and body:
                self.wfile.write(body)
        do_GET = do_HEAD = answer

        def log_message(self, *a):
            pass
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    srv.pictures, srv.asked, srv.broken = {}, [], 0
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setattr(scraper.LibretroProvider, "BASE_URL", f"http://127.0.0.1:{srv.server_port}")
    yield srv
    srv.shutdown()
    srv.server_close()


def rom(home, system, name, data=b"rom"):
    p = home / "Games/ROMs" / system / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data + name.encode())
    return p


def auto(scraper, config=None):
    return asyncio.run(scraper.fetch_missing_covers(config or {}))


def dock_covers():
    from richy import library
    env = library.Paths.default()
    return {i["title"]: i["icon"] for i in library.scan_roms(env.rom_root, env.metadata_db)}


def test_names_to_try_start_with_the_file_name_and_follow_the_collections_rules(scraper):
    names = scraper.LibretroProvider.candidates
    assert names("Tetris (World) (Rev 1)")[0] == "Tetris (World) (Rev 1)"
    assert "Tetris (USA)" in names("Tetris (World) (Rev 1)")
    assert names("Mario & Luigi (USA)")[0] == "Mario _ Luigi (USA)"
    assert "Legend of Zelda, The - A Link to the Past (USA)" in names("The Legend of Zelda - A Link to the Past")
    assert "Super Mario World (USA)" in names("super_mario_world")
    assert "Lord of the Rings, The (USA)" in names("the lord of the rings")
    assert all("/" not in n for n in names("../../etc/passwd"))


def test_every_system_the_scanner_knows_has_a_folder(scraper):
    assert set(scraper.LibretroProvider.FOLDERS) == set(scraper.ROMScanner.SYSTEM_EXTS)


def test_covers_appear_on_the_dock_without_any_setup(scraper, server, tmp_path):
    rom(tmp_path, "gb", "Tetris (World) (Rev 1).gb")
    rom(tmp_path, "snes", "The Quiet Forge.sfc")
    rom(tmp_path, "nes", "My Homebrew.nes")
    server.pictures = {"/Nintendo_-_Game_Boy/HEAD/Named_Boxarts/Tetris (World) (Rev 1).png": PNG,
                       "/Nintendo_-_Super_Nintendo_Entertainment_System/HEAD/Named_Boxarts/Quiet Forge, The (USA).png": PNG}
    assert auto(scraper) == 2
    covers = dock_covers()
    assert [t for t, c in covers.items() if c] and sum(bool(c) for c in covers.values()) == 2, covers
    assert all(Path(c).read_bytes() == PNG for c in covers.values() if c)
    server.asked.clear()
    assert auto(scraper) == 0 and server.asked == []                  # the found ones are kept, the unknown one is not asked again yet


def test_without_a_connection_nothing_is_written_off_as_missing(scraper, server, tmp_path, monkeypatch):
    monkeypatch.setattr(scraper.asyncio, "sleep", lambda s, _real=asyncio.sleep: _real(0))
    rom(tmp_path, "gb", "Tetris (World).gb")
    server.pictures = {"/Nintendo_-_Game_Boy/HEAD/Named_Boxarts/Tetris (World).png": PNG}
    server.broken = 503
    assert auto(scraper) == 0
    assert json.loads((tmp_path / ".local/share/richyos/covers-missing.json").read_text()) == {}
    server.broken = 0
    assert auto(scraper) == 1


def test_a_link_to_another_releases_picture_is_followed(scraper, server, tmp_path):
    rom(tmp_path, "gb", "Tetris (Japan).gb")
    folder = "/Nintendo_-_Game_Boy/HEAD/Named_Boxarts/"
    server.pictures = {folder + "Tetris (Japan).png": b"Tetris (World).png", folder + "Tetris (World).png": PNG}
    assert auto(scraper) == 1
    assert [Path(c).read_bytes() for c in dock_covers().values()] == [PNG]


def test_it_can_be_switched_off(scraper, server, tmp_path):
    rom(tmp_path, "gb", "Tetris (World).gb")
    assert auto(scraper, {"providers": {"libretro": {"enabled": False}}}) == 0 and server.asked == []


def test_details_that_came_without_a_picture_keep_their_text_and_gain_a_cover(scraper, server, tmp_path):
    path = rom(tmp_path, "gb", "Tetris (World).gb")
    cache = scraper.MetadataCache()
    cache.set(str(path), "", scraper.GameMetadata(source="igdb", source_id="7", name="Tetris", description="Falling blocks"))
    server.pictures = {"/Nintendo_-_Game_Boy/HEAD/Named_Boxarts/Tetris (World).png": PNG}
    assert auto(scraper) == 1
    meta = cache.get(str(path))
    assert meta.description == "Falling blocks" and meta.source == "igdb" and Path(meta.local_cover).is_file()


# ---- the dock asks for them -------------------------------------------------------------------------------------------
class FakeProc:
    code = None

    def poll(self):
        return self.code


def retro(*items):
    return [{"id": "retro", "items": [{"id": i, "icon": icon} for i, icon in items]}]


def test_the_dock_asks_once_for_the_same_games_and_again_for_new_ones():
    from richy.xmb.covers import AGAIN_AFTER, COMMAND, CoverFinder
    started, now = [], [1000.0]
    proc = FakeProc()
    finder = CoverFinder(popen=lambda argv, **kw: started.append(argv) or proc, clock=lambda: now[0])
    assert not finder.check(retro(("rom:a", "/a.png"), ("vita:X", "")))        # nothing that could be looked up
    assert finder.check(retro(("rom:a", ""))) and started == [list(COMMAND)]
    assert not finder.check(retro(("rom:a", ""), ("rom:b", "")))               # still running
    proc.code = 0
    assert finder.check(retro(("rom:a", ""), ("rom:b", "")))
    assert not finder.check(retro(("rom:b", "")))
    now[0] += AGAIN_AFTER + 1
    assert finder.check(retro(("rom:b", "")))


def test_a_missing_scraper_does_not_hurt_the_dock():
    from richy.xmb.covers import CoverFinder

    def gone(argv, **kw):
        raise FileNotFoundError(argv[0])
    assert CoverFinder(popen=gone).check(retro(("rom:a", ""))) is False


def test_an_installed_vita_game_shows_its_own_picture(tmp_path):
    from richy import library
    icon = tmp_path / "ux0/app/PCSA00001/sce_sys/icon0.png"
    icon.parent.mkdir(parents=True)
    icon.write_bytes(PNG)
    assert library.scan_vita(tmp_path)[0]["icon"] == str(icon)


def test_covers_are_drawn_in_the_list_and_large_in_the_full_menu(tmp_path):
    pytest.importorskip("PySide6")
    from PySide6.QtCore import QObject, Qt
    from PySide6.QtGui import QColor, QFont, QImage, QLinearGradient, QPainter
    from richy.xmb import app as xmb
    OUT.mkdir(exist_ok=True)
    c = xmb.create_app(demo=True, size=(1280, 720))
    try:
        items = c.host._cats[2]["items"]
        for n, it in enumerate(items[:5]):                                      # the last one stays without a cover
            w, h = ((600, 840), (840, 600), (600, 840), (840, 600), (700, 700))[n]
            img, p = QImage(w, h, QImage.Format.Format_RGB32), None
            p = QPainter(img)
            g = QLinearGradient(0, 0, w, h)
            g.setColorAt(0, QColor.fromHsv(n * 67 % 360, 200, 250))
            g.setColorAt(1, QColor.fromHsv((n * 67 + 50) % 360, 240, 90))
            p.fillRect(0, 0, w, h, g)
            p.setPen(QColor("white"))
            p.setFont(QFont("Inter Display", 60, QFont.Weight.Black))
            p.drawText(img.rect().adjusted(40, 40, -40, -40), Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, it["title"].upper())
            p.end()
            it["icon"] = str(tmp_path / f"{n}.png")
            assert img.save(it["icon"])
        c.host.categoriesChanged.emit()
        img = xmb.render(c, mode="dock", popup=True, cat=2)
        img.save(str(OUT / "covers-list.png"))
        # somewhere in the list's picture column there is the first cover's red
        def reds(im, x0, x1, y0, y1):
            return sum(1 for x in range(x0, x1, 4) for y in range(y0, y1, 4)
                       if im.pixelColor(x, y).red() > 180 and im.pixelColor(x, y).blue() < 110 and im.pixelColor(x, y).green() < 160)
        assert reds(img, 460, 560, 80, 260) > 20
        full = xmb.render(c, mode="full", cat=2)
        full.save(str(OUT / "covers-full.png"))
        assert c.root.findChild(QObject, "bigCover").property("art") == items[0]["icon"]
        assert reds(full, int(full.width() * .7), full.width() - 4, int(full.height() * .4), int(full.height() * .9)) > 400
        xmb.render(c, mode="full", cat=2, sel=5)
        assert c.root.findChild(QObject, "bigCover").property("art") == ""
    finally:
        c.close()
