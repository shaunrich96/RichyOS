#!/usr/bin/env bash
# render_plymouth_assets.sh - Convert SVG assets to PNG for Plymouth
# Requires: rsvg-convert (librsvg) or inkscape

set -euo pipefail

SRC_DIR="$(cd "$(dirname "$0")" && pwd)/images"
OUT_DIR="$SRC_DIR"

# Check for rsvg-convert or inkscape
if command -v rsvg-convert >/dev/null 2>&1; then
    CONVERT="rsvg-convert"
elif command -v inkscape >/dev/null 2>&1; then
    CONVERT="inkscape"
else
    echo "Error: Need rsvg-convert (librsvg) or inkscape to render SVGs"
    echo "Install: sudo pacman -S librsvg  # or inkscape"
    exit 1
fi

echo "Rendering Plymouth assets..."

# Particle (32x32)
if [ "$CONVERT" = "rsvg-convert" ]; then
    rsvg-convert -w 32 -h 32 "$SRC_DIR/particle.svg" -o "$OUT_DIR/particle.png"
    rsvg-convert -w 400 -h 120 "$SRC_DIR/richyos_logo.svg" -o "$OUT_DIR/richyos_logo.png"
    rsvg-convert -w 300 -h 50 "$SRC_DIR/richyos_text.svg" -o "$OUT_DIR/richyos_text.png"
else
    inkscape --export-type=png -w 32 -h 32 "$SRC_DIR/particle.svg" -o "$OUT_DIR/particle.png"
    inkscape --export-type=png -w 400 -h 120 "$SRC_DIR/richyos_logo.svg" -o "$OUT_DIR/richyos_logo.png"
    inkscape --export-type=png -w 300 -h 50 "$SRC_DIR/richyos_text.svg" -o "$OUT_DIR/richyos_text.png"
fi

echo "Done. Assets in $OUT_DIR:"
ls -la "$OUT_DIR"/*.png 2>/dev/null
