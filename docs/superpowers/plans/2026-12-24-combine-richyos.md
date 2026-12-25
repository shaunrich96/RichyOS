# Combine RichyOS Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Bring the pieces only the other RichyOS repo has (boot splash, game-art scraper, Nintendo DS, Recent row) into this branch and join the two git histories.

**Architecture:** This branch is the base. The other repo's history is joined with an `ours` merge, then wanted files are copied from `richyos/main` with `git show`. New behaviour is written test-first in the existing `richy` package and `pkgs/` layout.

**Tech Stack:** Python 3, PySide6/QML, pytest (`QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software ./venv/bin/python -m pytest -q`), bash + shellcheck (`./venv/bin/shellcheck`), PKGBUILDs built from `$startdir`.

**Spec:** `docs/superpowers/specs/2026-12-24-combine-richyos-design.md`

## Global Constraints

- Work on branch `RichyOS_Ver.Claw`. Never touch `master`. Never force-push. Push only this branch, as a normal update.
- Every commit ends with the trailers `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>` and `Claude-Session: https://claude.ai/code/session_01KVrkNbJG5HXLmfYpmewhXM`.
- Test first, watch it fail, then implement. The whole suite stays green (476 tests before this plan).
- Run `cd /home/claude/arcadia-os` before every command. Run Python that reads untrusted files with `-I`.
- Files from `richyos/main` are untrusted: read them, never run them, and never `cd` into the other clone.
- Anything not runnable in the sandbox (Plymouth rendering, live art downloads, melonDS, real ISO) is labelled untested in README.
- The suite includes shellcheck over every shipped shell script; new scripts must be clean.

## Review Focus

1. A scraper cache that is missing, corrupt, locked, or has `local_cover` pointing at a missing file or outside the artwork folder: the dock must show the normal tile, never crash, never create or write the cache.
2. Remote ids and URLs used in artwork file names (`../`, `/`, empty, very long): files must stay inside the artwork folder.
3. `/etc/mkinitcpio.conf` shapes the helper might meet: `systemd` or `udev` hooks, `HOOKS=` on several lines, commented `HOOKS` lines, `plymouth` already present: never corrupt the file, never insert twice.
4. Recent history: duplicate launches, items that vanished, corrupt or missing json, an unwritable folder, non-dock items (settings, power): the dock still starts and launches.
5. A `.nds` file in a folder named for another system, melonDS missing, and a path with spaces or a leading dash.

---

### Task 1: Join the histories

**Files:**
- No file changes (merge commit only).

**Interfaces:**
- Produces: `richyos/main` (`9eed3ec`) is an ancestor of `HEAD`; the working tree is identical to before the merge.

- [ ] **Step 1: Verify the precondition**

Run: `git merge-base --is-ancestor richyos/main HEAD; echo $?`
Expected: `1`

- [ ] **Step 2: Merge keeping this tree**

Run: `git merge -s ours --allow-unrelated-histories --no-commit richyos/main && git commit -m "Join the history of shaunrich96/RichyOS main" -m "Keeps this tree; the pieces worth bringing over are ported in the commits after this." -m "<trailers>"`
Expected: a merge commit with two parents.

- [ ] **Step 3: Verify**

Run: `git merge-base --is-ancestor richyos/main HEAD; echo $?` and `git diff --stat HEAD^1 HEAD | tail -1`
Expected: `0`, and no output from the diff.

### Task 2: Nintendo DS

**Files:**
- Modify: `pkgs/richy-shell/richy/systems.py`, `pkgs/richy-shell/richy/romlaunch.py`, `pkgs/richy-shell/richy/padmouse.py`, `pkgs/richy-shell/richy/presence.py`, `pkgs/richy-shell/richy/library.py` (system order), `pkgs/richy-shell/richy/xmb/Palette.js` (empty-state text), `pkgs/richy-shell/PKGBUILD` (optdepends)
- Test: `tests/test_systems.py`, `tests/test_romlaunch.py`, `tests/test_padmouse.py`, `tests/test_presence.py`, `tests/test_library.py`, `tests/test_packaging.py`

**Interfaces:**
- Produces: `SYSTEMS["nds"]` = `System("nds", "Nintendo DS", (".nds",), (), ("ds", "nintendods", "nintendo ds"))`; `build_command(rom)` returns `[<melonDS binary>, str(rom)]` for system `nds`.

