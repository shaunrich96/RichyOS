"""Lets rcheevos identify .chd disc images (its own disc reader only knows .cue, .gdi and plain images).

A CHD is compressed, so the few sectors rcheevos asks for are unpacked with `chdman` (package mame-tools), a piece at a
time: the whole disc is never extracted. Without chdman, or with a damaged file, the game simply is not recognised.
"""
from __future__ import annotations

import ctypes as C
import re
import subprocess
import tempfile
from pathlib import Path

SECTOR, FRAME = 2048, 2448                 # user data per sector; a CD frame in a CHD is 2352 bytes plus 96 of subcode
CHUNK_FRAMES = 256                         # read ahead about half a megabyte, so a game needs only a handful of calls
# where the 2048 bytes of user data start inside the frame, by chdman's name for the track type
_DATA_OFFSET = {"MODE1": 0, "MODE1_RAW": 16, "MODE2_FORM1": 0, "MODE2_RAW": 24}
_FIRST_DATA = 0xFFFFFFFF                  # rcheevos' "first data track"


class ChdTrack:
    """The first track of a CD image in a CHD file: the data track of every PlayStation disc."""

    def __init__(self, path, run=subprocess.run):
        self.path, self._run, self._chunks = str(path), run, {}
        info = run(["chdman", "info", "-i", self.path], capture_output=True, text=True, timeout=20)
        m = re.search(r"TRACK:1 TYPE:(\S+).*?FRAMES:(\d+)", info.stdout)
        if info.returncode != 0 or not m or m.group(1) not in _DATA_OFFSET:
            raise ValueError(f"no readable data track in {self.path}")
        self.offset, self.frames = _DATA_OFFSET[m.group(1)], int(m.group(2))

    def _chunk(self, n: int) -> bytes:
        if n not in self._chunks:
            start = n * CHUNK_FRAMES
            count = min(CHUNK_FRAMES, self.frames - start)
            with tempfile.TemporaryDirectory(prefix="richy-chd-") as d:
                out = Path(d) / "part"
                self._run(["chdman", "extractraw", "-i", self.path, "-o", str(out), "-isb", str(start * FRAME),
                           "-ib", str(count * FRAME)], capture_output=True, timeout=30, check=True)
                self._chunks[n] = out.read_bytes()
        return self._chunks[n]

    def read(self, sector: int, size: int) -> bytes:
        out = bytearray()
        while len(out) < size and sector < self.frames:
            n, frame = divmod(sector, CHUNK_FRAMES)
            at = frame * FRAME + self.offset
            out += self._chunk(n)[at:at + SECTOR]
            sector += 1
        return bytes(out[:size])


_OPEN = C.CFUNCTYPE(C.c_void_p, C.c_char_p, C.c_uint32)
_READ = C.CFUNCTYPE(C.c_size_t, C.c_void_p, C.c_uint32, C.c_void_p, C.c_size_t)
_CLOSE = C.CFUNCTYPE(None, C.c_void_p)
_FIRST = C.CFUNCTYPE(C.c_uint32, C.c_void_p)
_OPEN_IT = C.CFUNCTYPE(C.c_void_p, C.c_char_p, C.c_uint32, C.c_void_p)


class _CdReader(C.Structure):
    _fields_ = [("open_track", _OPEN), ("read_sector", _READ), ("close_track", _CLOSE), ("first_track_sector", _FIRST),
                ("open_track_iterator", _OPEN_IT)]


class _HashCallbacks(C.Structure):          # rc_hash_callbacks_t; what stays NULL keeps rcheevos' own behaviour
    _fields_ = [("messages", C.c_void_p * 2), ("filereader", C.c_void_p * 5), ("cdreader", _CdReader),
                ("encryption", C.c_void_p * 2)]


def install(lib, client):
    """Give the client a disc reader that also opens .chd. Returns what must stay referenced as long as the client lives."""
    default, tracks = _CdReader(), {}
    lib.rc_hash_get_default_cdreader.argtypes = [C.POINTER(_CdReader)]
    lib.rc_hash_get_default_cdreader.restype = None
    lib.rc_hash_get_default_cdreader(C.byref(default))
    buffers = {}                            # a handle must be an address no other reader can hand out: use our own memory

    def open_track(path, track, iterator):
        if not path.lower().endswith(b".chd"):
            return default.open_track_iterator(path, track, iterator)
        if track not in (1, _FIRST_DATA):
            return None
        try:
            opened = ChdTrack(path.decode("utf-8", "surrogateescape"))
        except (OSError, ValueError, subprocess.SubprocessError):
            return None
        mark = C.create_string_buffer(1)
        handle = C.addressof(mark)
        buffers[handle], tracks[handle] = mark, opened
        return handle

    def read_sector(handle, sector, buf, size):
        if handle not in tracks:
            return default.read_sector(handle, sector, buf, size)
        try:
            data = tracks[handle].read(sector, size)
        except (OSError, subprocess.SubprocessError):
            return 0
        C.memmove(buf, data, len(data))
        return len(data)

    def close_track(handle):
        if handle in tracks:
            del tracks[handle], buffers[handle]
        else:
            default.close_track(handle)

    def first_sector(handle):
        return 0 if handle in tracks else default.first_track_sector(handle)

    callbacks = _HashCallbacks()
    callbacks.cdreader = _CdReader(_OPEN(lambda path, track: open_track(path, track, None)), _READ(read_sector),
                                   _CLOSE(close_track), _FIRST(first_sector), _OPEN_IT(open_track))
    lib.rc_client_set_hash_callbacks.argtypes = [C.c_void_p, C.POINTER(_HashCallbacks)]
    lib.rc_client_set_hash_callbacks.restype = None
    lib.rc_client_set_hash_callbacks(client, C.byref(callbacks))
    return callbacks
