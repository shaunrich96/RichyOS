#!/usr/bin/env python3
"""Draws RichyOS's system sounds from sine waves and noise and writes the sound theme in pkgs/richy-shell/sounds/Richy.

They are original: the mood is that of a mid-2000s console menu (soft glass ticks, airy pads), but nothing is sampled from, or
copied note for note from, any console. Needs numpy and ffmpeg. Change this file and run it again rather than editing the sounds."""
import subprocess
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pkgs/richy-shell"))
from richy.sounds import ALIASES, SILENT  # noqa: E402

RATE = 48000
OUT = ROOT / "pkgs/richy-shell/sounds/Richy"
INDEX = """[Sound Theme]
Name=Richy
Comment=RichyOS system sounds
Inherits=ocean
Directories=stereo
Example=theme-demo

[stereo]
OutputProfile=stereo
"""


def silence(seconds):
    return np.zeros((int(RATE * seconds), 2))


def place(track, sound, at=0.0, gain=1.0, pan=0.0):
    """Mix a mono sound into the stereo track. pan: -1 left .. 1 right."""
    start = int(at * RATE)
    sound = sound[:len(track) - start]
    track[start:start + len(sound), 0] += sound * gain * np.cos((pan + 1) * np.pi / 4)
    track[start:start + len(sound), 1] += sound * gain * np.sin((pan + 1) * np.pi / 4)


def glass(freq, seconds, decay, bright=0.35):
    """A struck glass bar: a pure tone whose slightly inharmonic overtones die first."""
    t = np.arange(int(RATE * seconds)) / RATE
    wave = np.exp(-t * decay) * np.sin(2 * np.pi * freq * t)
    for ratio, level, faster in ((2.76, bright, 2.6), (5.4, bright * 0.35, 5.0)):
        if freq * ratio < RATE / 2.5:
            wave += level * np.exp(-t * decay * faster) * np.sin(2 * np.pi * freq * ratio * t)
    return wave * np.minimum(t / 0.002, 1)


def air(seconds, low, high, peak, seed):
    """A breath of band-limited noise that swells until `peak` (0..1 of its length) and fades."""
    n = int(RATE * seconds)
    spectrum = np.fft.rfft(np.random.default_rng(seed).standard_normal(n))
    f = np.fft.rfftfreq(n, 1 / RATE)
    spectrum *= np.exp(-((np.log2(np.maximum(f, 1)) - np.log2(np.sqrt(low * high))) / np.log2(high / low)) ** 2 * 4)
    x = np.linspace(0, 1, n)
    wave = np.fft.irfft(spectrum, n)
    return wave / np.abs(wave).max() * np.where(x < peak, x / peak, (1 - x) / (1 - peak)) ** 2


def pad(freq, seconds, attack, seed):
    """A soft string-like note: detuned voices with gentle harmonics."""
    t = np.arange(int(RATE * seconds)) / RATE
    rng = np.random.default_rng(seed)
    wave = np.zeros_like(t)
    for cents in (-7, -2, 3, 8):
        f = freq * 2 ** (cents / 1200)
        for k in range(1, 6):
            wave += np.sin(2 * np.pi * f * k * t + rng.uniform(0, 6.28)) / k ** 2.2
    swell = np.sin(np.minimum(t / attack, 1) * np.pi / 2) ** 2
    fade = np.cos(np.clip((t - attack) / (seconds - attack), 0, 1) * np.pi / 2) ** 2
    return wave / 4 * swell * fade


def room(track, seconds, wet, seed=5):
    """A small bright hall."""
    n = int(RATE * seconds)
    t = np.arange(n) / RATE
    tail = np.random.default_rng(seed).standard_normal((n, 2)) * np.exp(-t * 6.9 / seconds)[:, None]
    tail = (tail + np.roll(tail, 1, 0) + np.roll(tail, 2, 0)) / 3
    size = len(track) + n
    echo = np.fft.irfft(np.fft.rfft(track, size, axis=0) * np.fft.rfft(tail, size, axis=0), size, axis=0)[:len(track)]
    return track + echo * wet / np.sqrt((tail ** 2).sum(0)).max()


def move():
    s = silence(0.12)
    place(s, glass(1318.5, 0.11, 60, 0.2), gain=0.8)
    place(s, air(0.03, 2500, 7000, 0.15, 1), gain=0.12)
    return s


def category():
    s = silence(0.2)
    place(s, air(0.16, 900, 4200, 0.3, 2), gain=0.35, pan=-0.2)
    place(s, glass(880, 0.18, 34, 0.25), at=0.012, gain=0.75, pan=0.15)
    return s


