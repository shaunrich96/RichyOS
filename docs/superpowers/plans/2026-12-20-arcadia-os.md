# Arcadia OS Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A buildable archiso project for a gaming-first Arch distro with an XMB-style dock, macOS-looking Plasma desktop, a Proton `.exe` layer and a built-in libretro player (no RetroArch).

**Architecture:** One Python package `arcadia` (stdlib + pysdl2 + PySide6) containing the library scanner, `arcadia-rom` / `arcadia-run` launchers, `arcadia-player` (our libretro frontend) and the XMB QML shell. Two PKGBUILDs (`arcadia-shell`, `arcadia-desktop` meta+config) feed a local repo that an archiso profile (releng + overlay) installs.

**Tech Stack:** Python 3.11+, pysdl2 (SDL2), PySide6/QtQuick, pytest, gcc (fake test core), bash, archiso, KDE Plasma 6.

**Spec:** `docs/superpowers/specs/2026-12-20-arcadia-os-design.md`

## Global Constraints

- Emulation uses our own libretro frontend; RetroArch is not a dependency anywhere.
- Systems/cores: NES `nestopia_libretro.so`, SNES `snes9x_libretro.so`, Genesis `genesis_plus_gx_libretro.so`, N64 `mupen64plus_next_libretro.so`, PS1 `mednafen_psx_libretro.so` (SW) / `mednafen_psx_hw_libretro.so` (GL); cores live in `/usr/lib/libretro/`. PS2 = `pcsx2-qt`.
- No ROMs or BIOS shipped; BIOS looked up in `~/Games/BIOS`, ROMs in `~/Games/ROMs/<system id>/`.
- Windows layer: `umu-run` with `PROTONPATH` from `/usr/share/steam/compatibility_tools.d/*`, one prefix per program under `~/.local/share/arcadia/prefixes/`.
- Items handed to the XMB carry an `argv` list; the UI never builds commands itself.
- Anything not runnable in the sandbox (ISO boot, KWin rules, Plasma layout, kdotool, real cores) is labelled untested in README.

## Review Focus

- ROM/exe paths containing spaces, unicode and quotes launch intact (argv lists, never shell strings).
- Missing core `.so` or missing BIOS shows a readable message and exits non-zero, not a traceback.
- Zipped ROMs work for cores that cannot read zip (player extracts to a temp file).
- Empty library / missing Steam dir yields empty categories, not an exception.
- Closing the window mid-run or a core that sends 0 audio frames does not hang or crash the player.

---

### Task 1: Systems table and ROM detection

**Files:** Create `pkgs/arcadia-shell/arcadia/__init__.py`, `systems.py`; Test `tests/test_systems.py`

**Interfaces:**
- Produces: `SYSTEMS: dict[str, System]` (`System` dataclass: `id, name, exts: tuple[str,...], cores: tuple[str,...]`, `cores=()` for PS2), `detect_system(path: str|Path) -> str|None`, `clean_title(filename: str) -> str`.

- [ ] **Step 1: Tests** — `test_detect_by_extension` (`.nes`→`nes`, `.sfc`→`snes`, `.md`→`genesis`, `.z64`→`n64`); `test_detect_by_parent_dir` (`ps2/foo.chd`→`ps2`); `test_iso_sniff` builds a tiny ISO with `xorriso`-free bytes is not possible, so monkeypatch the `_read_system_cnf(path)->str|None` helper to return `BOOT2 = cdrom0:\SLUS_123.45;1` →`ps2`, `BOOT = cdrom:\SLUS_123.45;1` →`ps1`; `test_size_fallback` (`.chd` > 800 MB → `ps2`, else `ps1`); `test_clean_title` (`"Super Game (USA) [!].sfc"`→`"Super Game"`); unknown ext → `None`.
- [ ] **Step 2: Run** `pytest tests/test_systems.py` — expect ImportError failures.
- [ ] **Step 3: Implement** per the interfaces; `_read_system_cnf` uses `bsdtar -xOf <iso> SYSTEM.CNF` via subprocess, returning `None` on any failure.
- [ ] **Step 4: Run** — all pass. **Step 5: Commit.**

