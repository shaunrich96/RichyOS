#!/usr/bin/env bash
# build-iso.sh — Helper to assemble the archiso profile for RichyOS.
# Run on an Arch Linux host: ./build-iso.sh
# This creates the profile; you then run `mkarchiso` to produce the ISO.
set -euo pipefail

PROFILE_DIR="${1:-~/richyos-iso}"
PROFILE_DIR=$(cd "$PROFILE_DIR" && pwd) 2>/dev/null || mkdir -p "$PROFILE_DIR"
RICHYOS_SRC="$(cd "$(dirname "$0")" && pwd)"

echo "[build-iso] Creating archiso profile at $PROFILE_DIR"

mkdir -p "$PROFILE_DIR/airootfs/opt/richyos"
mkdir -p "$PROFILE_DIR/airootfs/etc/skel"

# Copy the full RichyOS stack into the live environment
cp -r "$RICHYOS_SRC/"* "$PROFILE_DIR/airootfs/opt/richyos/"

# Make scripts executable
chmod +x "$PROFILE_DIR/airootfs/opt/richyos/arch-install.sh"
chmod +x "$PROFILE_DIR/airootfs/opt/richyos/richyos-shell/richyos"
chmod +x "$PROFILE_DIR/airootfs/opt/richyos/emulator-configs/wrappers/"*
chmod +x "$PROFILE_DIR/airootfs/opt/richyos/configs/plasma/"*.sh
chmod +x "$PROFILE_DIR/airootfs/opt/richyos/services/ra-emit.sh"

# Package list for the live ISO
cat > "$PROFILE_DIR/packages.x86_64" <<'EOF'
# Base
base
linux
linux-firmware
amd-ucode
intel-ucode

# Installer / disk tools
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

# Display (live env + GPU drivers for Intel/AMD/NVIDIA Lenovo laptops)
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

# Input / bluetooth / controller support
bluez
bluez-utils
blueman
python-evdev

# RichyOS gaming stack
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

# Standalone emulators (no RetroArch)
nestopia snes9x genesis-plus-gx mupen64plus mupen64plus-glide64mk2 mednafen mgba
pcsx2 dolphin-emu melonds ppsspp waydroid

# KDE Plasma desktop (console + desktop mode)
plasma plasma-discover konsole dolphin kate sddm
qt5-wayland qt6-wayland gtk3 gtk4 lxappearance
xdg-desktop-portal-kde xdg-desktop-portal-gtk

# Apps
discord vlc qbittorrent simp-music chiaki obs-studio firefox chromium
rclone timeshift

# Build / system tools
git curl wget unzip p7zip unrar bsdtar patch
tk
python-pip
EOF

# Packages to remove from the live image (keep it lean)
cat > "$PROFILE_DIR/packages.x86_64.remove" <<'EOF'
# (none by default)
EOF

echo "[build-iso] Profile created. Next steps:"
echo "  cd $PROFILE_DIR"
echo "  sudo mkarchiso -v -w work -out out ."
echo "  # produces out/*.iso"
echo ""
echo "  Then flash to USB and run ./arch-install.sh on the target Lenovo."