def select():
    s = silence(0.55)
    place(s, glass(987.8, 0.5, 13), gain=0.6, pan=-0.2)
    place(s, glass(1480, 0.45, 11), at=0.055, gain=0.65, pan=0.2)
    return room(s, 0.35, 0.18)


def open_():
    s = silence(0.6)
    place(s, air(0.45, 500, 3500, 0.55, 3), gain=0.4)
    for i, f in enumerate((587.3, 880, 1318.5)):
        place(s, glass(f, 0.4, 13, 0.2), at=0.05 + 0.05 * i, gain=0.4, pan=(i - 1) * 0.4)
    return room(s, 0.4, 0.22)


def back():
    s = silence(0.4)
    place(s, glass(880, 0.35, 19, 0.2), gain=0.6, pan=0.15)
    place(s, glass(587.3, 0.33, 17, 0.2), at=0.05, gain=0.65, pan=-0.15)
    return room(s, 0.3, 0.14)


def error():
    s = silence(0.55)
    for at in (0.0, 0.16):
        place(s, glass(233.1, 0.36, 13, 0.3), at=at, gain=0.6, pan=-0.1)
        place(s, glass(311.1, 0.36, 14, 0.2), at=at, gain=0.4, pan=0.1)
    return room(s, 0.25, 0.1)


def notification():
    s = silence(1.1)
    place(s, glass(1174.7, 0.9, 6.5, 0.25), gain=0.5, pan=-0.25)
    place(s, glass(1760, 0.9, 6, 0.2), at=0.11, gain=0.5, pan=0.25)
    return room(s, 0.8, 0.25)


def trophy():
    s = silence(2.1)
    for i, f in enumerate((698.5, 1046.5, 932.3, 1396.9)):
        place(s, glass(f, 1.7, 4.2 if i == 3 else 8), at=0.1 * i, gain=0.45, pan=(-0.4, 0.3, -0.1, 0.2)[i])
    place(s, pad(349.2, 1.7, 0.35, 7), at=0.1, gain=0.18)
    place(s, air(0.9, 4000, 11000, 0.3, 8), at=0.28, gain=0.05)
    return room(s, 1.1, 0.3)


def startup():
    s = silence(5.0)
    place(s, air(2.4, 250, 2600, 0.7, 11), gain=0.2)
    for i, (f, at) in enumerate(((73.4, 0), (146.8, 0), (220, 0.25), (329.6, 0.5), (370, 0.8), (554.4, 1.1))):   # D major 9, opening out
        place(s, pad(f, 4.7 - at, 1.5, 20 + i), at=at, gain=0.34 - 0.03 * i, pan=(0, 0, -0.5, 0.5, -0.3, 0.3)[i])
    for i, f in enumerate((1108.7, 1318.5, 1760, 2217.5)):
        place(s, glass(f, 2.2, 3, 0.15), at=1.55 + 0.13 * i, gain=0.13, pan=(-0.6, 0.5, -0.2, 0.3)[i])
    s = room(s, 1.8, 0.35)
    s *= np.minimum(1, (len(s) - np.arange(len(s))) / (0.9 * RATE))[:, None] ** 1.5
    return s


# name -> (how it is made, peak level): ticks you hear all the time are much quieter than the ones that must be noticed
SOUNDS = {"move": (move, 0.16), "category": (category, 0.22), "select": (select, 0.32), "open": (open_, 0.28), "back": (back, 0.26),
          "error": (error, 0.4), "notification": (notification, 0.4), "trophy": (trophy, 0.5), "startup": (startup, 0.55)}


def main():
    stereo = OUT / "stereo"
    stereo.mkdir(parents=True, exist_ok=True)
    for old in stereo.iterdir():
        old.unlink()
    (OUT / "index.theme").write_text(INDEX)
    for name, (make, peak) in SOUNDS.items():
        s = make()
        s *= np.minimum(1, (len(s) - np.arange(len(s))) / (0.01 * RATE))[:, None]          # never end on a click
        pcm = (s / np.abs(s).max() * peak * 32767).astype("<i2").tobytes()
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "s16le", "-ar", str(RATE), "-ac", "2", "-i", "-", "-c:a", "libvorbis",
                        "-q:a", "5", "-map_metadata", "-1", "-fflags", "+bitexact", "-flags:a", "+bitexact", str(stereo / f"richy-{name}.oga")],
                       input=pcm, check=True)
        for event in ALIASES.get(name, ()):
            (stereo / f"{event}.oga").symlink_to(f"richy-{name}.oga")
    for event in SILENT:
        (stereo / f"{event}.disabled").touch()


if __name__ == "__main__":
    main()
