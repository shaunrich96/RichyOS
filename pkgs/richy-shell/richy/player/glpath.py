"""OpenGL presenter for hardware-rendered cores (N64, PS1 hardware renderer, ...).

The core renders into a framebuffer object we own; each frame we blit it, letterboxed,
to the window with glBlitFramebuffer (no shaders needed).
"""
import ctypes as C

import sdl2

from . import libretro as L
from .video import letterbox

GL_FRAMEBUFFER, GL_READ_FRAMEBUFFER, GL_DRAW_FRAMEBUFFER = 0x8D40, 0x8CA8, 0x8CA9
GL_TEXTURE_2D, GL_RGBA, GL_RGBA8, GL_UNSIGNED_BYTE = 0x0DE1, 0x1908, 0x8058, 0x1401
GL_COLOR_ATTACHMENT0, GL_DEPTH_STENCIL_ATTACHMENT, GL_DEPTH24_STENCIL8 = 0x8CE0, 0x821A, 0x88F0
GL_RENDERBUFFER, GL_FRAMEBUFFER_COMPLETE = 0x8D41, 0x8CD5
GL_COLOR_BUFFER_BIT, GL_NEAREST = 0x4000, 0x2600
GL_TEXTURE_MIN_FILTER, GL_TEXTURE_MAG_FILTER = 0x2801, 0x2800


def set_context_attributes(hw):
    a = sdl2
    a.SDL_GL_SetAttribute(a.SDL_GL_DOUBLEBUFFER, 1)
    if hw.context_type == L.HW_CONTEXT_OPENGL_CORE:
        a.SDL_GL_SetAttribute(a.SDL_GL_CONTEXT_PROFILE_MASK, a.SDL_GL_CONTEXT_PROFILE_CORE)
        major, minor = (hw.version_major, hw.version_minor) if hw.version_major else (3, 3)
        a.SDL_GL_SetAttribute(a.SDL_GL_CONTEXT_MAJOR_VERSION, major)
        a.SDL_GL_SetAttribute(a.SDL_GL_CONTEXT_MINOR_VERSION, minor)
    elif hw.context_type == L.HW_CONTEXT_OPENGL:
        a.SDL_GL_SetAttribute(a.SDL_GL_CONTEXT_PROFILE_MASK, a.SDL_GL_CONTEXT_PROFILE_COMPATIBILITY)
        if hw.version_major:
            a.SDL_GL_SetAttribute(a.SDL_GL_CONTEXT_MAJOR_VERSION, hw.version_major)
            a.SDL_GL_SetAttribute(a.SDL_GL_CONTEXT_MINOR_VERSION, hw.version_minor)
    else:                                                   # GLES2 / GLES3
        a.SDL_GL_SetAttribute(a.SDL_GL_CONTEXT_PROFILE_MASK, a.SDL_GL_CONTEXT_PROFILE_ES)
        a.SDL_GL_SetAttribute(a.SDL_GL_CONTEXT_MAJOR_VERSION, 3 if hw.context_type == L.HW_CONTEXT_OPENGLES3 else 2)
        a.SDL_GL_SetAttribute(a.SDL_GL_CONTEXT_MINOR_VERSION, 0)


def _fn(name, restype, *argtypes):
    addr = sdl2.SDL_GL_GetProcAddress(name.encode())
    if not addr:
        raise RuntimeError(f"OpenGL function {name} is not available")
    return C.CFUNCTYPE(restype, *argtypes)(addr)


