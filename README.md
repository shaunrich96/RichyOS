# RichyOS

A gaming-first Arch Linux distribution: a black-and-neon-blue macOS-style desktop (KDE Plasma + WhiteSur), a PS3-XMB-style
dock (`richy-xmb`), a Spotlight-style search (`richy-search`), Windows `.exe` support through Proton, Android apps through
Waydroid, and a built-in emulator player (`richy-player`, our own libretro frontend; **no RetroArch**) plus the standalone
emulators for the consoles a libretro core can't cover well. Everything can be driven by a game controller.

**This repository is the build recipe.** GitHub builds the ISO from it on every push (Actions, "Build RichyOS", artifact
`richyos-iso`), starts it in a virtual machine, opens a game for most systems and installs it to a virtual disk. It has not run on real hardware yet. Read [Untested here](#untested-here) before you trust any part of it.

## What you get

| Area | What |
|---|---|
| Desktop | Plasma 6 (Wayland), WhiteSur look + `RichyNeon` colour scheme (near-black, `#00e5ff` accent), traffic-light buttons on the left, top bar with menu/tray/clock, desktop clock. Our own macOS-style icons (see [Icons and fonts](#icons-and-fonts)) and the Inter font. Black macOS cursor (`apple_cursor`) |
| XMB | Dock at the bottom with icon magnification. Click an icon = XMB-style list. `Meta+X` (or tap Guide/Back on a pad) = full-screen XMB; on a pad the D-pad moves, A opens and B goes back. Categories: Recent, Games (Steam), Windows, Retro, Apps, Settings, Power, Running. **Recent** lists the last things you launched from the dock (only shown once there is one) |
| Search | Spotlight-style overlay: apps, games, ROMs, files, settings, power, calculator, web. `Meta+Space` or the pad's Menu/Options/Start button. On a pad, **X** opens an on-screen keyboard (D-pad moves, A types, B closes it) |
| Windows | `richy-run` + umu-launcher + Proton-GE, one Wine prefix per program (a generic file name such as `setup.exe` is told apart by the folder it sits in, so two different installers never share one); `.exe`/`.msi` registered with MIME and binfmt, so double-click or `./setup.exe` |
| Retro, own player | NES, SNES, Game Boy, Game Boy Color, Game Boy Advance, Genesis, N64, PS1 |
| Retro, standalone | Nintendo DS (melonDS), PS2 (PCSX2), PSP (PPSSPP), PS Vita (Vita3K, experimental), GameCube + Wii (Dolphin), original Xbox (xemu) |
| Cover art | Covers for your ROMs download by themselves and show in the dock and the full-screen menu. With your own API keys, also details from IGDB, TheGamesDB, SteamGridDB or MobyGames. See [Cover art](#cover-art) |
| Boot splash | `richy-plymouth`: a neon-blue Plymouth theme, off until you run `sudo richy-plymouth-enable`. See [Boot splash](#boot-splash) |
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
sudo ./build.sh iso       # -> out/richyos-*.iso (always from scratch: it assembles the profile again too)
./build.sh all            # or all of it in one go, as your normal user (sudo asks for your password on the way)
```
`build.sh repo` compiles AUR packages (PCSX2 is a big one) and our own `richy-rcheevos` (a small C library, needs `gcc`).
A line `name install` in `iso/aur-packages.txt` also installs that package on the build machine, because a later one needs it
(`rapidyaml`, for PCSX2). If an AUR package fails, fix or drop it from `iso/aur-packages.txt` and from the `depends` of the package that needs it.
`steam` needs the `multilib` repository enabled in the image's `pacman.conf`.

## Install it

1. Boot the ISO (you are auto-logged-in as `richy`, no password, in the RichyOS desktop).
2. Run `sudo archinstall`, choose a **minimal** profile, set up disk and user, choose
   **NetworkManager** as the network, and leave the installer **without rebooting**.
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
| X | Square | Tab (in Search: on-screen keyboard on/off) |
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
- Drop ROMs in `~/Games/ROMs/<system>/` (folders: `nes snes gb gbc gba nds genesis n64 ps1 ps2 psp vita gamecube wii xbox`),
  or double-click one anywhere. They appear under *Retro* in the XMB and in Search.
- **BIOS** (not included, bring your own): PS1 → `~/Games/BIOS/scph*.bin`; PS2 → a BIOS image in `~/Games/BIOS/ps2/`;
  original Xbox → the MCPX boot ROM, flash BIOS and a hard-disk image in `~/Games/BIOS/xbox/`. GameCube/Wii need none.
- **Nintendo DS**: `.nds` through the standalone **melonDS**, started fullscreen with `melonDS -f <rom>` (`-f` exists since melonDS 0.9.5:
  https://melonds.kuribo64.net/comments.php?id=174). It comes from the **AUR**
  (`melonds`) and is built into RichyOS. melonDS has its own replacement for the console's BIOS, so most games need no extra files.
- **PSP**: `.iso`/`.cso`; a `.pbp` counts as PS1 unless it sits in a `psp/` folder.
- **GameCube / Wii**: `.iso .gcm .gcz .ciso .tgc .rvz .wbfs .wia .wad` through Dolphin. **Xbox 360 is not supported** (no usable emulator).
- **Vita**: install the game once in Vita3K (`.vpk`/`.zip`/`.pkg` open its installer, firmware needed); it then shows in the XMB.
- **`.md` and `.m3u`** files are normally text and music, so outside a `genesis` or `ps1` folder they only count as games when
  they really are a Mega Drive dump or a list of discs. Open those from the dock or the Files app.
- **Built-in player keys**: Esc quit, F5 save state, F7 load state, F11 fullscreen; keyboard: arrows, Z/X/A/S, Q/W/E/R, Enter, Right-Shift.
  On a pad: **Guide**, or **Select/Back + Start**, quits; **Select + R1** saves a state, **Select + L1** loads it.
  Several players: the keyboard and the first pad are player 1, each further pad is the next player, in the order they were plugged in
  (up to 8; whether a game uses them is up to the game). Saves live in `~/Games/Saves/<system>/`.
- **Windows programs**: double-click the `.exe`/`.msi`; or XMB → Settings → Run Windows Program.

### Cover art
Covers arrive by themselves. When the Retro list has games without one, the dock starts `richy-metadata auto` in the background, which
looks them up in the libretro project's public box art collection (https://github.com/libretro-thumbnails, no account or key) and saves
them in `~/.local/share/richyos/`. They show up within a minute or two: in the dock's list, and large in the full-screen menu.
- It goes by the ROM's file name, so names from the usual lists work best: `Tetris (World) (Rev 1).gb`. A plain title such as
  `Super Metroid.sfc` is tried with the common regions. A game nobody knows keeps the normal icon and is tried again after a week.
- Only the game's name is sent. To switch it off, put `{"providers": {"libretro": {"enabled": false}}}` in `~/.config/richy-metadata.json`.
- Games installed in Vita3K show the picture they bring.

**More than covers**: with your own API keys `richy-metadata` also fetches descriptions, ratings and other pictures, and these services
are asked before the libretro collection.
1. Get free API keys from the services you want. Create `~/.config/richy-metadata.json`:
   ```
   {"providers": {
     "igdb":        {"enabled": true, "client_id": "...", "client_secret": "..."},
     "thegamesdb":  {"enabled": true, "key": "..."},
     "steamgriddb": {"enabled": true, "key": "..."},
     "mobygames":   {"enabled": true, "key": "..."}
   }}
   ```
   Nothing is looked up for a service that is not `enabled`. The keys stay in that file (yours to protect, e.g. `chmod 600`).
   The code also knows a fifth service, ScreenScraper, but its lookup was never finished (it finds nothing), so it is not offered here.
   The four above were written against the services' published formats and checked only against made-up replies, never against the
   real services: if one finds nothing, start with `richy-metadata fetch` in a terminal and read what it logs.
2. `richy-metadata scan` lists what it finds in `~/Games/ROMs`; `richy-metadata fetch` looks the games up
   (`--provider mobygames` asks only that one, `--rom FILE` only looks up that game);
   `richy-metadata download` saves the covers. `richy-metadata ui` (or the *RichyOS Metadata Manager* app) is the same in a window.
3. The dock rereads its lists whenever you open a category or the full XMB (and once a minute), so new covers appear on their own.
   A ROM you move to another folder keeps its cover (it is found again by its fingerprint; a copy gets its own entry). Images over
   25 MiB are refused, and files over 64 MiB are fingerprinted from their size plus the first and last 4 MiB so a scan stays quick.

### Icons and fonts
The icon theme `Richy` holds our own macOS-style icons: the dock, the full-screen menu, Files, Search, the task manager, and Plasma's
file manager, terminal, text editor, settings and screenshot apps. Every other app gets its icon from WhiteSur. The icons are drawn by
`scripts/make_icons.py`: change that and run it again, rather than editing the SVG files.

**Use an icon you downloaded**, for example from https://macosicons.com (their terms allow personal use on your own devices, but not
shipping the icons in an OS, so RichyOS can't include them):
1. Save it as a PNG in `~/.local/share/icons/Richy/custom/` (create the folder), named after the icon it replaces: `firefox.png`,
   `steam.png`, `com.discordapp.Discord.png`. An app's icon name is on the `Icon=` line of its file in `/usr/share/applications/` or
   `/var/lib/flatpak/exports/share/applications/`. The dock's own are `richy-games`, `richy-windows`, `richy-retro`, `richy-apps`,
   `richy-settings`, `richy-power`, `richy-running` and `richy-recent`.
2. Log out and in again. Delete the file to get the old icon back.

The system font is **Inter** (SIL Open Font License). Apple's San Francisco fonts are not included: Apple's license doesn't allow
redistributing them, or using them for the interface of a system that isn't Apple's.

### Sounds
The dock, the full-screen menu and Search tick, open and close with soft sounds in the style of the PS3's menu; there is a startup
sound, one for trophies, and Plasma's notifications, warnings and errors use the same set (the sound theme `Richy`). They are our own:
Sony's recordings are copyrighted, so RichyOS can't include them. `scripts/make_sounds.py` makes them.
- **Off or on**: dock, Settings, *System Sounds* (or `richy-sounds toggle`). It is the same switch as Plasma's in System Settings.
  The volume is *Notification Sounds* in Plasma's volume settings. The menu sounds are also silent while a game runs.
- **Your own sounds**: dock, Settings, *Open Sounds Folder* (`~/.config/richy/sounds/`). Put in a WAV, OGG, FLAC or MP3 named after
  the sound it replaces: `startup`, `move`, `category`, `select`, `open`, `back`, `error`, `notification` or `trophy`, for example
  `move.mp3`. The menu uses it right away; notifications and errors use it after the next login or `richy-sounds sync`.
  Delete the file to get ours back. `richy-sounds status` shows which files are used and `richy-sounds play move` plays one.

### Boot splash
Installing `richy-plymouth` only puts the theme on disk. To switch it on, run `sudo richy-plymouth-enable`: it adds `plymouth` to the
`HOOKS` line of `/etc/mkinitcpio.conf` (right after `udev` or `systemd`; the old file is kept as `mkinitcpio.conf.richy-bak`),
makes `richyos` the Plymouth theme and rebuilds the initramfs. It refuses, and changes nothing, on a file it does not understand (no `HOOKS=` line, a `HOOKS+=` line, no `udev` or `systemd` hook, an unclosed list). mkinitcpio reads the drop-in files in `/etc/mkinitcpio.conf.d/*.conf` after the main file and they win, so the helper reads them
too: it edits the last plain `HOOKS=` line that will really be used, in whichever file it is in (it says which), and refuses if a
later `HOOKS+=` line would undo it.
It never touches your bootloader: add `splash` (usually with `quiet`) to your kernel command line yourself; the command prints how.
To go back, copy the `.richy-bak` file over `mkinitcpio.conf` and run `sudo mkinitcpio -P`. On an encrypted disk the splash has
no passphrase prompt of its own: press `Esc` to see the text prompt. For a dry run, `RICHY_PLYMOUTH_DRYRUN=1` skips the theme and
initramfs step and `RICHY_MKINITCPIO_CONF=/path` points it at another file (then no drop-ins are read, unless you also set
`RICHY_MKINITCPIO_DROPINS=/folder`).

### Apps and updates
- **Steam** (native package, updates itself). **Epic Games** through **Heroic** (an unofficial launcher; Epic ships none for Linux).
- **Discord** with voice channels and screen share (Flatpak, with the desktop portals installed). Sharing a game's *audio* on
  Wayland may be limited.
- **VLC**, **qBittorrent**, **SimpMusic** (AUR), **Chiaki** for **PS4/PS5 Remote Play** from *your own console* on your network
  (this is not PlayStation Plus cloud streaming).
- **RichyOS updates itself.** A system timer (`richy-update.timer`, 3 minutes after boot and daily) compares the installed
  `richy-*` packages with the ones published at `releases/download/packages` in `shaunrich96/RichyOS`, and installs newer ones.
  You get a notification; log out and in to use the new version. `sudo richy-update richyos` does it right away.
  Changes reach a machine once they are in the repository **and** GitHub has built and published them, because machines
  install ready-built packages and never compile anything. If a new version needs newer Arch packages than you have, nothing
  is changed and the notification asks you to run `sudo richy-update system`.
  - To stay on the version you have, set `AUTO_RICHYOS=false` in `/etc/richy/update.conf`. If an update breaks something, do
    that first, then go back to the version your installer came with: `sudo pacman -U /opt/richy-repo/richy-*.pkg.tar.zst`
    (from a text console, `Ctrl+Alt+F3`, if the desktop doesn't start).
  - The packages are not signed: whoever can publish releases in that repository can change every RichyOS machine.
- The same timer installs and updates the **Flatpak** apps.
  Arch base-system upgrades are **off by default** (a surprise upgrade can break a working setup): you get a notification,
  then run `sudo richy-update system` when you are ready. SimpMusic updates are announced, then `richy-update aur` (it upgrades
  the installed AUR apps by name; the other AUR-built packages in the `[richy]` repo, such as PCSX2, Vita3K and
  `python-pysdl2`, are updated by `sudo richy-update system` when newer ones have been published).
  `/etc/richy/update.conf` has `AUTO_RICHYOS`, `AUTO_FLATPAK` and `AUTO_SYSTEM`.

### Android apps
Open an `.apk` (or `richy-apk install file.apk`). The first time, Waydroid downloads a vanilla LineageOS image (internet and
an admin prompt needed) **without Google services**, then launches the app. `richy-apk ui` opens the whole Android screen.
Waydroid needs kernel binder support: the stock Arch kernel has it built in since 6.12.7, otherwise use `linux-zen`.

### Trophies (RetroAchievements)
`richy-achievements login` asks for your RetroAchievements username and password once, trades them for a token and stores
only the token (`~/.config/richy/retroachievements.json`, mode 0600). After that, every achievement you unlock in the built-in
player pops up as a notification with its badge and a sound. `richy-achievements test-popup` shows what it looks like,
`status` and `logout` do what they say. It uses the official `rcheevos` library, **softcore** mode (save states stay on).
Zipped ROMs and `.chd` discs are recognised too. Games RetroAchievements doesn't recognise simply give no popups. An achievement you unlock while offline (or while the server
doesn't answer) is kept in `~/.local/state/richy/ra-pending.json` and sent the next time you play and sign in. Loading a save state
restarts the trophy tracking, so the jump in memory can't unlock one. **PCSX2, PPSSPP and Dolphin** have their own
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

## What came from the other RichyOS repository

A second agent's RichyOS (`shaunrich96/RichyOS`, `main`) was joined into this branch's history and compared with this build.
This branch stayed the base; the tree is ours, plus these pieces:

| Piece | What happened |
|---|---|
| Boot splash | Theme descriptor and the SVGs taken (the tagline was made a little narrower so it is not cut off at the edges). The script is rewritten (the original used JavaScript calls Plymouth does not have). The three PNGs are drawn from the SVGs once and committed, so building the package needs no fonts or SVG tools. Its service file, asset script and installer were not used; `richy-plymouth-enable` is new |
| Game-art scraper | Taken (MIT) with fixes: API keys were never read, SteamGridDB was added twice, the ROM folder was wrong, disc games (PS1, PS2, GameCube, Wii, PSP, Xbox) were never scanned, `download` never saved where the covers were, concurrent lookups closed each other's connection, two services could overwrite each other's picture, the window and its `ui` command could not start, IGDB, TheGamesDB and SteamGridDB requests were malformed, and a remote id could write outside the artwork folder. ScreenScraper is registered but is still an unfinished placeholder. New: the dock shows the covers |
| Nintendo DS | Written here: `.nds` detection, melonDS launch, presence and controller-mouse awareness |
| Recent row | Written here, in the dock |
| Left out | Their Tkinter shell, file manager, task manager, search, Discord presence, rcheevos and controller-mouse (this build already has all of those), their udev rules (they gave the `input` group access to whole vendors), their installers (destructive and untested), their CI workflow and their Hyprland notes (this build uses Plasma) |

Because the histories are joined, a pull request from `RichyOS_Ver.Claw` into `main` is possible; it would replace `main`'s files with this tree.

## Environment variables

`RICHY_LIBRETRO_DIR` (cores, default `/usr/lib/libretro`), `RICHY_BIOS_DIR`, `RICHY_DATA_DIR`, `RICHY_PROTON_DIR`,
`RICHY_VITA3K_DIR`, `RICHY_RCHEEVOS_LIB`, `RICHY_DISCORD_CLIENT_ID`, `RICHY_MKINITCPIO_CONF`, `RICHY_MKINITCPIO_DROPINS` and `RICHY_PLYMOUTH_DRYRUN` (boot splash helper),
and for the builder `RICHY_BUILD_DIR`, `RICHY_RELENG_DIR`, `RICHY_PKGREL` (the packages' release number; `build.sh` uses the commit
count, so it needs a full clone, not a shallow one).

## Packages that are not in the official repos

AUR: `pcsx2` (and its `rapidyaml`), `melonds`, `python-pysdl2`, `proton-ge-custom-bin`, `kdotool`, `vita3k-bin`, `whitesur-*`, `apple_cursor`,
`game-devices-udev`, `simpmusic-bin`, `paru-bin`.
Built from this repo: `richy-shell`, `richy-desktop`, `richy-hardware`, `richy-apps`, `richy-metadata`, `richy-plymouth`, `richy-rcheevos` (vendored RetroAchievements `rcheevos`, MIT, in `third_party/`).

## Tested here

`./venv/bin/python -m pytest` (723 tests): system detection, library scanning, ROM and Windows launchers (command
construction), cover art on ROM tiles against made-up scraper databases (missing, damaged, locked, pointing at missing files), the
Recent row (history file handling), the scraper's config, the fetch-then-download commands end to end, its window's actions (offscreen), artwork file names and installed command (with the network library
replaced by a stand-in), the boot splash helper on made-up `mkinitcpio.conf` files (including comments, several lines, symlinks,
nothing to change) with a stand-in for `plymouth-set-default-theme`, the built-in player against a fake libretro core (software and OpenGL paths, audio, saves, input), the XMB,
Search, task manager and file manager QML rendered offscreen and driven by keyboard events, the controller-to-mouse logic,
the Discord presence daemon against a fake Discord socket, the RetroAchievements chain (login, game hash, unlock, award,
mastery) against a fake server with the real compiled `rcheevos`, the task manager on real processes (sampling, CPU, ending,
force-killing, protection), the file manager on real temporary folders (copy/move/trash/restore), the update planner, a RichyOS update with
the real `pacman` (version 6) from a small repository on a local web server (skipped without `pacman` and root),
packaging (`package()` of each PKGBUILD run against the tree), shellcheck on every script, and the ISO profile assembly
against a **made-up releng tree** (not archiso's real profile: its real file set was not available here, so the live user's
groups are also set through `sysusers.d`).

**In a virtual machine, on every push** (`.github/scripts/boot-iso.py`): the packages and the ISO are built on Arch, the ISO boots to
the desktop with the dock, Search, network and controller-mouse service running, and free homebrew programs are opened full screen for
NES, SNES, Game Boy, Game Boy Color, Game Boy Advance, Mega Drive, N64, PSP and Nintendo DS, plus a GameCube program in Dolphin and a small
Windows program through Proton. PS1, PS2 and Xbox are only checked for the message that asks for your own BIOS. The full-screen XMB is
used to open a game with the keyboard. The ISO is also installed to an empty virtual disk (`archinstall`, then `richy-finish-install`),
started from it and signed in to. The menu and startup sounds are
played there to the end. This has software graphics, no controller, and nobody listening to the sound.

## Untested here

Everything below needs real hardware, your own files or an account, and none of it has run:

- Commercial games on any system, and PS1, PS2, PS Vita and Xbox games at all; real GameCube and Wii disc images; the xemu firmware
  autoconfiguration; speed on a real graphics chip.
- **N64**: homebrew with its own boot code (most of what libdragon makes today) does not run; the emulator core doesn't support it.
- **Nintendo DS**: controllers have to be mapped once in melonDS's own settings.
- **Cover art**: any real lookup (the services' APIs, your keys, their rate limits and terms) and the exact requests sent to
  IGDB, TheGamesDB, SteamGridDB and MobyGames; the IGDB platform numbers (N64, Wii, PS1, PS2, Xbox, Vita) match a published list
  (https://gist.github.com/ahmed-abdelazim/b533b443388baaafab3fc377e71e0109) but were not tried against IGDB; the
  scraper's window with real data. It only ever ran against a stand-in for its network library.
- **Boot splash**: Plymouth itself. The theme script was rewritten in Plymouth's language and has never been run by Plymouth;
  how the committed logo and tagline pictures look on a real boot; the real `mkinitcpio` and `plymouth-set-default-theme -R`; an
  encrypted disk with the splash; every bootloader. The tests only change a copy of the config file.
- How the sounds sound and how loud they are on real speakers; Plasma playing the sound theme for its notifications.
- Plasma: panel script, first-login script, KWin rules, global shortcuts (copied into existing users' homes by
  `richy-finish-install`; users created later get them from `/etc/skel`), `kdotool`, notification look.
- RichyOS updates from the real GitHub release, with Arch's current `pacman`, and the notification afterwards.
- Flatpak installs (the application ids are from memory), the update timer, Heroic, Discord voice and screen share, Chiaki.
- Waydroid and the whole Android layer; Steam games; larger Windows games.
- **Discord Rich Presence against the real Discord**, and **RetroAchievements against the real server** (only fakes were used);
  PS1 and N64 achievement memory maps use `rcheevos`' default regions, which the cores' memory exposure wasn't checked against.
- Controller hardware: the pad-mouse through `/dev/uinput`, the 8BitDo 2C in either mode, PlayStation pads. The on-screen keyboard
  and XMB navigation were tested with key presses made by the tests, never with a real pad through the pad daemon. Several players
  were tested with stand-in controllers only.
- The task manager and file manager on a real Plasma session (they were rendered offscreen).
- **Your Lenovo Slim 7 14IMH9**: Wi-Fi, Bluetooth, audio and graphics rely on `linux-firmware`, `sof-firmware`, Mesa and
  Intel media drivers being current. Nothing here was run on that machine. Known gaps: no NVIDIA proprietary driver,
  no IPU6 webcam. If something doesn't work, `journalctl -b` and `dmesg | grep -i firmware` are the first places to look.

## Not in v1

Immutable/atomic updates, a custom disk installer (archinstall is used), shipping ROMs/BIOS and Xbox 360 (no usable emulator).
