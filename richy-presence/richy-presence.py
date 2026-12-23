#!/usr/bin/env python3
"""
richy-presence - Discord Rich Presence daemon for RichyOS.
Detects running games (emulators, Steam, Wine, native) and updates Discord activity.
"""
import os
import sys
import time
import json
import subprocess
import threading
import logging
from pathlib import Path
from typing import Dict, List, Optional

try:
    import pypresence
except ImportError:
    print("pypresence not available. Install with: pip install pypresence")
    sys.exit(1)

logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
logger = logging.getLogger(__name__)

# Discord Application ID for RichyOS - load from config
CONFIG_PATH = os.path.expanduser("~/.config/richy-discord-rpc.json")
CLIENT_ID = "1061332767136374805"  # Replace with actual RichyOS Discord app ID

def load_client_id():
    global CLIENT_ID
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH) as f:
                config = json.load(f)
                if "client_id" in config:
                    CLIENT_ID = config["client_id"]
        except Exception:
            pass

load_client_id()

# Emulator process -> display name mapping
EMULATOR_MAP = {
    "nestopia": ("NES", "nestopia"),
    "snes9x": ("SNES", "snes9x"),
    "genesis-plus-gx": ("Sega Genesis", "genesis"),
    "mupen64plus": ("Nintendo 64", "n64"),
    "mednafen": ("PlayStation 1 / Game Boy", "ps1"),
    "mgba": ("Game Boy Advance", "gba"),
    "pcsx2": ("PlayStation 2", "ps2"),
    "dolphin-emu": ("Wii / GameCube", "wii"),
    "melonds": ("Nintendo DS", "nds"),
    "ppsspp": ("PSP", "psp"),
    "vita3k": ("PS Vita", "vita"),
    "xemu": ("Xbox", "xbox"),
}

# Windows game launchers
LAUNCHER_MAP = {
    "steam": ("Steam", "steam"),
    "heroic": ("Epic Games (Heroic)", "epic"),
    "lutris": ("Lutris", "lutris"),
    "bottles": ("Bottles", "bottles"),
    "chiaki": ("PS5 Remote Play (Chiaki)", "chiaki"),
}

class DiscordRPC:
    def __init__(self, client_id: str = CLIENT_ID):
        self.client_id = client_id
        self.rpc = None
        self.connected = False
        self.last_activity = None

    def connect(self) -> bool:
        try:
            self.rpc = pypresence.Presence(self.client_id)
            self.rpc.connect()
            self.connected = True
            logger.info("[richy-presence] Connected to Discord")
            return True
        except Exception as e:
            logger.error(f"[richy-presence] Failed to connect: {e}")
            return False

    def disconnect(self):
        if self.rpc and self.connected:
            try:
                self.rpc.close()
            except:
                pass
            self.connected = False

    def update(self, state: str, details: str, large_image: str = "richyos",
               large_text: str = "RichyOS", small_image: str = "",
               small_text: str = "", start_time: int = None):
        if not self.connected:
            return
        try:
            self.rpc.update(
                state=state,
                details=details,
                large_image=large_image,
                large_text=large_text,
                small_image=small_image or None,
                small_text=small_text or None,
                start=start_time,
            )
            self.last_activity = (state, details)
        except Exception as e:
            logger.error(f"[richy-presence] Update failed: {e}")
            self.connected = False

    def clear(self):
        if not self.connected:
            return
        try:
            self.rpc.clear()
            self.last_activity = None
        except:
            self.connected = False


