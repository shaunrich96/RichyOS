"""richy-padmouse: reads game controllers through SDL and drives the desktop through a uinput device."""
from __future__ import annotations

import os
import subprocess
import sys
import time

from .padmouse import PadMouse, PadState, games_running, running_comms

_BUTTONS = {
    "a": "a", "b": "b", "x": "x", "y": "y", "back": "back", "start": "start", "guide": "guide",
    "leftshoulder": "leftshoulder", "rightshoulder": "rightshoulder",
    "dpad_up": "up", "dpad_down": "down", "dpad_left": "left", "dpad_right": "right",
}
_AXES = ("lx", "ly", "rx", "ry", "lt", "rt")


def state_from_sdl(pads: list) -> PadState:
    """Merge several controllers' snapshots: any controller can press, the strongest deflection wins."""
    buttons, axes = set(), dict.fromkeys(_AXES, 0.0)
    for pad in pads:
        buttons |= {_BUTTONS[b] for b in pad["buttons"] if b in _BUTTONS}
        for k in _AXES:
            v = pad["axes"].get(k, 0.0)
            if abs(v) > abs(axes[k]):
                axes[k] = v
    return PadState(buttons=frozenset(buttons), **axes)


def _evdev():
    from evdev import ecodes
    return ecodes


class _Keymap(dict):
    def __missing__(self, name):
        raise KeyError(name)


def _build_keymap():
    e = _evdev()
    return _Keymap(esc=e.KEY_ESC, enter=e.KEY_ENTER, tab=e.KEY_TAB, up=e.KEY_UP, down=e.KEY_DOWN,
                   left=e.KEY_LEFT, right=e.KEY_RIGHT)


KEYMAP = _build_keymap()

# shell actions a controller button can trigger (the programs are single-instance toggles)
ACTIONS = {"search": ["richy-search", "--toggle"], "xmb": ["richy-xmb", "--toggle"]}


def run_action(name: str, popen=subprocess.Popen) -> None:
    cmd = ACTIONS.get(name)
    if cmd is None:
        return
    try:
        popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        pass                                    # program missing: keep the daemon alive