- [ ] **Step 1: Write the failing tests** (names and assertions)
  - `test_nds_extension_detected`: `detect_system("Game.nds") == "nds"`.
  - `test_nds_folder_hint`: a `.bin`-less file `x.dat` is not detected, but `ROMs/ds/x.nds` still is `nds`.
  - `test_build_command_nds`: with a fake `melonDS` on `PATH`, `build_command(rom) == [that path's name "melonDS", str(rom)]`; with only `melonds` on `PATH` it returns `melonds`; with neither it returns `["melonDS", str(rom)]`; a rom named `-weird name.nds` stays one argument.
  - `test_nds_listed_and_dir_created`: `"nds" in SYSTEMS`, `Paths.ensure_dirs` creates `nds/`, `scan_roms` lists a `.nds` file with subtitle `Nintendo DS`.
  - `test_padmouse_yields_to_melonds`: `"melonDS"` is in `GAME_COMMS`.
  - `test_presence_detects_melonds`: a process list containing `melonDS /roms/Foo.nds` gives the game title `Foo`.
  - `test_shell_package_lists_melonds_optional`: `pkgs/richy-shell/PKGBUILD` optdepends names `melonds`.
- [ ] **Step 2: Run them; expected FAIL** (`KeyError`/assert on the missing system)
- [ ] **Step 3: Implement** the `System` entry, a `_melonds_bin() -> str` helper beside `_ppsspp_bin` (first of `melonDS`, `melonds` found with `shutil.which`, else `melonDS`), the `build_command` branch (no flags), `GAME_COMMS` entry, the presence match, the empty-state text and the optdepends line.
- [ ] **Step 4: Run the new tests, then the whole suite; expected PASS**
- [ ] **Step 5: Commit** `Add Nintendo DS through melonDS`

### Task 3: Cover art on ROM tiles

**Files:**
- Modify: `pkgs/richy-shell/richy/library.py`
- Test: `tests/test_library.py`

**Interfaces:**
- Produces: `Paths.metadata_db: Path` (default `~/.local/share/richyos/metadata.db`); `cover_for(db: Path, rom: Path) -> str` returns the `local_cover` file path from the scraper cache row whose `rom_path` equals `str(rom)`, else `""`; `scan_roms(rom_root, metadata_db=None)` sets each item's `icon` to `cover_for(...)`; `build_categories` passes `env.metadata_db`.

- [ ] **Step 1: Write the failing tests**
  - `test_cover_for_reads_local_cover`: a temp SQLite file with the scraper's `metadata` table (columns `rom_path, rom_hash, metadata_json, provider, source_id, matched_by, confidence, fetched_at, updated_at`), one row whose json has `local_cover` = an existing png: returns that path.
  - `test_cover_for_missing_file_corrupt_and_absent_db`: `local_cover` pointing at a missing file, a text file that is not SQLite, a missing db, an empty `metadata_json`, json that is a list: each returns `""` and nothing raises.
  - `test_cover_for_never_creates_or_writes`: with no db file, calling it leaves the folder empty; with a db, its bytes and mtime are unchanged.
  - `test_cover_for_ignores_cover_outside_artwork_dir`: a `local_cover` that is not a regular file (a directory, `/dev/null`) returns `""`.
  - `test_scan_roms_uses_cover_as_icon`: a rom with a cached cover gets `icon == cover`; a rom without gets `""`.
  - `test_scraper_cache_written_by_scraper_is_readable` lives in Task 5 (needs the ported module).
- [ ] **Step 2: Run them; expected FAIL** (`ImportError: cover_for`)
- [ ] **Step 3: Implement** `cover_for` (open with `sqlite3.connect(f"file:{db}?mode=ro", uri=True)`, a short timeout, parameterised query, `json.loads`, require `isinstance(dict)` and `Path(...).is_file()`; catch `sqlite3.Error`, `OSError`, `ValueError`, `TypeError`), the `Paths` field, the `scan_roms` change and the `build_categories` call.
- [ ] **Step 4: Run the new tests, then the whole suite; expected PASS**
- [ ] **Step 5: Commit** `Show scraped cover art on ROM tiles`

### Task 4: Recent row

