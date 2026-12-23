#!/usr/bin/env python3
"""
RichyOS Discord Rich Presence broadcaster.
Detects running games (Steam/Proton, Wine .exe, standalone emulators) and
updates Discord activity via pypresence (pip install pypresence).
"""
import os, time, subprocess, sys
try:
    from pypresence import Presence
except ImportError:
    print("pip install pypresence", file=sys.stderr)
    raise

# Load from config, fallback to default
CONFIG_PATH = os.path.expanduser("~/.config/richy-discord-rpc.json")
CLIENT_ID = "1061332767136374805"  # public RichyOS app id; replace with your own

def load_client_id():
    global CLIENT_ID
    if os.path.exists(CONFIG_PATH):
        try:
            import json
            with open(CONFIG_PATH) as f:
                config = json.load(f)
                if "client_id" in config:
                    CLIENT_ID = config["client_id"]
        except Exception:
            pass

load_client_id()

EMULATOR_LABELS = {
    "nestopia": "NES", "snes9x": "SNES", "genesis-plus-gx": "Sega Genesis",
    "mupen64plus": "Nintendo 64", "mednafen": "PS1 / Game Boy", "mgba": "Game Boy Advance",
    "pcsx2": "PlayStation 2", "dolphin-emu": "Wii / GameCube", "melonds": "Nintendo DS",
    "ppsspp": "PSP", "vita3k": "PS Vita", "xemu": "Xbox",
}

def running_games():
    out = subprocess.check_output(["ps", "-eo", "comm"], text=True)
    found = []
    for line in out.splitlines():
        base = os.path.basename(line.strip()).lower()
        for exe, label in EMULATOR_LABELS.items():
            if exe in base:
                found.append(("emulator", label, line.strip()))
        if "steam" in base:
            found.append(("steam", "Steam", line.strip()))
        if "wine" in base and "explorer" not in base:
            found.append(("wine", "Windows app (Wine)", line.strip()))
        if "heroic" in base:
            found.append(("heroic", "Epic Games (Heroic)", line.strip()))
        if "chiaki" in base:
            found.append(("chiaki", "PS5 Remote Play", line.strip()))
    return found

def main():
    rpc = Presence(CLIENT_ID)
    rpc.connect()
    while True:
        games = running_games()
        if games:
            kind, label, proc = games[0]
            rpc.update(state=f"Playing on RichyOS", details=label,
                       large_image="richyos_logo", large_text="RichyOS",
                       small_image="gamepad", small_text=kind)
        else:
            rpc.clear()
        time.sleep(15)

if __name__ == "__main__":
    main()
