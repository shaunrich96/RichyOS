"""Controller mapping databases shared by the player and the pad-mouse daemon."""
from __future__ import annotations

import os
from pathlib import Path

import sdl2

DEFAULT_DB_FILES = (
    Path("/usr/share/sdl-gamecontrollerdb/gamecontrollerdb.txt"),   # community db (AUR sdl-gamecontrollerdb)
    Path("/usr/share/enrich/gamecontrollerdb.txt"),                 # enRichOS additions
    Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "enrich/gamecontrollerdb.txt",  # yours
)


def load_mappings(files=DEFAULT_DB_FILES) -> int:
    """Add every existing mapping file to SDL's controller database; returns how many mappings were added."""
    total = 0
    for f in files:
        f = Path(f)
        if f.is_file():
            n = sdl2.SDL_GameControllerAddMappingsFromFile(str(f).encode())
            total += max(n, 0)
    return total
