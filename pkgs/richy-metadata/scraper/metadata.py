#!/usr/bin/env python3
"""
richy-metadata — Game metadata scraper for RichyOS.
Fetches artwork, descriptions, ratings from multiple sources.
Supports the libretro box art collection (no key needed), IGDB, TheGamesDB, ScreenScraper, SteamGridDB, MobyGames.
"""
import os
import sys
import json
import sqlite3
import hashlib
import asyncio
import aiohttp
import logging
from pathlib import Path
from typing import Dict, List, Optional, Any, Tuple
from dataclasses import dataclass, asdict
from datetime import datetime
from difflib import SequenceMatcher
from abc import ABC, abstractmethod

# ============================================================
# Data Models
# ============================================================

@dataclass
class GameMetadata:
    """Complete game metadata from any source."""
    # Identification
    source: str                    # "igdb", "thegamesdb", "screen_scraper", etc.
    source_id: str                 # ID in the source database
    name: str
    alternative_names: List[str] = None
    
    # Core info
    description: str = ""
    release_date: str = ""
    developers: List[str] = None
    publishers: List[str] = None
    genres: List[str] = None
    platforms: List[str] = None
    players: str = ""
    rating: float = 0.0            # 0-100
    rating_count: int = 0
    
    # Artwork URLs
    cover_url: str = ""
    cover_thumb_url: str = ""
    background_url: str = ""
    banner_url: str = ""
    screenshot_urls: List[str] = None
    logo_url: str = ""
    icon_url: str = ""
    
    # Alternative artwork (for user selection)
    alternative_covers: List[Dict] = None  # [{"url": "", "width": 0, "height": 0, "source": ""}]
    alternative_backgrounds: List[Dict] = None
    alternative_logos: List[Dict] = None
    
    # Local paths (after download)
    local_cover: str = ""
    local_background: str = ""
    local_logo: str = ""
    local_screenshots: List[str] = None
    
    # ROM matching
    matched_rom_path: str = ""
    matched_by: str = ""           # "filename", "hash", "manual"
    confidence: float = 0.0        # 0-1
    
    # Timestamps
    fetched_at: str = ""
    updated_at: str = ""
    
    def __post_init__(self):
        if self.alternative_names is None:
            self.alternative_names = []
        if self.developers is None:
            self.developers = []
        if self.publishers is None:
            self.publishers = []
        if self.genres is None:
            self.genres = []
        if self.platforms is None:
            self.platforms = []
        if self.screenshot_urls is None:
            self.screenshot_urls = []
        if self.alternative_covers is None:
            self.alternative_covers = []
        if self.alternative_backgrounds is None:
            self.alternative_backgrounds = []
        if self.alternative_logos is None:
            self.alternative_logos = []
        if self.local_screenshots is None:
            self.local_screenshots = []
        if not self.fetched_at:
            self.fetched_at = datetime.now().isoformat()
        if not self.updated_at:
            self.updated_at = datetime.now().isoformat()

    def to_dict(self) -> Dict:
        return asdict(self)
    
    @classmethod
    def from_dict(cls, data: Dict) -> 'GameMetadata':
        known = cls.__dataclass_fields__                       # a row saved by another version may carry extra keys
        return cls(**{k: v for k, v in data.items() if k in known})

@dataclass
class ROMInfo:
    """Information about a ROM file."""
    path: str
    filename: str
    extension: str
    size: int
    crc32: str = ""
    md5: str = ""
    sha1: str = ""
    system: str = ""
    name: str = ""  # Cleaned filename


# ============================================================
# Provider Base Class
# ============================================================

class MetadataProvider(ABC):
    """Base class for metadata providers."""
    
    def __init__(self, config: Dict = None):
        self.config = config or {}
        self.session: Optional[aiohttp.ClientSession] = None
        self.rate_limit = 0.1  # seconds between requests
        self.last_request = 0
        self.max_retries = 3
        self.base_retry_delay = 1.0  # seconds
        self._users = 0              # lookups inside "async with provider" right now; they share one session
    
    async def __aenter__(self):
        # Use a single session with connection pooling.  Several lookups run at once on the same provider, so the first one
        # in opens the session and the last one out closes it (one lookup used to close the session under the others).
        self._users += 1
        if self.session is None:
            connector = aiohttp.TCPConnector(limit=10, limit_per_host=5)
            timeout = aiohttp.ClientTimeout(total=30)
            self.session = aiohttp.ClientSession(connector=connector, timeout=timeout)
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        self._users -= 1
        if self._users <= 0 and self.session is not None:
            session, self.session = self.session, None
            await session.close()
    
    @abstractmethod
    async def search(self, query: str, system: str = "") -> List[GameMetadata]:
        """Search for games matching query."""
        pass
    
    async def search_rom(self, rom: "ROMInfo") -> List[GameMetadata]:
        """Search for one ROM.  A provider that can use more than the cleaned title overrides this."""
        return await self.search(rom.name, rom.system)
    
    @abstractmethod
    def get_name(self) -> str:
        """Return provider name."""
        pass
    
    async def _rate_limit(self):
        now = asyncio.get_event_loop().time()
        elapsed = now - self.last_request
        if elapsed < self.rate_limit:
            await asyncio.sleep(self.rate_limit - elapsed)
        self.last_request = asyncio.get_event_loop().time()
    
    async def _request_with_retry(self, request_func, *args, **kwargs):
        """Execute request with exponential backoff retry."""
        last_exception = None
        for attempt in range(self.max_retries):
            try:
                return await request_func(*args, **kwargs)
            except (aiohttp.ClientError, asyncio.TimeoutError) as e:
                last_exception = e
                if attempt < self.max_retries - 1:
                    delay = self.base_retry_delay * (2 ** attempt)
                    await asyncio.sleep(delay)
                else:
                    raise
        raise last_exception
    
    def _normalize_name(self, name: str) -> str:
        """Normalize game name for matching."""
        import re
        # Remove region tags, version numbers, etc.
        name = re.sub(r'\([^)]*\)', '', name)  # Remove (USA), (Europe), etc.
        name = re.sub(r'\[[^\]]*\]', '', name)  # Remove [v1.0], [!], etc.
        name = re.sub(r'[^\w\s-]', '', name)    # Remove special chars
        name = re.sub(r'\s+', ' ', name).strip().lower()
        return name
    
    def _similarity(self, a: str, b: str) -> float:
        """Calculate similarity between two strings."""
        return SequenceMatcher(None, self._normalize_name(a), self._normalize_name(b)).ratio()
    
    def _match_rom_to_results(self, rom: ROMInfo, results: List[GameMetadata]) -> List[Tuple[GameMetadata, float]]:
        """Match ROM to search results with confidence scores."""
        matches = []
        rom_name = rom.name or Path(rom.filename).stem
        rom_clean = self._normalize_name(rom_name)
        
        for result in results:
            best_score = 0.0
            # Check main name
            score = self._similarity(rom_clean, result.name)
            best_score = max(best_score, score)
            
            # Check alternative names
            for alt in result.alternative_names:
                score = self._similarity(rom_clean, alt)
                best_score = max(best_score, score)
            
            if best_score > 0.5:  # Minimum threshold
                matches.append((result, best_score))
        
        matches.sort(key=lambda x: x[1], reverse=True)
        return matches


