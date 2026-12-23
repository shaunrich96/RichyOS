#!/usr/bin/env python3
"""
RichyOS Shell — PS3 XMB-style taskbar / dock + launcher + task manager.
Runs on Arch (Wayland/X11) via Tkinter. Black + neon-blue PS2 aesthetic,
futuristic font, black macOS cursor.
"""
import os
import sys
import json
import subprocess
import threading
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

# --- Palette: PS2 black / neon blue ---
BG        = "#0a0a0f"
PANEL     = "#11111a"
ACCENT    = "#00d2ff"      # neon blue
ACCENT_DIM= "#005a8a"
TEXT      = "#e8eef7"
DIMTEXT   = "#8a93a0"
BORDER    = "#222a38"
HOVER     = "#1a2030"
SYSTEM    = "#ff0055"

APP_NAME = "RichyOS"
CONFIG_DIR = os.path.expanduser("~/.local/share/richyos")
GAMES_DIR = os.path.expanduser("~/Games")
METADATA_CACHE = os.path.join(CONFIG_DIR, "metadata.db")
PLAY_HISTORY_DB = os.path.join(CONFIG_DIR, "play_history.db")
ARTWORK_DIR = os.path.expanduser("~/.local/share/richyos/artwork/covers")
EMULATORS = {
    "nes":     "nestopia",
    "snes":    "snes9x",
    "genesis": "genesis-plus-gx",
    "n64":     "mupen64plus",
    "ps1":     "mednafen",
    "gb":      "mednafen",
    "gbc":     "mednafen",
    "gba":     "mgba",
    "ps2":     "pcsx2",
    "wii":     "dolphin-emu",
    "gamecube":"dolphin-emu",
    "nds":     "melonds",
    "psp":     "ppsspp",
    "vita":    "vita3k",
    "xbox":    "xemu",
}
ROM_EXTS = (".nes", ".sfc", ".smc", ".gen", ".md", ".n64", ".v64", ".z64",
            ".iso", ".bin", ".cue", ".gb", ".gbc", ".gba", ".nds", ".iso",
            ".cso", ".wbfs", ".wbf1", ".wad", ".elf", ".dol", ".apk")

def ensure_dirs():
    os.makedirs(CONFIG_DIR, exist_ok=True)
    os.makedirs(GAMES_DIR, exist_ok=True)
    for sysname in EMULATORS:
        os.makedirs(os.path.join(GAMES_DIR, sysname), exist_ok=True)

