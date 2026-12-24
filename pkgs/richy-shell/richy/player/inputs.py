"""Keyboard + game controller -> RetroPad."""
import ctypes as C
import sdl2
from . import libretro as L
from ..gamepads import load_mappings

_KEYS = {
    L.PAD_UP: [sdl2.SDL_SCANCODE_UP], L.PAD_DOWN: [sdl2.SDL_SCANCODE_DOWN],
    L.PAD_LEFT: [sdl2.SDL_SCANCODE_LEFT], L.PAD_RIGHT: [sdl2.SDL_SCANCODE_RIGHT],
    L.PAD_B: [sdl2.SDL_SCANCODE_Z], L.PAD_A: [sdl2.SDL_SCANCODE_X],
    L.PAD_Y: [sdl2.SDL_SCANCODE_A], L.PAD_X: [sdl2.SDL_SCANCODE_S],
    L.PAD_L: [sdl2.SDL_SCANCODE_Q], L.PAD_R: [sdl2.SDL_SCANCODE_W],
    L.PAD_L2: [sdl2.SDL_SCANCODE_E], L.PAD_R2: [sdl2.SDL_SCANCODE_R],
    L.PAD_START: [sdl2.SDL_SCANCODE_RETURN], L.PAD_SELECT: [sdl2.SDL_SCANCODE_RSHIFT, sdl2.SDL_SCANCODE_BACKSPACE],
}
# SDL's A/B/X/Y are positional (Xbox layout); RetroPad B is the bottom face button.
_PAD = {
    sdl2.SDL_CONTROLLER_BUTTON_A: L.PAD_B, sdl2.SDL_CONTROLLER_BUTTON_B: L.PAD_A,
    sdl2.SDL_CONTROLLER_BUTTON_X: L.PAD_Y, sdl2.SDL_CONTROLLER_BUTTON_Y: L.PAD_X,
    sdl2.SDL_CONTROLLER_BUTTON_BACK: L.PAD_SELECT, sdl2.SDL_CONTROLLER_BUTTON_START: L.PAD_START,
    sdl2.SDL_CONTROLLER_BUTTON_DPAD_UP: L.PAD_UP, sdl2.SDL_CONTROLLER_BUTTON_DPAD_DOWN: L.PAD_DOWN,
    sdl2.SDL_CONTROLLER_BUTTON_DPAD_LEFT: L.PAD_LEFT, sdl2.SDL_CONTROLLER_BUTTON_DPAD_RIGHT: L.PAD_RIGHT,
    sdl2.SDL_CONTROLLER_BUTTON_LEFTSHOULDER: L.PAD_L, sdl2.SDL_CONTROLLER_BUTTON_RIGHTSHOULDER: L.PAD_R,
    sdl2.SDL_CONTROLLER_BUTTON_LEFTSTICK: L.PAD_L3, sdl2.SDL_CONTROLLER_BUTTON_RIGHTSTICK: L.PAD_R3,
}
_DEAD, _STICK_DPAD = 4000, 16000
PORTS = 8                                # libretro's usual limit of players


def pad_hotkey(button: int, back_held: bool):
    """Controller shortcuts while a game runs: Guide, or Select+Start, quits; Select+R1 saves a state; Select+L1 loads."""
    if button == sdl2.SDL_CONTROLLER_BUTTON_GUIDE:
        return "quit"
    if back_held:
        return {sdl2.SDL_CONTROLLER_BUTTON_START: "quit", sdl2.SDL_CONTROLLER_BUTTON_RIGHTSHOULDER: "save",
                sdl2.SDL_CONTROLLER_BUTTON_LEFTSHOULDER: "load"}.get(button)
    return None


class Inputs:
    def __init__(self):
        self.pads = [[False] * 16 for _ in range(PORTS)]
        self.axes = [[0, 0, 0, 0] for _ in range(PORTS)]      # left x/y, right x/y, per player
        self.pad, self.analog = self.pads[0], self.axes[0]
        self.override = {}               # used by tests / hotkeys
        self.controllers = {}

    def press(self, pad_id: int, down: bool):
        self.override[pad_id] = down

    def open_controllers(self):
        load_mappings()
        for i in range(sdl2.SDL_NumJoysticks()):
            self.add_controller(i)

    def add_controller(self, index: int):
        if sdl2.SDL_IsGameController(index):
            c = sdl2.SDL_GameControllerOpen(index)
            if c:
                self.controllers[sdl2.SDL_JoystickInstanceID(sdl2.SDL_GameControllerGetJoystick(c))] = c

    def remove_controller(self, instance_id: int):
        c = self.controllers.pop(instance_id, None)
        if c:
            sdl2.SDL_GameControllerClose(c)

    def back_held(self, instance_id: int) -> bool:
        c = self.controllers.get(instance_id)
        return bool(c and sdl2.SDL_GameControllerGetButton(c, sdl2.SDL_CONTROLLER_BUTTON_BACK))

    def poll(self):
        """Read every device.  The keyboard and the first controller are player 1 (port 0); the second controller is
        player 2 (port 1), and so on, in the order they were plugged in."""
        keys = sdl2.SDL_GetKeyboardState(None)
        pads = [[False] * 16 for _ in range(PORTS)]
        axes = [[0, 0, 0, 0] for _ in range(PORTS)]
        pads[0] = [any(keys[s] for s in _KEYS.get(i, ())) for i in range(16)]
        for slot, c in enumerate(list(self.controllers.values())[:PORTS]):
            pad, ax = pads[slot], axes[slot]
            for button, rid in _PAD.items():
                if sdl2.SDL_GameControllerGetButton(c, button):
                    pad[rid] = True
            get = lambda a: sdl2.SDL_GameControllerGetAxis(c, a)
            for n, axis in enumerate((sdl2.SDL_CONTROLLER_AXIS_LEFTX, sdl2.SDL_CONTROLLER_AXIS_LEFTY,
                                      sdl2.SDL_CONTROLLER_AXIS_RIGHTX, sdl2.SDL_CONTROLLER_AXIS_RIGHTY)):
                v = get(axis)
                if abs(v) > _DEAD:
                    ax[n] = v
            pad[L.PAD_L2] |= get(sdl2.SDL_CONTROLLER_AXIS_TRIGGERLEFT) > 8000
            pad[L.PAD_R2] |= get(sdl2.SDL_CONTROLLER_AXIS_TRIGGERRIGHT) > 8000
            pad[L.PAD_LEFT] |= ax[0] < -_STICK_DPAD
            pad[L.PAD_RIGHT] |= ax[0] > _STICK_DPAD
            pad[L.PAD_UP] |= ax[1] < -_STICK_DPAD
            pad[L.PAD_DOWN] |= ax[1] > _STICK_DPAD
        for pad, ax in zip(pads, axes):
            if not any(ax) and pad is pads[0]:      # the keyboard drives the left stick too (N64 and friends)
                ax[0] = 32767 * (pad[L.PAD_RIGHT] - pad[L.PAD_LEFT])
                ax[1] = 32767 * (pad[L.PAD_DOWN] - pad[L.PAD_UP])
        self.pads, self.axes = pads, axes
        self.pad, self.analog = pads[0], axes[0]

    def state(self, port: int, device: int, index: int, ident: int) -> int:
        if not 0 <= port < PORTS:
            return 0
        device &= 0xFF
        if device == L.DEVICE_JOYPAD and 0 <= ident < 16:
            pressed = self.pads[port][ident]
            return int(self.override.get(ident, pressed) if port == 0 else pressed)
        if device == L.DEVICE_ANALOG and ident in (0, 1) and index in (0, 1):
            return self.axes[port][index * 2 + ident]
        return 0