def get_running_games() -> List[Dict]:
    """Scan running processes for known games/emulators."""
    games = []
    try:
        out = subprocess.check_output(["ps", "-eo", "pid,comm,args"], text=True)
        for line in out.strip().split("\n")[1:]:
            parts = line.strip().split(None, 2)
            if len(parts) < 2:
                continue
            pid, comm = parts[0], parts[1]
            args = parts[2] if len(parts) > 2 else ""

            # Check emulators
            for proc_name, (display, system) in EMULATOR_MAP.items():
                if proc_name in comm.lower():
                    # Try to extract game name from args
                    game_name = extract_game_name(args, system)
                    games.append({
                        "pid": pid,
                        "type": "emulator",
                        "system": system,
                        "display": display,
                        "game": game_name,
                        "args": args,
                    })
                    break

            # Check launchers
            for proc_name, (display, system) in LAUNCHER_MAP.items():
                if proc_name in comm.lower():
                    games.append({
                        "pid": pid,
                        "type": "launcher",
                        "system": system,
                        "display": display,
                        "game": "Library / Store",
                        "args": args,
                    })
                    break

            # Wine games
            if "wine" in comm.lower() and "explorer" not in comm.lower() and "services" not in comm.lower():
                games.append({
                    "pid": pid,
                    "type": "wine",
                    "system": "windows",
                    "display": "Windows App (Wine)",
                    "game": extract_wine_game(args),
                    "args": args,
                })

    except Exception as e:
        print(f"[richy-presence] Process scan error: {e}")

    return games


def extract_game_name(args: str, system: str) -> str:
    """Extract game name from emulator command line arguments."""
    # Remove known emulator flags
    args = args.replace("-e", "").replace("--fullscreen", "").replace("--batch", "")
    # Get the last argument that looks like a file path
    parts = args.split()
    for part in reversed(parts):
        if "." in part and not part.startswith("-"):
            # Extract filename without extension
            name = os.path.basename(part)
            name = os.path.splitext(name)[0]
            # Clean up
            name = name.replace("_", " ").replace("-", " ")
            return name[:50]
    return f"{system.upper()} Game"


def extract_wine_game(args: str) -> str:
    """Extract game name from Wine command line."""
    parts = args.split()
    for part in parts:
        if part.endswith(".exe") or part.endswith(".EXE"):
            name = os.path.basename(part)
            return os.path.splitext(name)[0].replace("_", " ").replace("-", " ")[:50]
    return "Windows Application"


class PresenceDaemon:
    def __init__(self):
        self.rpc = DiscordRPC()
        self.running = False
        self.last_game = None

    def run(self):
        if not self.rpc.connect():
            logger.warning("[richy-presence] Could not connect to Discord, retrying in 30s...")
            time.sleep(30)
            if not self.rpc.connect():
                return

        self.running = True
        logger.info("[richy-presence] Daemon started")

        while self.running:
            try:
                games = get_running_games()
                if games:
                    # Pick the most relevant game (first emulator, then launcher)
                    game = games[0]
                    key = f"{game['type']}:{game['system']}:{game['game']}"

                    if key != self.last_game:
                        state = f"Playing {game['display']}"
                        details = game['game']
                        small_img = game['system']
                        small_text = game['display']

                        self.rpc.update(
                            state=state,
                            details=details,
                            large_image="richyos",
                            large_text="RichyOS",
                            small_image=small_img,
                            small_text=small_text,
                        )
                        self.last_game = key
                        logger.info(f"[richy-presence] Now playing: {details} ({game['display']})")
                else:
                    if self.last_game:
                        self.rpc.clear()
                        self.last_game = None
                        logger.info("[richy-presence] Cleared activity")

            except Exception as e:
                logger.error(f"[richy-presence] Loop error: {e}")

            time.sleep(15)

    def stop(self):
        self.running = False
        self.rpc.disconnect()


def main():
    import argparse
    parser = argparse.ArgumentParser(description="RichyOS Discord Rich Presence Daemon")
    parser.add_argument("--once", action="store_true", help="Run once and exit")
    args = parser.parse_args()

    daemon = PresenceDaemon()
    if args.once:
        daemon.rpc.connect()
        games = get_running_games()
        if games:
            g = games[0]
            daemon.rpc.update(f"Playing {g['display']}", g['game'])
        return

    try:
        daemon.run()
    except KeyboardInterrupt:
        daemon.stop()


if __name__ == "__main__":
    main()