# ============================================================
# IGDB Provider (requires Twitch OAuth)
# ============================================================

class IGDBProvider(MetadataProvider):
    """IGDB.com metadata provider."""
    
    # IGDB platform ids.  NES 18, SNES 19, DS 20, GameCube 21, GBC 22, GBA 24, Genesis 29, GB 33 and PSP 38 were checked
    # against a published list of IGDB platforms; N64 4, Wii 5, PS1 7, PS2 8, Xbox 11 and Vita 46 are from memory.
    PLATFORM_IDS = {"nes": 18, "snes": 19, "genesis": 29, "n64": 4, "ps1": 7, "ps2": 8, "psp": 38, "vita": 46,
                    "gb": 33, "gbc": 22, "gba": 24, "nds": 20, "wii": 5, "gamecube": 21, "xbox": 11}
    
    def __init__(self, config: Dict = None):
        super().__init__(config)
        self.client_id = config.get("igdb_client_id", "") if config else ""
        self.client_secret = config.get("igdb_client_secret", "") if config else ""
        self.access_token = ""
        self.token_expires = 0
        self._token_lock = asyncio.Lock()
    
    def get_name(self) -> str:
        return "igdb"
    
    async def _get_token(self):
        async with self._token_lock:
            if self.access_token and asyncio.get_event_loop().time() < self.token_expires:
                return
            
            if not self.client_id or not self.client_secret:
                raise ValueError("IGDB credentials not configured")
            
            url = "https://id.twitch.tv/oauth2/token"
            data = {
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "grant_type": "client_credentials"
            }
            
            async with self.session.post(url, data=data) as resp:
                data = await resp.json()
                self.access_token = data["access_token"]
                self.token_expires = asyncio.get_event_loop().time() + data["expires_in"] - 60
    
    async def search(self, query: str, system: str = "") -> List[GameMetadata]:
        await self._get_token()
        await self._rate_limit()
        
        # Build IGDB query
        fields = "name,summary,first_release_date,genres.name,platforms.name,cover.url,screenshots.url,artworks.url,rating,rating_count,involved_companies.company.name,involved_companies.developer,involved_companies.publisher,alternative_names.name"
        
        # IGDB's query language: the search text is a clause of its own (not part of `where`); `where` only filters.
        term = " ".join(query.split()).replace("\\", "\\\\").replace('"', '\\"')
        clauses = [f'search "{term}";', f"fields {fields};"]
        platform = self.PLATFORM_IDS.get(system.lower()) if system else None
        if platform:
            clauses.append(f"where platforms = ({platform});")
        clauses.append("limit 20;")
        query_str = " ".join(clauses)
        
        headers = {
            "Client-ID": self.client_id,
            "Authorization": f"Bearer {self.access_token}",
            "Accept": "application/json"
        }
        
        url = "https://api.igdb.com/v4/games"
        
        async def _do_request():
            async with self.session.post(url, headers=headers, data=query_str) as resp:
                if resp.status != 200:
                    logging.error(f"IGDB search failed: {resp.status}")
                    return []
                return await resp.json()
        
        try:
            data = await self._request_with_retry(_do_request)
        except Exception as e:
            logging.error(f"IGDB request error: {e}")
            return []
        
        results = []
        for game in data:
            meta = GameMetadata(
                source="igdb",
                source_id=str(game.get("id", "")),
                name=game.get("name", ""),
                alternative_names=[alt.get("name", "") for alt in game.get("alternative_names", [])],
                description=game.get("summary", ""),
                release_date=str(game.get("first_release_date", "")),
                genres=[g.get("name", "") for g in game.get("genres", [])],
                platforms=[p.get("name", "") for p in game.get("platforms", [])],
                rating=game.get("rating", 0),
                rating_count=game.get("rating_count", 0),
            )
            
            # Developers/Publishers
            for ic in game.get("involved_companies", []):
                company = ic.get("company", {}).get("name", "")
                if ic.get("developer"):
                    meta.developers.append(company)
                if ic.get("publisher"):
                    meta.publishers.append(company)
            
            # Cover
            cover = game.get("cover", {})
            if cover:
                url = cover.get("url", "")
                if url:
                    meta.cover_url = "https:" + url.replace("t_thumb", "t_cover_big")
                    meta.cover_thumb_url = "https:" + url
                    # Alternative covers
                    meta.alternative_covers.append({
                        "url": "https:" + url.replace("t_thumb", "t_cover_big"),
                        "width": 1200, "height": 1600, "source": "igdb"
                    })
            
            # Screenshots
            for shot in game.get("screenshots", []):
                url = shot.get("url", "")
                if url:
                    meta.screenshot_urls.append("https:" + url.replace("t_thumb", "t_1080p"))
            
            # Artworks (backgrounds/logos)
            for art in game.get("artworks", []):
                url = art.get("url", "")
                if url:
                    meta.alternative_backgrounds.append({
                        "url": "https:" + url.replace("t_thumb", "t_1080p"),
                        "source": "igdb"
                    })
            
            meta.fetched_at = datetime.now().isoformat()
            results.append(meta)
        
        return results


# ============================================================
# TheGamesDB Provider (free API)
# ============================================================