class GLPresenter:
    def __init__(self, window, hw, max_w, max_h, vsync=True):
        self.window, self.hw = window, hw
        self.ctx = sdl2.SDL_GL_CreateContext(window)
        if not self.ctx:
            raise RuntimeError("cannot create an OpenGL context: " + sdl2.SDL_GetError().decode())
        sdl2.SDL_GL_SetSwapInterval(1 if vsync else 0)
        u, i, p = C.c_uint, C.c_int, C.c_void_p
        self._gen_fb = _fn("glGenFramebuffers", None, i, C.POINTER(u))
        self._bind_fb = _fn("glBindFramebuffer", None, u, u)
        self._gen_tex = _fn("glGenTextures", None, i, C.POINTER(u))
        self._bind_tex = _fn("glBindTexture", None, u, u)
        self._tex_image = _fn("glTexImage2D", None, u, i, i, i, i, i, u, u, p)
        self._tex_param = _fn("glTexParameteri", None, u, u, i)
        self._fb_tex = _fn("glFramebufferTexture2D", None, u, u, u, u, i)
        self._gen_rb = _fn("glGenRenderbuffers", None, i, C.POINTER(u))
        self._bind_rb = _fn("glBindRenderbuffer", None, u, u)
        self._rb_storage = _fn("glRenderbufferStorage", None, u, u, i, i)
        self._fb_rb = _fn("glFramebufferRenderbuffer", None, u, u, u, u)
        self._status = _fn("glCheckFramebufferStatus", u, u)
        self._blit = _fn("glBlitFramebuffer", None, i, i, i, i, i, i, i, i, u, u)
        self._clear_color = _fn("glClearColor", None, C.c_float, C.c_float, C.c_float, C.c_float)
        self._clear = _fn("glClear", None, u)
        self._read = _fn("glReadPixels", None, i, i, i, i, u, u, p)
        self._get_error = _fn("glGetError", u)
        self.w, self.h = max_w, max_h
        self.frame = None
        self._build_fbo(hw)

    def _build_fbo(self, hw):
        fbo, tex = C.c_uint(), C.c_uint()
        self._gen_fb(1, C.byref(fbo))
        self._gen_tex(1, C.byref(tex))
        self._bind_tex(GL_TEXTURE_2D, tex.value)
        self._tex_image(GL_TEXTURE_2D, 0, GL_RGBA8, self.w, self.h, 0, GL_RGBA, GL_UNSIGNED_BYTE, None)
        self._tex_param(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST)
        self._tex_param(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST)
        self._bind_fb(GL_FRAMEBUFFER, fbo.value)
        self._fb_tex(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, tex.value, 0)
        if hw.depth or hw.stencil:
            rb = C.c_uint()
            self._gen_rb(1, C.byref(rb))
            self._bind_rb(GL_RENDERBUFFER, rb.value)
            self._rb_storage(GL_RENDERBUFFER, GL_DEPTH24_STENCIL8, self.w, self.h)
            self._fb_rb(GL_FRAMEBUFFER, GL_DEPTH_STENCIL_ATTACHMENT, GL_RENDERBUFFER, rb.value)
        if self._status(GL_FRAMEBUFFER) != GL_FRAMEBUFFER_COMPLETE:
            raise RuntimeError("OpenGL framebuffer for the emulator core is incomplete")
        self.fbo = fbo.value

    def framebuffer(self) -> int:
        return self.fbo

    def set_frame(self, w, h):
        self.frame = (w, h)

    def present(self, aspect):
        if not self.frame:
            return
        fw, fh = self.frame
        ww, wh = C.c_int(), C.c_int()
        sdl2.SDL_GL_GetDrawableSize(self.window, ww, wh)
        x, y, w, h = letterbox(ww.value, wh.value, aspect or fw / fh)
        self._bind_fb(GL_DRAW_FRAMEBUFFER, 0)
        self._clear_color(0.0, 0.0, 0.0, 1.0)
        self._clear(GL_COLOR_BUFFER_BIT)
        self._bind_fb(GL_READ_FRAMEBUFFER, self.fbo)
        y0, y1 = (y, y + h) if self.hw.bottom_left_origin else (y + h, y)   # flip top-left-origin cores
        self._blit(0, 0, fw, fh, x, y0, x + w, y1, GL_COLOR_BUFFER_BIT, GL_NEAREST)
        sdl2.SDL_GL_SwapWindow(self.window)
        self.frame = None

    # helpers used by tests
    def read_pixel(self, x, y):
        self._bind_fb(GL_READ_FRAMEBUFFER, self.fbo)
        buf = (C.c_ubyte * 4)()
        self._read(x, y, 1, 1, GL_RGBA, GL_UNSIGNED_BYTE, C.cast(buf, C.c_void_p))
        return tuple(buf)

    def gl_error(self):
        return self._get_error()

    def close(self):
        if self.ctx:
            sdl2.SDL_GL_DeleteContext(self.ctx)
            self.ctx = None