### Task 2: Library scanner

**Files:** Create `arcadia/library.py`; Test `tests/test_library.py`

**Interfaces:**
- Consumes: `detect_system`, `clean_title`, `SYSTEMS`.
- Produces: `Item = dict` with keys `id,title,subtitle,icon,argv`; `Category = {"id","title","icon","items":[Item]}`; `scan_steam(steam_roots: list[Path]) -> list[Item]` (argv `["steam","steam://rungameid/<id>"]`, skips Proton/Steam Linux Runtime/Steamworks entries, reads every `libraryfolders.vdf` path); `scan_roms(rom_root: Path) -> list[Item]` (argv `["arcadia-rom", path]`); `scan_windows(registry: Path) -> list[Item]` (reads `windows.json`, argv `["arcadia-run","--prefix",name,exe]`); `scan_apps(dirs: list[Path]) -> list[Item]` (.desktop files, skips NoDisplay/Hidden, argv `["gio","launch",path]`); `build_categories(env: Paths) -> list[Category]` ordered Games, Windows, Retro, Apps, Settings, Power; Settings/Power items are fixed (Run Windows program → `["arcadia-run","--pick"]`, Toggle full XMB, System Settings → `["systemsettings"]`, Sleep/Restart/Shut Down via `systemctl`, Log Out via `qdbus6 org.kde.Shutdown /Shutdown logout`).

- [ ] **Step 1: Tests** with tmp dirs: two Steam libraries across `libraryfolders.vdf`, a "Proton 9.0" manifest ignored, ROM tree with a name containing spaces + unicode, windows.json round trip, `.desktop` with `NoDisplay=true` skipped, `build_categories` on an empty home returns six categories with empty first three item lists (Review Focus: empty library).
- [ ] **Step 2: Run** — fail. **Step 3: Implement** (regex for `.acf`/`.vdf` fields; `configparser(interpolation=None, strict=False)` for desktop files). **Step 4: Run** — pass. **Step 5: Commit.**

### Task 3: libretro frontend, software path

**Files:** Create `arcadia/player/{__init__,libretro,core,audio,video,inputs,main}.py`, `tests/fakecore/fakecore.c`; Test `tests/test_player.py`

**Interfaces:**
- Produces: `libretro.py` ctypes structs/constants (`retro_game_info`, `retro_system_av_info`, `retro_variable`, env command ids, pixel formats); `Core(path: str)` with `.load_game(path: str)`, `.run()`, `.av_info`, `.save_state()->bytes`, `.load_state(bytes)`, `.sram()->bytes`, `.unload()`; `Player(core_path, rom_path, *, headless=False, max_frames=None, save_dir, system_dir)`; `main(argv)` CLI `arcadia-player --core X ROM [--headless --frames N]` returning 0 / non-zero with a stderr message on missing core, missing ROM, core load failure.
- Behaviour: handles env callbacks GET_SYSTEM_DIRECTORY, GET_SAVE_DIRECTORY, SET_PIXEL_FORMAT (0RGB1555, XRGB8888, RGB565), GET_VARIABLE (returns false), SET_VARIABLES, GET_LOG_INTERFACE, SET_INPUT_DESCRIPTORS, GET_CAN_DUPE; video via SDL_Renderer texture with aspect letterbox; audio via `SDL_QueueAudio` at `av_info.timing.sample_rate` with queue cap (drop when >0.5 s queued); input RetroPad from keyboard + SDL gamecontroller; zip extraction when the core lacks `zip` in `valid_extensions` and `need_fullpath`; SRAM load/save to `save_dir/<rom stem>.srm`; hotkeys F5 save state, F7 load state, F11 fullscreen, Esc quit.
- `fakecore.c`: implements the libretro API (fills a 64×48 XRGB8888 frame whose colour depends on frame count and pressed RetroPad button, emits a 440 Hz tone, 1 KB SRAM, serialize = frame counter).