class TheGamesDBProvider(MetadataProvider):
    """TheGamesDB.net metadata provider (free)."""
    
    BASE_URL = "https://api.thegamesdb.net/v1.1"
    
    def __init__(self, config: Dict = None):
        super().__init__(config)
        self.api_key = config.get("thegamesdb_key", "") if config else ""
    
    def get_name(self) -> str:
        return "thegamesdb"
    
    async def search(self, query: str, system: str = "") -> List[GameMetadata]:
        if not self.api_key:
            return []
        
        await self._rate_limit()
        
        # include=boxart asks for the cover pictures, which come back in a separate "include" block, not inside each game.
        # (The old code also sent a platform *name*; the service filters by platform id, so it is left out.)
        params = {
            "apikey": self.api_key,
            "name": query,
            "include": "boxart",
            "fields": "overview",
        }
        
        url = f"{self.BASE_URL}/Games/ByGameName"
        
        async def _do_request():
            async with self.session.get(url, params=params) as resp:
                if resp.status != 200:
                    return []
                return await resp.json()
        
        try:
            data = await self._request_with_retry(_do_request)
        except Exception as e:
            logging.error(f"TheGamesDB error: {e}")
            return []
        
        results = []
        for game in data.get("data", {}).get("games", []):
            meta = GameMetadata(
                source="thegamesdb",
                source_id=str(game.get("id", "")),
                name=game.get("game_title", ""),
                description=game.get("overview", ""),
                release_date=game.get("release_date", ""),
                developers=[game.get("developer", "")] if game.get("developer") else [],
                publishers=[game.get("publisher", "")] if game.get("publisher") else [],
                genres=[game.get("genre", "")] if game.get("genre") else [],
            )
            
            # Artwork: data["include"]["boxart"] has "base_url" and, per game id, a list of pictures with a side and a file name
            boxart = (data.get("include") or {}).get("boxart") if isinstance(data.get("include"), dict) else None
            boxart = boxart if isinstance(boxart, dict) else {}
            base_url = (boxart.get("base_url") or {}).get("original") or "https://cdn.thegamesdb.net/images/original/"
            pictures = (boxart.get("data") or {}).get(str(game.get("id")), [])
            for box in pictures if isinstance(pictures, list) else []:
                if box.get("side") == "front" and box.get("filename") and not meta.cover_url:
                    meta.cover_url = base_url.rstrip("/") + "/" + str(box["filename"]).lstrip("/")
                    meta.alternative_covers.append({"url": meta.cover_url, "source": "thegamesdb"})
            
            if game.get("fanart"):
                for fan in game["fanart"]:
                    meta.alternative_backgrounds.append({
                        "url": f"{base_url}/fanart/{fan['filename']}", "source": "thegamesdb"
                    })
            
            if game.get("clearlogo"):
                meta.logo_url = f"{base_url}/clearlogo/{game['clearlogo'][0]['filename']}"
            
            meta.fetched_at = datetime.now().isoformat()
            results.append(meta)
        
        return results


# ============================================================
# ScreenScraper Provider (free for personal use)
# ============================================================

class ScreenScraperProvider(MetadataProvider):
    """ScreenScraper.fr metadata provider."""
    
    BASE_URL = "https://www.screenscraper.fr/api2"
    
    def __init__(self, config: Dict = None):
        super().__init__(config)
        self.dev_id = config.get("screenscraper_dev_id", "") if config else ""
        self.dev_password = config.get("screenscraper_dev_password", "") if config else ""
        self.user_id = config.get("screenscraper_user_id", "") if config else ""
        self.user_password = config.get("screenscraper_user_password", "") if config else ""
    
    def get_name(self) -> str:
        return "screen_scraper"
    
    async def search(self, query: str, system: str = "") -> List[GameMetadata]:
        # ScreenScraper uses XML-RPC style API, simplified here
        # In reality, you'd use their XML API
        return []


# ============================================================
# SteamGridDB Provider (artwork focused)
# ============================================================

class SteamGridDBProvider(MetadataProvider):
    """SteamGridDB.com for high-quality artwork."""
    
    BASE_URL = "https://www.steamgriddb.com/api/v2"
    
    def __init__(self, config: Dict = None):
        super().__init__(config)
        self.api_key = config.get("steamgriddb_key", "") if config else ""
    
    def get_name(self) -> str:
        return "steamgriddb"
    
    async def search(self, query: str, system: str = "") -> List[GameMetadata]:
        if not self.api_key:
            return []
        
        await self._rate_limit()
        
        headers = {"Authorization": f"Bearer {self.api_key}"}
        
        # Search for game
        from urllib.parse import quote
        url = f"{self.BASE_URL}/search/autocomplete/{quote(query, safe='')}"
        
        async def _do_search():
            async with self.session.get(url, headers=headers) as resp:
                if resp.status != 200:
                    return []
                return await resp.json()
        
        try:
            data = await self._request_with_retry(_do_search)
        except Exception:
            return []
        
        results = []
        for game in data.get("data", [])[:10]:
            # Get grids for this game
            game_id = game.get("id")
            grids = await self._get_grids(game_id, headers)
            
            meta = GameMetadata(
                source="steamgriddb",
                source_id=str(game_id),
                name=game.get("name", ""),
            )
            
            for grid in grids:
                url = grid.get("url", "")
                if not url:
                    continue
                style = grid.get("style", "")
                width, height = grid.get("width", 0) or 0, grid.get("height", 0) or 0
                if style not in ("hero", "logo") and (style == "vertical" or height > width):    # a portrait picture is a cover
                    meta.alternative_covers.append({
                        "url": url, "width": grid.get("width", 0),
                        "height": grid.get("height", 0), "source": "steamgriddb"
                    })
                elif style == "hero":
                    meta.alternative_backgrounds.append({
                        "url": url, "source": "steamgriddb"
                    })
                elif style == "logo":
                    meta.alternative_logos.append({
                        "url": url, "source": "steamgriddb"
                    })
            
            if meta.alternative_covers:
                meta.cover_url = meta.alternative_covers[0]["url"]
            meta.fetched_at = datetime.now().isoformat()
            results.append(meta)
        
        return results
    
    async def _get_grids(self, game_id: int, headers: Dict) -> List[Dict]:
        url = f"{self.BASE_URL}/grids/game/{game_id}"
        
        async def _do_request():
            async with self.session.get(url, headers=headers) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    return data.get("data", [])
                return []
        
        try:
            return await self._request_with_retry(_do_request)
        except Exception:
            return []


# ============================================================
# MobyGames Provider
# ============================================================

