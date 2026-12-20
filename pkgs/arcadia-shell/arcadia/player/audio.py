"""Audio output through an SDL queue; never blocks the emulation loop."""
import ctypes as C
import sdl2


class Audio:
    MAX_QUEUE_SECONDS = 0.5

    def __init__(self, sample_rate: float):
        self.total_frames = 0
        self.rate = int(sample_rate) or 44100
        want = sdl2.SDL_AudioSpec(self.rate, sdl2.AUDIO_S16SYS, 2, 1024)
        have = sdl2.SDL_AudioSpec(0, 0, 0, 0)
        self.dev = sdl2.SDL_OpenAudioDevice(None, 0, want, have, 0)   # SDL converts if hardware differs
        if self.dev:
            sdl2.SDL_PauseAudioDevice(self.dev, 0)

    def push(self, ptr, frames: int):
        """ptr: address of interleaved int16 stereo samples."""
        if not frames:
            return
        self.total_frames += frames
        if self.dev and sdl2.SDL_GetQueuedAudioSize(self.dev) < self.rate * 4 * self.MAX_QUEUE_SECONDS:
            sdl2.SDL_QueueAudio(self.dev, C.c_void_p(ptr), frames * 4)

    def close(self):
        if self.dev:
            sdl2.SDL_CloseAudioDevice(self.dev)
            self.dev = 0
