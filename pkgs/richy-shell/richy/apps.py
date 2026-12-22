"""The apps RichyOS ships besides games and emulators, and how each one is kept up to date."""
from __future__ import annotations

import subprocess
from dataclasses import dataclass

FLATHUB_URL = "https://dl.flathub.org/repo/flathub.flatpakrepo"


@dataclass(frozen=True)
class App:
    id: str
    name: str
    source: str            # "flatpak" (auto-installed and auto-updated), "pacman", or "aur" (update on request)
    ref: str               # flatpak application id or package name
    overrides: tuple = ()  # flatpak override arguments applied after install
    note: str = ""


CATALOG = (
    App("steam", "Steam", "pacman", "steam", note="updates itself; games update inside Steam"),
    App("heroic", "Heroic (Epic Games, GOG)", "flatpak", "com.heroicgameslauncher.hgl", ("--filesystem=~/Games",)),
    App("discord", "Discord", "flatpak", "com.discordapp.Discord"),
    App("vlc", "VLC media player", "flatpak", "org.videolan.VLC"),
    App("qbittorrent", "qBittorrent", "flatpak", "org.qbittorrent.qBittorrent"),
    App("chiaki", "Chiaki (PS4/PS5 Remote Play)", "flatpak", "io.github.streetpea.Chiaki4deck"),
    App("xemu", "xemu (Xbox)", "flatpak", "app.xemu.xemu", ("--filesystem=~/Games",)),
    App("simpmusic", "SimpMusic", "aur", "simpmusic-bin", note="AUR: updates are announced, not silent"),
    App("waydroid", "Waydroid (Android apps)", "pacman", "waydroid", note="vanilla LineageOS image, no Google services"),
)


def flatpak_apps() -> list:
    return [a for a in CATALOG if a.source == "flatpak"]


def aur_apps() -> list:
    return [a for a in CATALOG if a.source == "aur"]


def default_run(argv) -> tuple:
    """Run a command; returns (exit code, stdout). A missing program is exit code 127, never an exception."""
    try:
        p = subprocess.run(list(argv), capture_output=True, text=True)
    except OSError as e:
        return 127, str(e)
    return p.returncode, p.stdout