class MobyGamesProvider(MetadataProvider):
    """MobyGames.com metadata provider."""
    
    BASE_URL = "https://api.mobygames.com/v1"
    
    # The service filters by platform id, not by name
    PLATFORM_IDS = {"nes": 22, "snes": 15, "genesis": 16, "n64": 9, "ps1": 6, "ps2": 7, "psp": 46, "vita": 105,
                    "gb": 10, "gbc": 11, "gba": 12, "nds": 44, "wii": 82, "gamecube": 14, "xbox": 13}
    
    def __init__(self, config: Dict = None):
        super().__init__(config)
        self.api_key = config.get("mobygames_key", "") if config else ""
    
    def get_name(self) -> str:
        return "mobygames"
    
    async def search(self, query: str, system: str = "") -> List[GameMetadata]:
        if not self.api_key:
            return []
        
        await self._rate_limit()
        
        params = {"api_key": self.api_key, "title": query, "limit": 20}
        platform = self.PLATFORM_IDS.get(system.lower()) if system else None
        if platform:
            params["platform"] = platform
        
        url = f"{self.BASE_URL}/games"
        
        async def _do_request():
            async with self.session.get(url, params=params) as resp:
                if resp.status != 200:
                    return []
                return await resp.json()
        
        try:
            data = await self._request_with_retry(_do_request)
        except Exception:
            return []
        
        results = []
        for game in data.get("games", []):
            meta = GameMetadata(
                source="mobygames",
                source_id=str(game.get("game_id", "")),
                name=game.get("title", ""),
                description=game.get("description", ""),
                release_date=game.get("first_release_date", ""),
                genres=[g.get("genre_name", "") for g in game.get("genres", [])],
                platforms=[p.get("platform_name", "") for p in game.get("platforms", [])],
            )
            
            # Sample cover
            if game.get("sample_cover", {}).get("image"):
                meta.cover_url = game["sample_cover"]["image"]
                meta.alternative_covers.append({"url": meta.cover_url, "source": "mobygames"})
            
            meta.fetched_at = datetime.now().isoformat()
            results.append(meta)
        
        return results


# ============================================================
# libretro box art (no account or key)
# ============================================================

class LibretroProvider(MetadataProvider):
    """The public box art collection of the libretro project: covers only, found by the ROM's file name.

    The pictures are named after the No-Intro and Redump lists ("Tetris (World) (Rev 1).png"), which most ROMs are too.  For
    others the plain title is tried with the usual region tags.  Only the file name is ever sent.
    Asked at the project's GitHub repositories, one per system: its own server, thumbnails.libretro.com, was empty in December 2026."""

    BASE_URL = "https://raw.githubusercontent.com/libretro-thumbnails"
    FOLDERS = {
        "nes": "Nintendo - Nintendo Entertainment System", "snes": "Nintendo - Super Nintendo Entertainment System",
        "gb": "Nintendo - Game Boy", "gbc": "Nintendo - Game Boy Color", "gba": "Nintendo - Game Boy Advance",
        "nds": "Nintendo - Nintendo DS", "n64": "Nintendo - Nintendo 64", "gamecube": "Nintendo - GameCube",
        "wii": "Nintendo - Wii", "genesis": "Sega - Mega Drive - Genesis", "ps1": "Sony - PlayStation",
        "ps2": "Sony - PlayStation 2", "psp": "Sony - PlayStation Portable", "vita": "Sony - PlayStation Vita",
        "xbox": "Microsoft - Xbox",
    }
    REGIONS = ("(USA)", "(World)", "(USA, Europe)", "(Europe)", "(Japan)", "(Japan, USA)", "(Japan, USA) (En)", "(USA, Australia)")

    def __init__(self, config: Dict = None):
        super().__init__(config)
        self.offline = False         # the last lookup got no answer at all, which says nothing about the game

    def get_name(self) -> str:
        return "libretro"

    @classmethod
    def candidates(cls, stem: str) -> List[str]:
        """The picture names to try for a ROM's file name (without its extension), best first."""
        import re
        if " " not in stem:
            stem = stem.replace("_", " ")
        title = re.split(r"\s*[(\[]", stem, maxsplit=1)[0].strip()
        titles = [title]
        if title and title == title.lower():
            small = {"a", "an", "and", "at", "for", "in", "no", "of", "on", "or", "the", "to", "vs"}
            words = title.split()
            titles = [" ".join(w if i and w in small else w[:1].upper() + w[1:] for i, w in enumerate(words))]
        m = re.match(r"(The|A|An) (.+?)( - .+)?$", titles[0])
        if m:                                        # the lists sort by the first real word: "Legend of Zelda, The - ..."
            titles.insert(0, f"{m[2]}, {m[1]}{m[3] or ''}")
        names = [stem.strip()] + [f"{t} {r}" for t in titles if t for r in cls.REGIONS] + titles
        names = [re.sub(r'[&*/:`<>?\\|"]', "_", name) for name in names if name]
        return list(dict.fromkeys(names))

    async def search(self, query: str, system: str = "") -> List[GameMetadata]:
        from urllib.parse import quote
        folder = self.FOLDERS.get(system.lower(), "").replace(" ", "_")
        if not folder:
            return []
        self.offline = False
        base = f"{self.BASE_URL}/{quote(folder)}/HEAD/Named_Boxarts/"

        async def picture_at(url, method="HEAD"):
            """The address of the picture itself, or "" when there is none."""
            async with self.session.request(method, url) as resp:
                if resp.status not in (200, 404):        # refused or broken: that says nothing about the game
                    raise aiohttp.ClientError(f"the server answered {resp.status}")
                if resp.status == 404:
                    return ""
                if resp.headers.get("Content-Type", "").startswith("image/"):
                    return url
                if method == "HEAD":
                    return await picture_at(url, "GET")
                # One picture for several releases: the others are links, which arrive as text naming the real file.
                target = (await resp.content.read(1000)).decode("utf-8", "replace").strip().rsplit("/", 1)[-1]
                return base + quote(target) if target.endswith(".png") else ""

        for name in self.candidates(query):
            await self._rate_limit()
            try:
                url = await self._request_with_retry(picture_at, f"{base}{quote(name)}.png")
            except (aiohttp.ClientError, asyncio.TimeoutError):
                self.offline = True
                return []
            if url:
                return [GameMetadata(source="libretro", source_id=f"{system}-{name}", name=name.split(" (")[0], cover_url=url,
                                     alternative_covers=[{"url": url, "source": "libretro"}])]
        return []

    async def search_rom(self, rom: ROMInfo) -> List[GameMetadata]:
        results = await self.search(Path(rom.filename).stem, rom.system)
        for r in results:
            r.alternative_names.append(rom.name)     # found by its file name, so it is this game however the title is written
        return results


