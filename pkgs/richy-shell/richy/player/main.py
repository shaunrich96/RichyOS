"""richy-player command line."""
import argparse
import os
import shutil
import subprocess
import sys

from .. import achievements
from .core import Player, PlayerError


def report_error(message: str):
    print(f"richy-player: {message}", file=sys.stderr)
    if not sys.stderr.isatty() and not os.environ.get("RICHY_NO_DIALOG") and shutil.which("kdialog"):
        subprocess.run(["kdialog", "--title", "RichyOS Player", "--error", message], check=False)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="richy-player", description="Built-in RichyOS emulator player")
    ap.add_argument("rom")
    ap.add_argument("--core", required=True, help="path to a libretro core (.so)")
    ap.add_argument("--fullscreen", action="store_true")
    ap.add_argument("--headless", action="store_true", help="no pacing, hidden window (tests)")
    ap.add_argument("--frames", type=int, default=None, help="stop after N frames")
    ap.add_argument("--save-dir")
    ap.add_argument("--system-dir")
    ap.add_argument("--system", help="system id (nes, snes, ...): turns on RetroAchievements when signed in")
    args = ap.parse_args(argv)
    try:
        hook = achievements.player_hook(args.rom, args.system) if args.system else None
        return Player(args.core, args.rom, headless=args.headless, max_frames=args.frames,
                      fullscreen=args.fullscreen, save_dir=args.save_dir, system_dir=args.system_dir,
                      achievements=hook, system=args.system).run()
    except PlayerError as e:
        report_error(str(e))
        return e.code


if __name__ == "__main__":
    sys.exit(main())
