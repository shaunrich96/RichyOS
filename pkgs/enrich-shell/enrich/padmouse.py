"""Game controller as mouse + keyboard for the desktop and XMB (pure logic; no devices here).

PadMouse turns a controller snapshot into pointer motion, clicks, scrolling and a few keys, and sends
them to a sink (the real one is a uinput device, see padd.py).
"""
from __future__ import annotations

import math
import os
from dataclasses import dataclass
from pathlib import Path

DEADZONE = 0.15
POINTER_SPEED = 900.0      # px/s at full deflection
SCROLL_RATE = 12.0         # wheel ticks/s at full deflection
HOLD_SECONDS = 1.5         # hold Guide (or Start+Back) this long to switch pad-mouse on/off

# held button -> output. Names follow the SDL controller layout (a = bottom face button).
_OUTPUTS = {
    "a": ("btn", "left"), "x": ("btn", "right"), "y": ("btn", "middle"),
    "b": ("key", "esc"), "start": ("key", "enter"),
    "up": ("key", "up"), "down": ("key", "down"), "left": ("key", "left"), "right": ("key", "right"),
}

# Processes that mean "a game owns the controller now": pad-mouse steps aside while one runs.
GAME_COMMS = frozenset({"enrich-player", "pcsx2-qt", "PPSSPPSDL", "ppsspp", "Vita3K", "reaper",
                        "umu-run", "wine-preloader", "wine64-preloade"})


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
        self._guide_t0 = self._combo_t0 = None
        self._guide_fired = self._combo_fired = False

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
        self._watch_toggle_gestures(held, now)
        if not self._active:
            return
        wanted = {_OUTPUTS[b] for b in held if b in _OUTPUTS}
        if "start" in held and "back" in held:
            wanted.discard(_OUTPUTS["start"])           # Start+Back is the toggle gesture, not Enter
        for out in sorted(self._down - wanted):         # releases first, then presses
            (self.sink.button if out[0] == "btn" else self.sink.key)(out[1], False)
        for out in sorted(wanted - self._down):
            (self.sink.button if out[0] == "btn" else self.sink.key)(out[1], True)
        self._down = wanted

        mag, ux, uy = _curve(st.lx, st.ly)
        mod = (1.0 - 0.7 * st.lt) * (1.0 + 1.5 * st.rt)
        self._ax += ux * mag * self.speed * mod * dt
        self._ay += uy * mag * self.speed * mod * dt
        dx, dy = math.trunc(self._ax), math.trunc(self._ay)
        if dx or dy:
            self._ax -= dx
            self._ay -= dy
            self.sink.move(dx, dy)

        mag, ux, uy = _curve(st.rx, st.ry)
        self._sv += -uy * mag * SCROLL_RATE * dt
        self._sh += ux * mag * SCROLL_RATE * dt
        v, h = math.trunc(self._sv), math.trunc(self._sh)
        if v or h:
            self._sv -= v
            self._sh -= h
            self.sink.scroll(v, h)
        self.sink.sync()

    def _watch_toggle_gestures(self, held, now):
        if "guide" in held:
            if self._guide_t0 is None:
                self._guide_t0, self._guide_fired = now, False
            elif not self._guide_fired and now - self._guide_t0 >= HOLD_SECONDS:
                self._guide_fired = True
                self._toggle()
        elif self._guide_t0 is not None:
            if not self._guide_fired and self._active:
                for k, d in (("meta", True), ("space", True), ("space", False), ("meta", False)):
                    self.sink.key(k, d)                  # tap Guide = Meta+Space = show/hide the XMB
                self.sink.sync()
            self._guide_t0 = None
        if "start" in held and "back" in held:
            if self._combo_t0 is None:
                self._combo_t0, self._combo_fired = now, False
            elif not self._combo_fired and now - self._combo_t0 >= HOLD_SECONDS:
                self._combo_fired = True
                self._toggle()
        else:
            self._combo_t0 = None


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
