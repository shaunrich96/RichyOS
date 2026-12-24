#!/usr/bin/env bash
# RichyOS image builder.
#   ./build.sh repo      build our packages (+ the AUR ones in iso/aur-packages.txt) into build/repo   (non-root, needs makepkg + sudo)
#                        its three steps can be run apart: own (our packages), aur [name...], index (the pacman database)
#   ./build.sh profile   assemble the archiso profile in build/profile                                (no root needed)
#   ./build.sh iso       run mkarchiso on that profile -> out/*.iso                                   (root)
#   ./build.sh all       repo + profile + iso                                                         (non-root, asks sudo for the iso step)
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
build="${RICHY_BUILD_DIR:-$here/build}"
releng="${RICHY_RELENG_DIR:-/usr/share/archiso/configs/releng}"

die() { echo "build.sh: $*" >&2; exit 1; }

install_built() {  # install_built <package dir> : makepkg -s only finds dependencies in the official repos, so an AUR
                   # package that a later one needs has to be installed on this machine first
  local files=() f
  while IFS= read -r f; do
    case "$f" in *-debug-*) continue ;; esac
    if [ -f "$f" ]; then files+=("$f"); fi
  done < <(cd "$1" && PKGDEST="$build/repo" makepkg --packagelist)
  [ "${#files[@]}" -gt 0 ] || die "no built package found for $1"
  sudo pacman -U --noconfirm --needed "${files[@]}"
}

import_keys() {  # import_keys <package dir> : makepkg checks a source's signature against the exact keys its recipe names, but
                 # never fetches them. Only those keys are fetched, by their full fingerprint.
  local key
  while read -r key; do
    gpg --list-keys "$key" >/dev/null 2>&1 && continue
    if [ -f "$1/keys/pgp/$key.asc" ]; then gpg --import "$1/keys/pgp/$key.asc"; continue; fi
    gpg --keyserver hkps://keyserver.ubuntu.com --recv-keys "$key" || gpg --keyserver hkps://keys.openpgp.org --recv-keys "$key"
  done < <(sed -nE 's/^[[:space:]]*validpgpkeys = ([0-9A-F]{40})$/\1/p' "$1/.SRCINFO" 2>/dev/null)
}

set_pkgrel() {  # the PKGBUILDs in pkgs/ read RICHY_PKGREL: machines only update when a version goes up, and the commit count always does
  if [ -n "${RICHY_PKGREL:-}" ]; then export RICHY_PKGREL; return; fi
  [ -e "$here/.git" ] || return 0      # a plain copy of the sources: the PKGBUILDs fall back to 1
  local shallow
  shallow="$(git -C "$here" rev-parse --is-shallow-repository)" || die "git can't read $here"
  [ "$shallow" = false ] || die "this is a shallow clone, so the commit count (our release number) is wrong: run 'git fetch --unshallow'"
  RICHY_PKGREL="$(git -C "$here" rev-list --count HEAD)" || die "git can't count the commits in $here"
  export RICHY_PKGREL
}

need_makepkg() {
  command -v makepkg >/dev/null || die "makepkg not found (run this on Arch Linux)"
  [ "$(id -u)" -ne 0 ] || die "run '$1' as a normal user, not root"
  mkdir -p "$build/repo" "$build/aur"
}

