#!/usr/bin/env bash
# RichyOS Plasma DESKTOP MODE — macOS clone (SteamOS desktop mode equivalent)
# Full KDE Plasma desktop styled like macOS: top menu bar, bottom dock,
# traffic-light window controls, black + neon-blue theme, futuristic font,
# black macOS cursor. XMB shell available as an app from the dock.
set -euo pipefail

USER="richy"
USER_HOME="/home/$USER"
CONFIG_DIR="$USER_HOME/.config"
THEME_DIR="$USER_HOME/.local/share/richyos/theme"

mkdir -p "$CONFIG_DIR" "$THEME_DIR"

# =====================================================================
# 1. FONTS — futuristic monospace (JetBrains Mono Nerd Font)
# =====================================================================
cat > "$CONFIG_DIR/kdeglobals" <<'EOF'
[General]
ColorScheme=RichyOSDark
widgetStyle=breeze
font=JetBrains Mono Nerd Font,13,-1,5,50,0,0,0,0,0
menuFont=JetBrains Mono Nerd Font,13,-1,5,50,0,0,0,0,0
taskBarFont=JetBrains Mono Nerd Font,13,-1,5,50,0,0,0,0,0
windowTitleFont=JetBrains Mono Nerd Font,13,-1,5,50,0,0,0,0,0
fixed=JetBrains Mono Nerd Font,13,-1,5,50,0,0,0,0,0
smallestReadableFont=JetBrains Mono Nerd Font,11,-1,5,50,0,0,0,0,0
iconTheme=RichyOS-MacIcons
cursorTheme=NumCircle
showTooltips=true
EOF

# =====================================================================
# 2. COLOR SCHEME — black + neon blue PS2/macOS hybrid
# =====================================================================
mkdir -p "$CONFIG_DIR/color-schemes"
cat > "$CONFIG_DIR/color-schemes/RichyOSDark.colors" <<'EOF'
[ColorScheme:General]
Name=RichyOS Dark
Description=Black background with neon blue accents (PS2/macOS aesthetic)

[Colors:Window]
BackgroundNormal=0a0a0f
BackgroundAlternate=11111a
ForegroundNormal=e8eef7
ForegroundInactive=8a93a0
ForegroundLink=00d2ff
DecorationFocus=00d2ff
DecorationHover=00a8c8
DecorationFocusMax=00d2ff
DecorationHoverMax=00a8c8

[Colors:Selection]
BackgroundNormal=00d2ff
ForegroundNormal=0a0a0f

[Colors:Button]
BackgroundNormal=11111a
BackgroundAlternate=1a2030
ForegroundNormal=e8eef7
ForegroundInactive=8a93a0
ForegroundLink=00d2ff
DecorationFocus=00d2ff
DecorationHover=00a8c8

[Colors:View]
BackgroundNormal=0a0a0f
BackgroundAlternate=11111a
ForegroundNormal=e8eef7
ForegroundInactive=8a93a0
ForegroundLink=00d2ff
DecorationFocus=00d2ff
DecorationHover=00a8c8

[Colors:Tooltip]
BackgroundNormal=1a2030
ForegroundNormal=e8eef7
EOF

# =====================================================================
# 3. KWIN — macOS traffic-light window buttons, borderless maximized
# =====================================================================
cat > "$CONFIG_DIR/kwinrc" <<'EOF'
[Windows]
BorderlessMaximized=true
FocusPolicy=followmouse
HoverDelay=200
ActiveScreenEdgeThreshold=10
ClickRaise=true
DoubleClickInterval=400
FocusStealingPreventionLevel=1
NoLoneWindowPlacement=centered
OpaqueShadeRange=70
ShadeActive=true
ShadeInactive=true

[Compositing]
Enabled=true
Backend=OpenGL
OpenGLIsUnsafe=false
LatteDockCorners=false
UnredirectFullscreen=true
CheckIsSafe=true
GLPlatformInterface=auto
GLTextureFilter=1
DisableChecks=false
CoresCount=4
BackendList=OpenGL,GLX,EGL

[Effect:-kwin4_effect_blur]
Enabled=true
BiNative=true
Contrast=0.0
EnabledAtStartup=true
Passes=1
Kernel=5
ContrastExclude=0.0

[Effect:dimscreen]
EnabledAtStartup=false

[Effect:kwin4_effect_blur]
Enabled=true

[Effect:lamp]
Enabled=false

[Effect:mag]
Enabled=false

[Effect:presentwindows]
Enabled=true

[Effect:slide]
Enabled=true

[Effect:zoom]
Enabled=false

[Plugin:org.kde.kwin.wayland.decoration]
Enabled=true

[Plugin:org.kde.kwin.x11.decoration]
Enabled=true
EOF

