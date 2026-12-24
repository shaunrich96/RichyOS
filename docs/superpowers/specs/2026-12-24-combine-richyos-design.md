# Combine the two RichyOS builds — design

Date: 2026-12-24. Branch: `RichyOS_Ver.Claw`. Approved by the user ("Okay") on 2026-12-24.

## Intent

Shaun has two RichyOS codebases: this one (PySide6/QML dock, own libretro player, 476 tests) and the one another
agent built on GitHub (`shaunrich96/RichyOS`, `main` at `9eed3ec`: Tkinter shell, no tests). He wants one RichyOS on
this branch. Most features exist in both; the other repo also has a few things this one lacks.

## Goals

- This branch stays the base. Everything that only the other repo has and a user would notice is brought in:
  boot splash theme, game-art scraper (with cover art on ROM tiles), Nintendo DS, a "Recent" row in the dock.
- The other repo's 13 commits become part of this branch's history, so a pull request into its `main` later is clean.
- Every new behaviour has a test that failed first. Anything that cannot run in the sandbox is labelled untested.

## Non-goals

- No change to the user's own `main`. No force push. No pull request unless asked.
- No second dock, file manager, task manager, search, presence or controller daemon. This branch's versions win.

## Anti-goals (what would make this a failure even if it technically works)

- Two copies of a feature that disagree with each other (the other repo already ships stale `/opt/richyos` copies).
- Shipping the other repo's wide udev rules or its untested destructive disk installer.
- A README that claims things were verified when they were not.

## Constraints

- No ISO build, boot, AUR build or real controller is possible in the sandbox.
- The user chose "our own player, no RetroArch" earlier; the other repo's per-system emulator wrappers do not replace it.
- Plasma 6 Wayland is the desktop. The other repo's Hyprland notes do not apply.

## Approaches

1. **This branch as base, port what is missing** (chosen). Keeps 476 tests and one coherent stack; costs a manual port.
2. Their repo as base, port mine into it. Throws away the tested code and the PySide6 dock for a Tkinter one.
3. Both side by side. Two docks and two daemons fighting over the same controller and sockets.

## Decisions (mine unless marked)

- History is joined with `git merge -s ours --allow-unrelated-histories`, then the wanted files are copied in.
- Covers: the dock reads the scraper's own SQLite cache (`~/.local/share/richyos/metadata.db`) read-only and shows
  `local_cover`; it never writes the cache and never creates it. The scraper keeps its own data directory.
- Scraper and its window are ported with their logic unchanged; only packaging is rewritten (the original PKGBUILD
  names a package that does not exist and cannot build). Remote ids used in file names get sanitised.
- DS runs in standalone melonDS (no libretro core). No BIOS check; melonDS has a built-in fallback (unverified).
- Plymouth: theme package plus an opt-in `richy-plymouth-enable` helper that adds the initramfs hook and sets the
  theme. It is not run automatically, never edits the bootloader, backs up the file it edits, and is idempotent.
  The other repo's boot-time service is dropped (a theme must be set when the initramfs is built).
- "Recent": launches from the dock are remembered by item id (newest first, 12 kept) in
  `~/.local/share/richy/recent.json`; a "Recent" row comes first when it has entries.
- Left out: other repo's dock/files/taskman/search/presence/rcheevos/padmouse, udev rules, `arch-install.sh`,
  `richyos-install`, console/desktop mode scripts, CI workflow, Hyprland docs, `enrich-hardware`.

## Left to the builder

File names inside the new packages, test layout, the small icon for the Recent row.