class UInputSink:
    """Virtual mouse+keyboard. It has no ABS axes or gamepad buttons, so SDL never mistakes it for a pad."""

    BUTTONS = {"left": "BTN_LEFT", "right": "BTN_RIGHT", "middle": "BTN_MIDDLE"}

    @staticmethod
    def capabilities() -> dict:
        e = _evdev()
        return {
            e.EV_KEY: [e.BTN_LEFT, e.BTN_RIGHT, e.BTN_MIDDLE, *KEYMAP.values()],
            e.EV_REL: [e.REL_X, e.REL_Y, e.REL_WHEEL, e.REL_HWHEEL],
        }

    def __init__(self):
        from evdev import UInput
        self.e = _evdev()
        self.dev = UInput(self.capabilities(), name="RichyOS Pad Mouse")

    def move(self, dx, dy):
        if dx:
            self.dev.write(self.e.EV_REL, self.e.REL_X, dx)
        if dy:
            self.dev.write(self.e.EV_REL, self.e.REL_Y, dy)

    def scroll(self, v, h):
        if v:
            self.dev.write(self.e.EV_REL, self.e.REL_WHEEL, v)
        if h:
            self.dev.write(self.e.EV_REL, self.e.REL_HWHEEL, h)

    def button(self, name, down):
        self.dev.write(self.e.EV_KEY, getattr(self.e, self.BUTTONS[name]), 1 if down else 0)

    def key(self, name, down):
        self.dev.write(self.e.EV_KEY, KEYMAP[name], 1 if down else 0)

    def sync(self):
        self.dev.syn()

    def action(self, name):
        run_action(name)

    def notify(self, text):
        try:
            subprocess.Popen(["notify-send", "-a", "RichyOS", "-i", "input-gaming", text],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            pass


class SdlPads:
    """Opens every SDL game controller (hotplug aware) and reports their combined state.

    drain_events() returns [("added"|"removed", controller name)] since the last call, so the daemon can
    tell the player a pad was found or lost.
    """

    _BTN = ("a", "b", "x", "y", "back", "guide", "start", "leftstick", "rightstick",
            "leftshoulder", "rightshoulder", "dpad_up", "dpad_down", "dpad_left", "dpad_right")

    def __init__(self):
        import sdl2
        from .gamepads import load_mappings
        self.sdl = sdl2
        os.environ.setdefault("SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS", "1")
        sdl2.SDL_SetHint(b"SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS", b"1")
        sdl2.SDL_SetHint(b"SDL_NO_SIGNAL_HANDLERS", b"1")     # else SIGTERM becomes an SDL_QUIT event nobody reads
        sdl2.SDL_Init(sdl2.SDL_INIT_GAMECONTROLLER | sdl2.SDL_INIT_EVENTS)
        load_mappings()
        self.pads, self._events = {}, []         # instance id -> (controller handle, name)
        for i in range(sdl2.SDL_NumJoysticks()):
            self._add(i, announce=False)

    def _add(self, index, announce=True):
        s = self.sdl
        if not s.SDL_IsGameController(index):
            return
        c = s.SDL_GameControllerOpen(index)
        if not c:
            return
        iid = s.SDL_JoystickInstanceID(s.SDL_GameControllerGetJoystick(c))
        if iid in self.pads:
            s.SDL_GameControllerClose(c)         # SDL re-announces pads we already hold
            return
        raw = s.SDL_GameControllerName(c)
        name = raw.decode(errors="replace") if raw else "Controller"
        self.pads[iid] = (c, name)
        if announce:
            self._events.append(("added", name))

    def _pump(self):
        s = self.sdl
        ev = s.SDL_Event()
        while s.SDL_PollEvent(ev):
            if ev.type == s.SDL_CONTROLLERDEVICEADDED:
                self._add(ev.cdevice.which)
            elif ev.type == s.SDL_CONTROLLERDEVICEREMOVED:
                gone = self.pads.pop(ev.cdevice.which, None)
                if gone:
                    s.SDL_GameControllerClose(gone[0])
                    self._events.append(("removed", gone[1]))

    def drain_events(self) -> list:
        self._pump()
        out, self._events = self._events, []
        return out

    def read(self) -> PadState:
        s = self.sdl
        self._pump()
        snaps = []
        for c, _name in self.pads.values():
            buttons = {n for n in self._BTN
                       if s.SDL_GameControllerGetButton(c, s.SDL_GameControllerGetButtonFromString(n.encode()))}
            ax = lambda name: s.SDL_GameControllerGetAxis(c, s.SDL_GameControllerGetAxisFromString(name)) / 32768.0
            snaps.append({"buttons": buttons, "axes": {
                "lx": ax(b"leftx"), "ly": ax(b"lefty"), "rx": ax(b"rightx"), "ry": ax(b"righty"),
                "lt": max(0.0, ax(b"lefttrigger")), "rt": max(0.0, ax(b"righttrigger"))}})
        return state_from_sdl(snaps)


def main() -> int:
    try:
        sink = UInputSink()
    except (OSError, PermissionError) as err:
        print(f"richy-padmouse: cannot open /dev/uinput ({err}). Is the uinput module loaded and are you "
              "logged in at the seat?", file=sys.stderr)
        return 1
    pads, mouse = SdlPads(), PadMouse(sink)
    hz, last, next_scan = 120.0, time.monotonic(), 0.0
    while True:
        now = time.monotonic()
        if now >= next_scan:
            mouse.set_suspended(games_running(running_comms()))
            next_scan = now + 2.0
        state = pads.read()
        for kind, name in pads.drain_events():
            sink.notify(f"Controller {'connected' if kind == 'added' else 'disconnected'}: {name}")
        mouse.update(state, now - last, now)
        last = now
        time.sleep(1.0 / hz)


if __name__ == "__main__":
    sys.exit(main())
