# RichyOS

Arch Linux–based gaming operating system with a PS3 XMB-style taskbar/dock, KDE Plasma desktop (console mode + desktop mode like SteamOS), black + neon-blue PS2 aesthetic, integrated standalone emulators, Proton/Wine .exe support, controller-to-mouse mapping, RetroAchievements notifications, Discord Rich Presence, and Google Drive save backups.

## What this is

This is the complete software stack and install blueprint for RichyOS. It is **not** a pre-built bootable ISO image — building a signed, bootable distro ISO is a multi-week release-engineering task. Instead, this repo contains everything you need to install Arch on your Lenovo laptop and convert it into RichyOS in one guided pass:

- `arch-install.sh` — full install + configuration script (run on Arch live ISO)
- `packages-pacman.txt` / `packages-aur.txt` — package lists
- `richyos-shell/` — the XMB taskbar + launcher + task manager (Python/Tkinter, runs full-screen as console mode)
- `configs/sddm` — SDDM autologin + console mode login theme
- `configs/plasma` — KDE Plasma console-mode + desktop-mode setup scripts
- `theme/` — black / neon-blue PS2 QSS + cursor theme
- `emulator-configs/` — standalone emulator configs + file associations
- `controller/` — udev rules + evdev→mouse mapping script
- `services/` — systemd units for RetroAchievements notifier, Discord RPC, Drive backup

## Prerequisites

- A Lenovo laptop (Intel or AMD) with UEFI
- An 8GB+ USB stick
- The Arch Linux ISO flashed to the USB (Etcher / `dd`)
- Internet access during install

## Quick start

1. Boot the Arch live ISO on your Lenovo.
2. Connect to WiFi: `iwctl` (or use Ethernet).
3. `pacman -Sy git` then clone this repo:
   ```
   git clone <this-repo> ~/RichyOS
   cd ~/RichyOS
   chmod +x arch-install.sh
   ```
4. Edit `arch-install.sh` to set your disk (default: `/dev/nvme0n1` or `/dev/sda`), username, and WiFi credentials.
5. Run: `./arch-install.sh`
6. Reboot into RichyOS — SDDM autologs into **RichyOS Console** (full-screen XMB shell). At the SDDM gear icon you can switch to **RichyOS Desktop** for full KDE Plasma.

## Features included

- **Console mode + desktop mode (SteamOS-like)** — Boot directly into full-screen XMB console mode (PS3 menu system). SDDM autologs into RichyOS Console. From the XMB Settings column, click **"Switch to Desktop Mode"** to launch the macOS-like KDE Plasma desktop. From Plasma, double-click the **"Switch to Console Mode"** desktop icon to return to the XMB menu. The `startrichyos` wrapper handles toggling between the two modes seamlessly.
- **Proton/Wine layer** — Steam (Proton), Wine, Wine-GE, wine-gecko/mono, so `.exe` files run natively. Right-click any `.exe` → "Run with Wine".
- **XMB taskbar/dock** — `richyos-shell` is a PS3 XMB-style menu that doubles as a macOS-like dock. Launch games, apps, emulators, and spotlight search from it.
- **KDE Plasma desktop mode (macOS clone)** — Full KDE Plasma desktop styled like macOS: top menu bar with app menu + clock + system tray, bottom Dock with app launchers and task manager, traffic-light window controls (close/minimize/maximize on the left), black + neon-blue PS2 theme, futuristic JetBrains Mono Nerd Font, Papyrus icon theme, black NumCircle macOS cursor. XMB shell available as a docked app.
- **Integrated emulators** (no RetroArch): NES (nestopia), SNES (snes9x), Genesis (genesis-plus-gx), N64 (mupen64plus), PS1/GB/GBA (mednafen, mgba), PS2 (pcsx2), Wii/GameCube (dolphin-emu), DS (melonds), PSP (ppsspp), Vita (vita3k, AUR), Xbox (xemu, AUR). Click any ROM to launch.
- **Android** — Waydroid (APK installs, no Google Play Services required).
- **Launchers** — Steam + Heroic Games Launcher (Epic/GOG/Amazon), both auto-updatable via pacman/AUR.
- **Apps** — Discord (voice + screenshare), SimpMusic, VLC, qBittorrent.
- **Controller mapping** — Right stick = cursor, RB/R1 = left click, LB/L1 = right click, A/Cross = confirm, B/Circle = back. Works for Xbox, PlayStation, and 8BitDo Ultimate Wired 2C. Detection is seamless via udev + evdev.
- **Spotlight search** — bound to controller Menu/Options button; also `Super+Space`.
- **RetroAchievements** — sign in once; toast notifications pop on trophy unlock (console-style).
- **Discord Rich Presence** — all games including emulated titles show in Discord.
- **Task manager** — built into the shell: stats, running apps, kill app.
- **File manager** — Dolphin (Plasma) + Thunar + shell file browser.
- **Save backup** — rclone + systemd timer uploads emulator/save files to Google Drive.
- **Chiaki** — PS5 Remote Play included for cloud/console streaming.

## Post-install

- Log into RetroAchievements via `richyos-notifier --login`
- Configure rclone Google Drive: `rclone config` (remote name `richyos-drive`)
- Pair controllers; they're hot-plug detected automatically
- Add ROMs to `~/Games/<system>/` and they appear in the XMB game launcher automatically
- To use full desktop mode, log out and select "RichyOS Desktop" at SDDM

## Safety

This script partitions disks. Review `arch-install.sh` before running, especially `DISK=` and `HOSTNAME=`.
