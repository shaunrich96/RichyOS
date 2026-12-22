# RichyOS — design (approved 2026-12-20)

## Intent
A gaming-first Arch Linux distribution in the spirit of SteamOS. The person wants a console-like machine where nothing needs a terminal: double-click a Windows `.exe` and it runs, double-click a ROM and it plays, and every installed game shows up in a PS3-XMB-style menu that behaves like the macOS dock, on a desktop that looks like macOS.

## Goals
- Arch-based live/install ISO built with archiso (project is the deliverable; user builds it on an Arch host).
- macOS-looking desktop: KDE Plasma (Wayland) with WhiteSur theme/icons/cursor, top bar (menu, tray, clock), desktop clock widget.
- XMB dock: own app. Collapsed = bottom-centre translucent dock with magnifying icons (Games, Windows, Retro, Apps, Settings, Power, Running if available). Click = vertical XMB list above the icon. Hotkey expands to full-screen XMB with animated month-coloured waves. Mouse + keyboard.
- Windows layer: Proton-GE + umu-launcher; `richy-run` handles .exe/.msi (MIME + binfmt), one prefix per program, installers register what they install; Steam games shown too.
- Emulation built into the OS, **no RetroArch**: our own libretro frontend ("RichyOS Player") loads the cores directly. Systems: NES (nestopia), SNES (snes9x), Genesis (genesis_plus_gx), N64 (mupen64plus_next, OpenGL), PS1 (beetle-psx; HW variant when GL available). PS2 = PCSX2 shipped in the image and launched by the same `richy-rom` entry point (no usable libretro core).
- Opening a ROM from the file manager launches it; ROM folders are also scanned into the XMB.
- Experimental second session: console mode (gamescope + full-screen XMB).

## Non-goals
Immutable/A-B updates like SteamOS; gamepad menu navigation in v1 (keyboard/mouse; Steam Input later); shipping ROMs or BIOS files; scraping cover art; a custom compositor or desktop from scratch; our own emulator cores.

## Anti-goals
Requiring the person to install or configure any emulator; shipping or fetching copyrighted ROM/BIOS.

## Constraints
No Arch host, root or real cores in the authoring sandbox: ISO boot, KWin rules, Plasma layout script, kdotool and real-core playback cannot be verified here and will be labelled untested.

## Approaches considered (for emulation)
1. Bundle RetroArch as hidden engine — lowest risk. Rejected by the person.
2. **Own libretro frontend (chosen)** — Python + SDL2 (pysdl2) host that dlopens cores; software-framebuffer path for 2D/PS1, OpenGL FBO path for N64/PS1-HW. Tested here against a fake libretro core built with gcc.
3. Own player for 2D + bundled engine for 3D — rejected (two paths).

## Decisions made by the builder (flag in README)
Plasma over a custom shell; PySide6/QML for the XMB; stdlib Python for library/launchers; KWin rules + maximized transparent overlay with input mask for the dock; umu-launcher + proton-ge from AUR/multilib; archinstall as installer; package names verified against Arch/AUR pages. Correction found during the build: `pcsx2` and `python-pysdl2` are AUR-only, not in extra.


## Amendment 1 (2026-12-21, requested by the person)
- Name is **RichyOS** (internal id `richy`).
- More systems: Game Boy, Game Boy Color (gambatte core), Game Boy Advance (mgba core) in our own player; PSP via standalone PPSSPP (extra); PS Vita via Vita3K (AUR, experimental: games must be installed into Vita3K, then launch by title ID).
- Theme: black with neon-blue (#00e5ff) accents, Orbitron + Exo 2 fonts, black macOS cursor (apple_cursor "macOS"), custom colour scheme on top of WhiteSur.
- Controller as mouse/keyboard everywhere on the desktop (`richy-padmouse`: SDL game controller API in, uinput out), stepping aside while a game runs. Overrides the earlier non-goal "gamepad menu navigation".
- Hardware: `richy-hardware` meta-package (firmware, Intel/AMD graphics, SOF audio, NetworkManager Wi-Fi, Bluetooth, power management) aimed at the person's Lenovo Slim 7i 14IMH9. NVIDIA proprietary and IPU6 webcam are out of v1.
- Installer: archinstall plus `richy-finish-install`.


## Amendment 2 (2026-12-21 to 2026-12-23, requested by the person)
- Renamed from "enRichOS" (taken by another company) to **RichyOS**.
- **Controller**: right stick = pointer, RB/R1 = left click, LB/L1 = right click, A/Cross = confirm, B/Circle = back, identical on Xbox, PlayStation and 8BitDo layouts; Menu/Options/Start opens Spotlight-style search; seamless detection through SDL hot-plug and udev. Supersedes the Amendment 1 mapping.
- **Search** (`richy-search`): apps, games, ROMs, files, settings, power, calculator and web; `Meta+Space`.
- **More systems**: GameCube and Wii (Dolphin), original Xbox (xemu; needs the person's own firmware). Xbox 360 is out of scope (no usable emulator).
- **Apps**: Steam, Epic (Heroic), Discord with voice and screen share, SimpMusic, VLC, qBittorrent, Chiaki. Chiaki is PS4/PS5 *Remote Play* of the person's own console, not PS Plus cloud streaming. Flatpaks update themselves daily; Arch base-system upgrades do not (unattended upgrades can break a gaming setup).
- **Android**: Waydroid with a vanilla LineageOS image (no Google services); APKs open directly.
- **RetroAchievements** in the built-in player through the official `rcheevos` library (softcore); console-style popup on unlock. Standalone emulators use their own RetroAchievements settings.
- **Discord Rich Presence** for built-in, standalone, Steam and Proton games, via our own IPC client; the person must create their own Discord application id.
- **Task manager** (`richy-taskman`) and **file manager** (`richy-files`), both usable with a controller; ending a task always asks first and core system processes are protected; deleting files only moves them to the trash and nothing is ever overwritten.
- Still unbuilt/untested here: see the README's "Untested here".
