# RichyOS — Integrated Emulation Layer (native click-to-launch)

Emulation is built directly into the OS — no RetroArch, no separate emulator installs needed by the user. Clicking any ROM in the file manager or XMB shell launches the game instantly through the integrated emulator wrapper.

## How it works

1. **ROM dropped into `~/Games/<system>/`** → appears automatically in the XMB "Games" column.
2. **Click the ROM** → file manager uses MIME association → `richyos-emulator <rom>` launches the correct standalone emulator.
3. **`richyos-emulator`** (at `/usr/lib/richyos/emulators/richyos-emulator`, symlinked to `/usr/bin/richyos-emulator`) detects the system by file extension and routes to the per-system wrapper.
4. **Per-system wrapper** (`/usr/lib/richyos/emulators/richyos-emulator-<system>`) launches the emulator with save-state paths and emits a RetroAchievements session hook.
5. **Saves** written to `~/.local/share/richyos/saves/<system>/` and synced to Google Drive every 30 min via rclone.

## Wrappers (all in `/usr/lib/richyos/emulators/`, on PATH via `/usr/bin` symlinks)

| ROM extension | System | Wrapper | Emulator (package) |
|---------------|--------|---------|-------------------|
| `.nes` | NES | `richyos-emulator-nes` | nestopia |
| `.sfc .smc` | SNES | `richyos-emulator-snes` | snes9x |
| `.gen .md` | Sega Genesis | `richyos-emulator-genesis` | genesis-plus-gx |
| `.n64 .v64 .z64` | N64 | `richyos-emulator-n64` | mupen64plus + glide64mk2 |
| `.bin .cue .iso` | PlayStation 1 | `richyos-emulator-mednafen` | mednafen |
| `.gb` | Game Boy | `richyos-emulator-mednafen` | mednafen |
| `.gbc` | Game Boy Color | `richyos-emulator-mednafen` | mednafen |
| `.gba` | Game Boy Advance | `richyos-emulator-gba` | mgba |
| `.iso .bin .cue` | PlayStation 2 | `richyos-emulator-ps2` | pcsx2 |
| `.wbfs .wbf1 .iso .elf .dol` | Wii | `richyos-emulator-dolphin` | dolphin-emu |
| `.iso .gcm .dol .elf` | GameCube | `richyos-emulator-dolphin` | dolphin-emu |
| `.nds` | Nintendo DS | `richyos-emulator-nds` | melonds |
| `.iso .cso` | PSP | `richyos-emulator-psp` | ppsspp |
| `.vpk` | PS Vita | `richyos-emulator-vita` | vita3k (AUR) |
| `.iso .xbe` | Original Xbox | `richyos-emulator-xbox` | xemu (AUR) |
| `.exe` | Windows | `richyos-emulator` | Wine / Proton-GE |

## MIME + desktop associations

- `emulator-configs/mime/richyos-roms.xml` → installed to `/usr/share/mime/packages/`
- `emulator-configs/desktop/richyos-emulators.desktop` → installed to `/usr/share/applications/`
- `~/.config/mimeapps.list` → maps each ROM MIME type to its emulator `.desktop`

Click any `.nes`, `.iso`, `.gba`, `.exe`, etc. in Dolphin/Thunar and it launches natively — no extra steps.

## RetroAchievements + Discord

- The wrapper writes a session hook to `~/.local/share/richyos/ra-trigger.json` on launch.
- `richyos-notifier` watches for unlock events and shows console-style toast popups.
- `richyos-discord-rpc` broadcasts the running emulator + system to Discord Rich Presence.

## ROM directories

System        Directory
─────────────────────────────
NES           ~/Games/nes
SNES          ~/Games/snes
Genesis/MD    ~/Games/genesis
N64           ~/Games/n64
PlayStation 1 ~/Games/ps1
Game Boy      ~/Games/gb
Game Boy C    ~/Games/gbc
Game Boy A    ~/Games/gba
PlayStation 2 ~/Games/ps2
Wii           ~/Games/wii
GameCube      ~/Games/gamecube
Nintendo DS   ~/Games/nds
PSP           ~/Games/psp
PS Vita       ~/Games/vita
Xbox          ~/Games/xbox

Android APKs: ~/Games/android — install with `waydroid session start` then
`waydroid app install file.apk` (no Google Play Services required).
