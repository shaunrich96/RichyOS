#!/usr/bin/env python3
"""
padmouse - Controller-as-mouse daemon for RichyOS.
Maps gamepad inputs to mouse/keyboard using uinput.
- Right stick  -> mouse cursor
- RB / R1      -> left click
- LB / L1      -> right click
- A / Cross    -> Enter (affirmative)
- B / Circle   -> Escape (back/negative)
- Menu/Options -> Meta+Space (Spotlight search)
- D-pad        -> Arrow keys
- Left stick   -> Scroll
- LT/L2        -> Scroll up
- RT/R2        -> Scroll down
Works with Xbox, PlayStation, and 8BitDo Ultimate 2C (wired).
"""
import os
import sys
import signal
import threading
import time
import logging
from pathlib import Path

logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
logger = logging.getLogger(__name__)

try:
    import evdev
    from evdev import InputDevice, categorize, ecodes, UInput, AbsInfo, list_devices
except ImportError:
    logger.error("evdev not available. Install with: pip install evdev")
    sys.exit(1)

# Button mappings (ecodes)
# Right stick axes
ABS_RX = ecodes.ABS_RX
ABS_RY = ecodes.ABS_RY
# Left stick axes (for scroll)
ABS_X = ecodes.ABS_X
ABS_Y = ecodes.ABS_Y
# Triggers (analog)
ABS_Z = ecodes.ABS_Z      # Left trigger (LT/L2)
ABS_RZ = ecodes.ABS_RZ    # Right trigger (RT/R2)

# Face buttons
BTN_A = ecodes.BTN_SOUTH      # Xbox A / PS Cross
BTN_B = ecodes.BTN_EAST       # Xbox B / PS Circle
BTN_X = ecodes.BTN_NORTH      # Xbox X / PS Square
BTN_Y = ecodes.BTN_WEST       # Xbox Y / PS Triangle

# Shoulders
BTN_TL = ecodes.BTN_TL        # Xbox LB / PS L1
BTN_TR = ecodes.BTN_TR        # Xbox RB / PS R1
BTN_TL2 = ecodes.BTN_TL2      # Xbox LT / PS L2
BTN_TR2 = ecodes.BTN_TR2      # Xbox RT / PS R2

# Menu buttons
BTN_START = ecodes.BTN_START      # Xbox Menu / PS Options
BTN_SELECT = ecodes.BTN_SELECT    # Xbox View / PS Create
BTN_MODE = ecodes.BTN_MODE        # Xbox Guide / PS Home

# D-pad
BTN_DPAD_UP = ecodes.BTN_DPAD_UP
BTN_DPAD_DOWN = ecodes.BTN_DPAD_DOWN
BTN_DPAD_LEFT = ecodes.BTN_DPAD_LEFT
BTN_DPAD_RIGHT = ecodes.BTN_DPAD_RIGHT

# uinput capabilities
UI_CAPS = {
    ecodes.EV_KEY: [
        ecodes.BTN_LEFT, ecodes.BTN_RIGHT, ecodes.BTN_MIDDLE,
        ecodes.KEY_ENTER, ecodes.KEY_ESC,
        ecodes.KEY_LEFT, ecodes.KEY_RIGHT, ecodes.KEY_UP, ecodes.KEY_DOWN,
        ecodes.KEY_LEFTMETA, ecodes.KEY_SPACE,  # Meta+Space for Spotlight
        ecodes.KEY_LEFTSHIFT,  # for potential modifiers
    ],
    ecodes.EV_REL: [ecodes.REL_X, ecodes.REL_Y, ecodes.REL_WHEEL, ecodes.REL_HWHEEL],
    ecodes.EV_ABS: [],
}

# Controller detection
VENDOR_MAP = {
    0x045e: "xbox",      # Microsoft
    0x054c: "playstation",  # Sony
    0x0e6f: "8bitdo",    # 8BitDo
    0x0f0d: "8bitdo",    # 8BitDo Ultimate
    0x2dc8: "8bitdo",    # 8BitDo 2C wired
}

# Deadzone and sensitivity
DEADZONE = 8000
SCROLL_DEADZONE = 5000
CURSOR_SPEED = 1.8
SCROLL_SPEED = 1.2

