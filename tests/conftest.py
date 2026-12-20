import os
import subprocess
from pathlib import Path
import pytest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")


@pytest.fixture(scope="session")
def fakecore(tmp_path_factory):
    out = tmp_path_factory.mktemp("core") / "fake_libretro.so"
    src = Path(__file__).parent / "fakecore" / "fakecore.c"
    subprocess.run(["gcc", "-shared", "-fPIC", "-O1", "-o", str(out), str(src), "-lm"], check=True)
    return str(out)
os.environ.setdefault("ARCADIA_NO_DIALOG", "1")
