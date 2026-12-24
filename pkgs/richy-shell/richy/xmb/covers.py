"""Has cover art looked up for ROMs that have none, in the background, so the Retro list fills up by itself."""
from __future__ import annotations

import subprocess
import time

COMMAND = ("nice", "-n", "15", "richy-metadata", "auto")
AGAIN_AFTER = 3600.0          # seconds before the same games are asked about again (there may have been no connection)


class CoverFinder:
    def __init__(self, popen=subprocess.Popen, clock=time.monotonic):
        self._popen, self._clock = popen, clock
        self._proc, self._asked, self._asked_at = None, frozenset(), 0.0

    def check(self, categories) -> bool:
        """Start a lookup when the Retro list has ROMs without a cover that were not just asked about. True if one started."""
        if self._proc is not None and self._proc.poll() is None:
            return False
        bare = frozenset(i["id"] for c in categories if c["id"] == "retro" for i in c["items"]
                         if i["id"].startswith("rom:") and not i["icon"])
        if not bare or (bare <= self._asked and self._clock() - self._asked_at < AGAIN_AFTER):
            return False
        self._asked, self._asked_at = bare, self._clock()
        try:
            self._proc = self._popen(list(COMMAND), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:                                    # richy-metadata is not installed
            self._proc = None
            return False
        return True