cmd_own() {
  need_makepkg "${1:-own}"
  set_pkgrel
  for d in "$here"/pkgs/*/; do
    ( cd "$d" && PKGDEST="$build/repo" makepkg -dfc --noconfirm )
  done
}

make_aur() {  # make_aur <recipe dir>
  ( cd "$1" && PKGDEST="$build/repo" makepkg -sfc --noconfirm --needed )
  # Some recipes ask a web service for the version. When it doesn't answer they carry on without a number, and pacman could
  # not order such a package among the others: build it again with the version its maintainer wrote down.
  if grep -qsE '^pkgver=[^0-9$]*$' "$1/PKGBUILD"; then
    ( cd "$1" && PKGDEST="$build/repo" makepkg --packagelist ) | xargs -d '\n' rm -f --
    git -C "$1" checkout -q -- PKGBUILD
    echo 'unset -f pkgver' >> "$1/PKGBUILD"
    ( cd "$1" && PKGDEST="$build/repo" makepkg -sfc --noconfirm --needed )
  fi
}

cmd_aur() {  # cmd_aur [name...] : every package in iso/aur-packages.txt, or only the ones named, in the list's order
  need_makepkg aur
  local want=" $* " name how
  for name in "$@"; do
    grep -qE "^$name([[:space:]]|\$)" "$here/iso/aur-packages.txt" || die "$name is not in iso/aur-packages.txt"
  done
  # The list is read on descriptor 3, so nothing makepkg starts can swallow the rest of it from standard input.
  while read -r name how <&3; do
    case "$name" in ''|'#'*) continue ;; esac
    if [ $# -gt 0 ] && [[ "$want" != *" $name "* ]]; then continue; fi
    [ -d "$build/aur/$name" ] || git clone "https://aur.archlinux.org/$name.git" "$build/aur/$name"
    import_keys "$build/aur/$name"
    make_aur "$build/aur/$name"
    if [ "$how" = install ]; then install_built "$build/aur/$name"; fi
  done 3< "$here/iso/aur-packages.txt"
  tidy_repo
}

tidy_repo() {  # drop debug symbols, which would only make the image bigger, and use file names that GitHub keeps as they are:
               # the ":" of a version epoch would be changed on upload, and pacman would then ask for a file that isn't there
  local f name
  rm -f "$build"/repo/*-debug-*.pkg.tar.*
  for f in "$build"/repo/*.pkg.tar.*; do
    [ -f "$f" ] || continue
    name="$(basename "$f")"
    if [ "$name" != "${name//[^A-Za-z0-9._+-]/.}" ]; then mv -f "$f" "$build/repo/${name//[^A-Za-z0-9._+-]/.}"; fi
  done
}

cmd_index() {  # the pacman database of build/repo
  command -v repo-add >/dev/null || die "repo-add not found (run this on Arch Linux)"
  rm -f "$build"/repo/richy.db* "$build"/repo/richy.files*
  tidy_repo
  repo-add "$build/repo/richy.db.tar.zst" "$build"/repo/*.pkg.tar.zst
}

cmd_repo() {
  cmd_own repo
  cmd_aur
  cmd_index
}

enable_unit() {   # enable_unit <unit> <wants-dir under etc/systemd/system>
  mkdir -p "$airootfs/etc/systemd/system/$2"
  ln -sf "/usr/lib/systemd/system/$1" "$airootfs/etc/systemd/system/$2/$1"
}

add_to_group() {  # add_to_group <group> <member> : only if the group exists in airootfs/etc/group
  [ -f "$airootfs/etc/group" ] || return 0
  awk -F: -v OFS=: -v g="$1" -v m="$2" '$1==g { $4 = ($4=="" ? m : $4 "," m) } { print }' \
    "$airootfs/etc/group" > "$airootfs/etc/group.new" && mv "$airootfs/etc/group.new" "$airootfs/etc/group"
}

cmd_profile() {
  [ -d "$releng" ] || die "archiso releng profile not found at $releng (install the archiso package, or set RICHY_RELENG_DIR)"
  profile="$build/profile"
  airootfs="$profile/airootfs"
  rm -rf "$profile"
  mkdir -p "$build"
  cp -a "$releng" "$profile"

  # packages
  { cat "$profile/packages.x86_64"; grep -vE '^[[:space:]]*(#|$)' "$here/iso/packages.extra"; } \
    | awk '!seen[$0]++' > "$profile/packages.x86_64.new"
  mv "$profile/packages.x86_64.new" "$profile/packages.x86_64"

  # archiso gives the live system 256 MB of writable space by default, too little for a desktop: allow up to half the RAM
  while IFS= read -r f; do
    sed -i 's/archisobasedir=%INSTALL_DIR%/& cow_spacesize=50%/' "$f"
  done < <(grep -rlF 'archisobasedir=%INSTALL_DIR%' "$profile" --include='*.cfg' --include='*.conf' || true)

  # image identity + permissions
  sed -i -E \
    -e 's/^iso_name=.*/iso_name="richyos"/' \
    -e 's/^iso_label=.*/iso_label="RICHYOS_$(date +%Y%m)"/' \
    -e 's/^iso_publisher=.*/iso_publisher="RichyOS"/' \
    -e 's/^iso_application=.*/iso_application="RichyOS Live\/Install"/' \
    "$profile/profiledef.sh"
  # zstd instead of xz: packs in a fraction of the time and reads much faster from a USB stick, for a slightly bigger image
  cat >> "$profile/profiledef.sh" <<'PERMS'
airootfs_image_tool_options=('-comp' 'zstd' '-Xcompression-level' '15' '-b' '1M')
file_permissions+=(
  ["/usr/local/bin/richy-finish-install"]="0:0:755"
  ["/etc/sudoers.d"]="0:0:750"
  ["/etc/sudoers.d/10-richy-wheel"]="0:0:440"
)
PERMS

  # pacman.conf: multilib (Steam/Proton need 32-bit libs) + our repo
  if grep -q '^#\[multilib\]' "$profile/pacman.conf"; then
    sed -i '/^#\[multilib\]/,/^#Include/ s/^#//' "$profile/pacman.conf"
  elif ! grep -q '^\[multilib\]' "$profile/pacman.conf"; then
    printf '\n[multilib]\nInclude = /etc/pacman.d/mirrorlist\n' >> "$profile/pacman.conf"
  fi
  cp "$profile/pacman.conf" "$profile/pacman.conf.runtime"
  printf '\n[richy]\nSigLevel = Optional TrustAll\nServer = file://%s/repo\n' "$build" >> "$profile/pacman.conf"
  mkdir -p "$airootfs/etc"
  { cat "$profile/pacman.conf.runtime"; printf '\n[richy]\nSigLevel = Optional TrustAll\nServer = file:///opt/richy-repo\n'; } \
    > "$airootfs/etc/pacman.conf"
  rm "$profile/pacman.conf.runtime"

  # static overlay from the repo
  cp -a "$here/iso/airootfs/." "$airootfs/"

  # live user (passwordless, sudo via wheel)
  echo "richy:x:1000:1000:RichyOS live user:/home/richy:/bin/bash" >> "$airootfs/etc/passwd"
  echo "richy::14871::::::" >> "$airootfs/etc/shadow"
  # Only edit group/gshadow when the releng profile ships them: a group file made here would replace the system's
  # own (no wheel, no video) and the adds below would do nothing. sysusers.d sets the memberships at boot either way.
  if [ -f "$airootfs/etc/group" ]; then echo "richy:x:1000:" >> "$airootfs/etc/group"; fi
  if [ -f "$airootfs/etc/gshadow" ]; then echo "richy:!::" >> "$airootfs/etc/gshadow"; fi
  for g in wheel video audio input; do add_to_group "$g" richy; done
  mkdir -p "$airootfs/etc/sysusers.d"
  { echo "g richy 1000"; for g in wheel video audio input; do echo "m richy $g"; done; } \
    > "$airootfs/etc/sysusers.d/richy-live.conf"
  mkdir -p "$airootfs/etc/sudoers.d" "$airootfs/etc/tmpfiles.d" "$airootfs/etc/sddm.conf.d"
  echo '%wheel ALL=(ALL:ALL) NOPASSWD: ALL' > "$airootfs/etc/sudoers.d/10-richy-wheel"
  # home is built from /etc/skel at boot, so the packaged skel files (kwin rule, shortcut, cursor) land in it
  printf 'C /home/richy 0750 richy richy - /etc/skel\nZ /home/richy - richy richy -\n' \
    > "$airootfs/etc/tmpfiles.d/richy-live-home.conf"
  echo richyos > "$airootfs/etc/hostname"
  cat > "$airootfs/etc/sddm.conf.d/richy.conf" <<'CONF'
[Autologin]
User=richy
Session=richy-desktop.desktop

[Theme]
Current=breeze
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
  ln -sf /usr/lib/systemd/user/richy-padmouse.service \
    "$airootfs/etc/systemd/user/graphical-session.target.wants/richy-padmouse.service"

  # ship the local package repo inside the image so `richy-finish-install` can use it offline
  if [ -d "$build/repo" ]; then
    mkdir -p "$airootfs/opt/richy-repo"
    cp -a "$build/repo/." "$airootfs/opt/richy-repo/"
  fi
  echo "profile ready: $profile"
}