# =====================================================================
# 4. PLASMA PANELS — macOS layout
#
#   Panel 1 (TOP): macOS menu bar — app menu (left), window title (center),
#                   system tray + clock (right)
#   Panel 2 (BOTTOM): macOS Dock — app launchers + task manager
# =====================================================================

cat > "$CONFIG_DIR/plasma-org.kde.plasma.desktop-appletsrc" <<'EOF'
[Containments][1]
activityId=
wallpaperplugin=org.kde.image
lastDesktop=0

[Containments][1][Applets][1]
immutability=1
plugin=org.kde.plasma.panel

[Containments][1][Applets][1][Configuration]
location=2
formfactor=0
geometry=0,0,1920,32

[Containments][1][Applets][1][Applets][10]
immutability=1
plugin=org.kde.plasma.globalmenu

[Containments][1][Applets][1][Applets][11]
immutability=1
plugin=org.kde.plasma.taskmanager

[Containments][1][Applets][1][Applets][11][Configuration]
launchers=org.kde.plasma.kickoff,org.kde.plasma.krunner

[Containments][1][Applets][1][Applets][12]
immutability=1
plugin=org.kde.plasma.systemtray

[Containments][1][Applets][1][Applets][13]
immutability=1
plugin=org.kde.plasma.digitalclock

[Containments][1][Applets][1][Applets][13][Configuration]
timeFormat=HH:mm
dateFormat=ddd MMM d

[Containments][2]
activityId=
wallpaperplugin=org.kde.image

[Containments][2][Applets][1]
immutability=1
plugin=org.kde.plasma.panel

[Containments][2][Applets][1][Configuration]
location=6
formfactor=0
geometry=0,1048,1920,72

[Containments][2][Applets][1][Applets][10]
immutability=1
plugin=org.kde.plasma.dock
EOF

# =====================================================================
# 5. ICON THEME — Papyrus (macOS-style), fallback to Breeze
# =====================================================================
cat > "$CONFIG_DIR/icontheme.json" <<'EOF'
{"name":"RichyOS-MacIcons","inherits":["Papirus","Breeze"],"theme":"RichyOS-MacIcons"}
EOF

# =====================================================================
# 6. CURSOR THEME — black macOS cursor (num-circle-cursors)
# =====================================================================
mkdir -p "$CONFIG_DIR/icons/default"
cat > "$CONFIG_DIR/icons/default/index.theme" <<'EOF'
[Icon Theme]
Name=NumCircle
Comment=Black macOS-style cursor theme
Inherits=Breeze
EOF

# =====================================================================
# 7. AUTOSTART — XMB shell as a docked app in desktop mode
# =====================================================================
mkdir -p "$CONFIG_DIR/autostart"
cat > "$CONFIG_DIR/autostart/richyos-shell.desktop" <<'EOF'
[Desktop Entry]
Name=RichyOS Shell
GenericName=PS3 XMB Taskbar
Comment=RichyOS XMB menu, game launcher, task manager
Exec=/usr/bin/startrichyos
Icon=richyos
Terminal=false
Type=Application
Categories=Game;System;
X-GNOME-Autostart-enabled=false
EOF

# Desktop icon to switch back to Console mode
DESKTOP_DIR="$USER_HOME/Desktop"
mkdir -p "$DESKTOP_DIR"
cat > "$DESKTOP_DIR/RichyOS-Console.desktop" <<'EOF'
[Desktop Entry]
Name=Switch to Console Mode
GenericName=RichyOS Console (XMB)
Comment=Exit Plasma and return to the XMB console menu
Exec=richyos-switch-to-console
Icon=richyos
Terminal=false
Type=Application
Categories=Game;System;
EOF
chmod +x "$DESKTOP_DIR/RichyOS-Console.desktop"

# Also add to autostart as a visible Plasma panel item (best-effort)
cat > "$CONFIG_DIR/autostart/richyos-switch-console.desktop" <<'EOF'
[Desktop Entry]
Name=RichyOS Console Switcher
Exec=richyos-switch-to-console
Type=Application
X-GNOME-Autostart-enabled=false
EOF

chown -R "$USER:$USER" "$CONFIG_DIR" "$DESKTOP_DIR"

# =====================================================================
# 8. KWIN RULES for macOS feel (traffic-light buttons on left)
# =====================================================================
cat > "$CONFIG_DIR/kwinrulesrc" <<'EOF'
[Rules]
count=1

[Rule0]
Name=macOS Traffic Light
Description=Show window buttons on left like macOS
types=1,2,4
wmclass=.*
title=.*
active=true
decorationButtons=1
EOF

echo "[richyos-plasma] macOS desktop mode configured for $USER"
