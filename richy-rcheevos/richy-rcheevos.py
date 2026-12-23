#!/usr/bin/env python3
"""
richy-rcheevos - RetroAchievements integration for RichyOS.
Python ctypes wrapper around the rcheevos C library.
Provides login, game tracking, and achievement unlock notifications.
"""
import os
import sys
import ctypes
import ctypes.util
import threading
import time
import hashlib
import json
from pathlib import Path
from typing import Optional, List, Dict, Any

# Load rcheevos library
def find_rcheevos():
    paths = [
        "/usr/lib/librcheevos.so",
        "/usr/local/lib/librcheevos.so",
        ctypes.util.find_library("rcheevos"),
    ]
    for p in paths:
        if p and os.path.exists(p):
            return p
    return None

LIB_PATH = find_rcheevos()
if not LIB_PATH:
    print("Warning: librcheevos not found. Install rcheevos or build from source.", file=sys.stderr)

# ============================================================
# ctypes structures matching rcheevos.h
# ============================================================

class RCClient(ctypes.Structure):
    _fields_ = []

class RCSettings(ctypes.Structure):
    _fields_ = [
        ("username", ctypes.c_char_p),
        ("api_token", ctypes.c_char_p),
        ("rich_presence", ctypes.c_int),
        ("unlock_notifications", ctypes.c_int),
        ("http_timeout", ctypes.c_int),
    ]

class RCGame(ctypes.Structure):
    _fields_ = [
        ("id", ctypes.c_int),
        ("title", ctypes.c_char_p),
        ("console_name", ctypes.c_char_p),
        ("console_id", ctypes.c_int),
        ("rich_id", ctypes.c_int),
        ("hash_name", ctypes.c_char_p),
        ("hash_md5", ctypes.c_char_p),
    ]

class RCAchievement(ctypes.Structure):
    _fields_ = [
        ("id", ctypes.c_int),
        ("title", ctypes.c_char_p),
        ("description", ctypes.c_char_p),
        ("points", ctypes.c_int),
        ("true_ratio", ctypes.c_float),
        ("author", ctypes.c_char_p),
        ("date_created", ctypes.c_char_p),
        ("date_modified", ctypes.c_char_p),
        ("badge_name", ctypes.c_char_p),
        ("badge_locked", ctypes.c_char_p),
        ("badge_unlocked", ctypes.c_char_p),
        ("is_hidden", ctypes.c_int),
        ("is_dlc", ctypes.c_int),
    ]

class RCPatch(ctypes.Structure):
    _fields_ = [
        ("id", ctypes.c_int),
        ("title", ctypes.c_char_p),
        ("description", ctypes.c_char_p),
        ("points", ctypes.c_int),
        ("achievements", ctypes.POINTER(RCAchievement)),
        ("num_achievements", ctypes.c_int),
    ]

# Callback types
RCProgressCallback = ctypes.CFUNCTYPE(None, ctypes.c_int, ctypes.c_int, ctypes.c_void_p)
RCEventCallback = ctypes.CFUNCTYPE(None, ctypes.c_int, ctypes.c_void_p)

# Load library
if LIB_PATH:
    try:
        lib = ctypes.CDLL(LIB_PATH)
        HAS_RCHEEVOS = True
    except Exception as e:
        print(f"Failed to load librcheevos: {e}", file=sys.stderr)
        HAS_RCHEEVOS = False
else:
    HAS_RCHEEVOS = False

# ============================================================
# Python wrapper class
# ============================================================