cmd_iso() {
  command -v mkarchiso >/dev/null || die "mkarchiso not found (install the archiso package)"
  [ "$(id -u)" -eq 0 ] || die "run 'iso' as root (sudo ./build.sh iso)"
  [ -f "$build/repo/richy.db.tar.zst" ] || die "no local repo yet: run ./build.sh repo first"
  # mkarchiso skips every step its work folder says is done, and the profile holds a copy of the package repo: start both
  # afresh, or a rebuild would hand back the previous image.
  if grep -qF " $build/work/" /proc/self/mounts; then
    die "something is still mounted under $build/work (an interrupted build?): unmount it or reboot, then try again"
  fi
  rm -rf --one-file-system "$build/work"
  cmd_profile
  if [ -n "${SUDO_UID:-}" ]; then chown -hR "$SUDO_UID:${SUDO_GID:-$SUDO_UID}" "$build/profile"; fi   # so `profile` still works without root
  mkarchiso -v -w "$build/work" -o "$here/out" "$build/profile"
}

case "${1:-}" in
  repo) cmd_repo ;;
  own) cmd_own ;;
  aur) shift; cmd_aur "$@" ;;
  index) cmd_index ;;
  profile) cmd_profile ;;
  iso) cmd_iso ;;
  all)   # makepkg refuses root and mkarchiso needs it, so only the last step goes through sudo
    cmd_repo
    sudo env RICHY_BUILD_DIR="$build" RICHY_RELENG_DIR="$releng" bash "$here/build.sh" iso ;;
  *) sed -n '2,7p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 2 ;;
esac
