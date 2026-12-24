"""Asks the real box art server for one well-known game per system. Exits 1 when a system finds nothing (a renamed folder, say)."""
import asyncio
import importlib.util
import sys
from pathlib import Path

GAMES = {"nes": "Super Mario Bros. 3 (USA)", "snes": "Super Metroid (Japan, USA) (En,Ja)", "gb": "Tetris (World) (Rev 1)",
         "gbc": "Pokemon - Crystal Version (USA, Europe) (Rev 1)", "gba": "Metroid Fusion (USA)", "nds": "Mario Kart DS (USA)",
         "n64": "Super Mario 64 (USA)", "gamecube": "Super Mario Sunshine (USA)", "wii": "Super Mario Galaxy (USA)",
         "genesis": "Sonic The Hedgehog 2 (World)", "ps1": "Crash Bandicoot (USA)", "ps2": "God of War (USA)",
         "psp": "Patapon (USA)", "vita": "Persona 4 Golden (USA)", "xbox": "Halo - Combat Evolved (USA)"}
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
    """What the server answers, so that a failure can be told apart from a wrong name."""
    url = f"{scraper.LibretroProvider.BASE_URL}/Nintendo_-_Game_Boy/HEAD/Named_Boxarts/Tetris%20%28World%29%20%28Rev%201%29.png"
    async with scraper.aiohttp.ClientSession() as session:
        async with session.get(url) as r:
            print(url, r.status, dict(r.headers), (await r.content.read(300)), flush=True)


sys.exit(1 if asyncio.run(main()) else 0)
