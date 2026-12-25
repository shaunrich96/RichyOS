#!/usr/bin/env bash
# Turn on Arch's 32-bit package repository (Steam and Proton need it) and refresh the package lists.
set -euo pipefail
if ! grep -q '^\[multilib\]' /etc/pacman.conf; then
  printf '\n[multilib]\nInclude = /etc/pacman.d/mirrorlist\n' >> /etc/pacman.conf
fi
pacman -Syu --noconfirm
