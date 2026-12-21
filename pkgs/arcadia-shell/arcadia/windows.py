"""Running windows for the XMB 'Running' category (KDE Wayland, via kdotool).

UNTESTED against a real kdotool: the command syntax is taken from its documentation.
Any failure simply yields an empty list.
"""
import shutil
import subprocess

_HIDDEN_CLASSES = {"plasmashell", "arcadia-xmb", "krunner", "ksmserver-logout-greeter"}


def _run(*args):
    return subprocess.run(["kdotool", *args], capture_output=True, text=True, timeout=3).stdout.strip()


def running_items() -> list:
    if not shutil.which("kdotool"):
        return []
    try:
        ids = [w for w in _run("search", "--name", ".").splitlines() if w.strip()]
        items = []
        for wid in ids:
            cls, name = _run("getwindowclassname", wid), _run("getwindowname", wid)
            if name and cls.lower() not in _HIDDEN_CLASSES:
                items.append({"id": f"win:{wid}", "title": name, "subtitle": cls, "icon": cls.lower(),
                              "argv": ["kdotool", "windowactivate", wid]})
        return sorted(items, key=lambda i: i["title"].lower())
    except (OSError, subprocess.SubprocessError):
        return []
