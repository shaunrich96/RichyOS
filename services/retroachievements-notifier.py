#!/usr/bin/env python3
"""
RichyOS RetroAchievements notifier.
Signs in to RetroAchievements, polls emulated-game progress (best-effort via
local emit hook used by emulators), and shows toast notifications on trophy
unlock — console-style popups.
"""
import os, json, time, subprocess, threading
import logging
from tkinter import Tk, Label, Toplevel

logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
logger = logging.getLogger(__name__)

CONFIG_DIR = os.path.expanduser("~/.local/share/richyos")
RA_STATE = os.path.join(CONFIG_DIR, "ra.json")
TOAST_MS = 4000

# Single Tk instance for all toasts
_toast_root = None
_toast_window = None

def _get_toast_root():
    """Get or create the single Tk root for toasts."""
    global _toast_root
    if _toast_root is None:
        _toast_root = Tk()
        _toast_root.withdraw()
    return _toast_root

def login():
    user = input("RetroAchievements username: ")
    import getpass
    key = getpass.getpass("RetroAchievements API key (from ra.retroachievements.org): ")
    with open(RA_STATE, "w") as f:
        json.dump({"user": user, "apikey": key}, f)
    logger.info("Saved credentials.")

def notify(title, msg):
    root = _get_toast_root()
    toast = Toplevel(root)
    toast.overrideredirect(True)
    toast.attributes("-topmost", True)
    toast.configure(bg="#00d2ff")
    lbl = Label(toast, text=f"{title}\n{msg}", bg="#00d2ff", fg="#0a0a0f",
                font=("JetBrains Mono Nerd Font", 13, "bold"), padx=16, pady=12)
    lbl.pack()
    root = _get_toast_root()
    toast.geometry("+{}+{}".format(root.winfo_screenwidth() - 340, root.winfo_screenheight() - 120))
    toast.after(TOAST_MS, toast.destroy)
    # Process events without starting mainloop
    root.update_idletasks()
    root.update()

def poll_loop():
    last = set()
    while True:
        time.sleep(10)
        if not os.path.exists(RA_STATE):
            continue
        trigger = os.path.join(CONFIG_DIR, "ra-trigger.json")
        if os.path.exists(trigger):
            try:
                with open(trigger) as f:
                    data = json.load(f)
                tid = data.get("id")
                if tid and tid not in last:
                    last.add(tid)
                    notify("TROPHY UNLOCKED", f"{data.get('title','')} — {data.get('desc','')}")
            except Exception as e:
                logger.error(f"Error processing trigger: {e}")

if __name__ == "__main__":
    import sys
    if "--login" in sys.argv:
        login()
    else:
        poll_loop()