- [ ] **Step 1: Tests** (compile `fakecore.c` with gcc in a fixture; run under `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy`): `test_runs_n_frames` (Player runs 30 frames, `frame_count==30`), `test_state_roundtrip` (state saved at frame 10, run 5 more, load, counter==10), `test_sram_persisted` (SRAM file written on exit and reloaded next run), `test_missing_core_message` (`main` returns 2, stderr contains "core"), `test_missing_rom`, `test_zip_rom_extracted` (zip containing `a.fake` loads), `test_no_audio_frames_ok` (core flag env `FAKECORE_SILENT=1`).
- [ ] **Step 2: Run** — fail. **Step 3: Implement** modules; keep ctypes callback objects referenced on the Player to avoid GC. **Step 4: Run** — pass. **Step 5: Commit.**

### Task 4: Hardware-render path (N64 / PS1-HW)

**Files:** Create `arcadia/player/glpath.py`; Modify `core.py`, `video.py`; Test `tests/test_glpath.py`

**Interfaces:**
- Consumes: `Core` env handler for `SET_HW_RENDER`.
- Produces: `GLPresenter(window, av_info, hw: retro_hw_render_callback)` with `.create_context()`, `.framebuffer() -> int`, `.present(width, height)`; context profile from `hw.context_type` (OPENGL→compat, OPENGL_CORE→core with `version_major/minor`, OPENGLES2/3→ES); FBO + depth/stencil per `hw.depth/stencil`; present via `glBlitFramebuffer` with letterbox, flipped when `hw.bottom_left_origin` is false; `context_reset` called after context creation, `context_destroy` on unload; `get_proc_address` backed by `SDL_GL_GetProcAddress`.

- [ ] **Step 1: Test** `test_hw_core_renders` — extend `fakecore.c` with a `FAKECORE_HW=1` mode that requests OPENGL, clears the bound FBO to solid green in `retro_run` via `glClearColor/glClear` obtained through `get_proc_address`, and calls `video_refresh(RETRO_HW_FRAME_BUFFER_VALID, w, h, 0)`; the test runs under `SDL_VIDEODRIVER=offscreen`, reads back a pixel from the default framebuffer and asserts green. `pytest.skip` when no GL context can be created (record that skip in the final report).
- [ ] **Step 2–5:** run-fail, implement, run-pass, commit.

### Task 5: `arcadia-rom` launcher

**Files:** Create `arcadia/romlaunch.py`; Test `tests/test_romlaunch.py`

**Interfaces:**
- Consumes: `detect_system`, `SYSTEMS`.
- Produces: `build_command(rom: Path, core_dir=Path("/usr/lib/libretro"), bios_dir=...) -> list[str]` (`["arcadia-player","--core",<first existing core>,rom]`; PS1 prefers `mednafen_psx_hw`, falls back to `mednafen_psx`; PS2 → `["pcsx2-qt","-batch","-fullscreen","--",rom]`); raises `LaunchError(message)` for unknown system, no installed core, missing PS1/PS2 BIOS (looks for `scph*.bin`/`ps2-*.bin` in `~/Games/BIOS`); `main(argv)` execs the command, or shows the error via `kdialog --error`/stderr and returns 1.

- [ ] **Step 1: Tests**: command per system with a tmp core dir; spaces/unicode kept as a single argv element; fallback PS1 core; each `LaunchError` case. **Steps 2–5** standard.

### Task 6: `arcadia-run` Proton layer

**Files:** Create `arcadia/winrun.py`; Test `tests/test_winrun.py`

**Interfaces:**
- Produces: `find_proton() -> Path|None`; `prefix_for(name: str) -> Path`; `is_installer(exe: Path) -> bool` (stem matches `setup|install|installer|unins` or suffix `.msi`); `build_command(exe: Path, prefix: Path, proton: Path|None) -> tuple[list[str], dict[str,str]]` (`umu-run exe` for `.exe`, `umu-run msiexec /i exe` for `.msi`; env `WINEPREFIX`, `PROTONPATH`, `GAMEID=umu-default`); `register_new_programs(prefix: Path, before: set[Path], registry: Path)` — diff of `.exe` files under `drive_c/Program Files*`, picks the largest non-uninstaller exe per new top folder; `main(argv)` supports `--pick` (kdialog file chooser), `--prefix NAME`, `--winecfg`, no args → usage; missing `umu-run` → readable error.

