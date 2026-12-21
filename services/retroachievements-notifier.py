#!/usr/bin/env python3
"""
RichyOS RetroAchievements notifier.
Signs in to RetroAchievements, polls emulated-game progress (best-effort via
local emit hook used by emulators), and shows toast notifications on trophy
unlock — console-style popups.
"""
import os, json, time, subprocess, threading
from tkinter import Tk, Label

CONFIG_DIR = os.path.expanduser("~/.local/share/richyos")
RA_STATE = os.path.join(CONFIG_DIR, "ra.json")
TOAST_MS = 4000

def login():
    user = input("RetroAchievements username: ")
    import getpass
    key = getpass.getpass("RetroAchievements API key (from ra.retroachievements.org): ")
    with open(RA_STATE, "w") as f:
        json.dump({"user": user, "apikey": key}, f)
    print("Saved credentials.")

def notify(title, msg):
    root = Tk()
    root.overrideredirect(True)
    root.attributes("-topmost", True)
    root.configure(bg="#00d2ff")
    lbl = Label(root, text=f"{title}\n{msg}", bg="#00d2ff", fg="#0a0a0f",
                font=("JetBrains Mono Nerd Font", 13, "bold"), padx=16, pady=12)
    lbl.pack()
    root.geometry("+{}+{}".format(root.winfo_screenwidth() - 340, root.winfo_screenheight() - 120))
    root.after(TOAST_MS, root.destroy)
    root.mainloop()

def poll_loop():
    last = set()
    while True:
        time.sleep(10)
        if not os.path.exists(RA_STATE):
            continue
        # Best-effort: emulators drop a JSON sidecar next to saves when a
        # RetroAchievements trigger fires (see emulator-configs/ra-emit.sh).
        trigger = os.path.join(CONFIG_DIR, "ra-trigger.json")
        if os.path.exists(trigger):
            try:
                with open(trigger) as f:
                    data = json.load(f)
                tid = data.get("id")
                if tid and tid not in last:
                    last.add(tid)
                    notify("TROPHY UNLOCKED", f"{data.get('title','')} — {data.get('desc','')}")
            except Exception:
                pass

if __name__ == "__main__":
    import sys
    if "--login" in sys.argv:
        login()
    else:
        poll_loop()