# ============================================================
# Local Cache Database
# ============================================================

class MetadataCache:
    """SQLite cache for metadata."""
    
    def __init__(self, db_path: str = "~/.local/share/richyos/metadata.db"):
        self.db_path = Path(db_path).expanduser()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()
    
    def _init_db(self):
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS metadata (
                    rom_path TEXT PRIMARY KEY,
                    rom_hash TEXT,
                    metadata_json TEXT,
                    provider TEXT,
                    source_id TEXT,
                    matched_by TEXT,
                    confidence REAL,
                    fetched_at TEXT,
                    updated_at TEXT
                )
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_hash ON metadata(rom_hash)
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_provider ON metadata(provider)
            """)
    
    def get(self, rom_path: str, rom_hash: str = "") -> Optional[GameMetadata]:
        """The metadata for a ROM: by its own path first, else (when a hash is given) by hash.

        A hash hit at another path means the file was moved or copied. The dock looks covers up by path, so the row
        follows a moved file (the old path no longer exists) or is copied for a copy (the old one still does)."""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute("SELECT * FROM metadata WHERE rom_path = ?", (rom_path,)).fetchone()
            if row is not None and rom_hash and row["rom_hash"] not in ("", None, rom_hash):
                row = None                 # other content under the same name: not this row's game
            if row is None and rom_hash:
                row = conn.execute("SELECT * FROM metadata WHERE rom_hash = ? ORDER BY updated_at DESC",
                                   (rom_hash,)).fetchone()
                if row is not None and row["rom_path"] != rom_path:
                    if Path(row["rom_path"]).exists():
                        conn.execute(
                            """INSERT OR IGNORE INTO metadata (rom_path, rom_hash, metadata_json, provider, source_id,
                                   matched_by, confidence, fetched_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                            (rom_path, row["rom_hash"], row["metadata_json"], row["provider"], row["source_id"],
                             row["matched_by"], row["confidence"], row["fetched_at"], row["updated_at"]))
                    else:
                        conn.execute("UPDATE OR IGNORE metadata SET rom_path = ? WHERE rom_path = ?",
                                     (rom_path, row["rom_path"]))
            if row and row["metadata_json"]:
                try:
                    meta = GameMetadata.from_dict(json.loads(row["metadata_json"]))
                    meta.matched_rom_path = rom_path       # the saved one is the old place, for a moved or copied file
                    return meta
                except Exception:
                    pass
        return None

    def set(self, rom_path: str, rom_hash: str, metadata: GameMetadata):
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """INSERT OR REPLACE INTO metadata 
                   (rom_path, rom_hash, metadata_json, provider, source_id, matched_by, confidence, fetched_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    rom_path, rom_hash,
                    json.dumps(metadata.to_dict()),
                    metadata.source, metadata.source_id,
                    metadata.matched_by, metadata.confidence,
                    metadata.fetched_at, metadata.updated_at
                )
            )
    
    def update(self, rom_path: str, metadata: GameMetadata):
        """Store changed details (a downloaded cover, an edited name) for a ROM already in the cache, keeping its stored hash.
        A ROM not in the cache yet is added with no hash."""
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.execute(
                """UPDATE metadata SET metadata_json = ?, provider = ?, source_id = ?, matched_by = ?, confidence = ?,
                          updated_at = ? WHERE rom_path = ?""",
                (json.dumps(metadata.to_dict()), metadata.source, metadata.source_id, metadata.matched_by,
                 metadata.confidence, metadata.updated_at, rom_path))
            if cur.rowcount == 0:
                self.set(rom_path, "", metadata)

    def get_all(self) -> List[Tuple[str, GameMetadata]]:
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute("SELECT rom_path, metadata_json FROM metadata").fetchall()
            results = []
            for row in rows:
                try:
                    meta = GameMetadata.from_dict(json.loads(row["metadata_json"]))
                    results.append((row["rom_path"], meta))
                except Exception:
                    pass
            return results


# ============================================================
# Main Metadata Manager
# ============================================================

class MetadataManager:
    """Main coordinator for metadata fetching."""
    
    def __init__(self, config: Dict = None):
        self.config = config or {}
        self.cache = MetadataCache()
        self.providers: List[MetadataProvider] = []
        self._init_providers()
    
    def _init_providers(self):
        # Order matters - first providers tried first.  The config nests each provider's keys under providers.<name>
        # ({"igdb": {"enabled": true, "client_id": ...}}) but the providers read flat names (igdb_client_id), so both
        # spellings are handed over.  Each enabled provider is added once.
        provider_configs = self.config.get("providers", {})
        for name, cls in (("igdb", IGDBProvider), ("thegamesdb", TheGamesDBProvider),
                          ("steamgriddb", SteamGridDBProvider), ("mobygames", MobyGamesProvider),
                          ("screenscraper", ScreenScraperProvider)):
            cfg = provider_configs.get(name, {})
            if cfg.get("enabled", False):
                self.providers.append(cls({**cfg, **{f"{name}_{k}": v for k, v in cfg.items()}}))
        # Needs no key, so it is on unless it is switched off; last, because the others know more than the cover
        if provider_configs.get("libretro", {}).get("enabled", True):
            self.providers.append(LibretroProvider())

    def has_provider(self, name: str) -> bool:
        return any(p.get_name() == name.lower() for p in self.providers)

    async def fetch_metadata(self, rom: ROMInfo, preferred_provider: str = "", force: bool = False) -> Optional[GameMetadata]:
        """Fetch metadata for a ROM, trying multiple providers, or only the preferred one when it is named.
        
        Saved details are returned without going online, unless force is set or they came from another provider than the
        one asked for.  They are also what you get back when nothing better is found."""
        preferred_provider = preferred_provider.lower()
        cached = self.cache.get(rom.path, rom.md5)
        if cached and not force and preferred_provider in ("", cached.source):
            return cached
        
        # Try providers in order
        for provider in self.providers:
            if preferred_provider and provider.get_name() != preferred_provider:
                continue
            
            try:
                async with provider:
                    results = await provider.search_rom(rom)
                    if results:
                        matches = provider._match_rom_to_results(rom, results)
                        if matches:
                            best_match, confidence = matches[0]
                            best_match.matched_by = provider.get_name()
                            best_match.confidence = confidence
                            best_match.matched_rom_path = rom.path
                            if cached:                 # keep the pictures on show until new ones are downloaded
                                best_match.local_cover = cached.local_cover
                                best_match.local_background = cached.local_background
                                best_match.local_logo = cached.local_logo
                            
                            # Cache result
                            self.cache.set(rom.path, rom.md5, best_match)
                            return best_match
            except Exception as e:
                logging.error(f"Provider {provider.get_name()} failed: {e}")
                continue
        
        return cached
    
    async def fetch_all_metadata(self, roms: List[ROMInfo], preferred_provider: str = "",
                                 force: bool = False) -> Dict[str, GameMetadata]:
        """Fetch metadata for multiple ROMs concurrently."""
        semaphore = asyncio.Semaphore(3)  # Limit concurrent requests
        
        async def fetch_one(rom):
            async with semaphore:
                return rom.path, await self.fetch_metadata(rom, preferred_provider, force)
        
        tasks = [fetch_one(rom) for rom in roms]
        results = await asyncio.gather(*tasks)
        return {path: meta for path, meta in results if meta}
    
    def get_cached(self, rom_path: str) -> Optional[GameMetadata]:
        return self.cache.get(rom_path)
    
    def get_all_cached(self) -> List[Tuple[str, GameMetadata]]:
        return self.cache.get_all()

    async def download_artwork(self, items: List[Tuple[str, GameMetadata]], downloader: "ArtworkDownloader" = None) -> int:
        """Download the pictures for each (rom path, details) pair and keep where they landed in the cache, which is where
        the dock looks for covers.  A game whose download fails is skipped; the count of games done is returned."""
        downloader = downloader or ArtworkDownloader()
        done = 0
        for path, meta in items:
            try:
                await downloader.download_artwork(meta)
            except Exception as e:                                   # one bad game must not stop the rest
                logging.error(f"Artwork download failed for {meta.name}: {e}")
                continue
            self.cache.update(path, meta)
            done += 1
        return done


# ============================================================
# ROM Scanner
# ============================================================

class ROMScanner:
    """Scans ROM directories and extracts info."""
    
    # What the dock accepts in each system's folder (richy-shell's systems.py)
    SYSTEM_EXTS = {
        "nes": [".nes", ".fds", ".unf", ".unif", ".zip"],
        "snes": [".sfc", ".smc", ".swc", ".fig", ".zip"],
        "genesis": [".gen", ".md", ".smd", ".bin", ".zip"],
        "n64": [".n64", ".v64", ".z64", ".zip"],
        "ps1": [".bin", ".cue", ".iso", ".pbp", ".chd", ".ccd", ".m3u", ".zip"],
        "ps2": [".iso", ".bin", ".cue", ".chd", ".zip"],
        "psp": [".iso", ".cso", ".pbp", ".chd", ".zip"],
        "vita": [".vpk", ".psvita", ".zip"],
        "gb": [".gb", ".zip"],
        "gbc": [".gbc", ".zip"],
        "gba": [".gba", ".zip"],
        "nds": [".nds", ".zip"],
        "wii": [".wbfs", ".wbf1", ".iso", ".wad", ".rvz", ".wia", ".gcz", ".ciso", ".zip"],
        "gamecube": [".iso", ".gcm", ".ciso", ".gcz", ".rvz", ".wia", ".tgc", ".zip"],
        "xbox": [".iso", ".xiso", ".xbe", ".zip"],
    }
    
    def __init__(self, roms_dir: str = "~/Games/ROMs"):
        self.roms_dir = Path(roms_dir).expanduser()
    
    def scan(self, skip=()) -> List[ROMInfo]:
        """Scan all ROM directories, leaving out the paths in skip (which are then not read to fingerprint them either)."""
        roms = []
        
        if not self.roms_dir.exists():
            return roms
        
        # One folder per system (the same layout the dock reads).  An extension means different systems in different folders
        # (.iso is a PS2, GameCube, Wii, PSP or Xbox disc), so the folder decides the system and the extension only has to be
        # one that system uses.
        for system, exts in self.SYSTEM_EXTS.items():
            sys_dir = self.roms_dir / system
            if not sys_dir.is_dir():
                continue
            wanted = {e.lower() for e in exts}
            for rom_path in sorted(sys_dir.rglob("*")):
                ext = rom_path.suffix.lower()
                if ext not in wanted or str(rom_path) in skip or not rom_path.is_file():
                    continue
                if ext == ".bin" and system in ("ps1", "ps2") and rom_path.with_suffix(".cue").exists():
                    continue                                       # the .cue sheet stands for the disc and its .bin tracks
                
                stat = rom_path.stat()
                
                # Compute hashes for matching
                md5_hash = self._hash_file(rom_path, "md5")
                crc32_hash = self._hash_file(rom_path, "crc32")
                
                # Clean name from filename
                name = self._clean_name(rom_path.stem)
                
                roms.append(ROMInfo(
                    path=str(rom_path),
                    filename=rom_path.name,
                    extension=ext,
                    size=stat.st_size,
                    crc32=crc32_hash,
                    md5=md5_hash,
                    system=system,
                    name=name
                ))
        
        return roms
    
    # A disc image is gigabytes and the scan hashes every file twice, so past this size a file is fingerprinted from its
    # size plus its first and last few MiB.  The value only has to tell games apart (it is the cache's key), and for
    # anything smaller it is the real MD5 / CRC32.
    FULL_HASH_LIMIT = 64 * 1024 * 1024
    END_BYTES = 4 * 1024 * 1024

    def _hash_file(self, path: Path, algo: str) -> str:
        """Compute file hash (a fingerprint from the ends for files over FULL_HASH_LIMIT)."""
        import zlib
        if algo == "md5":
            h = hashlib.md5()
        elif algo == "crc32":
            h = 0
        else:
            h = hashlib.sha1()

        try:
            size = Path(path).stat().st_size
            with open(path, "rb") as f:
                if size <= self.FULL_HASH_LIMIT:
                    chunks = iter(lambda: f.read(1 << 20), b"")
                else:
                    def ends():
                        yield size.to_bytes(8, "little")
                        yield f.read(self.END_BYTES)
                        f.seek(size - self.END_BYTES)
                        yield f.read(self.END_BYTES)
                    chunks = ends()
                for chunk in chunks:
                    if algo == "crc32":
                        h = zlib.crc32(chunk, h)
                    else:
                        h.update(chunk)
            if algo == "crc32":
                return format(h & 0xffffffff, '08x')
            return h.hexdigest()
        except Exception:
            return ""

    def _clean_name(self, filename: str) -> str:
        """Clean ROM filename to game name."""
        import re
        # Remove region tags, version, etc.
        name = re.sub(r'\([^)]*\)', '', filename)  # (USA), (Europe), etc.
        name = re.sub(r'\[[^\]]*\]', '', name)      # [v1.0], [!], etc.
        name = re.sub(r'[-_](?:\d+\.)?\d+$', '', name)  # version numbers
        name = re.sub(r'[_\-]+', ' ', name)          # underscores/dashes to spaces
        name = re.sub(r'\s+', ' ', name).strip()
        return name


# ============================================================
# Artwork Downloader
# ============================================================

_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
MAX_ARTWORK_BYTES = 25 * 1024 * 1024        # no cover, logo or screenshot is bigger than this; a web service that says otherwise is refused


def _safe_part(text, limit: int = 80) -> str:
    """Part of a file name made from something a web service sent: letters, digits and . _ - only, never a path."""
    cleaned = "".join(c if (c.isascii() and (c.isalnum() or c in "._-")) else "_" for c in str(text)).lstrip(".")
    return cleaned[:limit] or "item"


class ArtworkDownloader:
    """Downloads and manages artwork files."""
    
    def __init__(self, artwork_dir: str = "~/.local/share/richyos/artwork"):
        self.artwork_dir = Path(artwork_dir).expanduser()
        self.artwork_dir.mkdir(parents=True, exist_ok=True)
        (self.artwork_dir / "covers").mkdir(exist_ok=True)
        (self.artwork_dir / "backgrounds").mkdir(exist_ok=True)
        (self.artwork_dir / "logos").mkdir(exist_ok=True)
        (self.artwork_dir / "screenshots").mkdir(exist_ok=True)
    
    async def download_artwork(self, metadata: GameMetadata, session=None) -> GameMetadata:
        """Download all artwork for a game.  (session is unused: every picture opens its own connection.)"""
        # File names carry the service as well as its id: two services can hand out the same number for different games.
        key = f"{metadata.source}-{metadata.source_id}"
        
        # Download cover
        if metadata.cover_url:
            local = await self._download(metadata.cover_url, "covers", key, "cover")
            if local:
                metadata.local_cover = local
        
        # Download alternative covers
        for i, alt in enumerate(metadata.alternative_covers):
            url = alt.get("url", "")
            if url:
                local = await self._download(url, "covers", key, f"cover_alt_{i}")
                if local and local not in metadata.alternative_covers[i].values():
                    alt["local_path"] = local
        
        # Download backgrounds
        for i, bg in enumerate(metadata.alternative_backgrounds):
            url = bg.get("url", "")
            if url:
                local = await self._download(url, "backgrounds", key, f"bg_{i}")
                if local:
                    if not metadata.local_background:
                        metadata.local_background = local
                    bg["local_path"] = local
        
        # Download logos
        for i, logo in enumerate(metadata.alternative_logos):
            url = logo.get("url", "")
            if url:
                local = await self._download(url, "logos", key, f"logo_{i}")
                if local:
                    if not metadata.local_logo:
                        metadata.local_logo = local
                    logo["local_path"] = local
        
        # Download screenshots
        for i, url in enumerate(metadata.screenshot_urls):
            local = await self._download(url, "screenshots", key, f"shot_{i}")
            if local and local not in metadata.local_screenshots:
                metadata.local_screenshots.append(local)
        
        return metadata
    
    async def download_picture(self, metadata: GameMetadata, art: Dict, kind: str) -> str:
        """The file of one picture the user chose (kind: cover, background or logo), or "" if it can't be downloaded."""
        saved = art.get("local_path", "")
        if saved and os.path.isfile(saved):
            return saved
        key = f"{metadata.source}-{metadata.source_id}"
        return await self._download(art.get("url", ""), kind + "s", key, f"{kind}_picked") or ""
    
    async def _download(self, url: str, subdir: str, game_id: str, name: str) -> Optional[str]:
        """Download single image with retry.  A picture chosen from this computer is used where it is."""
        if os.path.isabs(url) and Path(url).suffix.lower() in _IMAGE_EXTS and os.path.isfile(url):
            return url
        for attempt in range(3):
            try:
                from urllib.parse import urlsplit
                ext = Path(urlsplit(url).path).suffix.lower()
                ext = ext if ext in _IMAGE_EXTS else ".jpg"
                # the web address is part of the name too, so two different pictures never end up in one file
                digest = hashlib.sha1(url.encode("utf-8", "replace")).hexdigest()[:8]
                filename = f"{_safe_part(game_id)}_{_safe_part(name)}-{digest}{ext}"
                path = self.artwork_dir / subdir / filename
                
                if path.exists():
                    return str(path)
                
                async with aiohttp.ClientSession() as session:
                    async with session.get(url) as resp:
                        if resp.status != 200:
                            return None
                        if (resp.content_length or 0) > MAX_ARTWORK_BYTES:
                            logging.error(f"Download refused (too big): {url}")
                            return None
                        data = bytearray()
                        async for chunk in resp.content.iter_chunked(1 << 16):
                            data += chunk
                            if len(data) > MAX_ARTWORK_BYTES:       # no length given, and it will not stop
                                logging.error(f"Download refused (too big): {url}")
                                return None
                        tmp = path.with_name(path.name + ".part")
                        tmp.write_bytes(bytes(data))
                        os.replace(tmp, path)                       # a half-written file is never taken for the picture
                        return str(path)
            except (aiohttp.ClientError, asyncio.TimeoutError) as e:
                if attempt < 2:
                    await asyncio.sleep(1 * (2 ** attempt))
                else:
                    logging.error(f"Download failed for {url}: {e}")
            except Exception as e:
                logging.error(f"Download failed for {url}: {e}")
                break
        return None


