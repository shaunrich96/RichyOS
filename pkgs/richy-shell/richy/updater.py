"""richy-update: keep RichyOS and the bundled apps current.

RichyOS itself (the richy-* packages) is updated from the packages GitHub builds out of the repository and publishes at
REPO_URL (`richy-update auto`, unless /etc/richy/update.conf says AUTO_RICHYOS=false).
Flatpak apps are installed and updated automatically (a systemd timer runs `richy-update auto`).
The base system is only upgraded unattended if /etc/richy/update.conf says AUTO_SYSTEM=true (default: no,
partial or surprise Arch upgrades are not something to do while you sleep). AUR apps are checked and announced.
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import pwd
import re
import shutil
import subprocess
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from . import apps
from .apps import default_run

FLATPAK_UPDATE = ["flatpak", "update", "--system", "-y", "--noninteractive"]
REPO_URL = "https://github.com/shaunrich96/RichyOS/releases/download/packages"
WORK = Path("/var/cache/richy-update")
PACMAN_DB = Path("/var/lib/pacman")
RUN_USER = Path("/run/user")


@dataclass(frozen=True)
class Config:
    auto_flatpak: bool = True
    auto_system: bool = False
    auto_richyos: bool = True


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
    return Config(values.get("AUTO_FLATPAK", True), values.get("AUTO_SYSTEM", False),
                  values.get("AUTO_RICHYOS", True))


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


def _packages(out: str) -> dict:
    """name -> version from `pacman -Sl` ("repo name version ...") or `pacman -Q` ("name version")."""
    rows = [l.split() for l in out.splitlines()]
    return {r[-2]: r[-1] for r in (r[1:3] if r[0] == "richy" else r[:2] for r in rows if len(r) >= 2)}


def _own_dependencies(info: str) -> set:
    """The richy-* names in the "Depends On" lines of `pacman -Si`."""
    names = set()
    for line in info.splitlines():
        if line.startswith("Depends On"):
            names |= {re.split("[<>=]", w)[0] for w in line.partition(":")[2].split() if w.startswith("richy-")}
    return names


def update_richyos(run, show=None, dry_run=False) -> tuple:
    """Update the installed richy-* packages from REPO_URL. Returns (result, what to tell the user); the result is
    "current", "updated", "retry" (offline, or pacman is busy) or "refused" (pacman won't install it; trying again won't help).

    The published database is read into a folder of our own. Refreshing pacman's real one (`pacman -Sy`) without upgrading
    everything would make the next `pacman -S something` a partial upgrade, which Arch doesn't support. AUR packages in the
    same repository are left for `richy-update system`: they are built against the libraries of that day's Arch."""
    show = show or run
    pacman = ["env", "LC_ALL=C", "pacman", "--config", str(WORK / "pacman.conf"), "--dbpath", str(WORK / "db")]
    if dry_run:
        run([*pacman, "-Syy"])
        return "current", ""
    try:
        WORK.mkdir(parents=True, exist_ok=True)
        lock = open(WORK / "lock", "w")
    except OSError as e:
        return "retry", f"can't write to {WORK} ({e.strerror}); run it with sudo"
    with lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return "retry", "another RichyOS update is running"
        for old in ("db", "pkgs"):
            shutil.rmtree(WORK / old, ignore_errors=True)
        (WORK / "db").mkdir()
        (WORK / "pkgs").mkdir()
        (WORK / "db/local").symlink_to(PACMAN_DB / "local")
        (WORK / "pacman.conf").write_text(
            f"[options]\nArchitecture = auto\n\n[richy]\nSigLevel = Optional TrustAll\nServer = {REPO_URL}\n")
        try:
            return _update_richyos(run, show, pacman)
        finally:
            shutil.rmtree(WORK / "pkgs", ignore_errors=True)


