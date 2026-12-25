"""libretro core wrapper and the Player that drives it."""
from __future__ import annotations

import ctypes as C
import os
import shutil
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path

import sdl2

from . import libretro as L
from .audio import Audio
from .inputs import Inputs, pad_hotkey
from .glpath import GLPresenter, set_context_attributes
from .video import SoftwarePresenter


def _atomic_write(path: Path, data: bytes):
    """Write beside the file and rename over it, so a crash or a full disk never leaves a truncated save."""
    tmp = path.with_name(path.name + ".tmp")
    try:
        tmp.write_bytes(data)
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


class PlayerError(Exception):
    def __init__(self, message, code=3):
        super().__init__(message)
        self.code = code


class Core:
    """Thin ctypes wrapper over one loaded libretro core (.so)."""

    def __init__(self, path):
        try:
            self.lib = C.CDLL(str(path))
        except OSError as e:
            raise PlayerError(f"cannot load emulator core {path}: {e}", 2)
        lib = self.lib
        for name, argtypes, restype in [
            ("retro_set_environment", [L.ENV_CB], None),
            ("retro_set_video_refresh", [L.VIDEO_CB], None),
            ("retro_set_audio_sample", [L.AUDIO_CB], None),
            ("retro_set_audio_sample_batch", [L.AUDIO_BATCH_CB], None),
            ("retro_set_input_poll", [L.POLL_CB], None),
            ("retro_set_input_state", [L.INPUT_CB], None),
            ("retro_init", [], None), ("retro_deinit", [], None), ("retro_run", [], None),
            ("retro_api_version", [], C.c_uint),
            ("retro_get_system_info", [C.POINTER(L.SystemInfo)], None),
            ("retro_get_system_av_info", [C.POINTER(L.AVInfo)], None),
            ("retro_load_game", [C.POINTER(L.GameInfo)], C.c_bool),
            ("retro_unload_game", [], None),
            ("retro_serialize_size", [], C.c_size_t),
            ("retro_serialize", [C.c_void_p, C.c_size_t], C.c_bool),
            ("retro_unserialize", [C.c_void_p, C.c_size_t], C.c_bool),
            ("retro_get_memory_data", [C.c_uint], C.c_void_p),
            ("retro_get_memory_size", [C.c_uint], C.c_size_t),
        ]:
            try:
                fn = getattr(lib, name)
            except AttributeError:
                raise PlayerError(f"{path} is not a libretro core (missing {name})", 2)
            fn.argtypes, fn.restype = argtypes, restype
        if lib.retro_api_version() != 1:
            raise PlayerError(f"{path}: unsupported libretro API version", 2)
        self.info = L.SystemInfo()
        lib.retro_get_system_info(C.byref(self.info))

    @property
    def valid_extensions(self):
        return (self.info.valid_extensions or b"").decode().lower().split("|")

    @property
    def av_info(self):
        av = L.AVInfo()
        self.lib.retro_get_system_av_info(C.byref(av))
        return av

    def save_state(self) -> bytes:
        size = self.lib.retro_serialize_size()
        buf = C.create_string_buffer(size)
        return buf.raw if size and self.lib.retro_serialize(buf, size) else b""

    def load_state(self, data: bytes) -> bool:
        return bool(data) and bool(self.lib.retro_unserialize(data, len(data)))

    def sram(self) -> bytes:
        size = self.lib.retro_get_memory_size(L.MEMORY_SAVE_RAM)
        ptr = self.lib.retro_get_memory_data(L.MEMORY_SAVE_RAM)
        return C.string_at(ptr, size) if size and ptr else b""

    def set_sram(self, data: bytes):
        size = self.lib.retro_get_memory_size(L.MEMORY_SAVE_RAM)
        ptr = self.lib.retro_get_memory_data(L.MEMORY_SAVE_RAM)
        if size and ptr:
            C.memmove(ptr, data, min(size, len(data)))


