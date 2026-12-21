import os
import stat
from arcadia.windows import running_items


def fake_kdotool(tmp_path, monkeypatch):
    script = tmp_path / "kdotool"
    script.write_text("""#!/bin/bash
case "$1" in
  search) printf '{a1}\\n{b2}\\n{c3}\\n' ;;
  getwindowname) case "$2" in '{a1}') echo "Terminal";; '{b2}') echo "Hades";; *) echo "Desktop";; esac ;;
  getwindowclassname) case "$2" in '{a1}') echo "konsole";; '{b2}') echo "steam_app_1145360";; *) echo "plasmashell";; esac ;;
esac
""")
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")


def test_running_items_lists_app_windows_and_hides_shell(tmp_path, monkeypatch):
    fake_kdotool(tmp_path, monkeypatch)
    items = running_items()
    assert [i["title"] for i in items] == ["Hades", "Terminal"]
    assert items[0]["argv"] == ["kdotool", "windowactivate", "{b2}"]


def test_running_items_empty_without_kdotool(monkeypatch):
    monkeypatch.setenv("PATH", "/nonexistent")
    assert running_items() == []