def _update_richyos(run, show, pacman) -> tuple:
    if show([*pacman, "-Syy"])[0] != 0:
        return "retry", f"can't read the published packages at {REPO_URL}"
    published = _packages(run([*pacman, "-Sl", "richy"])[1])
    installed = _packages(run(["pacman", "-Q"])[1])
    todo = {n for n, v in installed.items()
            if n.startswith("richy-") and n in published and vercmp_newer(v, published[n], run)}
    if not todo:
        return "current", ""
    look = set(todo)
    while look:         # a new version may need a RichyOS package that didn't exist when this machine was installed
        rc, info = run([*pacman, "-Si", *sorted(f"richy/{n}" for n in look)])
        if rc != 0:
            return "retry", "can't read the details of the published packages"
        look = {n for n in _own_dependencies(info) if n in published and n not in installed} - todo
        todo |= look
    names = sorted(todo)
    # -dd: only our own packages are in this database; the real check of the dependencies is `pacman -U` below
    rc, _ = show([*pacman, "--cachedir", str(WORK / "pkgs"), "-Swdd", "--noconfirm", *(f"richy/{n}" for n in names)])
    files = sorted(str(f) for f in (WORK / "pkgs").iterdir() if ".pkg.tar" in f.name and not f.name.endswith((".sig", ".part")))
    if rc != 0 or len(files) != len(names):
        return "retry", "the download of the new RichyOS packages failed"
    if (PACMAN_DB / "db.lck").exists():
        return "retry", "pacman is busy with something else"
    rc, _ = show(["systemd-inhibit", "--what=shutdown:sleep", "--who=RichyOS", "--why=RichyOS is being updated",
                  "pacman", "-U", "--noconfirm", "--needed", *files])
    if rc != 0:
        return "refused", "The new RichyOS version doesn't install on this system yet. Run: sudo richy-update system"
    return "updated", "RichyOS was updated (" + ", ".join(f"{n} {published[n]}" for n in names) + \
        "). Log out and in again to use the new version."


def notify_users(run, title: str, text: str) -> None:
    """A desktop notification for everyone who is logged in (the timer's service runs as root, outside their sessions)."""
    for bus in sorted(RUN_USER.glob("*/bus")):
        try:
            user = pwd.getpwuid(int(bus.parent.name))
        except (KeyError, ValueError):
            continue
        if user.pw_uid >= 1000:
            run(["runuser", "-u", user.pw_name, "--", "env", f"DBUS_SESSION_BUS_ADDRESS=unix:path={bus}",
                 "notify-send", "-a", "RichyOS", title, text])


def auto(run, cfg: Config, show=None, dry_run=False) -> int:
    """Everything the timer does. Non-zero if anything failed, so systemd retries later."""
    bad = 0
    if cfg.auto_richyos:
        result, text = update_richyos(run, show, dry_run)
        if text:
            print(f"richy-update: {text}", flush=True)
        if result in ("updated", "refused"):
            notify_users(run, "RichyOS updated" if result == "updated" else "RichyOS update waiting", text)
        bad |= result == "retry"        # "refused" waits for the next day: five minutes later the answer is the same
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


def check_report(run, installed_aur_pkgs: dict, fetch, newer, skip_richyos=False) -> dict:
    """skip_richyos: leave out the richy-* packages, because the timer updates those by itself."""
    system = [l for l in pending_system(run) if not (skip_richyos and l.startswith("richy-"))]
    return {"system": system, "aur": aur_outdated(installed_aur_pkgs, fetch, newer)}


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
    ap.add_argument("action", choices=["auto", "richyos", "apps", "system", "check", "aur"])
    ap.add_argument("--dry-run", action="store_true", help="print the commands as JSON instead of running them")
    ap.add_argument("--notify", action="store_true", help="with 'check': show a desktop notification")
    args = ap.parse_args(argv)
    run = _DryRun() if args.dry_run else default_run
    cfg = load_config(os.environ.get("RICHY_UPDATE_CONF", "/etc/richy/update.conf"))
    rc = 0
    if args.action == "auto":
        rc = auto(run, cfg, None if args.dry_run else interactive_run, args.dry_run)
    elif args.action == "richyos":
        result, text = update_richyos(run, None if args.dry_run else interactive_run, args.dry_run)
        print(text or "RichyOS is up to date.")
        rc = 1 if result in ("retry", "refused") else 0
    elif args.action == "apps":
        rc = auto(run, Config(auto_flatpak=True, auto_system=False, auto_richyos=False))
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
        report = check_report(run, installed_aur(run), fetch_aur_versions, vercmp_newer, skip_richyos=cfg.auto_richyos)
        text = summarize(report)
        print(text or "Everything is up to date.")
        if text and args.notify and not args.dry_run:
            run(["notify-send", "-a", "RichyOS", "Updates available", text])
    if args.dry_run:
        print(json.dumps(run.calls))
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
