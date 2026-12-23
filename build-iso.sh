#!/usr/bin/env bash
# build-iso.sh — Assemble the RichyOS archiso profile for building a bootable ISO.
#
# Run on an Arch Linux host:
#   ./build-iso.sh ~/richyos-iso          # creates the archiso profile
#   cd ~/richyos-iso
#   sudo mkarchiso -v -w work -out out .  # builds richyos.iso
#
set -euo pipefail

PROFILE_DIR="${1:-~/richyos-iso}"
PROFILE_DIR=$(cd "$PROFILE_DIR" 2>/dev/null && pwd) || (mkdir -p "$PROFILE_DIR" && cd "$PROFILE_DIR" && pwd)
RICHYOS_SRC="$(cd "$(dirname "$0")" && pwd)"

echo "[build-iso] Creating archiso profile at $PROFILE_DIR"

# --- Create archiso profile directory structure ---
mkdir -p "$PROFILE_DIR/airootfs/opt/richyos"
mkdir -p "$PROFILE_DIR/airootfs/etc/skel"
mkdir -p "$PROFILE_DIR/airootfs/etc/systemd/system"
mkdir -p "$PROFILE_DIR/airootfs/etc/systemd/user"
mkdir -p "$PROFILE_DIR/airootfs/usr/local/bin"
mkdir -p "$PROFILE_DIR/grub"
mkdir -p "$PROFILE_DIR/syslinux"
mkdir -p "$PROFILE_DIR/efiboot/loader/entries"

# --- Copy archiso profile configs ---
cp "$RICHYOS_SRC/profiledef.sh" "$PROFILE_DIR/"
cp "$RICHYOS_SRC/packages.x86_64" "$PROFILE_DIR/"
cp "$RICHYOS_SRC/packages-aur.txt" "$PROFILE_DIR/"
cp "$RICHYOS_SRC/pacman.conf" "$PROFILE_DIR/"
cp -r "$RICHYOS_SRC/configs/grub/"* "$PROFILE_DIR/grub/"
cp -r "$RICHYOS_SRC/configs/syslinux/"* "$PROFILE_DIR/syslinux/"
cp -r "$RICHYOS_SRC/configs/efiboot/"* "$PROFILE_DIR/efiboot/"

# --- Copy RichyOS packages (for building in chroot) ---
mkdir -p "$PROFILE_DIR/airootfs/opt/richyos/packages"
for pkg in richy-search padmouse richy-theme richy-taskman richy-files richy-rcheevos richy-presence enrich-hardware; do
    if [ -d "$RICHYOS_SRC/$pkg" ]; then
        cp -r "$RICHYOS_SRC/$pkg" "$PROFILE_DIR/airootfs/opt/richyos/packages/"
    fi
done

# --- Copy RichyOS stack into the live-image root ---
cp -r "$RICHYOS_SRC/"* "$PROFILE_DIR/airootfs/opt/richyos/"

# --- Copy live-environment overlays ---
cp -r "$RICHYOS_SRC/configs/airootfs/etc/skel/"* "$PROFILE_DIR/airootfs/etc/skel/" 2>/dev/null || true
cp -r "$RICHYOS_SRC/configs/airootfs/etc/systemd/"* "$PROFILE_DIR/airootfs/etc/systemd/system/" 2>/dev/null || true
cp -r "$RICHYOS_SRC/configs/airootfs/usr/local/bin/"* "$PROFILE_DIR/airootfs/usr/local/bin/" 2>/dev/null || true

# --- Make scripts executable ---
chmod +x "$PROFILE_DIR/airootfs/opt/richyos/arch-install.sh"
chmod +x "$PROFILE_DIR/airootfs/opt/richyos/richyos-shell/richyos"
chmod +x "$PROFILE_DIR/airootfs/opt/richyos/emulator-configs/wrappers/"*
chmod +x "$PROFILE_DIR/airootfs/opt/richyos/configs/plasma/"*.sh
chmod +x "$PROFILE_DIR/airootfs/opt/richyos/services/ra-emit.sh"
chmod +x "$PROFILE_DIR/airootfs/usr/local/bin/richyos-install"

echo ""
echo "[build-iso] Profile created at $PROFILE_DIR"
echo ""
echo "Next steps (on an Arch Linux host with root):"
echo "  cd $PROFILE_DIR"
echo "  sudo mkarchiso -v -w work -out out ."
echo ""
echo "This produces out/richyos.iso. Flash it to USB:"
echo "  sudo dd if=out/richyos.iso of=/dev/sdX bs=4M status=progress conv=fsync"
echo ""
echo "Then boot the USB on your laptop and run: sudo richyos-install"
