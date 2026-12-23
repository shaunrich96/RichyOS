#!/usr/bin/env bash
# RichyOS Arch installer
# Usage: boot Arch live ISO, run as root: ./arch-install.sh
# REVIEW DISK= and user settings before running — this partitions disks.

set -euo pipefail

# ==================== USER CONFIGURATION ====================
DISK="/dev/nvme0n1"          # change to /dev/sda if needed
HOSTNAME="richyos"
USERNAME="richy"
PASSWORD="richy"             # change me after first boot
TIMEZONE="UTC"
LOCALE="en_US.UTF-8"
KEYMAP="us"
WIFI_SSID=""
WIFI_PSK=""
# ============================================================

log() { echo "[richyos] $*"; }

require_root() {
  if [[ "$EUID" -ne 0 ]]; then
    log "Run as root"; exit 1
  fi
}

partition_disk() {
  log "Partitioning $DISK (UEFI + root)"
  parted -s "$DISK" mklabel gpt
  parted -s "$DISK" mkpart ESP fat32 1MiB 512MiB
  parted -s "$DISK" set 1 esp on
  parted -s "$DISK" mkpart primary ext4 512MiB 100%

  UEFI_PART="${DISK}p1"
  ROOT_PART="${DISK}p2"
  # handle /dev/sda style naming
  if [[ ! -e "$UEFI_PART" ]]; then UEFI_PART="${DISK}1"; ROOT_PART="${DISK}2"; fi

  mkfs.fat -F32 "$UEFI_PART"
  mkfs.ext4 -F "$ROOT_PART"
}

mount_fs() {
  mount "$ROOT_PART" /mnt
  mkdir -p /mnt/boot/efi
  mount "$UEFI_PART" /mnt/boot/efi
}

install_base() {
  log "Installing base system"
  pacstrap /mnt base base-devel linux linux-firmware linux-headers \
    networkmanager iwd wpa_supplicant dialog grub efibootmgr dosfstools mtools \
    os-prober ntfs-3g exfat-utils amd-ucode intel-ucode \
    mesa lib32-mesa vulkan-radeon vulkan-intel lib32-vulkan-radeon lib32-vulkan-intel \
    vulkan-mesa-layers lib32-vulkan-mesa-layers vulkan-icd-loader lib32-vulkan-icd-loader \
    libva-mesa-driver lib32-libva-mesa-driver mesa-vdpau lib32-mesa-vdpau \
    xorg-server xorg-xinit xorg-xrandr xorg-xsetroot xorg-xev \
    nvidia nvidia-utils lib32-nvidia-utils nvidia-settings \
    pipewire pipewire-pulse pipewire-alsa wireplumber alsa-utils sof-firmware \
    bluez bluez-utils blueman pulseaudio-bluetooth pipewire-bluetooth \
    tlp tpacpi-bb acpi_call acpid hid-apple hid-extra \
    plasma plasma-discover konsole dolphin kate sddm \
    qt5-wayland qt6-wayland gtk3 gtk4 lxappearance \
    thunar thunar-archive-plugin file-roller gvfs gvfs-mtp gvfs-gphoto2 gvfs-smb gvfs-afc \
    xdg-desktop-portal-kde xdg-desktop-portal-gtk \
    pipewire pipewire-pulse wireplumber \
    dunst notify-osd ttf-firacode-nerd ttf-jetbrains-mono-nerd noto-fonts noto-fonts-emoji \
    steam wine wine-gecko wine-mono lib32-wine lib32-wine-gecko lib32-wine-mono \
    mangohud lib32-mangohud gamemode lib32-gamemode sdl2 lib32-sdl2 \
    nestopia snes9x genesis-plus-gx mupen64plus mupen64plus-glide64mk2 mednafen \
    pcsx2 dolphin-emu melonds mgba ppsspp waydroid \
    discord qbittorrent vlc obs-studio firefox chromium htop btop lxtask \
    rclone timeshift git curl wget unzip p7zip unrar bsdtar patch
}

configure_system() {
  genfstab -U /mnt >> /mnt/etc/fstab
  arch-chroot /mnt ln -sf /usr/share/zoneinfo/"$TIMEZONE" /etc/localtime
  arch-chroot /mnt hwclock --systohc
  sed -i "s/#$LOCALE/$LOCALE/" /mnt/etc/locale.gen
  arch-chroot /mnt locale-gen
  echo "KEYMAP=$KEYMAP" > /mnt/etc/vconsole.conf
  echo "$HOSTNAME" > /mnt/etc/hostname
  cat > /mnt/etc/hosts <<EOF
127.0.0.1   localhost
::1         localhost
127.0.1.1   $HOSTNAME.localdomain $HOSTNAME
EOF
  # user
  arch-chroot /mnt useradd -m -G wheel,games,input,video,audio,optical,lp -s /bin/bash "$USERNAME"
  echo "$USERNAME:$PASSWORD" | arch-chroot /mnt chpasswd
  echo "%wheel ALL=(ALL:ALL) NOPASSWD: ALL" > /mnt/etc/sudoers.d/richyos-wheel
  # enable services
  arch-chroot /mnt systemctl enable NetworkManager bluetooth tlp acpid sddm
  arch-chroot /mnt systemctl disable tlp-sleep
  # grub UEFI
  arch-chroot /mnt grub-install --target=x86_64-efi --efi-directory=/boot/efi --bootloader-id=RichyOS
  arch-chroot /mnt grub-mkconfig -o /boot/grub/grub.cfg
}