class PadMouse:
    def __init__(self):
        self.running = False
        self.devices = {}
        self.uinput = None
        self.lock = threading.Lock()
        self.cursor_x = 0
        self.cursor_y = 0

    def find_controllers(self):
        """Find all connected gamepad devices."""
        controllers = {}
        for path in list_devices():
            try:
                dev = InputDevice(path)
                caps = dev.capabilities()
                # Must have gamepad-like buttons and axes
                if ecodes.EV_KEY in caps and ecodes.EV_ABS in caps:
                    keys = caps[ecodes.EV_KEY]
                    if BTN_A in keys or BTN_TR in keys:
                        vendor = dev.info.vendor
                        ctype = VENDOR_MAP.get(vendor, "generic")
                        controllers[path] = {"device": dev, "type": ctype, "name": dev.name}
            except Exception:
                pass
        return controllers

    def open_uinput(self):
        """Create uinput virtual device."""
        try:
            self.uinput = UInput(UI_CAPS, name="padmouse", vendor=0x1, product=0x1, version=1)
            return True
        except PermissionError:
            logger.error("Permission denied: user must be in 'input' group or run as root")
            return False
        except Exception as e:
            logger.error(f"Failed to create uinput device: {e}")
            return False

    def emit_key(self, code, value):
        if self.uinput:
            self.uinput.write(ecodes.EV_KEY, code, value)
            self.uinput.syn()

    def emit_rel(self, x, y):
        if self.uinput:
            self.uinput.write(ecodes.EV_REL, ecodes.REL_X, int(x))
            self.uinput.write(ecodes.EV_REL, ecodes.REL_Y, int(y))
            self.uinput.syn()

    def emit_wheel(self, delta):
        if self.uinput:
            self.uinput.write(ecodes.EV_REL, ecodes.REL_WHEEL, int(delta))
            self.uinput.syn()

    def process_device(self, path, info):
        """Event loop for a single controller."""
        dev = info["device"]
        ctype = info["type"]
        logger.info(f"[padmouse] Listening on {path} ({info['name']}, type={ctype})")

        # Button state tracking
        btn_state = {}

        try:
            for event in dev.read_loop():
                if not self.running:
                    break

                if event.type == ecodes.EV_ABS:
                    # Right stick -> cursor
                    if event.code == ABS_RX:
                        val = event.value
                        if abs(val) > DEADZONE:
                            self.emit_rel((val - (DEADZONE if val > 0 else -DEADZONE)) * CURSOR_SPEED, 0)
                    elif event.code == ABS_RY:
                        val = event.value
                        if abs(val) > DEADZONE:
                            self.emit_rel(0, (val - (DEADZONE if val > 0 else -DEADZONE)) * CURSOR_SPEED)
                    # Left stick -> scroll
                    elif event.code == ABS_X:
                        val = event.value
                        if abs(val) > SCROLL_DEADZONE:
                            self.emit_wheel(-(val - (SCROLL_DEADZONE if val > 0 else -SCROLL_DEADZONE)) * SCROLL_SPEED / 1000)
                    elif event.code == ABS_Y:
                        val = event.value
                        if abs(val) > SCROLL_DEADZONE:
                            self.emit_wheel((val - (SCROLL_DEADZONE if val > 0 else -SCROLL_DEADZONE)) * SCROLL_SPEED / 1000)
                    # Triggers (analog) -> additional scroll or middle click
                    elif event.code == ABS_Z:      # Left trigger (LT/L2)
                        if event.value > SCROLL_DEADZONE:
                            self.emit_wheel(-(event.value - SCROLL_DEADZONE) * SCROLL_SPEED / 2000)
                    elif event.code == ABS_RZ:    # Right trigger (RT/R2)
                        if event.value > SCROLL_DEADZONE:
                            self.emit_wheel((event.value - SCROLL_DEADZONE) * SCROLL_SPEED / 2000)

                elif event.type == ecodes.EV_KEY:
                    pressed = event.value == 1
                    released = event.value == 0
                    btn_state[event.code] = pressed

                    # Shoulders -> clicks
                    if event.code == BTN_TR:      # RB / R1 -> left click
                        self.emit_key(ecodes.BTN_LEFT, 1 if pressed else 0)
                    elif event.code == BTN_TL:    # LB / L1 -> right click
                        self.emit_key(ecodes.BTN_RIGHT, 1 if pressed else 0)

                    # Face buttons
                    elif event.code == BTN_A and pressed:   # A / Cross -> Enter
                        self.emit_key(ecodes.KEY_ENTER, 1)
                        self.emit_key(ecodes.KEY_ENTER, 0)
                    elif event.code == BTN_B and pressed:   # B / Circle -> Escape
                        self.emit_key(ecodes.KEY_ESC, 1)
                        self.emit_key(ecodes.KEY_ESC, 0)

                    # Menu/Options -> Meta+Space (Spotlight)
                    elif event.code == BTN_START and pressed:
                        self.emit_key(ecodes.KEY_LEFTMETA, 1)
                        self.emit_key(ecodes.KEY_SPACE, 1)
                        self.emit_key(ecodes.KEY_SPACE, 0)
                        self.emit_key(ecodes.KEY_LEFTMETA, 0)

                    # D-pad -> arrow keys
                    elif event.code == BTN_DPAD_UP:
                        self.emit_key(ecodes.KEY_UP, 1 if pressed else 0)
                    elif event.code == BTN_DPAD_DOWN:
                        self.emit_key(ecodes.KEY_DOWN, 1 if pressed else 0)
                    elif event.code == BTN_DPAD_LEFT:
                        self.emit_key(ecodes.KEY_LEFT, 1 if pressed else 0)
                    elif event.code == BTN_DPAD_RIGHT:
                        self.emit_key(ecodes.KEY_RIGHT, 1 if pressed else 0)

        except OSError:
            pass  # Device disconnected
        finally:
            with self.lock:
                self.devices.pop(dev.path, None)
            logger.info(f"[padmouse] Device disconnected: {path}")

    def run(self):
        if not self.open_uinput():
            return 1

        self.running = True
        logger.info("[padmouse] Started")

        # Initial device scan
        for path, info in self.find_controllers().items():
            with self.lock:
                if path not in self.devices:
                    self.devices[path] = info
                    t = threading.Thread(target=self.process_device, args=(path, info), daemon=True)
                    t.start()

        # Hotplug monitor loop
        try:
            while self.running:
                time.sleep(2)
                current = self.find_controllers()
                with self.lock:
                    for path, info in current.items():
                        if path not in self.devices:
                            self.devices[path] = info
                            t = threading.Thread(target=self.process_device, args=(path, info), daemon=True)
                            t.start()
        except KeyboardInterrupt:
            pass
        finally:
            self.running = False
            if self.uinput:
                self.uinput.close()
            logger.info("[padmouse] Stopped")
        return 0

def main():
    # Check for input group
    if os.geteuid() != 0 and "input" not in os.getgroups():
        print("Warning: not in 'input' group. uinput may fail.", file=sys.stderr)

    pm = PadMouse()
    signal.signal(signal.SIGINT, lambda s, f: setattr(pm, 'running', False))
    signal.signal(signal.SIGTERM, lambda s, f: setattr(pm, 'running', False))
    return pm.run()

if __name__ == "__main__":
    sys.exit(main())