- [ ] **Step 1: Tests** on every function above using fake prefix trees; `test_register_new_programs` asserts one entry named after the folder, uninstaller ignored; path with spaces stays one argv element. **Steps 2–5** standard.

### Task 7: XMB shell (dock + full-screen)

**Files:** Create `arcadia/xmb/{__init__,app}.py`, `Main.qml`, `Waves.qml`, `assets/*.svg` (games, windows, retro, apps, settings, power, running); Test `tests/test_xmb_render.py`, `scripts/render_xmb.py`

**Interfaces:**
- Consumes: `build_categories()`.
- Produces: `arcadia-xmb [--demo] [--fullscreen] [--toggle]`; Python host object `Host` exposing `categories` (QVariantList), `launch(argv: list)`, `reload()`, `quit()`; single-instance via `QLocalServer` so `--toggle` flips dock/full mode; `QGuiApplication.setDesktopFileName("arcadia-xmb")`; window = transparent frameless always-on-top, input mask limited to the dock and open list in dock mode.
- QML: dock with hover magnification, category list popup above the hovered/selected icon, full mode with month-coloured animated waves, left/right/up/down/Enter/Esc keys.

- [ ] **Step 1: Test** `test_render_dock_and_full` — under `QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software` grab both modes with `--demo` data to PNGs; assert files exist, 1280×720, and not uniformly one colour. **Step 2–4** implement; open the PNGs and fix visible defects; **Step 5** commit.

### Task 8: Desktop packaging and configuration

**Files:** Create `pkgs/arcadia-shell/PKGBUILD`, `pkgs/arcadia-desktop/PKGBUILD` plus `data/` (desktop entries, `arcadia-mime.xml`, `mimeapps.list`, `binfmt.d/arcadia-exe.conf`, `kwinrulesrc`, `kglobalshortcutsrc` snippet, `plasma-layout.js`, `arcadia-apply-theme`, wallpaper SVG, sessions `arcadia-desktop.desktop` / `arcadia-console.desktop`, `arcadia-session`, sddm conf, sysctl gaming tweaks); Test `tests/test_packaging.py`

- [ ] **Step 1: Test**: `bash -n` on every shell script, `shellcheck` when present, XML well-formedness of the mime file, every `.desktop` parses with required keys, PKGBUILD `source`ing in bash yields non-empty `pkgname/depends`, every file a PKGBUILD installs exists. **Steps 2–5** standard.

### Task 9: ISO profile, build script, README

**Files:** Create `iso/overlay/…`, `iso/customize_airootfs.sh`, `iso/aur-packages.txt`, `build.sh`, `README.md`; Test `tests/test_iso.py`

- [ ] **Step 1: Test**: `build.sh` passes `bash -n`; `aur-packages.txt` names equal the verified list; README contains an "Untested here" section. **Steps 2–5** standard; `build.sh` has `repo` and `iso` subcommands, copies `/usr/share/archiso/configs/releng`, overlays, appends packages, adds the `[arcadia]` local repo to `pacman.conf`.

### Task 10: Whole-project verification and delivery

- [ ] Run `pytest -q` and `shellcheck`; re-run the render script and view PNGs; `tar czf` the project (excluding venv/.git) and send with the screenshots; final report lists tested vs untested.

---

## Self-review notes
Spec coverage: every spec goal maps to a task (desktop theming → 8, XMB → 7, Windows → 6, emulation → 3/4/5, console session and installer → 8/9). Types are consistent: `Item`/`Category` (Task 2) are what Task 7 consumes; `build_command` names are distinct per module (`romlaunch`, `winrun`).
