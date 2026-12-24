"""richy-update: keep the bundled apps current.

Flatpak apps are installed and updated automatically (a systemd timer runs `richy-update auto`).
The base system is only upgraded unattended if /etc/richy/update.conf says AUTO_SYSTEM=true (default: no,
partial or surprise Arch upgrades are not something to do while you sleep). AUR apps are checked and announced.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from . import apps
from .apps import default_run

FLATPAK_UPDATE = ["flatpak", "update", "--system", "-y", "--noninteractive"]


@dataclass(frozen=True)
class Config:
    auto_flatpak: bool = True
    auto_system: bool = False


def load_config(path) -> Config:
    values = {}
    try:
        for line in Path(path).read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                values[k.strip().upper()] = v.strip().strip("'\"").lower() in ("1", "true", "yes", "on")
    except OSError:
        pass
    return Config(values.get("AUTO_FLATPAK", True), values.get("AUTO_SYSTEM", False))


def ensure_flathub(run) -> int:
    rc, _ = run(["flatpak", "remote-add", "--system", "--if-not-exists", "flathub", apps.FLATHUB_URL])
    return rc


def installed_flatpaks(run) -> set:
    _, out = run(["flatpak", "list", "--system", "--app", "--columns=application"])
    return {l.strip() for l in out.splitlines() if l.strip()}


def install_missing(run, failed: list | None = None) -> list:
    have, done = installed_flatpaks(run), []
    for app in apps.flatpak_apps():
        if app.ref in have:
            continue
        rc, _ = run(["flatpak", "install", "--system", "-y", "--noninteractive", "flathub", app.ref])
        if rc != 0:
            if failed is not None:
                failed.append(app.ref)
            continue
        done.append(app.ref)
        if app.overrides:
            run(["flatpak", "override", "--system", *app.overrides, app.ref])
    return done


def update_flatpaks(run) -> int:
    rc, _ = run(FLATPAK_UPDATE)
    return rc


def auto(run, cfg: Config) -> int:
    """Everything the timer does. Non-zero if anything failed, so systemd retries later."""
    bad = 0
    if cfg.auto_flatpak:
        bad |= ensure_flathub(run) != 0
        failed: list = []
        install_missing(run, failed)
        bad |= bool(failed)
        bad |= update_flatpaks(run) != 0
    if cfg.auto_system:
        rc, _ = run(["pacman", "-Syu", "--noconfirm"])
        bad |= rc != 0
    return 1 if bad else 0


def pending_system(run) -> list:
    rc, out = run(["checkupdates"])
    return [l.strip() for l in out.splitlines() if l.strip()] if rc == 0 else []


def fetch_aur_versions(names) -> dict:
    query = "&".join("arg[]=" + urllib.parse.quote(n) for n in names)
    with urllib.request.urlopen(f"https://aur.archlinux.org/rpc/v5/info?{query}", timeout=15) as r:
        data = json.loads(r.read())
    return {x["Name"]: x["Version"] for x in data.get("results", [])}


def vercmp_newer(old: str, new: str, run=default_run) -> bool:
    rc, out = run(["vercmp", new, old])
    try:
        return rc == 0 and int(out.strip()) > 0
    except ValueError:
        return False


def aur_outdated(installed: dict, fetch, newer) -> list:
    if not installed:
        return []
    try:
        remote = fetch(list(installed))
    except (OSError, ValueError):
        return []
    return [(n, v, remote[n]) for n, v in installed.items() if n in remote and newer(v, remote[n])]


def installed_aur(run) -> dict:
    """The AUR apps that are installed. Asked by name: our own [richy] repo carries them, so `pacman -Qm`
    (packages missing from every sync database) would never list them."""
    wanted = sorted(a.ref for a in apps.aur_apps())
    _, out = run(["pacman", "-Q", *wanted])        # prints the installed ones even when another is missing
    pairs = (l.split() for l in out.splitlines() if l.strip())
    return {p[0]: p[1] for p in pairs if len(p) >= 2 and p[0] in wanted}


def check_report(run, installed_aur_pkgs: dict, fetch, newer) -> dict:
    return {"system": pending_system(run), "aur": aur_outdated(installed_aur_pkgs, fetch, newer)}


def summarize(report: dict) -> str:
    parts = []
    if report["system"]:
        parts.append(f"{len(report['system'])} system package update(s)")
    if report["aur"]:
        parts.append("AUR: " + ", ".join(f"{n} {old} → {new}" for n, old, new in report["aur"]))
    return "; ".join(parts)


def interactive_run(argv) -> tuple:
    """Run a command on the user's terminal (output and questions visible); returns (exit code, "")."""
    try:
        return subprocess.run(list(argv)).returncode, ""
    except OSError as e:
        print(f"richy-update: {e}")
        return 127, ""


class _DryRun:
    def __init__(self):
        self.calls = []

    def __call__(self, argv):
        self.calls.append(list(argv))
        return 0, ""


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="richy-update")
    ap.add_argument("action", choices=["auto", "apps", "system", "check", "aur"])
    ap.add_argument("--dry-run", action="store_true", help="print the commands as JSON instead of running them")
    ap.add_argument("--notify", action="store_true", help="with 'check': show a desktop notification")
    args = ap.parse_args(argv)
    run = _DryRun() if args.dry_run else default_run
    cfg = load_config(os.environ.get("RICHY_UPDATE_CONF", "/etc/richy/update.conf"))
    rc = 0
    if args.action == "auto":
        rc = auto(run, cfg)
    elif args.action == "apps":
        rc = auto(run, Config(auto_flatpak=True, auto_system=False))
    elif args.action == "system":
        rc, _ = (run if args.dry_run else interactive_run)(["pacman", "-Syu"])
    elif args.action == "aur":
        helper = next((h for h in ("paru", "yay") if default_run(["which", h])[0] == 0), None)
        if not helper and not args.dry_run:
            print("Install paru or yay to update AUR apps (SimpMusic).")
            return 1
        names = sorted(installed_aur(default_run))
        if not names:
            print("No AUR apps are installed.")
        else:
            # by name: `-Sua` skips packages that a sync database (our [richy] repo) also has
            rc, _ = (run if args.dry_run else interactive_run)([helper or "paru", "-S", "--aur", "--needed", *names])
    elif args.action == "check":
        report = check_report(run, installed_aur(run), fetch_aur_versions, vercmp_newer)
        text = summarize(report)
        print(text or "Everything is up to date.")
        if text and args.notify and not args.dry_run:
            run(["notify-send", "-a", "RichyOS", "Updates available", text])
    if args.dry_run:
        print(json.dumps(run.calls))
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
