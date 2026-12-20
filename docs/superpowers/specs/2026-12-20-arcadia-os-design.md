# Arcadia OS — design (approved 2026-12-20)

## Intent
A gaming-first Arch Linux distribution in the spirit of SteamOS. The person wants a console-like machine where nothing needs a terminal: double-click a Windows `.exe` and it runs, double-click a ROM and it plays, and every installed game shows up in a PS3-XMB-style menu that behaves like the macOS dock, on a desktop that looks like macOS.

## Goals
- Arch-based live/install ISO built with archiso (project is the deliverable; user builds it on an Arch host).
- macOS-looking desktop: KDE Plasma (Wayland) with WhiteSur theme/icons/cursor, top bar (menu, tray, clock), desktop clock widget.
- XMB dock: own app. Collapsed = bottom-centre translucent dock with magnifying icons (Games, Windows, Retro, Apps, Settings, Power, Running if available). Click = vertical XMB list above the icon. Hotkey expands to full-screen XMB with animated month-coloured waves. Mouse + keyboard.
- Windows layer: Proton-GE + umu-launcher; `arcadia-run` handles .exe/.msi (MIME + binfmt), one prefix per program, installers register what they install; Steam games shown too.
- Emulation built into the OS, **no RetroArch**: our own libretro frontend ("Arcadia Player") loads the cores directly. Systems: NES (nestopia), SNES (snes9x), Genesis (genesis_plus_gx), N64 (mupen64plus_next, OpenGL), PS1 (beetle-psx; HW variant when GL available). PS2 = PCSX2 shipped in the image and launched by the same `arcadia-rom` entry point (no usable libretro core).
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
Plasma over a custom shell; PySide6/QML for the XMB; stdlib Python for library/launchers; KWin rules + maximized transparent overlay with input mask for the dock; umu-launcher + proton-ge from AUR/multilib; archinstall as installer; package names verified against Arch/AUR pages except `pcsx2` (assumed in extra).
