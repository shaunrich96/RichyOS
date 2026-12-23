#!/usr/bin/env python3
"""
RichyOS Spotlight Search - Search overlay for apps, games, ROMs, files, calculator.
Activated by Meta+Space or controller Menu/Options button.
"""
import os
import sys
import json
import subprocess
import re
from pathlib import Path
from typing import List, Dict, Any, Optional
from dataclasses import dataclass

try:
    from PySide6.QtWidgets import (QApplication, QWidget, QVBoxLayout, QHBoxLayout,
                                    QLineEdit, QListWidget, QListWidgetItem, QLabel,
                                    QFrame, QGraphicsDropShadowEffect)
    from PySide6.QtCore import Qt, QTimer, QRect, QPoint, Signal, QEvent, QSize
    from PySide6.QtGui import QFont, QIcon, QPixmap, QColor, QPainter, QBrush
except ImportError:
    print("PySide6 not available. Install with: pip install PySide6")
    sys.exit(1)

# Theme colors
BG_COLOR = "#0a0a0f"
PANEL_COLOR = "#11111a"
ACCENT = "#00d2ff"
ACCENT_DIM = "#005a8a"
TEXT = "#e8eef7"
DIM_TEXT = "#8a93a0"
BORDER = "#222a38"
HOVER = "#1a2030"
SELECTED = "#00d2ff"

@dataclass
class SearchResult:
    id: str
    title: str
    subtitle: str
    category: str
    icon: str
    action: str  # 'launch_app', 'launch_game', 'open_file', 'calc', 'web'
    payload: Any

class SearchEngine:
    def __init__(self):
        self.apps = []
        self.games = []
        self.recent_files = []
        self._load_apps()
        self._load_games()

    def _load_apps(self):
        """Scan .desktop files for installed applications."""
        desktop_dirs = [
            "/usr/share/applications",
            "/usr/local/share/applications",
            os.path.expanduser("~/.local/share/applications"),
        ]
        seen = set()
        for d in desktop_dirs:
            if not os.path.isdir(d):
                continue
            for f in os.listdir(d):
                if not f.endswith(".desktop"):
                    continue
                path = os.path.join(d, f)
                try:
                    with open(path) as fp:
                        content = fp.read()
                    if "NoDisplay=true" in content or "Hidden=true" in content:
                        continue
                    name = self._extract(content, "Name=")
                    exec_cmd = self._extract(content, "Exec=")
                    icon = self._extract(content, "Icon=")
                    categories = self._extract(content, "Categories=")
                    if name and exec_cmd and name not in seen:
                        seen.add(name)
                        self.apps.append({
                            "name": name,
                            "exec": exec_cmd.split("%")[0].strip(),
                            "icon": icon or "application-x-executable",
                            "categories": categories or "",
                        })
                except Exception:
                    pass

    def _extract(self, content: str, key: str) -> str:
        for line in content.split("\n"):
            if line.startswith(key):
                return line[len(key):].strip()
        return ""

    def _load_games(self):
        """Scan ~/Games for ROMs."""
        games_dir = Path.home() / "Games"
        if not games_dir.exists():
            return
        ext_map = {
            ".nes": "NES", ".sfc": "SNES", ".smc": "SNES", ".gen": "Genesis",
            ".md": "Genesis", ".n64": "N64", ".v64": "N64", ".z64": "N64",
            ".gba": "GBA", ".gb": "GB", ".gbc": "GBC",
            ".iso": "PS2/Wii/GC/Xbox", ".bin": "PS1/PS2", ".cue": "PS1/PS2",
            ".wbfs": "Wii", ".wbf1": "Wii", ".gcm": "GameCube", ".dol": "Wii/GC",
            ".nds": "NDS", ".cso": "PSP", ".vpk": "Vita", ".xbe": "Xbox",
        }
        for ext, system in ext_map.items():
            for rom in games_dir.rglob(f"*{ext}"):
                self.games.append({
                    "name": rom.stem,
                    "path": str(rom),
                    "system": system,
                    "ext": ext,
                })

    def search(self, query: str, limit: int = 20) -> List[SearchResult]:
        if not query:
            return self._recent_results(limit)
        q = query.lower()
        results = []

        # Apps
        for app in self.apps:
            if q in app["name"].lower():
                results.append(SearchResult(
                    id=f"app:{app['name']}",
                    title=app["name"],
                    subtitle="Application",
                    category="app",
                    icon=app["icon"],
                    action="launch_app",
                    payload=app["exec"],
                ))

        # Games/ROMs
        for game in self.games:
            if q in game["name"].lower():
                results.append(SearchResult(
                    id=f"game:{game['path']}",
                    title=game["name"],
                    subtitle=f"{game['system']} ROM",
                    category="game",
                    icon="🎮",
                    action="launch_game",
                    payload=game["path"],
                ))

        # Calculator
        calc_result = self._try_calc(query)
        if calc_result:
            results.insert(0, calc_result)

        # Web search fallback
        if len(results) < limit:
            results.append(SearchResult(
                id=f"web:{query}",
                title=f"Search web for '{query}'",
                subtitle="Web search",
                category="web",
                icon="🌐",
                action="web_search",
                payload=query,
            ))

        return results[:limit]

    def _try_calc(self, query: str) -> Optional[SearchResult]:
        try:
            result = eval(query, {"__builtins__": {}}, {})
            return SearchResult(
                id=f"calc:{query}",
                title=f"{query} = {result}",
                subtitle="Calculator",
                category="calc",
                icon="🧮",
                action="calc",
                payload=str(result),
            )
        except Exception:
            return None

    def _recent_results(self, limit: int) -> List[SearchResult]:
        # Return recently used apps/games (stub)
        results = []
        for app in self.apps[:5]:
            results.append(SearchResult(
                id=f"app:{app['name']}",
                title=app["name"],
                subtitle="Application",
                category="app",
                icon=app["icon"],
                action="launch_app",
                payload=app["exec"],
            ))
        for game in self.games[:5]:
            results.append(SearchResult(
                id=f"game:{game['path']}",
                title=game["name"],
                subtitle=f"{game['system']} ROM",
                category="game",
                icon="🎮",
                action="launch_game",
                payload=game["path"],
            ))
        return results[:limit]

