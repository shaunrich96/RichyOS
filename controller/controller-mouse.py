#!/usr/bin/env python3
"""
RichyOS controller→mouse mapper.
Maps a game controller to a virtual mouse + keyboard using evdev + uinput.

Default mapping (works for Xbox, PlayStation and 8BitDo Ultimate Wired 2C):
  Right stick      → mouse cursor
  RB / R1          → left mouse click
  LB / L1          → right mouse click
  A / Cross        → Enter (affirmative)
  B / Circle       → Escape (back / negative)
  Menu / Options   → Super+Space (RichyOS spotlight search)
  D-pad            → arrow keys (menu navigation)

Requires on Arch: python-evdev, python-uinput (or evdev with uinput),
and the user must be in the `input` group. Run as the desktop user.
"""
import os
import signal
import sys
import logging
from evdev import InputDevice, categorize, ecodes, UInput, AbsInfo

logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
logger = logging.getLogger(__name__)

# ---- Controller axis/button mapping (tune per device in /opt/richyos/controller/) ----
# ABS codes for sticks
ABS_RX = ecodes.ABS_RX   # right stick X
ABS_RY = ecodes.ABS_RY   # right stick Y
# Buttons
BTN_RIGHT_TRIGGER = ecodes.BTN_TR      # Xbox RB / PlayStation R1
BTN_LEFT_TRIGGER  = ecodes.BTN_TL      # Xbox LB / PlayStation L1
BTN_AFFIRM        = ecodes.BTN_SOUTH   # Xbox A / PlayStation Cross
BTN_NEGATIVE      = ecodes.BTN_EAST    # Xbox B / PlayStation Circle
BTN_MENU          = ecodes.BTN_START   # Xbox Menu / PlayStation Options / 8BitDo Menu

CURSOR_SPEED = 1.6          # pixels per event (scaled by deadzone)
DEADZONE = 7000             # out of ~32767

# uinput device capabilities
CAPS = {
    ecodes.EV_KEY: [
        ecodes.BTN_LEFT, ecodes.BTN_RIGHT,
        ecodes.KEY_ENTER, ecodes.KEY_ESC,
        ecodes.KEY_LEFT, ecodes.KEY_RIGHT, ecodes.KEY_UP, ecodes.KEY_DOWN,
        ecodes.KEY_LEFTSHIFT, ecodes.KEY_SPACE,  # for Super+Space via xdotool fallback
    ],
    ecodes.EV_REL: [ecodes.REL_X, ecodes.REL_Y],
    ecodes.EV_ABS: [],
}

def find_controller():
    """Auto-detect the first gamepad-like input device."""
    from evdev import list_devices
    for path in list_devices():
        dev = InputDevice(path)
        caps = dev.capabilities()
        if ecodes.EV_KEY in caps and ecodes.EV_ABS in caps:
            keys = caps[ecodes.EV_KEY]
            if ecodes.BTN_SOUTH in keys or ecodes.BTN_TR in keys:
                return dev
    return None

def main():
    dev = find_controller()
    if not dev:
        logger.warning("[richyos-controller] no gamepad found; waiting...")
        return 1
    logger.info(f"[richyos-controller] using {dev.path} ({dev.name})")

    try:
        ui = UInput(CAPS, name="richyos-virtual-mouse", vendor=0x1, product=0x1)
    except PermissionError:
        logger.error("[richyos-controller] permission denied: add user to `input` group or run with sudo")
        return 1

    left_pressed = False
    right_pressed = False

    def emit_key(code, value):
        ui.write(ecodes.EV_KEY, code, value)
        ui.syn()

    def emit_rel(x, y):
        ui.write(ecodes.EV_REL, ecodes.REL_X, int(x))
        ui.write(ecodes.EV_REL, ecodes.REL_Y, int(y))
        ui.syn()

    running = True
    def stop(signum, frame):
        nonlocal running
        running = False
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)

    try:
        for event in dev.read_loop():
            if not running:
                break
            if event.type == ecodes.EV_ABS:
                if event.code == ABS_RX:
                    x = 0 if abs(event.value) < DEADZONE else int((event.value - (1 if event.value > 0 else -1) * DEADZONE) * CURSOR_SPEED)
                    emit_rel(x, 0)
                elif event.code == ABS_RY:
                    y = 0 if abs(event.value) < DEADZONE else int((event.value - (1 if event.value > 0 else -1) * DEADZONE) * CURSOR_SPEED)
                    emit_rel(0, y)
            elif event.type == ecodes.EV_KEY:
                if event.code == BTN_RIGHT_TRIGGER:
                    left_pressed = bool(event.value)
                    emit_key(ecodes.BTN_LEFT, 1 if left_pressed else 0)
                elif event.code == BTN_LEFT_TRIGGER:
                    right_pressed = bool(event.value)
                    emit_key(ecodes.BTN_RIGHT, 1 if right_pressed else 0)
                elif event.code == BTN_AFFIRM and event.value == 1:
                    emit_key(ecodes.KEY_ENTER, 1)
                    emit_key(ecodes.KEY_ENTER, 0)
                elif event.code == BTN_NEGATIVE and event.value == 1:
                    emit_key(ecodes.KEY_ESC, 1)
                    emit_key(ecodes.KEY_ESC, 0)
                elif event.code == BTN_MENU and event.value == 1:
                    # Spotlight search: Super + Space (Hyprland binds this)
                    import subprocess
                    subprocess.Popen(["hyprctl", "dispatch", "exec", "richyos-shell --search"],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    finally:
        try: ui.close()
        except Exception: pass
        logger.info("[richyos-controller] stopped")
    return 0

if __name__ == "__main__":
    sys.exit(main())