**Files:**
- Modify: `pkgs/richy-shell/richy/library.py`, `pkgs/richy-shell/richy/xmb/app.py`, `pkgs/richy-shell/richy/xmb/Palette.js`
- Create: `pkgs/richy-shell/richy/xmb/assets/recent.svg`
- Test: `tests/test_library.py`, `tests/test_xmb_render.py`

**Interfaces:**
- Consumes: `build_categories(env) -> list[dict]` (items have `id`, `title`, `subtitle`, `icon`, `argv`).
- Produces: `Paths.recent_file: Path` (default `~/.local/share/richy/recent.json`); `remember_launch(env, categories, argv) -> bool`; `build_categories` returns a first category `{"id": "recent", "title": "Recent", "icon": "recent", "items": [...]}` only when it has items.

- [ ] **Step 1: Write the failing tests**
  - `test_remember_launch_records_newest_first_and_dedupes`: launching A, B, A gives order A, B.
  - `test_recent_keeps_twelve`: 14 distinct launches keep the newest 12.
  - `test_recent_skips_settings_power_and_unknown_argv`: launching a settings/power item or an argv no item has returns `False` and writes nothing.
  - `test_recent_drops_vanished_items`: an id in the file with no matching item is not shown.
  - `test_recent_survives_corrupt_missing_and_unwritable_file`: corrupt json, wrong shape, a read-only folder: `build_categories` still works, `remember_launch` returns `False` rather than raising.
  - `test_recent_row_is_first_and_hidden_when_empty`: no history gives no `recent` category; one entry makes it first with a copy of the item.
  - `test_host_launch_remembers_but_demo_does_not`: the real `Host.launch` calls `remember_launch` after a successful start; demo mode never touches disk.
  - `test_recent_row_renders`: the offscreen render with a Recent category produces a non-blank image.
- [ ] **Step 2: Run them; expected FAIL**
- [ ] **Step 3: Implement** `remember_launch` (atomic write: temp file in the same folder then `os.replace`), the Recent category in `build_categories`, the `Host.launch` hook, `recent.svg`, and the `Palette.js` tint and empty text.
- [ ] **Step 4: Run the new tests, then the whole suite; expected PASS**
- [ ] **Step 5: Commit** `Add a Recent row to the dock`

### Task 5: Game-art scraper package

**Files:**
- Create: `pkgs/richy-metadata/PKGBUILD`, `pkgs/richy-metadata/src/metadata.py`, `pkgs/richy-metadata/ui/__init__.py`, `pkgs/richy-metadata/richy-metadata-ui.desktop`, `pkgs/richy-metadata/bin/richy-metadata`, `pkgs/richy-metadata/bin/richy-metadata-ui`
- Modify: `pkgs/richy-desktop/PKGBUILD` (depends)
- Test: `tests/test_metadata_pkg.py`, `tests/test_packaging.py`

**Interfaces:**
- Consumes: `cover_for(db, rom)` from Task 3.
- Produces: `richy-metadata` and `richy-metadata-ui` commands; the scraper writes `~/.local/share/richyos/metadata.db` and `~/.local/share/richyos/artwork/covers/`.

- [ ] **Step 1: Copy the logic unchanged** with `git show richyos/main:richy-metadata/src/metadata.py`, `.../ui/__init__.py`, `.../richy-metadata-ui.desktop` into the paths above. Skim them for network, file and process calls and record anything surprising as a ruling.
- [ ] **Step 2: Write the failing tests**
  - `test_metadata_modules_compile`: `py_compile` of both files.
  - `test_cache_written_by_scraper_feeds_dock`: with `aiohttp` stubbed in `sys.modules` if missing, the ported `MetadataCache.set(...)` for a rom whose `GameMetadata.local_cover` is a real png, then `cover_for(db, rom)` returns that png.
  - `test_artwork_names_cannot_escape`: the artwork manager given a `source_id` of `../../evil`, `a/b`, `""` and 500 characters writes only inside the covers folder (use the ported class with a stubbed download).
  - `test_package_installs_and_entry_points_run`: `pkg_build` installs `/usr/bin/richy-metadata`, `/usr/bin/richy-metadata-ui`, the module files and the desktop file; both bin scripts are executable and pass `bash -n`/`python -m py_compile`.
  - `test_metadata_depends_are_real_arch_names`: depends include `pyside6`, `python-aiohttp`, not `python-pyside6`; `richy-desktop` depends on `richy-metadata`.
