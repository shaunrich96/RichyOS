"""richy-apk: install and run Android apps with Waydroid (no Google Play Services; the stock image is vanilla LineageOS)."""
from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from .apps import default_run
from .player.main import report_error


class AndroidError(Exception):
    pass


def parse_app_list(text: str) -> set:
    return set(re.findall(r"^packageName:\s*(\S+)", text, re.M))


def session_running(status: str) -> bool:
    return bool(re.search(r"^Session:\s*RUNNING", status, re.M))


class Android:
    def __init__(self, run=default_run, popen=None, root=Path("/var/lib/waydroid"), sleep=time.sleep,
                 which=shutil.which):
        self.run, self.root, self.sleep, self.which = run, Path(root), sleep, which
        self.popen = popen or (lambda argv: subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                                              stderr=subprocess.DEVNULL, start_new_session=True))

    def _status(self) -> bool:
        return session_running(self.run(["waydroid", "status"])[1])

    def ensure_ready(self, timeout: int = 90) -> None:
        if not self.which("waydroid"):
            raise AndroidError("Waydroid is not installed (package: waydroid).")
        if not (self.root / "waydroid.cfg").exists():     # first use: download the Android image (needs admin rights)
            if self.run(["pkexec", "waydroid", "init"])[0] != 0:
                raise AndroidError("Android setup (waydroid init) did not finish. Check your internet connection and try again.")
        if self._status():
            return
        self.popen(["waydroid", "session", "start"])
        for _ in range(timeout):
            self.sleep(1)
            if self._status():
                return
        raise AndroidError("The Android session did not start. Waydroid needs a kernel with binder support "
                           "(the stock Arch kernel has it built in since 6.12.7; otherwise install linux-zen) "
                           "and the waydroid-container service running.")

    def show_ui(self) -> None:
        self.ensure_ready()
        self.run(["waydroid", "show-full-ui"])

    def install_apk(self, apk) -> None:
        self.ensure_ready()
        before = parse_app_list(self.run(["waydroid", "app", "list"])[1])
        rc, out = self.run(["waydroid", "app", "install", str(apk)])
        if rc != 0:
            raise AndroidError(f"Android could not install {Path(apk).name}: {out.strip()[-200:]}")
        new = parse_app_list(self.run(["waydroid", "app", "list"])[1]) - before
        if new:
            self.run(["waydroid", "app", "launch", sorted(new)[0]])
        else:                                             # an update of an app that was already there
            self.run(["waydroid", "show-full-ui"])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="richy-apk")
    ap.add_argument("action", choices=["install", "ui"])
    ap.add_argument("apk", nargs="?")
    args = ap.parse_args(argv)
    try:
        android = Android()
        if args.action == "ui":
            android.show_ui()
        elif not args.apk:
            ap.error("install needs an .apk file")
        else:
            android.install_apk(args.apk)
    except AndroidError as e:
        report_error(str(e))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