def get_play_history_db():
    """Initialize and return play history database connection."""
    conn = sqlite3.connect(PLAY_HISTORY_DB)
    conn.row_factory = sqlite3.Row
    conn.execute("""
        CREATE TABLE IF NOT EXISTS play_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            rom_path TEXT NOT NULL,
            system TEXT NOT NULL,
            game_name TEXT NOT NULL,
            launched_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            play_duration INTEGER DEFAULT 0
        )
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_rom_path ON play_history(rom_path)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_launched_at ON play_history(launched_at DESC)")
    conn.commit()
    return conn

def record_play(rom_path, system, game_name):
    """Record a game launch in play history."""
    try:
        conn = get_play_history_db()
        conn.execute(
            "INSERT INTO play_history (rom_path, system, game_name) VALUES (?, ?, ?)",
            (rom_path, system, game_name)
        )
        conn.commit()
        conn.close()
    except Exception as e:
        print(f"Failed to record play history: {e}")

def get_recently_played(limit=10):
    """Get recently played games, most recent first."""
    try:
        conn = get_play_history_db()
        rows = conn.execute("""
            SELECT rom_path, system, game_name, launched_at,
                   COUNT(*) as play_count,
                   MAX(launched_at) as last_played
            FROM play_history
            GROUP BY rom_path
            ORDER BY last_played DESC
            LIMIT ?
        """, (limit,)).fetchall()
        conn.close()
        return [dict(row) for row in rows]
    except Exception:
        return []

def get_jump_back_in():
    """Get the single most recently played game for 'Jump Back In'."""
    try:
        conn = get_play_history_db()
        row = conn.execute("""
            SELECT rom_path, system, game_name, launched_at
            FROM play_history
            ORDER BY launched_at DESC
            LIMIT 1
        """).fetchone()
        conn.close()
        return dict(row) if row else None
    except Exception:
        return None

def load_game_metadata(rom_path):
    """Load metadata for a specific ROM from cache."""
    cache = get_metadata_cache()
    return cache.get(rom_path)

def find_cover_art(rom_path, metadata):
    """Find cover art path for a game."""
    # 1. Check metadata local_cover
    if metadata and metadata.get("local_cover") and os.path.exists(metadata["local_cover"]):
        return metadata["local_cover"]
    # 2. Check artwork directory for matching file
    if metadata and metadata.get("source_id"):
        for ext in [".png", ".jpg", ".jpeg", ".webp"]:
            # Try source_id based naming
            for prefix in ["", "cover_", "cover_alt_"]:
                path = os.path.expanduser(f"~/.local/share/richyos/artwork/covers/{metadata['source_id']}_{prefix}cover{ext}")
                if os.path.exists(path):
                    return path
    # 3. Fallback: look for any image matching ROM name
    rom_name = os.path.splitext(os.path.basename(rom_path))[0]
    for ext in [".png", ".jpg", ".jpeg", ".webp"]:
        path = os.path.join(os.path.dirname(rom_path), f"{os.path.splitext(os.path.basename(rom_path))[0]}{ext}")
        if os.path.exists(path):
            return path
    return None

def scan_games():
    """Return list of (system, name, path, metadata) for ROMs in ~/Games/<system>."""
    found = []
    metadata_cache = get_metadata_cache()
    if not os.path.isdir(GAMES_DIR):
        return found
    for system in os.listdir(GAMES_DIR):
        spath = os.path.join(GAMES_DIR, system)
        if not os.path.isdir(spath):
            continue
        for root, _, files in os.walk(spath):
            for f in sorted(files):
                if f.lower().endswith(ROM_EXTS):
                    path = os.path.join(root, f)
                    meta = metadata_cache.get(path)
                    found.append((system, f, path, meta))
    return found

def launch_emulator(system, path):
    emu = EMULATORS.get(system)
    if not emu:
        return False, f"No emulator mapped for {system}"
    try:
        # Route through the native RichyOS emulator launcher (integrated into OS)
        subprocess.Popen(["richyos-emulator", path],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True, None
    except FileNotFoundError:
        return False, f"richyos-emulator not installed"
    except Exception as e:
        return False, str(e)

def launch_app(app):
    try:
        subprocess.Popen(app, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True, None
    except FileNotFoundError:
        return False, f"'{app[0]}' not installed"
    except Exception as e:
        return False, str(e)

def open_exe(path):
    try:
        subprocess.Popen(["wine", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True, None
    except FileNotFoundError:
        return False, "Wine not installed"
    except Exception as e:
        return False, str(e)

def kill_process(name):
    try:
        subprocess.run(["pkill", "-f", name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except Exception:
        return False

class XMBColumn(tk.Canvas):
    """One XMB category column."""
    def __init__(self, parent, title, items, on_select, icon_emoji="📦", **kw):
        super().__init__(parent, bg=BG, highlightthickness=0, width=210, **kw)
        self.title = title
        self.items = items          # list of (label, icon, callback)
        self.on_select = on_select
        self.index = 0
        self.icon_emoji = icon_emoji
        self.bind("<Configure>", lambda e: self.redraw())
        self.bind_all("<Left>", self._on_left)
        self.bind_all("<Right>", self._on_right)
        self.bind_all("<Up>", self._on_up)
        self.bind_all("<Down>", self._on_down)
        self.bind_all("<Return>", self._on_enter)
        self.bind_all("<Escape>", lambda e: self.on_select("back", None))

    def _grab(self): self.focus_set()
    def _on_left(self, e):
        if self.winfo_containing(e.x_root, e.y_root) is not self: return "break"
        self.move(-1); return "break"
    def _on_right(self, e):
        if self.winfo_containing(e.x_root, e.y_root) is not self: return "break"
        self.move(1); return "break"
    def _on_up(self, e):
        if self.winfo_containing(e.x_root, e.y_root) is not self: return "break"
        self.move(-1); return "break"
    def _on_down(self, e):
        if self.winfo_containing(e.x_root, e.y_root) is not self: return "break"
        self.move(1); return "break"
    def _on_enter(self, e):
        if self.winfo_containing(e.x_root, e.y_root) is not self: return "break"
        self.activate(); return "break"

    def move(self, step):
        if not self.items: return
        self.index = (self.index + step) % len(self.items)
        self.redraw()

    def activate(self):
        if not self.items: return
        _, _, cb = self.items[self.index]
        self.on_select(self.title, self.items[self.index])

    def redraw(self):
        self.delete("all")
        w = self.winfo_width(); h = self.winfo_height()
        # header
        self.create_rectangle(0, 0, w, 46, fill=PANEL, outline=BORDER)
        self.create_text(14, 24, anchor="w", fill=ACCENT, font=("JetBrains Mono Nerd Font", 15, "bold"),
                         text=f"{self.icon_emoji}  {self.title}")
        # list
        if not self.items:
            self.create_text(14, 90, anchor="w", fill=DIMTEXT, font=("JetBrains Mono Nerd Font", 12),
                             text="empty")
            return
        item_h = 44
        y0 = 60
        visible = max(1, (h - y0) // item_h)
        start = max(0, self.index - visible // 2)
        start = min(start, max(0, len(self.items) - visible))
        for i in range(start, min(start + visible, len(self.items))):
            label, icon, _ = self.items[i]
            y = y0 + (i - start) * item_h + item_h // 2
            sel = (i == self.index)
            if sel:
                self.create_rectangle(8, y - item_h//2 + 4, w - 8, y + item_h//2 - 4,
                                      fill=ACCENT, outline="")
                self.create_text(18, y, anchor="w", fill=BG, font=("JetBrains Mono Nerd Font", 13, "bold"),
                                 text=f"{icon}  {label}")
            else:
                self.create_text(18, y, anchor="w", fill=TEXT if not sel else TEXT,
                                 font=("JetBrains Mono Nerd Font", 12),
                                 text=f"{icon}  {label}")
        # indicator
        self.create_text(w - 22, y0 + 14, anchor="e", fill=ACCENT_DIM,
                         font=("JetBrains Mono Nerd Font", 14), text=f"{self.index+1}/{len(self.items)}")

class RichyOSShell(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(APP_NAME)
        self.attributes("-fullscreen", True)
        self.configure(bg=BG)
        self.bind("<F11>", lambda e: self.attributes("-fullscreen", not self.attributes("-fullscreen")))
        self.bind("<Alt-F4>", lambda e: self.destroy())
        self.focus_force()

        ensure_dirs()

        # top bar (macOS-like)
        self.top = tk.Frame(self, bg=PANEL, height=44)
        self.top.pack(side="top", fill="x")
        self.top.pack_propagate(False)
        self.apple = tk.Label(self.top, text="◉ RichyOS", bg=PANEL, fg=ACCENT,
                              font=("JetBrains Mono Nerd Font", 15, "bold"), cursor="hand2")
        self.apple.pack(side="left", padx=16)
        self.clock = tk.Label(self.top, bg=PANEL, fg=TEXT, font=("JetBrains Mono Nerd Font", 13))
        self.clock.pack(side="right", padx=20)
        self.status = tk.Label(self.top, bg=PANEL, fg=DIMTEXT, font=("JetBrains Mono Nerd Font", 11))
        self.status.pack(side="right", padx=10)
        self.tick()

        # main area: XMB columns
        self.main = tk.Frame(self, bg=BG)
        self.main.pack(side="top", fill="both", expand=True)
        self.columns = []

        self.left_col = XMBColumn(self.main, "XMB / HOME", [
            ("Games", "🎮", lambda: self.open_column("games")),
            ("Applications", "📦", lambda: self.open_column("apps")),
            ("Settings", "⚙️", lambda: self.open_column("settings")),
            ("Shutdown", "⏻", self.do_shutdown),
        ], self.on_column_select, icon_emoji="🧭")
        self.left_col.pack(side="left", fill="y", padx=(8, 0), pady=80)
        self.left_col._grab()
        self.columns.append(self.left_col)

        self.content = tk.Canvas(self.main, bg=BG, highlightthickness=0)
        self.content.pack(side="left", fill="both", expand=True, padx=(16, 8), pady=80)
        self.content_items = []
        self.content_index = 0
        self.content_title = ""
        self.content_icon = "📦"

        self.build_content_items()

        # dock bar (macOS dock at bottom)
        self.dock = tk.Frame(self, bg=PANEL, height=92)
        self.dock.pack(side="bottom", fill="x")
        self.dock.pack_propagate(False)
        self.dock_items = [
            ("🎮 Games", lambda: self.open_column("games")),
            ("🔍 Search", self.open_search),
            ("📁 Files", lambda: launch_app(["thunar"])),
            ("🎧 Discord", lambda: launch_app(["discord"])),
            ("💻 Terminal", lambda: launch_app(["kitty"])),
            ("⏻ Power", self.do_shutdown),
        ]
        self.build_dock()

        # search overlay (spotlight)
        self.search_overlay = tk.Frame(self, bg="#000000aa")
        self.search_entry = tk.Entry(self.search_overlay, font=("JetBrains Mono Nerd Font", 18),
                                     bg="#1a2030", fg=TEXT, insertbackground=ACCENT, relief="flat")
        self.search_entry.place(relx=0.5, rely=0.45, anchor="center", width=520, height=44)
        self.search_entry.bind("<Return>", lambda e: self.do_search())
        self.search_entry.bind("<Escape>", lambda e: self.hide_search())
        self.search_results = tk.Listbox(self.search_overlay, font=("JetBrains Mono Nerd Font", 13),
                                         bg=PANEL, fg=TEXT, selectbackground=ACCENT,
                                         selectforeground=BG, relief="flat", borderwidth=0)
        self.search_results.place(relx=0.5, rely=0.56, anchor="center", width=520, height=220)
        self.search_results.bind("<Return>", lambda e: self.launch_search_result())
        self.search_overlay.place_forget()

        # notification toast
        self.toast = tk.Label(self, bg=ACCENT, fg=BG, font=("JetBrains Mono Nerd Font", 12, "bold"),
                              padx=16, pady=8)
        self.toast.place_forget()

        # task manager overlay state
        self.task_win = None

        # controller nav note
        self.status.config(text="Right-stick = cursor  |  RB/R1 = click  |  Menu/Options = Search")

    # ---------- clock ----------
    def tick(self):
        import time
        self.clock.config(text=time.strftime("%a %b %d  %H:%M"))
        self.after(1000, self.tick)

    # ---------- XMB columns ----------
    def on_column_select(self, title, item):
        label, icon, cb = item
        if callable(cb):
            cb()

    def open_column(self, kind):
        self.content.delete("all")
        self.content_items = []
        self.content_index = 0
        if kind == "games":
            self.content_title = "GAMES"; self.content_icon = "🎮"
            
            # Jump Back In - single most recent game
            jump_back = get_jump_back_in()
            if jump_back:
                meta = load_game_metadata(jump_back["rom_path"])
                self.content_items.append((
                    f"⏮  Jump Back In: {jump_back['game_name']}",
                    "⏮",
                    lambda p=jump_back["rom_path"], s=jump_back["system"], m=load_game_metadata(jump_back["rom_path"]): self.launch_game(s, p, m)
                ))
                # Add separator
                self.content_items.append(("", "────────", lambda: None))
            
            # Recently Played
            recent = get_recently_played(limit=8)
            if recent:
                self.content_items.append(("🕐  Recently Played", "🕐", lambda: None))
                for game in recent:
                    if jump_back and game["rom_path"] == jump_back["rom_path"]:
                        continue  # Skip duplicate of jump back in
                    meta = load_game_metadata(game["rom_path"])
                    display = f"  {game['game_name']} ({game['system'].upper()})"
                    if meta and meta.get("rating", 0) > 0:
                        display += f"  ★{meta['rating']:.1f}"
                    self.content_items.append((
                        display,
                        "🎮",
                        lambda p=game["rom_path"], s=game["system"], m=load_game_metadata(game["rom_path"]): self.launch_game(s, p, m)
                    ))
                # Add separator
                self.content_items.append(("", "────────", lambda: None))
            
            # All Games by System
            self.content_title = "GAMES"; self.content_icon = "🎮"
            games = scan_games()
            for system, name, path, meta in games:
                # Build display label with rating if available
                display_name = name
                if meta and meta.get("rating", 0) > 0:
                    display_name = f"{name}  ★{meta['rating']:.1f}"
                # Find cover art
                cover_path = None
                if meta:
                    cover_path = find_cover_art(path, meta)
                self.content_items.append((name, "🕹️", lambda s=system, p=path, m=meta: self.launch_game(s, p, m)))
        elif kind == "apps":
            self.content_title = "APPLICATIONS"; self.content_icon = "📦"
            self.content_items = [
                ("Steam", "🟢", lambda: launch_app(["steam"])),
                ("Epic Games (Heroic)", "🏆", lambda: launch_app(["heroic"])),
                ("Discord", "💬", lambda: launch_app(["discord"])),
                ("SimpMusic", "🎵", lambda: launch_app(["simpmusic"])),
                ("VLC Media Player", "🎬", lambda: launch_app(["vlc"])),
                ("qBittorrent", "🌊", lambda: launch_app(["qbittorrent"])),
                ("Chiaki (PS5 Remote Play)", "🎮", lambda: launch_app(["chiaki"])),
                ("File Manager", "📁", lambda: launch_app(["thunar"])),
                ("Task Manager", "📊", self.open_task_manager),
                ("Settings", "⚙️", lambda: launch_app(["lxappearance"])),
                ("Run .exe / Wine", "🪟", self.pick_exe),
                ("Android (Waydroid)", "🤖", lambda: launch_app(["waydroid"])),
            ]
        elif kind == "settings":
            self.content_title = "SETTINGS"; self.content_icon = "⚙️"
            self.content_items = [
                ("WiFi / Network", "📶", lambda: launch_app(["nm-connection-editor"])),
                ("Bluetooth", "🔵", lambda: launch_app(["blueman-manager"])),
                ("Display / Themes", "🎨", lambda: launch_app(["lxappearance"])),
                ("Controller Mapping", "🕹️", lambda: launch_app(["kitty", "-e", "nano", "/opt/richyos/controller/controller-mouse.py"])),
                ("RetroAchievements Login", "🏆", lambda: launch_app(["kitty", "-e", "python3", "/opt/richyos/services/retroachievements-notifier.py", "--login"])),
                ("Google Drive Backup", "☁️", lambda: launch_app(["kitty", "-e", "rclone", "config"])),
                ("Game Metadata Manager", "🎨", lambda: launch_app(["richy-metadata-ui"])),
                ("Switch to Desktop Mode", "🖥️", self.switch_to_desktop),
            ]
        self.draw_content()

    def draw_content(self):
        self.content.delete("all")
        w = self.content.winfo_width() or 900
        h = self.content.winfo_height() or 600
        # header strip
        self.content.create_rectangle(0, 0, w, 56, fill=PANEL, outline=BORDER)
        self.content.create_text(20, 28, anchor="w", fill=ACCENT, font=("JetBrains Mono Nerd Font", 18, "bold"),
                                 text=f"{self.content_icon}  {self.content_title}")
        if not self.content_items:
            self.content.create_text(20, 110, anchor="w", fill=DIMTEXT, font=("JetBrains Mono Nerd Font", 14),
                                     text="No items. Add ROMs to ~/Games/<system>/")
            return
        item_h = 72  # taller to fit cover art
        y0 = 76
        visible = max(1, (h - y0) // item_h)
        start = max(0, self.content_index - visible // 2)
        start = min(start, max(0, len(self.content_items) - visible))
        for i in range(start, min(start + visible, len(self.content_items))):
            label, icon, cb = self.content_items[i]
            # Get metadata from the callback closure
            meta = None
            try:
                meta = cb.__closure__[2].cell_contents if cb.__closure__ and len(cb.__closure__) > 2 else None
            except Exception:
                pass
            
            y = y0 + (i - start) * item_h + item_h // 2
            sel = (i == self.content_index)
            
            # Draw selection background
            if sel:
                self.content.create_rectangle(10, y - item_h//2 + 4, w - 10, y + item_h//2 - 4,
                                              fill=ACCENT, outline="")
            
            # Draw cover art on the left (48x60)
            cover_x = 24
            cover_y = y - 30
            if meta:
                cover_path = find_cover_art("", meta)  # path not needed, uses metadata
                if cover_path and os.path.exists(cover_path):
                    try:
                        from PIL import Image, ImageTk
                        img = Image.open(cover_path)
                        img.thumbnail((48, 60), Image.Resampling.LANCZOS)
                        photo = ImageTk.PhotoImage(img)
                        self.content.create_image(cover_x, cover_y, anchor="nw", image=photo)
                        # Keep reference to prevent garbage collection
                        if not hasattr(self, '_cover_images'):
                            self._cover_images = []
                        self._cover_images.append(photo)
                    except Exception:
                        pass
            
            # Draw game name
            text_x = cover_x + 58
            display_name = label
            if meta and meta.get("rating", 0) > 0:
                display_name = f"{label}  ★{meta['rating']:.1f}"
            
            if sel:
                self.content.create_text(text_x, y - 10, anchor="w", fill=BG, font=("JetBrains Mono Nerd Font", 13, "bold"),
                                         text=f"{icon}  {display_name}")
            else:
                self.content.create_text(text_x, y - 10, anchor="w", fill=TEXT,
                                         font=("JetBrains Mono Nerd Font", 12), text=f"{icon}  {display_name}")
            
            # Draw system and rating on second line
            if meta:
                system_text = meta.get("system", "").upper()
                rating_text = f"  ★{meta['rating']:.1f}/100" if meta.get("rating", 0) > 0 else ""
                meta_text = f"{system_text}{rating_text}"
                if sel:
                    self.content.create_text(text_x, y + 12, anchor="w", fill=BG, font=("JetBrains Mono Nerd Font", 10),
                                             text=meta_text)
                else:
                    self.content.create_text(text_x, y + 12, anchor="w", fill=DIMTEXT,
                                             font=("JetBrains Mono Nerd Font", 10), text=meta_text)
            
        self.content.create_text(w - 24, y0 + 16, anchor="e", fill=ACCENT_DIM,
                                 font=("JetBrains Mono Nerd Font", 14), text=f"{self.content_index+1}/{len(self.content_items)}")
        self.content.bind_all("<Up>", lambda e: (self.content_move(-1), "break")[1] if False else "break")
        self.content.bind_all("<Down>", lambda e: (self.content_move(1), "break")[1] if False else "break")
        self.content.bind_all("<Return>", lambda e: self.content_activate())
        self.content.bind_all("<Left>", lambda e: "break")
        self.content.bind_all("<Right>", lambda e: "break")
        self.content.focus_set()

    def content_move(self, step):
        if not self.content_items: return
        # Skip non-selectable items (separators/headers)
        new_index = (self.content_index + step) % len(self.content_items)
        # If landing on a non-selectable item, keep moving
        while self.content_items[new_index][0] == "" or self.content_items[new_index][0].startswith("🕐") or self.content_items[new_index][0].startswith("  "):
            new_index = (new_index + step) % len(self.content_items)
            if new_index == self.content_index:  # Full loop, no valid items
                break
        self.content_index = new_index
        self.draw_content()

    def content_activate(self):
        if not self.content_items: return
        label, _, cb = self.content_items[self.content_index]
        # Skip non-selectable items
        if label == "" or label.startswith("🕐") or label.startswith("  "):
            return
        cb()

    # ---------- dock ----------
    def build_dock(self):
        for w in self.dock.winfo_children(): w.destroy()
        for label, cb in self.dock_items:
            b = tk.Button(self.dock, text=label, bg=PANEL, fg=TEXT, activebackground=HOVER,
                          activeforeground=ACCENT, relief="flat", font=("JetBrains Mono Nerd Font", 12),
                          cursor="hand2", command=cb, padx=14, pady=6, bd=0, highlightthickness=0)
            b.pack(side="left", padx=8, pady=20)

    # ---------- actions ----------
    def launch_game(self, system, path, meta=None):
        ok, err = launch_emulator(system, path)
        if not ok:
            messagebox.showerror("Emulator error", err)
        else:
            name = meta.get("name") if meta else os.path.basename(path)
            self.toast(f"Launching {name}")
            # Record play history
            record_play(path, system, name)

    def pick_exe(self):
        path = filedialog.askopenfilename(filetypes=[("Windows executables", "*.exe"), ("All files", "*")])
        if path:
            ok, err = open_exe(path)
            if not ok:
                messagebox.showerror("Wine error", err)
            else:
                self.toast(f"Running {os.path.basename(path)} with Wine")

    def open_search(self):
        self.search_overlay.place(relx=0, rely=0, relwidth=1, relheight=1)
        self.search_entry.focus_set()
        self.search_entry.delete(0, "end")
        self.search_results.delete(0, "end")

    def hide_search(self):
        self.search_overlay.place_forget()
        self.left_col._grab()

    def do_search(self):
        q = self.search_entry.get().lower()
        self.search_results.delete(0, "end")
        matches = []
        for system, name, path, meta in scan_games():
            if q in name.lower() or q in system.lower():
                display = f"{name} ({system})"
                if meta and meta.get("rating", 0) > 0:
                    display = f"{name} ★{meta['rating']:.1f} ({system})"
                matches.append((display, lambda s=system, p=path, m=meta: self.launch_game(s, p, m)))
        apps = [
            ("Steam", lambda: launch_app(["steam"])),
            ("Heroic / Epic", lambda: launch_app(["heroic"])),
            ("Discord", lambda: launch_app(["discord"])),
            ("VLC", lambda: launch_app(["vlc"])),
            ("qBittorrent", lambda: launch_app(["qbittorrent"])),
            ("SimpMusic", lambda: launch_app(["simpmusic"])),
            ("Task Manager", self.open_task_manager),
            ("File Manager", lambda: launch_app(["thunar"])),
        ]
        for label, cb in apps:
            if q in label.lower():
                matches.append((label, cb))
        for label, cb in matches[:20]:
            self.search_results.insert("end", label)
        self.search_results._cbs = [cb for _, cb in matches[:20]]

    def launch_search_result(self):
        sel = self.search_results.curselection()
        if not sel: return
        idx = sel[0]
        cb = getattr(self.search_results, "_cbs", [])[idx]
        self.hide_search()
        cb()

    def open_task_manager(self):
        if self.task_win and self.task_win.winfo_exists():
            self.task_win.lift(); return
        win = tk.Toplevel(self)
        win.title("RichyOS Task Manager")
        win.geometry("700x420")
        win.configure(bg=PANEL)
        self.task_win = win
        cols = ("pid", "name", "cpu", "mem", "status")
        tree = ttk.Treeview(win, columns=cols, show="headings", height=14)
        for c, wdt in (("pid", 60), ("name", 220), ("cpu", 80), ("mem", 100), ("status", 100)):
            tree.heading(c, text=c.upper())
            tree.column(c, width=wdt)
        tree.pack(side="left", fill="both", expand=True, padx=10, pady=10)
        scroll = ttk.Scrollbar(win, orient="vertical", command=tree.yview)
        tree.configure(yscroll=scroll.set)
        scroll.pack(side="right", fill="y")
        btns = tk.Frame(win, bg=PANEL)
        btns.pack(side="bottom", fill="x", pady=8)
        tk.Button(btns, text="Refresh", bg=ACCENT, fg=BG, relief="flat",
                  command=lambda: refresh_tasks(tree)).pack(side="left", padx=10)
        tk.Button(btns, text="End Task", bg=SYSTEM, fg="white", relief="flat",
                  command=lambda: end_task(tree)).pack(side="left", padx=10)
        tk.Button(btns, text="Close", bg=PANEL, fg=TEXT, relief="flat",
                  command=win.destroy).pack(side="right", padx=10)
        refresh_tasks(tree)

    def toast(self, msg, ms=2500):
        self.toast.config(text=msg)
        self.toast.place(relx=0.5, rely=0.9, anchor="center")
        self.after(ms, self.toast.place_forget)

    def do_shutdown(self):
        if messagebox.askyesno("RichyOS", "Shut down the system?"):
            subprocess.run(["systemctl", "poweroff"])

    def switch_to_desktop(self):
        mode_file = os.path.expanduser("~/.local/share/richyos/mode")
        os.makedirs(os.path.dirname(mode_file), exist_ok=True)
        with open(mode_file, "w") as f:
            f.write("desktop")
        self.toast("Switching to Desktop Mode...")
        self.after(800, self.destroy)

def refresh_tasks(tree):
    for i in tree.get_children(): tree.delete(i)
    try:
        out = subprocess.check_output(["ps", "-eo", "pid,comm,pcpu,pmem,stat"], text=True)
        lines = out.strip().splitlines()[1:31]
        for ln in lines:
            parts = ln.split(None, 4)
            if len(parts) == 5:
                tree.insert("", "end", values=parts)
    except Exception as e:
        tree.insert("", "end", values=("-", str(e), "-", "-", "-"))

def end_task(tree):
    sel = tree.selection()
    if not sel: return
    pid = tree.item(sel[0])["values"][0]
    try:
        subprocess.run(["kill", "-9", str(pid)])
    except Exception as e:
        messagebox.showerror("Error", str(e))

if __name__ == "__main__":
    app = RichyOSShell()
    app.mainloop()