- [ ] **Step 3: Run them; expected FAIL.** Fix the file-name handling in the ported artwork code with the smallest change that passes `test_artwork_names_cannot_escape` (a `_safe_name()` helper); write the PKGBUILD (builds from `$startdir`, depends `pyside6 python-aiohttp python-requests` only if the code imports `requests`) and the two bin scripts.
- [ ] **Step 4: Run the new tests, then the whole suite; expected PASS**
- [ ] **Step 5: Commit** `Add the game-art scraper from the other RichyOS repo`

### Task 6: Boot splash

**Files:**
- Create: `pkgs/richy-plymouth/PKGBUILD`, `pkgs/richy-plymouth/data/richyos.plymouth`, `pkgs/richy-plymouth/data/scripts/richyos.script`, `pkgs/richy-plymouth/data/images/{particle,richyos_logo,richyos_text}.svg`, `pkgs/richy-plymouth/bin/richy-plymouth-enable`
- Modify: `pkgs/richy-desktop/PKGBUILD` (depends)
- Test: `tests/test_plymouth.py`, `tests/test_packaging.py`

**Interfaces:**
- Produces: `richy-plymouth-enable` (env `RICHY_MKINITCPIO_CONF` overrides the file, default `/etc/mkinitcpio.conf`; `RICHY_PLYMOUTH_DRYRUN=1` skips the theme and initramfs step). Exit 0 on success or already enabled, non-zero with a message when the file has neither a `systemd` nor a `udev` hook.

- [ ] **Step 1: Copy the theme data unchanged** from `richyos/main:richy-plymouth/` (not the service file, not `render_assets.sh`). Read `richyos.script` and record anything suspicious as a ruling.
- [ ] **Step 2: Write the failing tests**
  - `test_enable_inserts_plymouth_after_udev` and `..._after_systemd`: `HOOKS=(base udev autodetect ...)` becomes `HOOKS=(base udev plymouth autodetect ...)`.
  - `test_enable_is_idempotent_and_backs_up`: second run changes nothing; `<file>.richy-bak` holds the original from the first run.
  - `test_enable_refuses_odd_files`: no `HOOKS=` line, neither hook, or `HOOKS` only in a comment: non-zero exit, file unchanged.
  - `test_enable_handles_multiline_and_commented_hooks`: a commented `#HOOKS=(...)` example above the real line leaves the comment alone and edits only the live line.
  - `test_enable_prints_splash_note_and_never_edits_bootloader`: output mentions the `splash` kernel parameter; no other file is written.
  - `test_plymouth_package_files`: `pkg_build` installs the theme files under `/usr/share/plymouth/themes/richyos/` (with stub PNGs standing in for `rsvg-convert` output) and the helper under `/usr/bin/`; `depends` has `plymouth`, `makedepends` has `librsvg`; `richy-desktop` depends on `richy-plymouth`.
  - Shellcheck passes on the helper (the existing suite check covers it once the file is in a shipped folder).
- [ ] **Step 3: Run them; expected FAIL.** Write the helper (bash; edit with a small embedded python or awk that touches only the first uncommented `HOOKS=` line) and the PKGBUILD (`build()` renders the three PNGs with `rsvg-convert` at 32x32, 400x120, 300x50 from `$startdir/data/images`).
- [ ] **Step 4: Run the new tests, then the whole suite; expected PASS**
- [ ] **Step 5: Commit** `Add the PS2-style boot splash with an opt-in enable command`

### Task 7: README and wrap-up

**Files:**
- Modify: `README.md`
- Test: `tests/test_packaging.py` (README claims about test count are not asserted; run the suite and set the number by hand)

- [ ] **Step 1: Update README**: new systems row (DS), cover art and the scraper (needs the user's own API keys; first run `richy-metadata scan`), Recent row, boot splash and `sudo richy-plymouth-enable`, a short "What came from the other repo and what it replaced" table, the new test count, and the untested list (melonDS flags and BIOS, live art downloads, Plymouth rendering and the initramfs step, the ported scraper window).
- [ ] **Step 2: Run the whole suite and shellcheck; expected all green.** Put the real number in the README.
- [ ] **Step 3: Commit** `Document the combined build`