class Player:
    def __init__(self, core_path, rom_path, *, headless=False, max_frames=None, fullscreen=False,
                 save_dir=None, system_dir=None, capture=False, achievements=None, system=None):
        self.core_path, self.rom_path = Path(core_path), Path(rom_path)
        self.headless, self.max_frames, self.fullscreen, self.capture = headless, max_frames, fullscreen, capture
        # one folder per system: nes/Tetris and gb/Tetris must not share (and overwrite) one Tetris.srm
        self.save_dir = Path(save_dir or Path.home() / "Games/Saves") / (system or "")
        self.system_dir = Path(system_dir or Path.home() / "Games/BIOS")
        self.frames = 0
        self.quit = False
        self.last_frame = b""
        self.last_size = (0, 0)
        self.pixel_format = L.PIXEL_0RGB1555
        self.aspect = 0.0
        self.core = self.audio = self.video = self.window = self.hw = None
        self.inputs = Inputs()
        self._vars, self._varbuf, self._strbuf = {}, {}, {}
        self._tmpdir = None
        self._next_frame = 0.0
        self._game_buf = None
        self._cb = (L.ENV_CB(self._on_env), L.VIDEO_CB(self._on_video), L.AUDIO_CB(self._on_audio),
                    L.AUDIO_BATCH_CB(self._on_audio_batch), L.POLL_CB(self._on_poll),
                    L.INPUT_CB(self.inputs.state))      # kept alive for the core's lifetime
        self._log_cb = L.LOG_CB(self._on_log)
        self.error = None
        self._hw_cbs = None
        self.achievements = achievements        # richy.achievements.PlayerHook or None

    # ---- environment callback -------------------------------------------------------------
    def _cstr(self, key, text):
        buf = C.create_string_buffer(str(text).encode())
        self._strbuf[key] = buf
        return C.addressof(buf)

    def _on_env(self, cmd, data):
        try:
            return self._env(cmd, data)
        except Exception as e:                      # never let an exception cross into C
            self.error = e
            return False

    def _on_log(self, level, text):
        # only the unfilled format string: ctypes can't read C's variable arguments
        if level >= L.LOG_WARN and text:
            print("core:", text.decode(errors="replace").rstrip(), file=sys.stderr, flush=True)

    def _env(self, cmd, data):
        if cmd == L.ENV_SET_PIXEL_FORMAT:
            fmt = C.c_int.from_address(data).value
            if fmt not in (L.PIXEL_0RGB1555, L.PIXEL_XRGB8888, L.PIXEL_RGB565):
                return False
            self.pixel_format = fmt
            return True
        if cmd in (L.ENV_GET_SYSTEM_DIRECTORY, L.ENV_GET_CORE_ASSETS_DIRECTORY):
            self.system_dir.mkdir(parents=True, exist_ok=True)
            C.c_void_p.from_address(data).value = self._cstr("sys", self.system_dir)
            return True
        if cmd == L.ENV_GET_SAVE_DIRECTORY:
            self.save_dir.mkdir(parents=True, exist_ok=True)
            C.c_void_p.from_address(data).value = self._cstr("save", self.save_dir)
            return True
        if cmd == L.ENV_GET_LOG_INTERFACE:              # some cores (N64) call it without checking that they got one
            C.c_void_p.from_address(data).value = C.cast(self._log_cb, C.c_void_p).value
            return True
        if cmd == L.ENV_GET_LIBRETRO_PATH:
            C.c_void_p.from_address(data).value = self._cstr("core", self.core_path)
            return True
        if cmd == L.ENV_SET_VARIABLES:
            arr = C.cast(data, C.POINTER(L.Variable))
            i = 0
            while arr[i].key:
                _, _, opts = (arr[i].value or b"").decode().partition("; ")
                self._vars[arr[i].key.decode()] = opts.split("|")[0] if opts else ""
                i += 1
            return True
        if cmd == L.ENV_GET_VARIABLE:
            key = C.cast(data, C.POINTER(L.Variable)).contents.key
            if key and key.decode() in self._vars:
                C.c_void_p.from_address(data + L.Variable.value.offset).value = self._cstr(
                    "var:" + key.decode(), self._vars[key.decode()])
                return True
            return False
        if cmd == L.ENV_GET_VARIABLE_UPDATE:
            C.c_bool.from_address(data).value = False
            return True
        if cmd == L.ENV_GET_CORE_OPTIONS_VERSION:
            C.c_uint.from_address(data).value = 0        # legacy SET_VARIABLES options only
            return True
        if cmd == L.ENV_GET_CAN_DUPE:
            C.c_bool.from_address(data).value = True
            return True
        if cmd == L.ENV_SHUTDOWN:
            self.quit = True
            return True
        if cmd in (L.ENV_SET_MESSAGE, L.ENV_SET_MESSAGE_EXT):
            return True
        if cmd == L.ENV_SET_GEOMETRY:
            g = C.cast(data, C.POINTER(L.Geometry)).contents
            self.aspect = g.aspect_ratio or (g.base_width / max(g.base_height, 1))
            return True
        if cmd == L.ENV_SET_SYSTEM_AV_INFO:
            return True
        if cmd == L.ENV_GET_PREFERRED_HW_RENDER:
            return self._env_preferred_hw(data)
        if cmd == L.ENV_SET_HW_RENDER:
            return self._env_set_hw(data)
        if cmd in (L.ENV_SET_PERFORMANCE_LEVEL, L.ENV_SET_INPUT_DESCRIPTORS, L.ENV_SET_SUPPORT_NO_GAME,
                   L.ENV_SET_CONTROLLER_INFO):
            return True
        return False                                    # unknown commands: unsupported, per the libretro spec

    def _env_set_hw(self, data):
        hw = C.cast(data, C.POINTER(L.HWRender)).contents
        if hw.context_type not in (L.HW_CONTEXT_OPENGL, L.HW_CONTEXT_OPENGL_CORE,
                                   L.HW_CONTEXT_OPENGLES2, L.HW_CONTEXT_OPENGLES3):
            return False                                # Vulkan/D3D cores are not supported
        self._hw_cbs = (L.HW_GET_FB_CB(lambda: self.video.framebuffer()),
                        L.HW_PROC_CB(lambda name: sdl2.SDL_GL_GetProcAddress(name)))
        hw.get_current_framebuffer, hw.get_proc_address = self._hw_cbs
        self.hw = hw
        return True

    def _env_preferred_hw(self, data):
        C.c_uint.from_address(data).value = L.HW_CONTEXT_OPENGL_CORE
        return True

    # ---- audio / video / input callbacks -------------------------------------------------------
    def _on_video(self, data, width, height, pitch):
        try:
            if not data:
                return                                  # core asks us to duplicate the last frame
            self.last_size = (width, height)
            if data == L.HW_FRAME_BUFFER_VALID:
                self.hw_frame(width, height)
                return
            if self.capture:
                self.last_frame = C.string_at(data, pitch * height)
            self.video.update(data, width, height, pitch)
        except Exception as e:
            self.error = e

    def hw_frame(self, width, height):
        self.video.set_frame(width, height)

    def _on_audio(self, left, right):
        pair = (C.c_int16 * 2)(left, right)
        self.audio.push(C.addressof(pair), 1)

    def _on_audio_batch(self, data, frames):
        try:
            self.audio.push(data, frames)
        except Exception as e:
            self.error = e
        return frames

    def _on_poll(self):
        self.inputs.poll()

    # ---- lifecycle ------------------------------------------------------------------------------
    def _prepare_rom(self):
        """Returns (path, data|None).  Extracts zips for cores that cannot read them."""
        path = self.rom_path
        try:
            if path.suffix.lower() == ".zip" and "zip" not in self.core.valid_extensions:
                self._tmpdir = Path(tempfile.mkdtemp(prefix="richy-"))
                with zipfile.ZipFile(path) as zf:
                    names = [n for n in zf.namelist() if not n.endswith("/")]
                    pick = next((n for n in names if Path(n).suffix.lstrip(".").lower() in self.core.valid_extensions),
                                names[0] if names else None)
                    if pick is None:
                        raise PlayerError(f"{path.name} is an empty zip file")
                    zf.extractall(self._tmpdir)       # all of it: a .cue sheet needs its tracks beside it
                path = self._tmpdir / pick
            data = None if self.core.info.need_fullpath else path.read_bytes()
        except (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError, RuntimeError, OSError) as e:
            raise PlayerError(f"{self.rom_path.name} could not be read ({e}). "
                              "The file may be damaged, password-protected or unreadable.")
        return path, data

    def _sram_file(self):
        return self.save_dir / (self.rom_path.stem + ".srm")

    def open(self):
        if not self.core_path.exists():
            raise PlayerError(f"emulator core not found: {self.core_path}", 2)
        if not self.rom_path.exists():
            raise PlayerError(f"ROM not found: {self.rom_path}", 2)
        self.core = Core(self.core_path)
        if sdl2.SDL_Init(sdl2.SDL_INIT_VIDEO | sdl2.SDL_INIT_AUDIO | sdl2.SDL_INIT_GAMECONTROLLER
                         | sdl2.SDL_INIT_EVENTS) != 0:
            raise PlayerError("cannot initialise SDL: " + sdl2.SDL_GetError().decode(), 3)
        lib = self.core.lib
        lib.retro_set_environment(self._cb[0])
        lib.retro_init()
        lib.retro_set_video_refresh(self._cb[1])
        lib.retro_set_audio_sample(self._cb[2])
        lib.retro_set_audio_sample_batch(self._cb[3])
        lib.retro_set_input_poll(self._cb[4])
        lib.retro_set_input_state(self._cb[5])
        path, data = self._prepare_rom()
        self._game_buf = C.create_string_buffer(data, len(data)) if data is not None else None
        info = L.GameInfo(str(path).encode(), C.addressof(self._game_buf) if self._game_buf else None,
                          len(data) if data is not None else 0, None)
        if not lib.retro_load_game(C.byref(info)):
            raise PlayerError(f"the emulator core could not load {self.rom_path.name} "
                              "(wrong system, a damaged file, or a missing BIOS in ~/Games/BIOS)", 3)
        av = self.core.av_info
        self.aspect = av.geometry.aspect_ratio or av.geometry.base_width / max(av.geometry.base_height, 1)
        self._open_window(av)
        if self.hw and self.hw.context_reset:
            self.hw.context_reset()
        self.audio = Audio(av.timing.sample_rate)
        self.inputs.open_controllers()
        sram = self._sram_file()
        if sram.exists():
            self.core.set_sram(sram.read_bytes())
        self._frame_dt = 1.0 / (av.timing.fps or 60.0)
        self._next_frame = time.perf_counter()
        if self.achievements:
            self.achievements.attach(self.core.lib, path)     # the unpacked file, not the zip: its hash is what counts

    def _open_window(self, av):
        scale = max(1, 720 // max(av.geometry.base_height, 1))
        w, h = int(av.geometry.base_height * scale * self.aspect), av.geometry.base_height * scale
        flags = sdl2.SDL_WINDOW_RESIZABLE
        if self.hw:
            flags |= sdl2.SDL_WINDOW_OPENGL
            set_context_attributes(self.hw)
        if self.headless:
            flags |= sdl2.SDL_WINDOW_HIDDEN
        elif self.fullscreen:
            flags |= sdl2.SDL_WINDOW_FULLSCREEN_DESKTOP
        self.window = sdl2.SDL_CreateWindow(f"RichyOS Player - {self.rom_path.stem}".encode(),
                                            sdl2.SDL_WINDOWPOS_CENTERED, sdl2.SDL_WINDOWPOS_CENTERED, w, h, flags)
        if not self.window:
            raise PlayerError("cannot create a window: " + sdl2.SDL_GetError().decode(), 3)
        if self.fullscreen:
            sdl2.SDL_ShowCursor(0)
        try:
            if self.hw:
                self.video = GLPresenter(self.window, self.hw, av.geometry.max_width, av.geometry.max_height,
                                         vsync=not self.headless)
            else:
                self.video = SoftwarePresenter(self.window, self.pixel_format)
        except RuntimeError as e:
            raise PlayerError(str(e), 3)

    def _handle_events(self):
        event = sdl2.SDL_Event()
        while sdl2.SDL_PollEvent(event):
            t = event.type
            if t == sdl2.SDL_QUIT:
                self.quit = True
            elif t == sdl2.SDL_CONTROLLERDEVICEADDED:
                self.inputs.add_controller(event.cdevice.which)
            elif t == sdl2.SDL_CONTROLLERDEVICEREMOVED:
                self.inputs.remove_controller(event.cdevice.which)
            elif t == sdl2.SDL_CONTROLLERBUTTONDOWN:
                action = pad_hotkey(event.cbutton.button, self.inputs.back_held(event.cbutton.which))
                if action == "quit":
                    self.quit = True
                elif action == "save":
                    self.save_state_file()
                elif action == "load":
                    self.load_state_file()
            elif t == sdl2.SDL_KEYDOWN and not event.key.repeat:
                key = event.key.keysym.sym
                if key == sdl2.SDLK_ESCAPE:
                    self.quit = True
                elif key == sdl2.SDLK_F5:
                    self.save_state_file()
                elif key == sdl2.SDLK_F7:
                    self.load_state_file()
                elif key == sdl2.SDLK_F11:
                    self.fullscreen = not self.fullscreen
                    sdl2.SDL_SetWindowFullscreen(self.window,
                                                 sdl2.SDL_WINDOW_FULLSCREEN_DESKTOP if self.fullscreen else 0)
                    sdl2.SDL_ShowCursor(0 if self.fullscreen else 1)

    def _state_file(self):
        return self.save_dir / (self.rom_path.stem + ".state")

    def save_state_file(self):
        data = self.core.save_state()
        if data:
            self.save_dir.mkdir(parents=True, exist_ok=True)
            _atomic_write(self._state_file(), data)

    def load_state_file(self):
        f = self._state_file()
        if f.exists() and self.core.load_state(f.read_bytes()) and self.achievements:
            self.achievements.reset()          # the game just jumped: what the trophies were watching no longer applies

    def step(self) -> bool:
        """Run one frame. Returns False when the player should stop."""
        self._handle_events()
        if self.quit:
            return False
        self.core.lib.retro_run()
        if self.achievements:
            self.achievements.frame()
        if self.error:
            raise PlayerError(f"internal error while emulating: {self.error!r}", 3)
        self.video.present(self.aspect)
        self.frames += 1
        if self.frames % 3600 == 0:
            self._write_sram()
        if not self.headless:
            self._next_frame += self._frame_dt
            delay = self._next_frame - time.perf_counter()
            if delay > 0:
                time.sleep(delay)
            elif delay < -0.25:
                self._next_frame = time.perf_counter()
        return True

    def _write_sram(self):
        data = self.core.sram()
        if data:
            self.save_dir.mkdir(parents=True, exist_ok=True)
            _atomic_write(self._sram_file(), data)

    def close(self):
        if self.core is None:
            return
        try:
            if self.achievements:
                self.achievements.close()
            self._write_sram()
            if self.hw and self.hw.context_destroy:
                self.hw.context_destroy()
            self.core.lib.retro_unload_game()
            self.core.lib.retro_deinit()
        finally:
            if self.audio:
                self.audio.close()
            if self.video:
                self.video.close()
            if self.window:
                sdl2.SDL_DestroyWindow(self.window)
            sdl2.SDL_Quit()
            if self._tmpdir:
                shutil.rmtree(self._tmpdir, ignore_errors=True)
            self.core = None

    def run(self) -> int:
        try:
            self.open()
        except BaseException:
            if self._tmpdir:                       # a ROM that fails to open must not leave its unpacked copy behind
                shutil.rmtree(self._tmpdir, ignore_errors=True)
            raise
        try:
            while self.step() and (self.max_frames is None or self.frames < self.max_frames):
                pass
        finally:
            self.close()
        return 0
