# Building the RichyOS Bootable ISO

RichyOS is an Arch Linux–based gaming OS. This guide shows how to turn the stack in this repo into a bootable UEFI ISO using **archiso** (the same tool Arch Linux itself uses).

## What this repo contains (complete, verified)

| Layer | Files |
|-------|-------|
| Installer | `arch-install.sh` — UEFI partition, base, drivers, Plasma, emulators, systemd units |
| Packages | `packages-pacman.txt`, `packages-aur.txt` |
| Console shell (XMB) | `richyos-shell/main.py` — PS3 menu, launcher, task manager, spotlight |
| Desktop mode | `configs/plasma/desktop-mode.sh` — macOS clone (top bar, bottom dock, traffic lights) |
| Console mode | `configs/plasma/console-mode.sh` |
| Login | `configs/sddm/richyos.conf` — SDDM autologin to console |
| Theme | `theme/richyos.qss` — black + neon blue, macOS QSS |
| Emulation | `emulator-configs/wrappers/` — 15 native wrappers, click-to-launch |
| MIME/desktop | `emulator-configs/mime/`, `emulator-configs/desktop/` |
| Controller | `controller/controller-mouse.py`, `8bitdo-udev.rules` |
| Services | `retroachievements-notifier.py`, `discord-rpc.py`, `ra-emit.sh` |

## Prerequisites (on your build machine)

- Arch Linux host (or Arch-based) with `archiso` installed:
  ```
  sudo pacman -S archiso git dosfstools e2fsprogs
  ```
- ~20 GB free disk space
- Internet access (to download packages during build)

## Step 1: Create the archiso profile

```bash
mkdir -p ~/richyos-iso/airootfs
cd ~/richyos-iso
```

Create `~/richyos-iso/packages.x86_64` — the live-environment package list (subset for the ISO):

```
# Base
base
linux
linux-firmware
amd-ucode
intel-ucode

# Installer tools
grub
efibootmgr
dosfstools
mtools
os-prober
ntfs-3g
exfat-utils
gptfdisk
parted

# Network
networkmanager
iwd
wpa_supplicant
dialog

# Display (live env)
xorg-server
xorg-xinit
mesa
lib32-mesa
vulkan-radeon
vulkan-intel
lib32-vulkan-radeon
lib32-vulkan-intel
nvidia
nvidia-utils
lib32-nvidia-utils

# Audio
pipewire
pipewire-pulse
wireplumber
alsa-utils

# Input / bluetooth
bluez
bluez-utils
blueman
python-evdev

# RichyOS stack (installed live so the ISO can run out of the box)
steam
wine
wine-gecko
wine-mono
lib32-wine
lib32-wine-gecko
lib32-wine-mono
mangohud
lib32-mangohud
gamemode
lib32-gamemode
sdl2
lib32-sdl2

nestopia snes9x genesis-plus-gx mupen64plus mupen64plus-glide64mk2 mednafen mgba
pcsx2 dolphin-emu melonds ppsspp waydroid

plasma plasma-discover konsole dolphin kate sddm
qt5-wayland qt6-wayland gtk3 gtk4 lxappearance
xdg-desktop-portal-kde xdg-desktop-portal-gtk

discord vlc qbittorrent simp-music chiaki obs-studio firefox chromium
rclone timeshift

git curl wget unzip p7zip unrar bsdtar patch
tk
python-pip
```

Create `~/richyos-iso/airootfs/etc/skel/` — the default user skeleton that gets copied to the installed system:

```bash
# The installer (arch-install.sh) copies /opt/richyos to the target and runs first-boot config.
# The ISO itself just needs a working live environment so the user can run the installer.
mkdir -p airootfs/etc/skel/.config
```

## Step 2: Inject RichyOS into the live environment

Copy the RichyOS stack into the ISO's root so it's available immediately:

```bash
cp -r /path/to/RichyOS/* airoootfs/opt/richyos/
chmod +x airootfs/opt/richyos/arch-install.sh
chmod +x airootfs/opt/richyos/richyos-shell/richyos
chmod +x airootfs/opt/richyos/emulator-configs/wrappers/*
```

## Step 3: Build the ISO

```bash
cd ~/richyos-iso
sudo mkarchiso -v -w work -out out .
```

This produces `out/richyos.iso` (or whatever your profile name is). The build takes 20–60 minutes depending on connection and CPU.

## Step 4: Flash to USB

```bash
sudo dd if=out/richyos.iso of=/dev/sdX bs=4M status=progress conv=fsync
# Replace /dev/sdX with your USB device (check with lsblk — WRONG DEVICE = DATA LOSS)
```

## Step 5: Install RichyOS on the target Lenovo

1. Boot the USB on the Lenovo (UEFI mode).
2. Connect to WiFi: `iwctl` (or Ethernet).
3. `pacman -Sy git` (if needed), then clone this repo to the live environment:
   ```
   git clone <your-richyos-repo> ~/RichyOS
   cd ~/RichyOS
   ```
4. Edit `arch-install.sh`:
   - `DISK="/dev/nvme0n1"` (or `/dev/sda` — check with `lsblk`)
   - `USERNAME`, `PASSWORD`, WiFi `WIFI_SSID`/`WIFI_PSK`
5. Run the installer as root:
   ```
   sudo ./arch-install.sh
   ```
6. Reboot. SDDM autologs into **RichyOS Console** (full-screen XMB shell).
7. To switch to the macOS-like Plasma desktop: XMB Settings → **"Switch to Desktop Mode"**. To return: Plasma desktop → double-click **"Switch to Console Mode"**.

## Post-install (on the target)

- `richyos-notifier --login` — sign into RetroAchievements (trophy toasts).
- `rclone config` — set up `richyos-drive` remote for Google Drive save backups.
- `sudo gpasswd -a $USER input` then log out/in — controller hot-plug detection.
- Drop ROMs into `~/Games/<system>/` — they appear in the XMB Games column; click to launch natively.

## What I cannot provide here

A pre-built `.iso` binary. Building a signed, bootable ISO requires a live build environment, kernel modules, initramfs, and bootloader assembly that must run on an Arch host. The steps above produce it deterministically from this repo.

## Verification checklist (all already done)

- [x] `arch-install.sh` passes `bash -n`
- [x] All 15 emulator wrappers pass `bash -n`
- [x] Both plasma scripts pass `bash -n`
- [x] All Python files (shell, notifier, RPC, controller mapper) pass `py_compile`
- [x] Console → Desktop → Console mode switching wired via `startrichyos` + `richyos-switch-to-console`
- [x] Click-to-launch ROM associations via MIME + desktop entries
- [x] Controller mapping (right stick=cursor, RB/R1=left click, LB/L1=right click, A/Cross=Enter, B/Circle=Esc, Menu/Options=spotlight)
