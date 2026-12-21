#!/usr/bin/env bash
# RichyOS Plasma console-mode setup (SteamOS game-mode equivalent)
# Run once after install (or from first-boot) to configure KDE Plasma:
#   - Panel as a dock (macOS-style, bottom)
#   - Black + neon-blue theme
#   - Futuristic monospace font
#   - XMB shell autostarted full-screen
#   - Desktop Mode session available for full Plasma access
set -euo pipefail

USER="richy"
USER_HOME="/home/$USER"
CONFIG_DIR="$USER_HOME/.config"

mkdir -p "$CONFIG_DIR/plasmashell" "$CONFIG_DIR/kwinrc" "$CONFIG_DIR/autostart"

# --- Plasma shell rc: dock-style panel at bottom, black + neon blue ---
cat > "$CONFIG_DIR/plasmashell/org.kde.plasma.desktop.appletsrc" <<'EOF'
[Containments][1]
activityId=
wallpaperplugin=org.kde.image
wallpaperplugin=org.kde.slideshow

[Containments][1][Applets][27]
immutability=1
plugin=org.kde.plasma.taskmanager

[Containments][1][Applets][28]
immutability=1
plugin=org.kde.plasma.digitalclock

[Containments][1][Applets][29]
immutability=1
plugin=org.kde.plasma.systemtray

[Containments][1][Applets][30]
immutability=1
plugin=org.kde.plasma.pager

[Containments][1][Configuration]
formfactor=2
location=2
lastScreen=0
geometry=0,940,1920,140
EOF

# --- KWin: no window decorations on full-screen shell, black theme ---
cat > "$CONFIG_DIR/kwinrc" <<'EOF'
[Windows]
BorderlessMaximized=true
FocusPolicy=followmouse
HoverDelay=200

[Compositing]
Enabled=true
Backend=OpenGL
OpenGLIsUnsafe=false
EOF

# --- Autostart: launch XMB shell full-screen on login ---
cat > "$CONFIG_DIR/autostart/richyos-shell.desktop" <<'EOF'
[Desktop Entry]
Name=RichyOS Shell
Exec=/usr/bin/startrichyos
Type=Application
X-GNOME-Autostart-enabled=true
EOF

# --- Theme hints ---
cat > "$CONFIG_DIR/kdeglobals" <<'EOF'
[General]
ColorScheme=RichyOSDark
widgetStyle=breeze
font=JetBrains Mono Nerd Font,13,-1,5,50,0,0,0,0,0
EOF

chown -R "$USER:$USER" "$CONFIG_DIR"
echo "[richyos-plasma] console-mode config written for $USER"