# ============================================================
# Covers without being asked (what the dock runs)
# ============================================================

RETRY_MISSING_AFTER = 7 * 24 * 3600         # seconds before a game no service knew is looked up again


async def fetch_missing_covers(config: Dict, roms_dir: str = "~/Games/ROMs") -> int:
    """Find and save a cover for every ROM that has none.  Each one is stored as soon as it is there, so the dock fills up
    along the way.  Returns how many were saved.  Without a connection it stops early and remembers nothing."""
    import fcntl
    import time
    manager = MetadataManager(config)
    data_dir = manager.cache.db_path.parent
    with open(data_dir / "covers.lock", "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return 0                                                 # another run is at it
        missing_file = data_dir / "covers-missing.json"
        now = time.time()
        try:
            missing = {p: t for p, t in json.loads(missing_file.read_text()).items() if 0 <= now - t < RETRY_MISSING_AFTER}
        except (OSError, ValueError, AttributeError, TypeError):
            missing = {}
        have = {p for p, m in manager.get_all_cached() if m.local_cover and Path(m.local_cover).is_file()}
        roms = await asyncio.to_thread(ROMScanner(roms_dir).scan, have | set(missing))
        libretro = next((p for p in manager.providers if isinstance(p, LibretroProvider)), None)
        downloader, one_at_a_time = ArtworkDownloader(), asyncio.Semaphore(3)
        offline, saved = False, 0

        async def cover(rom):
            nonlocal offline, saved
            async with one_at_a_time:
                if offline:
                    return
                meta = await manager.fetch_metadata(rom)
                if meta and meta.local_cover and Path(meta.local_cover).is_file():
                    return                                           # a moved or copied game: its cover came along
                if meta and not meta.cover_url and libretro:         # details but no picture
                    async with libretro:
                        found = await libretro.search_rom(rom)
                    meta.cover_url = found[0].cover_url if found else ""
                if libretro and libretro.offline:
                    offline = True
                    return
                local = None
                if meta and meta.cover_url:
                    local = await downloader._download(meta.cover_url, "covers", f"{meta.source}-{meta.source_id}", "cover")
                    if not local:
                        return                                       # it exists but did not arrive: try again next time
                if local:
                    meta.local_cover = local
                    manager.cache.update(rom.path, meta)
                    saved += 1
                else:
                    missing[rom.path] = now
        await asyncio.gather(*(cover(r) for r in roms))
        tmp = missing_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(missing))
        os.replace(tmp, missing_file)
        return saved


