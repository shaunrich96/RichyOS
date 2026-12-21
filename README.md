# enRichOS

A gaming-first Arch Linux distribution: black-and-neon-blue macOS-style desktop (KDE Plasma + WhiteSur), a PS3-XMB-style
dock (`enrich-xmb`), Windows `.exe` support through Proton, and a built-in emulator player (`enrich-player`, our own
libretro frontend; **no RetroArch**).

**This repository is the build recipe, not a ready ISO.** It was written and unit-tested on a machine without Arch,
root, a GPU or a controller, so it was never booted. See [Untested here](#untested-here) before you trust it.

## What you get

| Area | What |
|---|---|
| Desktop | Plasma 6 (Wayland), WhiteSur look + `EnrichNeon` colour scheme (near-black, #00e5ff accent), traffic-light buttons on the left, top bar with menu/tray/clock, desktop clock |
| Fonts / cursor | Orbitron (titles, clock) + Exo 2 (UI); black macOS cursor (`macOS` from AUR `apple_cursor`) |
| XMB | Dock at the bottom with icon magnification. Click an icon = XMB-style list. `Meta+Space` (or tap the controller's Guide button) = full-screen XMB. Categories: Games (Steam), Windows, Retro, Apps, Settings, Power, Running |
| Windows | `enrich-run` + umu-launcher + Proton-GE; one Wine prefix per program; `.exe`/`.msi` are registered with MIME and binfmt, so double-click or run `./setup.exe` |
| Retro (own player) | NES, SNES, Game Boy, Game Boy Color, Game Boy Advance, Genesis, N64, PS1 |
| Retro (standalone, bundled) | PS2 (PCSX2), PSP (PPSSPP), PS Vita (Vita3K, experimental) |
| Controllers | Pad-as-mouse/keyboard on the desktop and XMB; SDL controller database for the player |
| Hardware | `enrich-hardware`: firmware, Intel/AMD graphics + Vulkan, SOF audio, NetworkManager Wi-Fi, Bluetooth, power profiles, thermald |

## Build it (on an Arch machine)

```
sudo pacman -S --needed archiso base-devel git devtools
./build.sh repo           # as your normal user: builds our packages + the AUR ones in iso/aur-packages.txt
./build.sh profile        # assembles build/profile from archiso's releng profile
sudo ./build.sh iso       # -> out/enrichos-*.iso
```
`build.sh repo` compiles AUR packages (PCSX2 is a big one). If an AUR package fails, fix or drop it from
`iso/aur-packages.txt` and from the `depends` of `pkgs/enrich-shell/PKGBUILD`.

## Install it

1. Boot the ISO (you are auto-logged-in as `enrich`, no password, in the enRichOS desktop).
2. Run `sudo archinstall`, choose a **minimal** profile, set up disk/user/network, and **don't reboot**.
3. Run `sudo enrich-finish-install /mnt`. It copies the enRichOS repo into the new system and installs
   `enrich-desktop` + `enrich-hardware` there.
4. Reboot, pick the "enRichOS Desktop" session if SDDM asks.

## Using it

- **ROMs**: drop them in `~/Games/ROMs/<system>/` (folders: `nes snes gb gbc gba genesis n64 ps1 ps2 psp vita`), or
  double-click one anywhere. They also appear under *Retro* in the XMB.
- **BIOS** (not included, bring your own): PS1 → `~/Games/BIOS/scph*.bin`; PS2 → a BIOS image in `~/Games/BIOS/ps2/`.
- **PSP**: `.iso`/`.cso`; `.pbp` counts as PS1 unless it sits in a `psp/` folder.
- **Vita**: install the game once in Vita3K (`.vpk`/`.zip`/`.pkg` open the Vita3K installer, firmware needed), then it shows
  in the XMB. A text file `Name.psvita` containing the title ID (e.g. `PCSE00005`) also works.
- **Player keys**: Esc quit, F5 save state, F7 load state, F11 fullscreen; keyboard: arrows, Z/X/A/S, Q/W/E/R, Enter, Right-Shift.
- **Windows programs**: double-click the `.exe`/`.msi`; or XMB → Settings → Run Windows Program.

### Controllers (8BitDo and friends)

- Anything the Linux kernel exposes as a gamepad and SDL knows about works, including via the community mapping db
  (install AUR `sdl-gamecontrollerdb-git`; put your own lines in `~/.config/enrich/gamecontrollerdb.txt`).
- **8BitDo Ultimate 2C wired**: it has two USB modes. Reports say hold **X** while plugging in for XInput mode (the
  one to use) and **B** for the HID mode. A udev rule gives it raw-HID access.
- **Pad-as-mouse** (`enrich-padmouse`, a systemd user service): left stick pointer (LT slow, RT fast), right stick
  scroll, A left click, X right click, Y middle click, B Esc, Start Enter, D-pad arrow keys, Guide tap = show/hide XMB.
  **Hold Guide (or Start+Back) for 1.5 s to switch it off/on.** It switches itself off while a game process
  (enrich-player, PCSX2, PPSSPP, Vita3K, a Steam game, Proton) is running.

## Environment variables

`ENRICH_LIBRETRO_DIR` (cores, default `/usr/lib/libretro`), `ENRICH_BIOS_DIR`, `ENRICH_DATA_DIR`, `ENRICH_PROTON_DIR`,
`ENRICH_VITA3K_DIR`, and for the builder `ENRICH_BUILD_DIR`, `ENRICH_RELENG_DIR`.

## Packages that are not in the official repos

AUR: `pcsx2`, `python-pysdl2`, `proton-ge-custom-bin`, `kdotool`, `vita3k-bin`, `whitesur-*`, `apple_cursor`,
`ttf-orbitron`, `ttf-exo-2`. (Early notes assumed `pcsx2` and `python-pysdl2` were in `extra`; they are not.)

## Tested here

Python/QML unit tests (`./venv/bin/python -m pytest`, 132 tests): system detection, library scanning, ROM and Windows
launchers (command construction), the player against a fake libretro core (software and OpenGL paths, audio, saves,
input), the XMB QML rendered offscreen, the controller-to-mouse logic, packaging (`package()` of each PKGBUILD run
against the tree), shellcheck on every script, and the ISO profile assembly against a fake releng tree.

## Untested here

Everything below needs a real Arch machine and hardware, and none of it has run:

- Booting the ISO; `mkarchiso`; `makepkg` of any package; the AUR packages building.
- `customize_airootfs.sh` is gone upstream, so users/services/home are done with files and symlinks; whether the image's
  own `pacman.conf` ends up as ours is unverified.
- Real cores (nestopia, snes9x, gambatte, mgba, genesis_plus_gx, mupen64plus_next, beetle-psx) driven by our player,
  including real OpenGL for N64/PS1-HW.
- PCSX2, PPSSPP and Vita3K command lines (Vita3K flags come from forum reports and may differ per version).
- Plasma panel script, first-login script, KWin rule for the dock overlay, the `Meta+Space` shortcut, running-window
  list via `kdotool`.
- umu-launcher/Proton registration of installed programs (assumes `drive_c` directly inside the prefix).
- gamescope "console" session (experimental).
- Controller hardware: pad-as-mouse through `/dev/uinput`, the 8BitDo 2C in either mode.
- **Your Lenovo Slim 7 14IMH9**: Wi-Fi, Bluetooth, audio and graphics rely on `linux-firmware`, `sof-firmware`, Mesa and
  Intel media drivers being current. Nothing here was run on that machine. Known gaps: no NVIDIA proprietary driver,
  no IPU6 webcam support. If something doesn't work, `journalctl -b` and `dmesg | grep -i firmware` are the first
  places to look.

## Not in v1

Immutable/atomic updates, a custom disk installer (archinstall is used), shipping ROMs/BIOS, cover-art scraping.
