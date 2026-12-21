"""Software-framebuffer presenter (SDL_Renderer) with aspect-correct letterboxing."""
import sdl2
from . import libretro as L

_FORMATS = {L.PIXEL_0RGB1555: sdl2.SDL_PIXELFORMAT_RGB555,
            L.PIXEL_XRGB8888: sdl2.SDL_PIXELFORMAT_XRGB8888,
            L.PIXEL_RGB565: sdl2.SDL_PIXELFORMAT_RGB565}


def letterbox(win_w, win_h, aspect):
    """Largest centred (x, y, w, h) with the given aspect ratio inside the window."""
    if win_w / max(win_h, 1) > aspect:
        h, w = win_h, int(win_h * aspect)
    else:
        w, h = win_w, int(win_w / aspect)
    return (win_w - w) // 2, (win_h - h) // 2, w, h


class SoftwarePresenter:
    def __init__(self, window, pixel_format):
        self.window = window
        self.fmt = _FORMATS.get(pixel_format, sdl2.SDL_PIXELFORMAT_RGB555)
        self.renderer = (sdl2.SDL_CreateRenderer(window, -1, sdl2.SDL_RENDERER_ACCELERATED)
                         or sdl2.SDL_CreateRenderer(window, -1, sdl2.SDL_RENDERER_SOFTWARE))
        if not self.renderer:
            raise RuntimeError("cannot create an SDL renderer")
        sdl2.SDL_SetHint(b"SDL_RENDER_SCALE_QUALITY", b"0")
        self.texture = None
        self.size = (0, 0)
        self.has_frame = False

    def update(self, data, width, height, pitch):
        if self.size != (width, height):
            if self.texture:
                sdl2.SDL_DestroyTexture(self.texture)
            self.texture = sdl2.SDL_CreateTexture(self.renderer, self.fmt, sdl2.SDL_TEXTUREACCESS_STREAMING,
                                                  width, height)
            self.size = (width, height)
        sdl2.SDL_UpdateTexture(self.texture, None, data, pitch)
        self.has_frame = True

    def present(self, aspect):
        sdl2.SDL_SetRenderDrawColor(self.renderer, 0, 0, 0, 255)
        sdl2.SDL_RenderClear(self.renderer)
        if self.has_frame:
            import ctypes as C
            w, h = C.c_int(), C.c_int()
            sdl2.SDL_GetRendererOutputSize(self.renderer, w, h)
            x, y, dw, dh = letterbox(w.value, h.value, aspect or self.size[0] / self.size[1])
            sdl2.SDL_RenderCopy(self.renderer, self.texture, None, sdl2.SDL_Rect(x, y, dw, dh))
        sdl2.SDL_RenderPresent(self.renderer)

    def close(self):
        if self.texture:
            sdl2.SDL_DestroyTexture(self.texture)
        sdl2.SDL_DestroyRenderer(self.renderer)
