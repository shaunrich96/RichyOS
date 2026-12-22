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
os.environ.setdefault("RICHY_NO_DIALOG", "1")


@pytest.fixture(scope="session")
def rcheevos_lib(tmp_path_factory):
    """The vendored RetroAchievements runtime, built with the same script the package uses."""
    out = tmp_path_factory.mktemp("rcheevos") / "librcheevos.so"
    script = Path(__file__).parent.parent / "third_party" / "build-rcheevos.sh"
    subprocess.run(["bash", str(script), str(out)], check=True)
    return str(out)