class ResultItem(QListWidgetItem):
    def __init__(self, result: SearchResult):
        super().__init__()
        self.result = result
        self.setText(f"{result.icon}  {result.title}")
        self.setToolTip(f"{result.subtitle}\n{result.payload}")

class SearchOverlay(QWidget):
    def __init__(self, engine: SearchEngine):
        super().__init__()
        self.engine = engine
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.resize(720, 520)
        self._setup_ui()
        self._center_on_screen()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        # Main frame
        self.frame = QFrame()
        self.frame.setStyleSheet(f"""
            QFrame {{
                background-color: {PANEL_COLOR};
                border: 1px solid {BORDER};
                border-radius: 16px;
            }}
        """)
        shadow = QGraphicsDropShadowEffect()
        shadow.setBlurRadius(32)
        shadow.setColor(QColor(0, 0, 0, 180))
        shadow.setOffset(0, 8)
        self.frame.setGraphicsEffect(shadow)

        frame_layout = QVBoxLayout(self.frame)
        frame_layout.setContentsMargins(20, 20, 20, 20)
        frame_layout.setSpacing(16)

        # Search input
        self.input = QLineEdit()
        self.input.setPlaceholderText("Search apps, games, files, calculate…")
        self.input.setStyleSheet(f"""
            QLineEdit {{
                background-color: {BG_COLOR};
                border: 1px solid {BORDER};
                border-radius: 10px;
                padding: 14px 18px;
                color: {TEXT};
                font: 15pt 'JetBrains Mono', 'Fira Code', monospace;
                selection-background-color: {ACCENT};
                selection-color: {BG_COLOR};
            }}
            QLineEdit:focus {{
                border: 1px solid {ACCENT};
            }}
        """)
        self.input.textChanged.connect(self._on_text_changed)
        self.input.returnPressed.connect(self._activate_selected)
        self.input.installEventFilter(self)
        frame_layout.addWidget(self.input)

        # Results list
        self.list = QListWidget()
        self.list.setStyleSheet(f"""
            QListWidget {{
                background-color: transparent;
                border: none;
                outline: none;
                color: {TEXT};
                font: 13pt 'JetBrains Mono', 'Fira Code', monospace;
            }}
            QListWidget::item {{
                padding: 12px 16px;
                border-radius: 8px;
                margin: 2px 0;
            }}
            QListWidget::item:selected {{
                background-color: {SELECTED};
                color: {BG_COLOR};
            }}
            QListWidget::item:hover {{
                background-color: {HOVER};
            }}
        """)
        self.list.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.itemActivated.connect(self._activate_item)
        frame_layout.addWidget(self.list)

        layout.addWidget(self.frame)

    def _center_on_screen(self):
        screen = QApplication.primaryScreen().geometry()
        self.move((screen.width() - self.width()) // 2, (screen.height() - self.height()) // 2)

    def _on_text_changed(self, text: str):
        self.list.clear()
        results = self.engine.search(text)
        for r in results:
            item = ResultItem(r)
            self.list.addItem(item)
        if self.list.count() > 0:
            self.list.setCurrentRow(0)

    def _activate_selected(self):
        item = self.list.currentItem()
        if item:
            self._activate_item(item)

    def _activate_item(self, item: ResultItem):
        r = item.result
        if r.action == "launch_app":
            subprocess.Popen(r.payload, shell=True)
        elif r.action == "launch_game":
            subprocess.Popen(["richyos-emulator", r.payload])
        elif r.action == "web_search":
            subprocess.Popen(["xdg-open", f"https://duckduckgo.com/?q={r.payload}"])
        elif r.action == "calc":
            # Copy to clipboard
            QApplication.clipboard().setText(r.payload)
        self.hide()

    def eventFilter(self, obj, event):
        if obj == self.input and event.type() == QEvent.KeyPress:
            if event.key() == Qt.Key_Escape:
                self.hide()
                return True
            if event.key() in (Qt.Key_Down, Qt.Key_Up):
                self.list.setFocus()
                return False
        if obj == self.list and event.type() == QEvent.KeyPress:
            if event.key() == Qt.Key_Escape:
                self.hide()
                return True
        return super().eventFilter(obj, event)

    def showEvent(self, event):
        super().showEvent(event)
        self.input.setFocus()
        self.input.selectAll()

def main():
    app = QApplication(sys.argv)
    app.setFont(QFont("JetBrains Mono", 10))
    engine = SearchEngine()
    overlay = SearchOverlay(engine)
    overlay.show()
    sys.exit(app.exec())

if __name__ == "__main__":
    main()