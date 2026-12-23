#!/usr/bin/env bash
# add-richyos-repo.sh — Add RichyOS custom repository to pacman.conf
# Run as root on the installed RichyOS system

set -euo pipefail

REPO_NAME="richyos"
REPO_URL="https://shaunrich96.github.io/RichyOS/\$arch"
PACMAN_CONF="/etc/pacman.conf"

echo "Adding RichyOS custom repository..."

# Check if repo already exists
if grep -q "^\[$REPO_NAME\]" "$PACMAN_CONF"; then
    echo "Repository [$REPO_NAME] already exists in $PACMAN_CONF"
    exit 0
fi

# Backup
cp "$PACMAN_CONF" "$PACMAN_CONF.backup.$(date +%s)"

# Append repo configuration
cat >> "$PACMAN_CONF" <<EOF

[$REPO_NAME]
SigLevel = Optional TrustAll
Server = $REPO_URL
EOF

echo "Added repository [$REPO_NAME] to $PACMAN_CONF"
echo "Server: $REPO_URL"
echo ""
echo "Now run: pacman -Sy"
echo "Then install RichyOS packages: pacman -S richy-search padmouse richy-theme richy-taskman richy-files richy-rcheevos richy-presence enrich-hardware"
