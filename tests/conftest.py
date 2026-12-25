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


@pytest.fixture(autouse=True)
def quiet_and_own_settings(tmp_path_factory, monkeypatch):
    """No test plays a sound out loud or looks at the sound settings of whoever runs it."""
    from richy import sounds
    monkeypatch.setattr(sounds.Player, "play", lambda self, name: None)
    monkeypatch.setattr(sounds, "at_login", lambda: None)
    home = tmp_path_factory.mktemp("sound-settings")
    monkeypatch.setattr(sounds, "_xdg", lambda var, default: home / default)


@pytest.fixture(scope="session")
def rcheevos_lib(tmp_path_factory):
    """The vendored RetroAchievements runtime, built with the same script the package uses."""
    out = tmp_path_factory.mktemp("rcheevos") / "librcheevos.so"
    script = Path(__file__).parent.parent / "third_party" / "build-rcheevos.sh"
    subprocess.run(["bash", str(script), str(out)], check=True)
    return str(out)