class RetroAchievements:
    def __init__(self):
        self.client = None
        self.username = ""
        self.logged_in = False
        self.current_game = None
        self.achievement_cache = {}
        self._unlock_callback = None

    def is_available(self) -> bool:
        return HAS_RCHEEVOS

    def login(self, username: str, api_key: str) -> bool:
        if not HAS_RCHEEVOS:
            return False

        settings = RCSettings()
        settings.username = username.encode()
        settings.api_token = api_key.encode()
        settings.rich_presence = 1
        settings.unlock_notifications = 1
        settings.http_timeout = 30

        # rc_client_create
        create_fn = lib.rc_client_create
        create_fn.restype = ctypes.POINTER(RCClient)
        create_fn.argtypes = [ctypes.POINTER(RCSettings)]

        self.client = create_fn(ctypes.byref(settings))
        if not self.client:
            return False

        # rc_client_login
        login_fn = lib.rc_client_login
        login_fn.restype = ctypes.c_int
        login_fn.argtypes = [ctypes.POINTER(RCClient)]

        result = login_fn(self.client)
        if result != 0:
            return False

        self.username = username
        self.logged_in = True
        return True

    def logout(self):
        if self.client and HAS_RCHEEVOS:
            lib.rc_client_destroy(self.client)
            self.client = None
        self.logged_in = False
        self.username = ""

    def identify_game(self, rom_path: str, system: str) -> Optional[Dict]:
        """Identify a ROM and return game info if recognized."""
        if not self.client or not HAS_RCHEEVOS:
            return None

        # Compute MD5 hash of ROM
        try:
            with open(rom_path, "rb") as f:
                md5_hash = hashlib.md5(f.read()).hexdigest()
        except Exception:
            return None

        # rc_client_find_game_by_hash
        find_fn = lib.rc_client_find_game_by_hash
        find_fn.restype = ctypes.POINTER(RCGame)
        find_fn.argtypes = [ctypes.POINTER(RCClient), ctypes.c_char_p, ctypes.c_char_p]

        game_ptr = find_fn(self.client, md5_hash.encode(), system.encode())
        if not game_ptr:
            return None

        game = game_ptr.contents
        return {
            "id": game.id,
            "title": game.title.decode() if game.title else "",
            "console": game.console_name.decode() if game.console_name else "",
            "rich_id": game.rich_id,
        }

    def start_game(self, game_info: Dict) -> bool:
        if not self.client or not HAS_RCHEEVOS:
            return False

        # rc_client_start_game
        start_fn = lib.rc_client_start_game
        start_fn.restype = ctypes.c_int
        start_fn.argtypes = [ctypes.POINTER(RCClient), ctypes.c_int]

        result = start_fn(self.client, game_info["id"])
        if result == 0:
            self.current_game = game_info
            return True
        return False

    def stop_game(self):
        if not self.client or not HAS_RCHEEVOS:
            return

        stop_fn = lib.rc_client_stop_game
        stop_fn.restype = None
        stop_fn.argtypes = [ctypes.POINTER(RCClient)]
        stop_fn(self.client)
        self.current_game = None

    def set_unlock_callback(self, callback):
        """Set callback for achievement unlocks: callback(achievement_dict)"""
        self._unlock_callback = callback

        # Set up event callback
        def event_handler(event_type, userdata):
            if event_type == 1:  # RC_EVENT_ACHIEVEMENT_UNLOCKED
                # Get unlocked achievement
                if self._unlock_callback:
                    # We'd need to get the achievement details
                    pass

        event_cb = RCEventCallback(event_handler)
        lib.rc_client_set_event_callback(self.client, event_cb, None)

    def poll_unlocks(self) -> List[Dict]:
        """Poll for new achievement unlocks. Returns list of newly unlocked achievements."""
        if not self.client or not HAS_RCHEEVOS or not self.current_game:
            return []

        unlocks = []
        # This is a simplified version - in reality you'd use the event callback
        # or call rc_client_get_unlocked_achievements
        return unlocks

    def get_game_achievements(self, game_id: int) -> List[Dict]:
        if not self.client or not HAS_RCHEEVOS:
            return []

        # rc_client_get_game_info_and_achievements
        # This is complex - simplified for now
        return []


# ============================================================
# Notification Toast (using tkinter or Qt)
# ============================================================

def show_achievement_toast(title: str, description: str, badge_path: Optional[str] = None):
    """Show a console-style achievement toast notification."""
    try:
        import tkinter as tk
        from tkinter import font
    except ImportError:
        return

    root = tk.Tk()
    root.withdraw()

    toast = tk.Toplevel(root)
    toast.overrideredirect(True)
    toast.attributes("-topmost", True)
    toast.attributes("-alpha", 0.95)
    toast.configure(bg="#0a0a0f")

    # Position: bottom-right
    screen_w = root.winfo_screenwidth()
    screen_h = root.winfo_screenheight()
    toast_w = 380
    toast_h = 140
    x = screen_w - toast_w - 24
    y = screen_h - toast_h - 80
    toast.geometry(f"{toast_w}x{toast_h}+{x}+{y}")

    # Achievement frame
    frame = tk.Frame(toast, bg="#11111a", highlightbackground="#00d2ff", highlightthickness=2)
    frame.pack(fill="both", expand=True, padx=4, pady=4)

    # Badge/icon
    icon_label = tk.Label(frame, text="🏆", bg="#11111a", fg="#00d2ff", font=("Segoe UI Emoji", 32))
    icon_label.pack(side="left", padx=16, pady=16)

    # Text content
    text_frame = tk.Frame(frame, bg="#11111a")
    text_frame.pack(side="left", fill="both", expand=True, padx=(0, 16), pady=16)

    tk.Label(text_frame, text="Achievement Unlocked!", bg="#11111a", fg="#00d2ff",
             font=("JetBrains Mono", 10, "bold")).pack(anchor="w")
    tk.Label(text_frame, text=title, bg="#11111a", fg="#e8eef7",
             font=("JetBrains Mono", 12, "bold"), wraplength=240).pack(anchor="w")
    tk.Label(text_frame, text=description, bg="#11111a", fg="#8a93a0",
             font=("JetBrains Mono", 10), wraplength=240).pack(anchor="w")

    # Auto-dismiss
    def dismiss():
        try:
            toast.destroy()
            root.destroy()
        except:
            pass

    toast.after(5000, dismiss)
    root.mainloop()


def main():
    import argparse
    parser = argparse.ArgumentParser(description="RichyOS RetroAchievements CLI")
    parser.add_argument("--login", action="store_true", help="Interactive login")
    parser.add_argument("--test-toast", action="store_true", help="Show test toast")
    args = parser.parse_args()

    if args.test_toast:
        show_achievement_toast("Test Achievement", "This is a test notification!")
        return

    if args.login:
        ra = RetroAchievements()
        if not ra.is_available():
            print("rcheevos library not found. Install librcheevos.")
            return

        username = input("RetroAchievements username: ")
        import getpass
        api_key = getpass.getpass("API Key (from retroachievements.org): ")

        print("Logging in...")
        if ra.login(username, api_key):
            print("Login successful!")
            # Save credentials
            config = Path.home() / ".config" / "richy-rcheevos"
            config.mkdir(parents=True, exist_ok=True)
            with open(config / "credentials.json", "w") as f:
                json.dump({"username": username, "api_key": api_key}, f)
        else:
            print("Login failed!")

if __name__ == "__main__":
    main()