# ============================================================
# CLI Entry Point
# ============================================================

async def main():
    import argparse
    
    parser = argparse.ArgumentParser(description="RichyOS Metadata Tool")
    parser.add_argument("command", choices=["scan", "fetch", "download", "auto"],
                        help="auto: find and save the covers that are still missing (the dock runs this by itself)")
    parser.add_argument("--roms-dir", default="~/Games/ROMs", help="ROMs directory")
    parser.add_argument("--system", help="Filter by system")
    parser.add_argument("--provider", help="Only use this provider (libretro, igdb, thegamesdb, steamgriddb, mobygames); for fetch")
    parser.add_argument("--rom", help="Only this ROM file; for fetch and download")
    parser.add_argument("--config", default="~/.config/richy-metadata.json", help="Config file")
    args = parser.parse_args()
    
    only_rom = Path(args.rom).expanduser().resolve() if args.rom else None
    
    # Load config
    config_path = Path(args.config).expanduser()
    config = {}
    if config_path.exists():
        with open(config_path) as f:
            config = json.load(f)
    
    if args.command == "scan":
        scanner = ROMScanner(args.roms_dir)
        roms = scanner.scan()
        if args.system:
            roms = [r for r in roms if r.system == args.system]
        print(f"Found {len(roms)} ROMs")
        for rom in roms[:20]:
            print(f"  {rom.system}: {rom.name} ({rom.filename})")
    
    elif args.command == "fetch":
        scanner = ROMScanner(args.roms_dir)
        roms = scanner.scan()
        if args.system:
            roms = [r for r in roms if r.system == args.system]
        if args.rom:
            roms = [r for r in roms if Path(r.path).resolve() == only_rom]
            if not roms:
                sys.exit(f"richy-metadata: {args.rom} is not a game in {args.roms_dir}")
        
        manager = MetadataManager(config)
        if args.provider and not manager.has_provider(args.provider):
            sys.exit(f"richy-metadata: the provider {args.provider} is not set up in {args.config}")
        results = await manager.fetch_all_metadata(roms, args.provider or "")
        
        print(f"Fetched metadata for {len(results)} games")
        for path, meta in list(results.items())[:10]:
            print(f"  {meta.name} [{meta.source}] - {meta.rating}/100")
    
    elif args.command == "auto":
        print(f"Saved {await fetch_missing_covers(config, args.roms_dir)} new covers")
    
    elif args.command == "download":
        manager = MetadataManager(config)
        cached = manager.get_all_cached()
        if args.rom:
            cached = [(p, m) for p, m in cached if Path(p).resolve() == only_rom]
        done = await manager.download_artwork(cached)
        print(f"Downloaded artwork for {done} of {len(cached)} games")


def cli(argv=None):
    """The command the installed launcher runs.  The window is a Qt program with its own event loop and its own argument
    parser, so it is started from here, outside asyncio.run, and is handed only the options it understands."""
    import argparse
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["ui"]:
        window_args = argparse.ArgumentParser(add_help=False)
        window_args.add_argument("--config", default="~/.config/richy-metadata.json")
        known, _ = window_args.parse_known_args(argv[1:])
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent))      # the window lives in ui/ next to src/
        from ui import main as ui_main
        return ui_main(["--config", known.config])
    return asyncio.run(main())


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    cli()


# ============================================================
# Config Example
# ============================================================
"""
Save as ~/.config/richy-metadata.json:

{
  "providers": {
    "igdb": {
      "enabled": true,
      "client_id": "your_twitch_client_id",
      "client_secret": "your_twitch_client_secret"
    },
    "thegamesdb": {
      "enabled": true,
      "key": "your_api_key"
    },
    "steamgriddb": {
      "enabled": true,
      "key": "your_api_key"
    },
    "mobygames": {
      "enabled": true,
      "key": "your_api_key"
    }
  }
}
"""
