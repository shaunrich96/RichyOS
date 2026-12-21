#!/usr/bin/env bash
# RichyOS RetroAchievements trigger emitter.
# Emulators (or a wrapper) call this when a RA achievement unlocks:
#   ra-emit.sh "TITLE" "DESCRIPTION"
# The notifier (services/retroachievements-notifier.py) picks up the sidecar
# and shows a console-style toast notification.
set -euo pipefail
CONFIG_DIR="${HOME:-/home/richy}/.local/share/richyos"
mkdir -p "$CONFIG_DIR"
TITLE="${1:-Achievement}"
DESC="${2:-}"
TS=$(date +%s)
cat > "$CONFIG_DIR/ra-trigger.json" <<JSON
{"id":"$TS","title":"$TITLE","desc":"$DESC","ts":$TS}
JSON
# notify-send fallback (console-style toast)
notify-send -u critical -i /opt/richyos/theme/icon.png "RetroAchievements" "Trophy unlocked: $TITLE" 2>/dev/null || true
