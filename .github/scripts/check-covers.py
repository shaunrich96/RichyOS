"""Asks the real box art server for one well-known game per system. Exits 1 when a system finds nothing (a renamed folder, say)."""
import asyncio
import importlib.util
import sys
from pathlib import Path

GAMES = {"nes": "Super Mario Bros. 3 (USA)", "snes": "Super Metroid (Japan, USA) (En,Ja)", "gb": "Tetris (World) (Rev 1)",
         "gbc": "Pokemon - Crystal Version (USA, Europe) (Rev 1)", "gba": "Metroid Fusion (USA)", "nds": "Mario Kart DS (USA)",
         "n64": "Super Mario 64 (USA)", "gamecube": "Super Mario Sunshine (USA)", "wii": "Super Mario Galaxy (USA)",
         "genesis": "Sonic The Hedgehog 2 (World)", "ps1": "Crash Bandicoot (USA)", "ps2": "God of War (USA)",
         "psp": "Patapon (USA)", "vita": "Gravity Rush (USA)", "xbox": "Halo - Combat Evolved (USA)"}
spec = importlib.util.spec_from_file_location("metadata", Path(__file__).parents[2] / "pkgs/richy-metadata/scraper/metadata.py")
scraper = importlib.util.module_from_spec(spec)
spec.loader.exec_module(scraper)


async def main():
    provider, bad = scraper.LibretroProvider(), 0
    async with provider:
        for system, name in GAMES.items():
            found = await provider.search(name, system)
            print(f"{system:9} {found[0].cover_url if found else 'NO ANSWER' if provider.offline else 'nothing for ' + name}")
            bad += not found
    if bad:
        await explain()
    return bad


async def explain():
    """What the servers answer, so that a failure can be told apart from a wrong name."""
    folder, name = "Nintendo%20-%20Game%20Boy", "Tetris%20%28World%29%20%28Rev%201%29.png"
    urls = [f"https://thumbnails.libretro.com/{folder}/Named_Boxarts/{name}", f"http://thumbnails.libretro.com/{folder}/Named_Boxarts/{name}",
            f"https://thumbnails.libretro.com/{folder}/Named_Boxarts/", "https://thumbnails.libretro.com/",
            f"https://raw.githubusercontent.com/libretro-thumbnails/Nintendo_-_Game_Boy/master/Named_Boxarts/{name}"]
    for agent in (None, "richy-metadata/1.0"):
        async with scraper.aiohttp.ClientSession(headers={"User-Agent": agent} if agent else None) as session:
            for url in urls:
                for method in ("HEAD", "GET"):
                    try:
                        async with session.request(method, url) as r:
                            body = await r.content.read(300)
                            print(agent, method, url, r.status, dict(r.headers), body[:300], flush=True)
                    except Exception as e:
                        print(agent, method, url, repr(e), flush=True)

sys.exit(1 if asyncio.run(main()) else 0)
