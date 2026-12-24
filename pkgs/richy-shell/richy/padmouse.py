"""Game controller as mouse + keyboard for the desktop and XMB (pure logic; no devices here).

PadMouse turns a controller snapshot into pointer motion, clicks, scrolling, a few keys and two
shell actions, and sends them to a sink (the real one is a uinput device, see padd.py).

Layout (SDL names, so it is the same on Xbox, PlayStation and 8BitDo pads; SDL's "a" is the bottom face
button = Cross, "b" the right one = Circle, "start" = Menu / Options):

    right stick  pointer          LT / RT  slow / fast pointer
    left stick   scroll           RB       left click
    A / Cross    Enter (confirm)  LB       right click
    B / Circle   Esc (back)       Y        middle click
    X / Square   Tab (Search: on-screen keyboard on/off)
    D-pad        arrow keys       Menu / Options  search (Spotlight style)
    Guide or Back, tap  XMB       Guide or Back, hold 1.5 s  controller mouse on/off
"""
from __future__ import annotations

import math
import os
from dataclasses import dataclass
from pathlib import Path

DEADZONE = 0.15
POINTER_SPEED = 900.0      # px/s at full deflection
SCROLL_RATE = 12.0         # wheel ticks/s at full deflection
HOLD_SECONDS = 1.5         # hold Guide (or Back) this long to switch pad-mouse on/off

# held button -> output. Names follow the SDL controller layout (a = bottom face button).
_OUTPUTS = {
    "rightshoulder": ("btn", "left"), "leftshoulder": ("btn", "right"), "y": ("btn", "middle"),
    "a": ("key", "enter"), "b": ("key", "esc"), "x": ("key", "tab"),
    "up": ("key", "up"), "down": ("key", "down"), "left": ("key", "left"), "right": ("key", "right"),
}
# button pressed -> shell action (once per press)
_ACTIONS = {"start": "search"}
# buttons that open the XMB when tapped and switch the controller mouse on/off when held
_GESTURE_BUTTONS = ("guide", "back")

# Processes that mean "a game owns the controller now": pad-mouse steps aside while one runs.
GAME_COMMS = frozenset({"richy-player", "pcsx2-qt", "PPSSPPSDL", "ppsspp", "vita3k", "Vita3K", "dolphin-emu", "xemu",
                        "melonDS", "melonds", "chiaki", "reaper", "umu-run", "wine-preloader", "wine64-preloade"})


@dataclass
class PadState:
    buttons: frozenset = frozenset()
    lx: float = 0.0
    ly: float = 0.0
    rx: float = 0.0
    ry: float = 0.0
    lt: float = 0.0
    rt: float = 0.0


def _curve(x: float, y: float = 0.0):
    """Radial deadzone + quadratic response. Returns (magnitude 0..1, unit x, unit y)."""
    m = math.hypot(x, y)
    if m < DEADZONE:
        return 0.0, 0.0, 0.0
    scaled = ((min(m, 1.0) - DEADZONE) / (1.0 - DEADZONE)) ** 2
    return scaled, x / m, y / m


class PadMouse:
    def __init__(self, sink, speed: float = POINTER_SPEED):
        self.sink, self.speed = sink, speed
        self.enabled, self.suspended = True, False
        self._down: set = set()
        self._ax = self._ay = self._sv = self._sh = 0.0
        self._prev_held: frozenset = frozenset()
        self._hold_t0: dict = {}
        self._hold_fired: dict = {}

    # -- state changes -------------------------------------------------------------------------
    def set_enabled(self, on: bool):
        if on == self.enabled:
            return
        self.enabled = on
        if not on:
            self._release_all()

    def set_suspended(self, on: bool):
        if on == self.suspended:
            return
        self.suspended = on
        if on:
            self._release_all()

    def _release_all(self):
        for kind, name in sorted(self._down):
            (self.sink.button if kind == "btn" else self.sink.key)(name, False)
        self._down.clear()
        self.sink.sync()

    def _toggle(self):
        self.set_enabled(not self.enabled)
        self.sink.notify("Controller mouse " + ("on" if self.enabled else "off"))

    @property
    def _active(self) -> bool:
        return self.enabled and not self.suspended

    # -- one tick ------------------------------------------------------------------------------
    def update(self, st: PadState, dt: float, now: float):
        if self.suspended:
            return
        held = st.buttons
        self._watch_gestures(held, now)
        if not self._active:
            self._prev_held = held
            return
        wanted = {_OUTPUTS[b] for b in held if b in _OUTPUTS}
        for out in sorted(self._down - wanted):         # releases first, then presses
            (self.sink.button if out[0] == "btn" else self.sink.key)(out[1], False)
        for out in sorted(wanted - self._down):
            (self.sink.button if out[0] == "btn" else self.sink.key)(out[1], True)
        self._down = wanted
        for b in sorted(held - self._prev_held):
            if b in _ACTIONS:
                self.sink.action(_ACTIONS[b])
        self._prev_held = held

        mag, ux, uy = _curve(st.rx, st.ry)              # right stick = pointer
        mod = (1.0 - 0.7 * st.lt) * (1.0 + 1.5 * st.rt)
        self._ax += ux * mag * self.speed * mod * dt
        self._ay += uy * mag * self.speed * mod * dt
        dx, dy = math.trunc(self._ax), math.trunc(self._ay)
        if dx or dy:
            self._ax -= dx
            self._ay -= dy
            self.sink.move(dx, dy)

        mag, ux, uy = _curve(st.lx, st.ly)              # left stick = scroll
        self._sv += -uy * mag * SCROLL_RATE * dt
        self._sh += ux * mag * SCROLL_RATE * dt
        v, h = math.trunc(self._sv), math.trunc(self._sh)
        if v or h:
            self._sv -= v
            self._sh -= h
            self.sink.scroll(v, h)
        self.sink.sync()

    def _watch_gestures(self, held, now):
        for b in _GESTURE_BUTTONS:
            if b in held:
                if b not in self._hold_t0:
                    self._hold_t0[b], self._hold_fired[b] = now, False
                elif not self._hold_fired[b] and now - self._hold_t0[b] >= HOLD_SECONDS:
                    self._hold_fired[b] = True
                    self._toggle()
            elif b in self._hold_t0:
                if not self._hold_fired.pop(b) and self._active:
                    self.sink.action("xmb")             # a tap, not a hold
                del self._hold_t0[b]


def running_comms(proc_root="/proc") -> list:
    """Command names of all running processes (from /proc/<pid>/comm)."""
    names = []
    for d in Path(proc_root).iterdir():
        if d.name.isdigit():
            try:
                names.append((d / "comm").read_text().strip())
            except OSError:
                pass
    return names


def games_running(comms) -> bool:
    return any(c in GAME_COMMS for c in comms)
