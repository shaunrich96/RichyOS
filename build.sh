#!/usr/bin/env bash
# enRichOS image builder.
#   ./build.sh repo      build our packages (+ the AUR ones in iso/aur-packages.txt) into build/repo   (non-root, needs makepkg + sudo)
#   ./build.sh profile   assemble the archiso profile in build/profile                                (no root needed)
#   ./build.sh iso       run mkarchiso on that profile -> out/*.iso                                   (root)
#   ./build.sh all       repo + profile + iso
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
build="${ENRICH_BUILD_DIR:-$here/build}"
releng="${ENRICH_RELENG_DIR:-/usr/share/archiso/configs/releng}"

die() { echo "build.sh: $*" >&2; exit 1; }

cmd_repo() {
  command -v makepkg >/dev/null || die "makepkg not found (run this on Arch Linux)"
  [ "$(id -u)" -ne 0 ] || die "run 'repo' as a normal user, not root"
  mkdir -p "$build/repo" "$build/aur"
  rm -f "$build"/repo/enrich.db* "$build"/repo/enrich.files*
  for d in "$here"/pkgs/*/; do
    ( cd "$d" && PKGDEST="$build/repo" makepkg -dfc --noconfirm )
  done
  while read -r name; do
    case "$name" in ''|'#'*) continue ;; esac
    [ -d "$build/aur/$name" ] || git clone "https://aur.archlinux.org/$name.git" "$build/aur/$name"
    ( cd "$build/aur/$name" && PKGDEST="$build/repo" makepkg -sfc --noconfirm --needed )
  done < "$here/iso/aur-packages.txt"
  repo-add "$build/repo/enrich.db.tar.zst" "$build"/repo/*.pkg.tar.zst
}

enable_unit() {   # enable_unit <unit> <wants-dir under etc/systemd/system>
  mkdir -p "$airootfs/etc/systemd/system/$2"
  ln -sf "/usr/lib/systemd/system/$1" "$airootfs/etc/systemd/system/$2/$1"
}

add_to_group() {  # add_to_group <group> <member> : only if the group exists in airootfs/etc/group
  awk -F: -v OFS=: -v g="$1" -v m="$2" '$1==g { $4 = ($4=="" ? m : $4 "," m) } { print }' \
    "$airootfs/etc/group" > "$airootfs/etc/group.new" && mv "$airootfs/etc/group.new" "$airootfs/etc/group"
}

cmd_profile() {
  [ -d "$releng" ] || die "archiso releng profile not found at $releng (install the archiso package, or set ENRICH_RELENG_DIR)"
  profile="$build/profile"
  airootfs="$profile/airootfs"
  rm -rf "$profile"
  mkdir -p "$build"
  cp -a "$releng" "$profile"

  # packages
  { cat "$profile/packages.x86_64"; grep -vE '^[[:space:]]*(#|$)' "$here/iso/packages.extra"; } \
    | awk '!seen[$0]++' > "$profile/packages.x86_64.new"
  mv "$profile/packages.x86_64.new" "$profile/packages.x86_64"

  # image identity + permissions
  sed -i -E \
    -e 's/^iso_name=.*/iso_name="enrichos"/' \
    -e 's/^iso_label=.*/iso_label="ENRICHOS_$(date +%Y%m)"/' \
    -e 's/^iso_publisher=.*/iso_publisher="enRichOS"/' \
    -e 's/^iso_application=.*/iso_application="enRichOS Live\/Install"/' \
    "$profile/profiledef.sh"
  cat >> "$profile/profiledef.sh" <<'PERMS'
file_permissions+=(
  ["/usr/local/bin/enrich-finish-install"]="0:0:755"
  ["/etc/sudoers.d"]="0:0:750"
  ["/etc/sudoers.d/10-enrich-wheel"]="0:0:440"
)
PERMS

  # pacman.conf: multilib (Steam/Proton need 32-bit libs) + our repo
  if grep -q '^#\[multilib\]' "$profile/pacman.conf"; then
    sed -i '/^#\[multilib\]/,/^#Include/ s/^#//' "$profile/pacman.conf"
  elif ! grep -q '^\[multilib\]' "$profile/pacman.conf"; then
    printf '\n[multilib]\nInclude = /etc/pacman.d/mirrorlist\n' >> "$profile/pacman.conf"
  fi
  cp "$profile/pacman.conf" "$profile/pacman.conf.runtime"
  printf '\n[enrich]\nSigLevel = Optional TrustAll\nServer = file://%s/repo\n' "$build" >> "$profile/pacman.conf"
  mkdir -p "$airootfs/etc"
  { cat "$profile/pacman.conf.runtime"; printf '\n[enrich]\nSigLevel = Optional TrustAll\nServer = file:///opt/enrich-repo\n'; } \
    > "$airootfs/etc/pacman.conf"
  rm "$profile/pacman.conf.runtime"

  # static overlay from the repo
  cp -a "$here/iso/airootfs/." "$airootfs/"

  # live user (passwordless, sudo via wheel)
  echo "enrich:x:1000:1000:enRichOS live user:/home/enrich:/bin/bash" >> "$airootfs/etc/passwd"
  echo "enrich::14871::::::" >> "$airootfs/etc/shadow"
  echo "enrich:x:1000:" >> "$airootfs/etc/group"
  echo "enrich:!::" >> "$airootfs/etc/gshadow"
  for g in wheel video audio input; do add_to_group "$g" enrich; done
  mkdir -p "$airootfs/etc/sudoers.d" "$airootfs/etc/tmpfiles.d" "$airootfs/etc/sddm.conf.d"
  echo '%wheel ALL=(ALL:ALL) NOPASSWD: ALL' > "$airootfs/etc/sudoers.d/10-enrich-wheel"
  # home is built from /etc/skel at boot, so the packaged skel files (kwin rule, shortcut, cursor) land in it
  printf 'C /home/enrich 0750 enrich enrich - /etc/skel\nZ /home/enrich - enrich enrich -\n' \
    > "$airootfs/etc/tmpfiles.d/enrich-live-home.conf"
  echo enrichos > "$airootfs/etc/hostname"
  cat > "$airootfs/etc/sddm.conf.d/enrich.conf" <<'CONF'
[Autologin]
User=enrich
Session=enrich-desktop.desktop

[Theme]
CursorTheme=macOS
Font=Exo 2,10
CONF

  # services: NetworkManager replaces releng's iwd + systemd-networkd
  rm -f "$airootfs"/etc/systemd/system/*.wants/iwd.service \
        "$airootfs"/etc/systemd/system/*.wants/systemd-networkd.service \
        "$airootfs"/etc/systemd/system/*.wants/systemd-networkd-wait-online.service \
        "$airootfs"/etc/systemd/system/sockets.target.wants/systemd-networkd.socket
  rm -f "$airootfs"/etc/systemd/network/*.network
  enable_unit NetworkManager.service multi-user.target.wants
  enable_unit NetworkManager-dispatcher.service multi-user.target.wants
  enable_unit systemd-resolved.service multi-user.target.wants
  enable_unit thermald.service multi-user.target.wants
  enable_unit bluetooth.service bluetooth.target.wants
  enable_unit power-profiles-daemon.service graphical.target.wants
  ln -sf /usr/lib/systemd/system/sddm.service "$airootfs/etc/systemd/system/display-manager.service"
  ln -sf /usr/lib/systemd/system/graphical.target "$airootfs/etc/systemd/system/default.target"
  mkdir -p "$airootfs/etc/systemd/user/graphical-session.target.wants"
  ln -sf /usr/lib/systemd/user/enrich-padmouse.service \
    "$airootfs/etc/systemd/user/graphical-session.target.wants/enrich-padmouse.service"

  # ship the local package repo inside the image so `enrich-finish-install` can use it offline
  if [ -d "$build/repo" ]; then
    mkdir -p "$airootfs/opt/enrich-repo"
    cp -a "$build/repo/." "$airootfs/opt/enrich-repo/"
  fi
  echo "profile ready: $profile"
}

cmd_iso() {
  command -v mkarchiso >/dev/null || die "mkarchiso not found (install the archiso package)"
  [ "$(id -u)" -eq 0 ] || die "run 'iso' as root (sudo ./build.sh iso)"
  [ -f "$build/repo/enrich.db.tar.zst" ] || die "no local repo yet: run ./build.sh repo first"
  [ -d "$build/profile" ] || cmd_profile
  mkarchiso -v -w "$build/work" -o "$here/out" "$build/profile"
}

case "${1:-}" in
  repo) cmd_repo ;;
  profile) cmd_profile ;;
  iso) cmd_iso ;;
  all) cmd_repo; cmd_profile; cmd_iso ;;
  *) sed -n '2,6p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 2 ;;
esac
