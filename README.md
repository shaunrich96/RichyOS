# RichyOS

A gaming-first Arch Linux distribution: a black-and-neon-blue macOS-style desktop (KDE Plasma + WhiteSur), a PS3-XMB-style
dock (`richy-xmb`), a Spotlight-style search (`richy-search`), Windows `.exe` support through Proton, Android apps through
Waydroid, and a built-in emulator player (`richy-player`, our own libretro frontend; **no RetroArch**) plus the standalone
emulators for the consoles a libretro core can't cover well. Everything can be driven by a game controller.

**This repository is the build recipe, not a ready ISO.** It was written and unit-tested on a machine without Arch, root,
a GPU or a controller, so it was never booted. Read [Untested here](#untested-here) before you trust any part of it.

## What you get

| Area | What |
|---|---|
| Desktop | Plasma 6 (Wayland), WhiteSur look + `RichyNeon` colour scheme (near-black, `#00e5ff` accent), traffic-light buttons on the left, top bar with menu/tray/clock, desktop clock. Orbitron (titles, clock) + Exo 2 (UI). Black macOS cursor (`apple_cursor`) |
| XMB | Dock at the bottom with icon magnification. Click an icon = XMB-style list. `Meta+X` (or tap Guide/Back on a pad) = full-screen XMB. Categories: Games (Steam), Windows, Retro, Apps, Settings, Power, Running |
| Search | Spotlight-style overlay: apps, games, ROMs, files, settings, power, calculator, web. `Meta+Space` or the pad's Menu/Options/Start button |
| Windows | `richy-run` + umu-launcher + Proton-GE, one Wine prefix per program name (so two different `setup.exe` files share one); `.exe`/`.msi` registered with MIME and binfmt, so double-click or `./setup.exe` |
| Retro, own player | NES, SNES, Game Boy, Game Boy Color, Game Boy Advance, Genesis, N64, PS1 |
| Retro, standalone | PS2 (PCSX2), PSP (PPSSPP), PS Vita (Vita3K, experimental), GameCube + Wii (Dolphin), original Xbox (xemu) |
| Stores and apps | Steam, Epic Games (via Heroic), Discord (voice + screen share), VLC, qBittorrent, SimpMusic, Chiaki (PS4/PS5 Remote Play). Auto-updating, see [Apps and updates](#apps-and-updates) |
| Android | Waydroid: open an `.apk` and it runs, no Google Play Services |
| Trophies | RetroAchievements in the built-in player with console-style popups |
| Discord | Your game shows as your Discord status ("Rich Presence"), emulated games included |
| Tools | `richy-taskman` (task manager) and `richy-files` (file manager) |
| Hardware | `richy-hardware`: firmware, Intel/AMD graphics + Vulkan, SOF audio, NetworkManager Wi-Fi, Bluetooth, power profiles, thermald |

## Build it (on an Arch machine)

```
sudo pacman -S --needed archiso base-devel git devtools
./build.sh repo           # as your normal user: builds our packages + the AUR ones in iso/aur-packages.txt
./build.sh profile        # assembles build/profile from archiso's releng profile
sudo ./build.sh iso       # -> out/richyos-*.iso
```
`build.sh repo` compiles AUR packages (PCSX2 is a big one) and our own `richy-rcheevos` (a small C library, needs `gcc`).
If an AUR package fails, fix or drop it from `iso/aur-packages.txt` and from the `depends` of the package that needs it.
`steam` needs the `multilib` repository enabled in the image's `pacman.conf`.

## Install it

1. Boot the ISO (you are auto-logged-in as `richy`, no password, in the RichyOS desktop).
2. Run `sudo archinstall`, choose a **minimal** profile, set up disk/user/network, and **don't reboot**.
3. Run `sudo richy-finish-install /mnt`. It copies the RichyOS repo into the new system and installs
   `richy-desktop`, `richy-hardware` and `richy-apps` there.
4. Reboot, pick the "RichyOS Desktop" session if SDDM asks. The first boot with internet installs the Flatpak apps.

## Controllers

Cursor and clicks work everywhere on the desktop, the XMB and the apps below. The layout uses SDL's controller names, so
it is the same on Xbox, PlayStation and 8BitDo pads:

| Xbox / 8BitDo | PlayStation | Does |
|---|---|---|
| Right stick | Right stick | Move the pointer (LT/L2 = slow, RT/R2 = fast) |
| RB | R1 | Left click |
| LB | L1 | Right click |
| A | Cross | Confirm (Enter) |
| B | Circle | Back (Esc) |
| Y | Triangle | Middle click |
| Left stick | Left stick | Scroll |
| D-pad | D-pad | Arrow keys |
| Menu / Start | Options | **Search** (Spotlight) |
| Guide or View/Back, tap | PS button or Share/Create, tap | Show/hide the XMB |
| Guide or View/Back, hold 1.5 s | PS button or Share/Create, hold 1.5 s | Controller mouse on/off |

- **Detection** is automatic: pads are picked up as you plug them in (SDL hot-plug), several pads can be used at once, and
  udev rules give your user access without any setup. Extra mappings: AUR `sdl-gamecontrollerdb`, or your own lines in
  `~/.config/richy/gamecontrollerdb.txt`. A pad with neither a Guide nor a Back button can't open the XMB (Search still works).
- **8BitDo Ultimate 2C wired**: it has two USB modes. Reports say hold **X** while plugging in for XInput mode (the one to
  use) and **B** for HID mode. A udev rule gives vendor `2dc8` raw-HID access.
- The controller mouse **steps aside while a game is running** (built-in player, PCSX2, PPSSPP, Vita3K, Steam/Proton games)
  so the game gets the pad, and comes back afterwards.
- Dolphin needs its controllers mapped once in its own settings (RichyOS doesn't pre-fill a profile).

## Keyboard shortcuts

| Keys | Does |
|---|---|
| `Meta+Space` | Search |
| `Meta+X` | Full-screen XMB |
| `Meta+E` | Files |
| `Ctrl+Shift+Esc` | Task manager |

## Using it

### Games and ROMs
- Drop ROMs in `~/Games/ROMs/<system>/` (folders: `nes snes gb gbc gba genesis n64 ps1 ps2 psp vita gamecube wii xbox`),
  or double-click one anywhere. They appear under *Retro* in the XMB and in Search.
- **BIOS** (not included, bring your own): PS1 → `~/Games/BIOS/scph*.bin`; PS2 → a BIOS image in `~/Games/BIOS/ps2/`;
  original Xbox → the MCPX boot ROM, flash BIOS and a hard-disk image in `~/Games/BIOS/xbox/`. GameCube/Wii need none.
- **PSP**: `.iso`/`.cso`; a `.pbp` counts as PS1 unless it sits in a `psp/` folder.
- **GameCube / Wii**: `.iso .gcm .gcz .ciso .tgc .rvz .wbfs .wia .wad` through Dolphin. **Xbox 360 is not supported** (no usable emulator).
- **Vita**: install the game once in Vita3K (`.vpk`/`.zip`/`.pkg` open its installer, firmware needed); it then shows in the XMB.
- **Built-in player keys**: Esc quit, F5 save state, F7 load state, F11 fullscreen; keyboard: arrows, Z/X/A/S, Q/W/E/R, Enter, Right-Shift.
  On a pad: **Guide**, or **Select/Back + Start**, quits; **Select + R1** saves a state, **Select + L1** loads it.
  One player only (every pad drives player 1). Saves live in `~/Games/Saves/<system>/`.
- **Windows programs**: double-click the `.exe`/`.msi`; or XMB → Settings → Run Windows Program.

### Apps and updates
- **Steam** (native package, updates itself). **Epic Games** through **Heroic** (an unofficial launcher; Epic ships none for Linux).
- **Discord** with voice channels and screen share (Flatpak, with the desktop portals installed). Sharing a game's *audio* on
  Wayland may be limited.
- **VLC**, **qBittorrent**, **SimpMusic** (AUR), **Chiaki** for **PS4/PS5 Remote Play** from *your own console* on your network
  (this is not PlayStation Plus cloud streaming).
- A system timer (`richy-update.timer`, 3 minutes after boot and daily) installs and updates the **Flatpak** apps on its own.
  Arch base-system upgrades are **off by default** (a surprise upgrade can break a working setup): you get a notification,
  then run `sudo richy-update system` when you are ready. SimpMusic updates are announced, then `richy-update aur` (it upgrades
  the installed AUR apps by name; the other AUR-built packages in the image's `[richy]` repo, such as PCSX2, Vita3K and
  `python-pysdl2`, stay at the version the image was built with until you rebuild it).
  `/etc/richy/update.conf` has `AUTO_FLATPAK` and `AUTO_SYSTEM`.

### Android apps
Open an `.apk` (or `richy-apk install file.apk`). The first time, Waydroid downloads a vanilla LineageOS image (internet and
an admin prompt needed) **without Google services**, then launches the app. `richy-apk ui` opens the whole Android screen.
Waydroid needs kernel binder support: the stock Arch kernel has it built in since 6.12.7, otherwise use `linux-zen`.

### Trophies (RetroAchievements)
`richy-achievements login` asks for your RetroAchievements username and password once, trades them for a token and stores
only the token (`~/.config/richy/retroachievements.json`, mode 0600). After that, every achievement you unlock in the built-in
player pops up as a notification with its badge and a chime. `richy-achievements test-popup` shows what it looks like,
`status` and `logout` do what they say. It uses the official `rcheevos` library, **softcore** mode (save states stay on).
Games RetroAchievements doesn't recognise simply give no popups. **PCSX2, PPSSPP and Dolphin** have their own
RetroAchievements settings: sign in inside each emulator (RichyOS doesn't set that up; check your version supports it).

### Discord status
A user service (`richy-presence`) tells Discord what you're playing: built-in player games, PCSX2, Dolphin, PPSSPP, Vita3K,
xemu, Steam games and Windows programs started by `richy-run`. Discord only shows a status for a *Discord application*
that belongs to a developer account, so you make one (free): discord.com/developers/applications → New Application →
name it "RichyOS" → copy the Application ID → `richy-presence --client-id <id>` (then log out and in).
People see "Playing RichyOS" with the game's name on the next line. Heroic/Epic and Android apps aren't detected.

### Task manager and file manager
- **Task manager** (`Ctrl+Shift+Esc`): Performance (CPU with per-thread bars, memory, network, storage, GPU load on AMD, temperature,
  battery, uptime), **Apps** (running applications with their combined CPU/memory) and **Processes**. *End task* asks first,
  then asks the program to close; *Force quit* (`Shift+Del`) kills it. Core system processes (the compositor, `systemd`, audio, …) are protected.
- **Files** (`Meta+E`, also the default for folders): places and drives, copy/cut/paste, rename, new folder, multi-select, hidden
  files, sort by column, type a path (`Ctrl+L`). Delete moves to the **trash** (restore from there); nothing is ever overwritten
  (a clash gets "name (copy)"). `Esc`/B goes up a folder; `Ctrl+W` or the window button closes it.

## Environment variables

`RICHY_LIBRETRO_DIR` (cores, default `/usr/lib/libretro`), `RICHY_BIOS_DIR`, `RICHY_DATA_DIR`, `RICHY_PROTON_DIR`,
`RICHY_VITA3K_DIR`, `RICHY_RCHEEVOS_LIB`, `RICHY_DISCORD_CLIENT_ID`, and for the builder `RICHY_BUILD_DIR`, `RICHY_RELENG_DIR`.

## Packages that are not in the official repos

AUR: `pcsx2`, `python-pysdl2`, `proton-ge-custom-bin`, `kdotool`, `vita3k-bin`, `whitesur-*`, `apple_cursor`, `ttf-orbitron`,
`ttf-exo-2`, `game-devices-udev`, `simpmusic-bin`, `paru-bin`. Built from this repo: `richy-shell`, `richy-desktop`,
`richy-hardware`, `richy-apps`, `richy-rcheevos` (vendored RetroAchievements `rcheevos`, MIT, in `third_party/`).

## Tested here

`./venv/bin/python -m pytest` (476 tests): system detection, library scanning, ROM and Windows launchers (command
construction), the built-in player against a fake libretro core (software and OpenGL paths, audio, saves, input), the XMB,
Search, task manager and file manager QML rendered offscreen and driven by keyboard events, the controller-to-mouse logic,
the Discord presence daemon against a fake Discord socket, the RetroAchievements chain (login, game hash, unlock, award,
mastery) against a fake server with the real compiled `rcheevos`, the task manager on real processes (sampling, CPU, ending,
force-killing, protection), the file manager on real temporary folders (copy/move/trash/restore), the update planner,
packaging (`package()` of each PKGBUILD run against the tree), shellcheck on every script, and the ISO profile assembly
against a **made-up releng tree** (not archiso's real profile: its real file set was not available here, so the live user's
groups are also set through `sysusers.d`).

## Untested here

Everything below needs a real Arch machine and hardware, and none of it has run:

- Booting the ISO; `mkarchiso`; the live user's `sudo` and groups at boot (`sysusers.d` plus the group file edit); `makepkg` of any package; the AUR packages building; the image's `pacman.conf` ordering.
- `customize_airootfs.sh` is gone upstream, so users/services/home are done with files and symlinks.
- Real libretro cores driven by our player, including OpenGL for N64/PS1-HW.
- Command lines for PCSX2, PPSSPP, Vita3K (flags from forum reports), Dolphin and xemu; the xemu firmware autoconfiguration.
- Plasma: panel script, first-login script, KWin rules, global shortcuts (copied into existing users' homes by
  `richy-finish-install`; users created later get them from `/etc/skel`), `kdotool`, notification look.
- Flatpak installs (the application ids are from memory), the update timer, Heroic, Discord voice and screen share, Chiaki.
- Waydroid and the whole Android layer; Steam/Proton launching.
- **Discord Rich Presence against the real Discord**, and **RetroAchievements against the real server** (only fakes were used);
  PS1 and N64 achievement memory maps use `rcheevos`' default regions, which the cores' memory exposure wasn't checked against.
- Controller hardware: the pad-mouse through `/dev/uinput`, the 8BitDo 2C in either mode, PlayStation pads.
- The task manager and file manager on a real Plasma session (they were rendered offscreen); icons there are letter tiles.
- **Your Lenovo Slim 7 14IMH9**: Wi-Fi, Bluetooth, audio and graphics rely on `linux-firmware`, `sof-firmware`, Mesa and
  Intel media drivers being current. Nothing here was run on that machine. Known gaps: no NVIDIA proprietary driver,
  no IPU6 webcam. If something doesn't work, `journalctl -b` and `dmesg | grep -i firmware` are the first places to look.

## Not in v1

Immutable/atomic updates, a custom disk installer (archinstall is used), shipping ROMs/BIOS, cover-art scraping, Xbox 360,
native gamepad navigation inside the XMB beyond the controller mouse, an on-screen keyboard in Search.