copy_richyos() {
  log "Copying RichyOS stack into the new system"
  arch-chroot /mnt mkdir -p /opt/richyos /home/"$USERNAME"/.config /home/"$USERNAME"/Games
  SRC=""
  if [[ -d /RichyOS ]]; then SRC=/RichyOS; elif [[ -d ~/RichyOS ]]; then SRC=~/RichyOS; elif [[ -d $HOME/RichyOS ]]; then SRC=$HOME/RichyOS; fi
  if [[ -z "$SRC" ]]; then
    log "RichyOS repo not found; cloning (needs network)"
    arch-chroot /mnt git clone https://github.com/shaunrich96/RichyOS.git /mnt/opt/richyos || true
  else
    cp -r "$SRC"/* /mnt/opt/richyos/ 2>/dev/null || true
  fi
  chown -R "$USERNAME:$USERNAME" /mnt/home/"$USERNAME" 2>/dev/null || true
  chown -R root:root /mnt/opt/richyos 2>/dev/null || true
}

deploy_emulation_layer() {
  log "Deploying integrated emulation layer (wrappers + MIME associations)"
  arch-chroot /mnt mkdir -p /usr/lib/richyos/emulators /usr/share/mime/packages /usr/share/applications

  # Install emulator wrappers
  for w in "$SRC"/emulator-configs/wrappers/*; do
    bn=$(basename "$w")
    cp "$w" "/mnt/usr/lib/richyos/emulators/$bn"
    chmod +x "/mnt/usr/lib/richyos/emulators/$bn"
    # Symlink into /usr/bin so richyos-emulator and per-system wrappers are on PATH
    ln -sf "/usr/lib/richyos/emulators/$bn" "/mnt/usr/bin/$bn" 2>/dev/null || true
  done

  # Install MIME types
  cp "$SRC/emulator-configs/mime/richyos-roms.xml" "/mnt/usr/share/mime/packages/richyos-roms.xml"

  # Install .desktop associations
  cp "$SRC/emulator-configs/desktop/richyos-emulators.desktop" "/mnt/usr/share/applications/richyos-emulators.desktop"

  # Register MIME associations in mimeapps.list
  arch-chroot /mnt mkdir -p /home/"$USERNAME"/.config
  cat > "/mnt/home/$USERNAME/.config/mimeapps.list" <<'MIME'
[Default Applications]
application/x-richyos-nes=richyos-emulator-nes.desktop
application/x-richyos-snes=richyos-emulator-snes.desktop
application/x-richyos-genesis=richyos-emulator-genesis.desktop
application/x-richyos-n64=richyos-emulator-n64.desktop
application/x-richyos-ps1=richyos-emulator-ps1.desktop
application/x-richyos-gb=richyos-emulator-gb.desktop
application/x-richyos-gbc=richyos-emulator-gbc.desktop
application/x-richyos-gba=richyos-emulator-gba.desktop
application/x-richyos-ps2=richyos-emulator-ps2.desktop
application/x-richyos-wii=richyos-emulator-wii.desktop
application/x-richyos-gamecube=richyos-emulator-gamecube.desktop
application/x-richyos-nds=richyos-emulator-nds.desktop
application/x-richyos-psp=richyos-emulator-psp.desktop
application/x-richyos-vita=richyos-emulator-vita.desktop
application/x-richyos-xbox=richyos-emulator-xbox.desktop
application/x-ms-dos-executable=richyos-emulator.desktop
MIME
  chown "$USERNAME:$USERNAME" "/mnt/home/$USERNAME/.config/mimeapps.list"

  # Update MIME and desktop databases (best-effort in chroot)
  arch-chroot /mnt update-desktop-database /usr/share/applications 2>/dev/null || true
  arch-chroot /mnt update-mime-database /usr/share/mime 2>/dev/null || true

  chown -R root:root /mnt/usr/lib/richyos /mnt/usr/share/mime /mnt/usr/share/applications
}

first_boot_config() {
  log "Writing first-boot systemd units + SDDM autologin + Plasma console mode"

  # SDDM autologin to RichyOS console mode
  mkdir -p /mnt/etc/sddm.conf.d
  cat > /mnt/etc/sddm.conf.d/richyos.conf <<'EOF'
[Autologin]
User=richy
Session=richyos-console
EOF

  # Plasma console-mode session: launches XMB shell full-screen (SteamOS game mode)
  mkdir -p /mnt/usr/share/xsessions
  cat > /mnt/usr/share/xsessions/richyos-console.desktop <<'EOF'
[Desktop Entry]
Name=RichyOS Console
Comment=SteamOS-like console mode (full-screen XMB shell)
Exec=/usr/bin/startrichyos
Type=Application
EOF

  # Plasma desktop-mode session: full Plasma desktop (SteamOS desktop mode)
  cat > /mnt/usr/share/xsessions/richyos-desktop.desktop <<'EOF'
[Desktop Entry]
Name=RichyOS Desktop
Comment=Full KDE Plasma desktop mode
Exec=startplasma-wayland
Type=Application
EOF

  # Wrapper that switches between Console mode (XMB shell) and Desktop mode (Plasma)
  cat > /mnt/usr/bin/startrichyos <<'EOF'
#!/usr/bin/env bash
# RichyOS mode switcher — boots into XMB console mode by default.
# "Switch to Desktop Mode" in XMB Settings writes "desktop" to the mode file
# and exits the shell; this loop then starts Plasma. From Plasma, running
# richyos-switch-to-console writes "console" and exits Plasma, returning here.
MODE_FILE="$HOME/.local/share/richyos/mode"
mkdir -p "$(dirname "$MODE_FILE")"
echo "console" > "$MODE_FILE"

while true; do
    MODE=$(cat "$MODE_FILE" 2>/dev/null || echo "console")
    case "$MODE" in
        desktop)
            echo "console" > "$MODE_FILE"
            startplasma-wayland
            ;;
        console|*)
            python3 /opt/richyos/richyos-shell/main.py
            ;;
    esac
done
EOF
  chmod +x /mnt/usr/bin/startrichyos

  # Script to switch from Plasma desktop back to console mode
  cat > /mnt/usr/bin/richyos-switch-to-console <<'EOF'
#!/usr/bin/env bash
MODE_FILE="$HOME/.local/share/richyos/mode"
mkdir -p "$(dirname "$MODE_FILE")"
echo "console" > "$MODE_FILE"
# Log out of Plasma session to return to the mode loop (which restarts XMB shell)
if command -v qdbus6 >/dev/null 2>&1; then
    qdbus6 org.kde.ksmserver /KSMServer logout 0 0 0 2>/dev/null || true
elif command -v qdbus >/dev/null 2>&1; then
    qdbus org.kde.ksmserver /KSMServer logout 0 0 0 2>/dev/null || true
fi
# Fallback: kill the session
loginctl kill-session "$XDG_SESSION_ID" 2>/dev/null || true
EOF
  chmod +x /mnt/usr/bin/richyos-switch-to-console

  cat > /mnt/etc/systemd/system/richyos-shell.service <<'EOF'
[Unit]
Description=RichyOS XMB Shell (console mode)
After=graphical-session.target sddm.service
Wants=graphical-session.target

[Service]
Type=simple
User=richy
Environment=DISPLAY=:0
ExecStart=/usr/bin/python3 /opt/richyos/richyos-shell/main.py
Restart=on-failure

[Install]
WantedBy=graphical-session.target
EOF

  cat > /mnt/etc/systemd/system/richyos-notifier.service <<'EOF'
[Unit]
Description=RichyOS RetroAchievements Notifier
After=network.target

[Service]
Type=simple
User=richy
ExecStart=/usr/bin/python3 /opt/richyos/services/retroachievements-notifier.py
Restart=on-failure

[Install]
WantedBy=multi-user.target
EOF

  cat > /mnt/etc/systemd/system/richyos-discord-rpc.service <<'EOF'
[Unit]
Description=RichyOS Discord Rich Presence
After=network.target

[Service]
Type=simple
User=richy
ExecStart=/usr/bin/python3 /opt/richyos/services/discord-rpc.py
Restart=on-failure

[Install]
WantedBy=multi-user.target
EOF

  cat > /mnt/etc/systemd/system/richyos-drive-backup.service <<'EOF'
[Unit]
Description=RichyOS Google Drive save backup
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
User=richy
ExecStart=/usr/bin/rclone sync /home/richy/.local/share/richyos/saves richyos-drive:richyos-saves --progress
EOF

  cat > /mnt/etc/systemd/system/richyos-drive-backup.timer <<'EOF'
[Unit]
Description=Run RichyOS save backup every 30 min
[Timer]
OnCalendar=*:0/30
Persistent=true
[Install]
WantedBy=timers.target
EOF

  arch-chroot /mnt systemctl enable richyos-shell.service richyos-notifier.service richyos-discord-rpc.service richyos-drive-backup.timer sddm.service
}

finish() {
  log "Install complete. Unmount and reboot."
  umount -R /mnt || true
}

require_root
partition_disk
mount_fs
install_base
configure_system
copy_richyos
deploy_emulation_layer
first_boot_config
finish
