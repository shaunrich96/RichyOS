#!/usr/bin/env python3
"""
richy-metadata UI — Qt-based GUI for managing game metadata.
Features: game grid, metadata editor, artwork picker, alternative artwork selection.
"""
import os
import sys
import asyncio
import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Optional, List, Dict

try:
    from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
                                    QGridLayout, QLabel, QPushButton, QLineEdit, QListWidget,
                                    QListWidgetItem, QScrollArea, QFrame, QSplitter, QComboBox,
                                    QTextEdit, QProgressBar, QMessageBox, QFileDialog, QMenu,
                                    QDialog, QDialogButtonBox, QTabWidget, QGroupBox, QFormLayout,
                                    QSpinBox, QDoubleSpinBox, QCheckBox, QTabBar)
    from PySide6.QtCore import Qt, QThread, Signal, QTimer, QSize, QRect, QUrl, QMimeData
    from PySide6.QtGui import QPixmap, QIcon, QFont, QColor, QPalette, QDragEnterEvent, QDropEvent, QDesktopServices
    from PySide6.QtNetwork import QNetworkAccessManager, QNetworkRequest, QNetworkReply
except ImportError:
    print("PySide6 not available. Install with: pip install PySide6")
    sys.exit(1)

# Import our metadata module
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))
from metadata import (MetadataManager, ROMScanner, ROMInfo, GameMetadata, 
                       MetadataCache, ArtworkDownloader)

# ============================================================
# Theme
# ============================================================

DARK_STYLE = """
QWidget {
    background-color: #0a0a0f;
    color: #e8eef7;
    font-family: 'JetBrains Mono', 'Fira Code', monospace;
    font-size: 13px;
}
QMainWindow {
    background-color: #0a0a0f;
}
QScrollArea {
    background-color: #0a0a0f;
    border: none;
}
QFrame {
    background-color: #11111a;
    border: 1px solid #222a38;
    border-radius: 6px;
}
QLabel {
    color: #e8eef7;
}
QPushButton {
    background-color: #11111a;
    border: 1px solid #222a38;
    border-radius: 6px;
    padding: 8px 16px;
    color: #e8eef7;
}
QPushButton:hover {
    background-color: #1a2030;
    border: 1px solid #00d2ff;
    color: #00d2ff;
}
QPushButton:pressed {
    background-color: #00d2ff;
    color: #0a0a0f;
}
QPushButton#primary {
    background-color: #00d2ff;
    color: #0a0a0f;
    font-weight: bold;
}
QPushButton#primary:hover {
    background-color: #00a8c8;
}
QLineEdit, QTextEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    background-color: #11111a;
    border: 1px solid #222a38;
    border-radius: 6px;
    padding: 6px;
    color: #e8eef7;
}
QLineEdit:focus, QTextEdit:focus, QComboBox:focus {
    border: 1px solid #00d2ff;
}
QListWidget {
    background-color: #11111a;
    border: 1px solid #222a38;
    border-radius: 6px;
    color: #e8eef7;
}
QListWidget::item {
    padding: 8px;
    border-bottom: 1px solid #222a38;
}
QListWidget::item:selected {
    background-color: #00d2ff;
    color: #0a0a0f;
}
QListWidget::item:hover {
    background-color: #1a2030;
}
QScrollBar:vertical {
    background-color: #0a0a0f;
    width: 12px;
    border: none;
}
QScrollBar::handle:vertical {
    background-color: #222a38;
    border-radius: 6px;
    min-height: 40px;
}
QScrollBar::handle:vertical:hover {
    background-color: #00d2ff;
}
QTabWidget::pane {
    border: 1px solid #222a38;
    border-radius: 6px;
    background-color: #11111a;
}
QTabBar::tab {
    background-color: #11111a;
    color: #8a93a0;
    padding: 8px 16px;
    border: 1px solid #222a38;
    border-bottom: none;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
}
QTabBar::tab:selected {
    background-color: #00d2ff;
    color: #0a0a0f;
    font-weight: bold;
}
QGroupBox {
    border: 1px solid #222a38;
    border-radius: 6px;
    margin-top: 12px;
    padding-top: 12px;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 6px;
    color: #00d2ff;
}
QProgressBar {
    background-color: #11111a;
    border: 1px solid #222a38;
    border-radius: 6px;
    text-align: center;
    color: #e8eef7;
}
QProgressBar::chunk {
    background-color: #00d2ff;
    border-radius: 6px;
}
"""

# ============================================================
# Worker Threads
# ============================================================

class ScanWorker(QThread):
    progress = Signal(int, int, str)  # current, total, current_file
    finished = Signal(list)  # List[ROMInfo]
    
    def __init__(self, roms_dir: str, system_filter: str = ""):
        super().__init__()
        self.roms_dir = roms_dir
        self.system_filter = system_filter
    
    def run(self):
        scanner = ROMScanner(self.roms_dir)
        roms = scanner.scan()
        
        if self.system_filter:
            roms = [r for r in roms if r.system == self.system_filter]
        
        self.finished.emit(roms)


class FetchWorker(QThread):
    progress = Signal(int, int, str)  # current, total, game_name
    game_fetched = Signal(str, object)  # rom_path, GameMetadata
    finished = Signal(dict)  # path -> GameMetadata
    
    def __init__(self, roms: List[ROMInfo], config: Dict, provider_filter: str = "", refresh: bool = False):
        super().__init__()
        self.roms = roms
        self.config = config
        self.provider_filter = provider_filter
        self.refresh = refresh        # look online even for saved games, and get the new pictures too
    
    def run(self):
        results = {}
        loop = asyncio.new_event_loop()
        try:
            asyncio.set_event_loop(loop)
            manager = MetadataManager(self.config)
            results = loop.run_until_complete(
                manager.fetch_all_metadata(self.roms, self.provider_filter, force=self.refresh)
            )
            if self.refresh:
                loop.run_until_complete(manager.download_artwork(list(results.items())))
        except Exception:
            logging.exception("Fetching metadata failed")       # the window must still be told the search is over
        finally:
            loop.close()
            self.finished.emit(results)


class ArtworkDownloadWorker(QThread):
    progress = Signal(int, int, str)
    finished = Signal()
    
    def __init__(self, metadata_dict: Dict[str, GameMetadata]):
        super().__init__()
        self.metadata_dict = metadata_dict
    
    def run(self):
        loop = asyncio.new_event_loop()
        try:
            asyncio.set_event_loop(loop)
            # the manager downloads each game's pictures and records where they landed, so the dock can show the covers
            manager = MetadataManager({})
            loop.run_until_complete(manager.download_artwork(list(self.metadata_dict.items())))
        except Exception:
            logging.exception("Downloading artwork failed")
        finally:
            loop.close()
            self.finished.emit()


class PictureWorker(QThread):
    """Gets the one picture the user chose; `ready` carries this worker, with the file in .path ("" if it failed)."""
    ready = Signal(object)
    _running = set()                  # keeps a worker alive until it is done, even if its dialog was closed meanwhile
    
    def __init__(self, metadata: GameMetadata, kind: str, art: Dict, rom_path: str = ""):
        super().__init__()
        self.metadata, self.kind, self.art, self.rom_path = metadata, kind, art, rom_path
        self.path = ""
        self.finished.connect(self._forget)
    
    def begin(self, on_ready):
        self.ready.connect(on_ready)
        self._running.add(self)
        self.start()
    
    def _forget(self):
        self._running.discard(self)
    
    def run(self):
        try:
            self.path = asyncio.run(ArtworkDownloader().download_picture(self.metadata, self.art, self.kind))
        except Exception:
            logging.exception("Downloading a picture failed")
        self.ready.emit(self)


def use_picture(metadata: GameMetadata, kind: str, url: str, path: str):
    """Make a downloaded picture the game's cover or background."""
    if kind == "cover":
        metadata.cover_url, metadata.local_cover = url, path
    elif kind == "background":
        metadata.local_background = path
        if not any(a.get("url") == url or a.get("local_path") == path for a in metadata.alternative_backgrounds):
            metadata.alternative_backgrounds.insert(0, {"url": url, "source": "Manual", "local_path": path})


# ============================================================
# Game Card Widget
# ============================================================

import urllib.request

class GameCard(QFrame):
    clicked = Signal(object)  # GameMetadata
    
    def __init__(self, metadata: GameMetadata, parent=None):
        super().__init__(parent)
        self.metadata = metadata
        self.setFixedSize(200, 280)
        self.setCursor(Qt.PointingHandCursor)
        self._setup_ui()
        self._load_cover_async()
    
    def _setup_ui(self):
        self.setStyleSheet("""
            GameCard {
                background-color: #11111a;
                border: 1px solid #222a38;
                border-radius: 8px;
            }
            GameCard:hover {
                border: 1px solid #00d2ff;
            }
        """)
        
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)
        
        # Cover image
        self.cover_label = QLabel()
        self.cover_label.setFixedSize(184, 220)
        self.cover_label.setAlignment(Qt.AlignCenter)
        self.cover_label.setStyleSheet("background-color: #0a0a0f; border-radius: 4px;")
        layout.addWidget(self.cover_label)
        
        # Name
        self.name_label = QLabel(self.metadata.name)
        self.name_label.setWordWrap(True)
        self.name_label.setAlignment(Qt.AlignCenter)
        self.name_label.setStyleSheet("font-weight: bold; font-size: 12px;")
        layout.addWidget(self.name_label)
        
        # Rating
        if self.metadata.rating > 0:
            rating_label = QLabel(f"★ {self.metadata.rating:.1f}/100")
            rating_label.setAlignment(Qt.AlignCenter)
            rating_label.setStyleSheet("color: #00d2ff; font-size: 11px;")
            layout.addWidget(rating_label)
    
    def _load_cover_async(self):
        """Load cover image in background thread."""
        self._cover_loader = CoverLoader(self.metadata)
        self._cover_loader.finished.connect(self._on_cover_loaded)
        self._cover_loader.start()
    
    def _on_cover_loaded(self, pixmap: QPixmap):
        if pixmap and not pixmap.isNull():
            self.cover_label.setPixmap(pixmap.scaled(184, 220, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        else:
            self.cover_label.setText("📦")
            self.cover_label.setStyleSheet("font-size: 48px; color: #8a93a0;")


class CoverLoader(QThread):
    """Background thread for loading cover images."""
    finished = Signal(QPixmap)
    
    def __init__(self, metadata: GameMetadata):
        super().__init__()
        self.metadata = metadata
    
    def run(self):
        pixmap = None
        
        # Try local cover first
        if self.metadata.local_cover and os.path.exists(self.metadata.local_cover):
            pixmap = QPixmap(self.metadata.local_cover)
        
        # Try downloading from URL if no local cover
        if (not pixmap or pixmap.isNull()) and self.metadata.cover_url:
            try:
                import urllib.request
                data = urllib.request.urlopen(self.metadata.cover_url, timeout=5).read()
                pixmap = QPixmap()
                pixmap.loadFromData(data)
            except Exception:
                pass
        
        self.finished.emit(pixmap if pixmap and not pixmap.isNull() else QPixmap())


# ============================================================
# Artwork Picker Dialog
# ============================================================
# Artwork Picker Dialog
# ============================================================

class ArtworkPickerDialog(QDialog):
    def __init__(self, metadata: GameMetadata, artwork_type: str, parent=None):
        super().__init__(parent)
        self.metadata = metadata
        self.artwork_type = artwork_type  # "cover", "background", "logo"
        self.selected = None               # the chosen entry: {"url", "source", maybe "local_path"}
        self.setWindowTitle(f"Select {artwork_type.capitalize()}")
        self.resize(800, 600)
        self._setup_ui()
    
    def _setup_ui(self):
        layout = QVBoxLayout(self)
        
        # Source selector
        source_layout = QHBoxLayout()
        source_layout.addWidget(QLabel("Source:"))
        self.source_combo = QComboBox()
        self.source_combo.addItems(["All", "IGDB", "TheGamesDB", "SteamGridDB", "MobyGames", "Local"])
        self.source_combo.currentTextChanged.connect(self._filter_artwork)
        source_layout.addWidget(self.source_combo)
        source_layout.addStretch()
        layout.addLayout(source_layout)
        
        # Artwork grid
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self.grid_widget = QWidget()
        self.grid_layout = QGridLayout(self.grid_widget)
        self.grid_layout.setSpacing(12)
        scroll.setWidget(self.grid_widget)
        layout.addWidget(scroll)
        
        # Buttons
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()
        self.select_btn = QPushButton("Select")
        self.select_btn.setObjectName("primary")
        self.select_btn.clicked.connect(self.accept)
        self.select_btn.setEnabled(False)
        btn_layout.addWidget(self.select_btn)
        
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        btn_layout.addWidget(cancel_btn)
        layout.addLayout(btn_layout)
        
        self._populate_artwork()
    
    def _get_artwork_list(self) -> List[Dict]:
        if self.artwork_type == "cover":
            return self.metadata.alternative_covers
        elif self.artwork_type == "background":
            return self.metadata.alternative_backgrounds
        elif self.artwork_type == "logo":
            return self.metadata.alternative_logos
        return []
    
    def _populate_artwork(self):
        # Clear grid
        for i in reversed(range(self.grid_layout.count())):
            self.grid_layout.itemAt(i).widget().deleteLater()
        
        artworks = self._get_artwork_list()
        source_filter = self.source_combo.currentText()
        
        filtered = []
        for art in artworks:
            if source_filter == "All" or art.get("source", "").lower() == source_filter.lower():
                filtered.append(art)
        
        # Add local if exists
        local_path = getattr(self.metadata, f"local_{self.artwork_type}", "")
        if local_path and os.path.exists(local_path):
            filtered.insert(0, {"url": local_path, "source": "Local", "local_path": local_path})
        
        for i, art in enumerate(filtered):
            card = ArtworkCard(art, self.artwork_type)
            card.clicked.connect(lambda u=art: self._on_artwork_selected(u))
            row, col = divmod(i, 4)
            self.grid_layout.addWidget(card, row, col)
    
    def _filter_artwork(self):
        self._populate_artwork()
    
    def _on_artwork_selected(self, artwork: Dict):
        self.selected = artwork
        self.select_btn.setEnabled(True)
    
    def get_selected(self) -> Optional[Dict]:
        return self.selected


class ArtworkCard(QFrame):
    clicked = Signal(dict)
    
    def __init__(self, artwork: Dict, art_type: str, parent=None):
        super().__init__(parent)
        self.artwork = artwork
        self.art_type = art_type
        self.setFixedSize(160, 160)
        self.setCursor(Qt.PointingHandCursor)
        self.setStyleSheet("""
            ArtworkCard {
                background-color: #11111a;
                border: 1px solid #222a38;
                border-radius: 6px;
            }
            ArtworkCard:hover {
                border: 1px solid #00d2ff;
            }
        """)
        self._setup_ui()
    
    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        
        self.image_label = QLabel()
        self.image_label.setFixedSize(152, 100)
        self.image_label.setAlignment(Qt.AlignCenter)
        self.image_label.setStyleSheet("background-color: #0a0a0f; border-radius: 4px;")
        layout.addWidget(self.image_label)
        
        # Source label
        source = self.artwork.get("source", "Unknown")
        dims = ""
        if self.artwork.get("width") and self.artwork.get("height"):
            dims = f" {self.artwork['width']}x{self.artwork['height']}"
        self.source_label = QLabel(f"{source}{dims}")
        self.source_label.setAlignment(Qt.AlignCenter)
        self.source_label.setStyleSheet("color: #8a93a0; font-size: 10px;")
        layout.addWidget(self.source_label)
        
        # Load image if local
        local = self.artwork.get("local_path")
        if local and os.path.exists(local):
            pixmap = QPixmap(local)
            if not pixmap.isNull():
                self.image_label.setPixmap(pixmap.scaled(152, 100, Qt.KeepAspectRatio, Qt.SmoothTransformation))
    
    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self.artwork)
        super().mousePressEvent(event)


# ============================================================
# Metadata Editor Dialog
# ============================================================

class MetadataEditorDialog(QDialog):
    def __init__(self, metadata: GameMetadata, parent=None):
        super().__init__(parent)
        self.metadata = metadata
        self._new_pictures = {}            # kind -> (url, file), applied by Save
        self.setWindowTitle(f"Edit Metadata: {metadata.name}")
        self.resize(700, 800)
        self._setup_ui()
    
    def _setup_ui(self):
        layout = QVBoxLayout(self)
        
        # Tabs
        tabs = QTabWidget()
        
        # Basic Info Tab
        basic_tab = QWidget()
        basic_layout = QFormLayout(basic_tab)
        
        self.name_edit = QLineEdit(self.metadata.name)
        basic_layout.addRow("Name:", self.name_edit)
        
        self.alt_names_edit = QTextEdit()
        self.alt_names_edit.setPlainText("\n".join(self.metadata.alternative_names))
        self.alt_names_edit.setMaximumHeight(80)
        basic_layout.addRow("Alternative Names:", self.alt_names_edit)
        
        self.desc_edit = QTextEdit()
        self.desc_edit.setPlainText(self.metadata.description)
        self.desc_edit.setMaximumHeight(120)
        basic_layout.addRow("Description:", self.desc_edit)
        
        self.release_edit = QLineEdit(self.metadata.release_date)
        basic_layout.addRow("Release Date:", self.release_edit)
        
        self.developers_edit = QLineEdit(", ".join(self.metadata.developers))
        basic_layout.addRow("Developers:", self.developers_edit)
        
        self.publishers_edit = QLineEdit(", ".join(self.metadata.publishers))
        basic_layout.addRow("Publishers:", self.publishers_edit)
        
        self.genres_edit = QLineEdit(", ".join(self.metadata.genres))
        basic_layout.addRow("Genres:", self.genres_edit)
        
        self.platforms_edit = QLineEdit(", ".join(self.metadata.platforms))
        basic_layout.addRow("Platforms:", self.platforms_edit)
        
        self.rating_spin = QDoubleSpinBox()
        self.rating_spin.setRange(0, 100)
        self.rating_spin.setValue(self.metadata.rating)
        self.rating_spin.setSuffix("/100")
        basic_layout.addRow("Rating:", self.rating_spin)
        
        tabs.addTab(basic_tab, "Basic Info")
        
        # Artwork Tab
        artwork_tab = QWidget()
        artwork_layout = QVBoxLayout(artwork_tab)
        
        # Cover
        cover_group = QGroupBox("Cover Art")
        cover_layout = QHBoxLayout(cover_group)
        
        self.cover_preview = QLabel()
        self.cover_preview.setFixedSize(150, 200)
        self.cover_preview.setAlignment(Qt.AlignCenter)
        self.cover_preview.setStyleSheet("background-color: #0a0a0f; border: 1px solid #222a38; border-radius: 4px;")
        cover_layout.addWidget(self.cover_preview)
        
        cover_btns = QVBoxLayout()
        self.cover_url_edit = QLineEdit()
        self.cover_url_edit.setPlaceholderText("Cover URL")
        cover_btns.addWidget(self.cover_url_edit)
        
        pick_cover_btn = QPushButton("Pick from Alternatives")
        pick_cover_btn.clicked.connect(lambda: self._pick_artwork("cover"))
        cover_btns.addWidget(pick_cover_btn)
        
        download_cover_btn = QPushButton("Download from URL")
        download_cover_btn.clicked.connect(self._download_cover)
        cover_btns.addWidget(download_cover_btn)
        
        cover_btns.addStretch()
        cover_layout.addLayout(cover_btns)
        artwork_layout.addWidget(cover_group)
        
        # Background
        bg_group = QGroupBox("Background")
        bg_layout = QHBoxLayout(bg_group)
        
        self.bg_preview = QLabel()
        self.bg_preview.setFixedSize(200, 120)
        self.bg_preview.setAlignment(Qt.AlignCenter)
        self.bg_preview.setStyleSheet("background-color: #0a0a0f; border: 1px solid #222a38; border-radius: 4px;")
        bg_layout.addWidget(self.bg_preview)
        
        bg_btns = QVBoxLayout()
        pick_bg_btn = QPushButton("Pick from Alternatives")
        pick_bg_btn.clicked.connect(lambda: self._pick_artwork("background"))
        bg_btns.addWidget(pick_bg_btn)
        bg_btns.addStretch()
        bg_layout.addLayout(bg_btns)
        artwork_layout.addWidget(bg_group)
        
        artwork_layout.addStretch()
        tabs.addTab(artwork_tab, "Artwork")
        
        # Screenshots Tab
        shots_tab = QWidget()
        shots_layout = QVBoxLayout(shots_tab)
        
        self.shots_list = QListWidget()
        self.shots_list.setSelectionMode(QListWidget.MultiSelection)
        for url in self.metadata.screenshot_urls:
            self.shots_list.addItem(url)
        shots_layout.addWidget(self.shots_list)
        
        shots_btns = QHBoxLayout()
        add_shot_btn = QPushButton("Add Screenshot URL")
        add_shot_btn.clicked.connect(self._add_screenshot)
        shots_btns.addWidget(add_shot_btn)
        
        remove_shot_btn = QPushButton("Remove Selected")
        remove_shot_btn.clicked.connect(self._remove_screenshot)
        shots_btns.addWidget(remove_shot_btn)
        shots_layout.addLayout(shots_btns)
        
        tabs.addTab(shots_tab, "Screenshots")
        
        layout.addWidget(tabs)
        
        # Buttons
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()
        
        self.save_btn = QPushButton("Save")
        self.save_btn.setObjectName("primary")
        self.save_btn.clicked.connect(self._save)
        btn_layout.addWidget(self.save_btn)
        
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        btn_layout.addWidget(cancel_btn)
        
        layout.addLayout(btn_layout)
        
        self._load_previews()
    
    def _load_previews(self):
        if self.metadata.local_cover and os.path.exists(self.metadata.local_cover):
            pixmap = QPixmap(self.metadata.local_cover)
            self.cover_preview.setPixmap(pixmap.scaled(150, 200, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        elif self.metadata.cover_url:
            self.cover_preview.setText("🌐 URL")
        
        if self.metadata.local_background and os.path.exists(self.metadata.local_background):
            pixmap = QPixmap(self.metadata.local_background)
            self.bg_preview.setPixmap(pixmap.scaled(200, 120, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        elif self.metadata.alternative_backgrounds:
            self.bg_preview.setText(f"🎨 {len(self.metadata.alternative_backgrounds)} alternatives")
    
    def _pick_artwork(self, art_type: str):
        dialog = ArtworkPickerDialog(self.metadata, art_type, self)
        if dialog.exec() == QDialog.Accepted:
            art = dialog.get_selected()
            if art:
                self._get_picture(art_type, art)
    
    def _download_cover(self):
        url = self.cover_url_edit.text().strip()
        if url:
            self._get_picture("cover", {"url": url, "source": "Manual"})
    
    def _get_picture(self, kind: str, art: Dict):
        self.save_btn.setEnabled(False)
        self._preview_of(kind).setText("Downloading...")
        PictureWorker(self.metadata, kind, art).begin(self._on_picture_ready)
    
    def _on_picture_ready(self, worker):
        self.save_btn.setEnabled(True)
        preview = self._preview_of(worker.kind)
        pixmap = QPixmap(worker.path) if worker.path else QPixmap()
        if pixmap.isNull():
            preview.setText("No picture there")
            return
        self._new_pictures[worker.kind] = (worker.art.get("url") or worker.path, worker.path)
        preview.setPixmap(pixmap.scaled(preview.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))
    
    def _preview_of(self, kind: str) -> QLabel:
        return self.cover_preview if kind == "cover" else self.bg_preview
    
    def _add_screenshot(self):
        url, ok = QFileDialog.getOpenFileName(self, "Add Screenshot URL", "", "Images (*.png *.jpg *.jpeg)")
        if ok and url:
            self.metadata.screenshot_urls.append(url)
            self.shots_list.addItem(url)
    
    def _remove_screenshot(self):
        for item in self.shots_list.selectedItems():
            self.metadata.screenshot_urls.remove(item.text())
            self.shots_list.takeItem(self.shots_list.row(item))
    
    def _save(self):
        self.metadata.name = self.name_edit.text()
        self.metadata.alternative_names = [n.strip() for n in self.alt_names_edit.toPlainText().split("\n") if n.strip()]
        self.metadata.description = self.desc_edit.toPlainText()
        self.metadata.release_date = self.release_edit.text()
        self.metadata.developers = [d.strip() for d in self.developers_edit.text().split(",") if d.strip()]
        self.metadata.publishers = [p.strip() for p in self.publishers_edit.text().split(",") if p.strip()]
        self.metadata.genres = [g.strip() for g in self.genres_edit.text().split(",") if g.strip()]
        self.metadata.platforms = [p.strip() for p in self.platforms_edit.text().split(",") if p.strip()]
        self.metadata.rating = self.rating_spin.value()
        for kind, (url, path) in self._new_pictures.items():
            use_picture(self.metadata, kind, url, path)
        self.metadata.updated_at = datetime.now().isoformat()
        
        # Save to cache
        cache = MetadataCache()
        cache.update(self.metadata.matched_rom_path, self.metadata)        # keeps the hash the cache already holds
        
        self.accept()


# ============================================================
# Main Window
# ============================================================

class MainWindow(QMainWindow):
    def __init__(self, config: Dict):
        super().__init__()
        self.config = config
        self.metadata_manager = MetadataManager(config)
        self.roms: List[ROMInfo] = []
        self.current_metadata: Dict[str, GameMetadata] = {}
        self._setup_ui()
        self._load_config()
    
    def _setup_ui(self):
        self.setWindowTitle("RichyOS Metadata Manager")
        self.resize(1400, 900)
        self.setStyleSheet(DARK_STYLE)
        
        # Central widget
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(8)
        
        # Toolbar
        toolbar = QHBoxLayout()
        
        self.scan_btn = QPushButton("Scan ROMs")
        self.scan_btn.setObjectName("primary")
        self.scan_btn.clicked.connect(self._scan_roms)
        toolbar.addWidget(self.scan_btn)
        
        self.fetch_btn = QPushButton("Fetch Metadata")
        self.fetch_btn.clicked.connect(self._fetch_metadata)
        self.fetch_btn.setEnabled(False)
        toolbar.addWidget(self.fetch_btn)
        
        self.download_art_btn = QPushButton("Download Artwork")
        self.download_art_btn.clicked.connect(self._download_artwork)
        self.download_art_btn.setEnabled(False)
        toolbar.addWidget(self.download_art_btn)
        
        toolbar.addStretch()
        
        self.system_filter = QComboBox()
        self.system_filter.addItem("All Systems")
        self.system_filter.addItems(sorted(ROMScanner.SYSTEM_EXTS.keys()))
        self.system_filter.currentTextChanged.connect(self._filter_roms)
        toolbar.addWidget(QLabel("System:"))
        toolbar.addWidget(self.system_filter)
        
        self.provider_filter = QComboBox()
        self.provider_filter.addItem("Auto (All)")
        self.provider_filter.addItems(["IGDB", "TheGamesDB", "SteamGridDB", "MobyGames"])
        toolbar.addWidget(QLabel("Provider:"))
        toolbar.addWidget(self.provider_filter)
        
        layout.addLayout(toolbar)
        
        # Progress bar
        self.progress_bar = QProgressBar()
        self.progress_bar.setVisible(False)
        layout.addWidget(self.progress_bar)
        
        # Main splitter
        splitter = QSplitter(Qt.Horizontal)
        
        # Left: ROM list
        left_widget = QWidget()
        left_layout = QVBoxLayout(left_widget)
        left_layout.setContentsMargins(0, 0, 0, 0)
        
        left_layout.addWidget(QLabel("ROM Library"))
        
        self.rom_list = QListWidget()
        self.rom_list.setSelectionMode(QListWidget.SingleSelection)
        self.rom_list.currentItemChanged.connect(self._on_rom_selected)
        left_layout.addWidget(self.rom_list)
        
        splitter.addWidget(left_widget)
        
        # Right: Metadata view
        right_widget = QWidget()
        right_layout = QVBoxLayout(right_widget)
        right_layout.setContentsMargins(0, 0, 0, 0)
        
        # Tabs for metadata/artwork
        self.detail_tabs = QTabWidget()
        
        # Metadata tab
        meta_tab = QWidget()
        meta_layout = QVBoxLayout(meta_tab)
        
        # Header with cover
        header_layout = QHBoxLayout()
        
        self.cover_preview = QLabel()
        self.cover_preview.setFixedSize(200, 280)
        self.cover_preview.setAlignment(Qt.AlignCenter)
        self.cover_preview.setStyleSheet("background-color: #0a0a0f; border: 1px solid #222a38; border-radius: 8px;")
        header_layout.addWidget(self.cover_preview)
        
        # Basic info
        info_layout = QVBoxLayout()
        
        self.game_title = QLabel("Select a game")
        self.game_title.setStyleSheet("font-size: 24px; font-weight: bold; color: #00d2ff;")
        info_layout.addWidget(self.game_title)
        
        self.game_subtitle = QLabel("")
        self.game_subtitle.setStyleSheet("color: #8a93a0; font-size: 14px;")
        info_layout.addWidget(self.game_subtitle)
        
        # Rating
        self.rating_label = QLabel("")
        self.rating_label.setStyleSheet("font-size: 16px; color: #00d2ff;")
        info_layout.addWidget(self.rating_label)
        
        # Description
        self.desc_label = QLabel("")
        self.desc_label.setWordWrap(True)
        self.desc_label.setStyleSheet("color: #e8eef7;")
        info_layout.addWidget(self.desc_label)
        
        info_layout.addStretch()
        
        # Action buttons
        btn_layout = QHBoxLayout()
        self.edit_btn = QPushButton("Edit Metadata")
        self.edit_btn.clicked.connect(self._edit_metadata)
        btn_layout.addWidget(self.edit_btn)
        
        self.artwork_btn = QPushButton("Manage Artwork")
        self.artwork_btn.clicked.connect(self._manage_artwork)
        btn_layout.addWidget(self.artwork_btn)
        
        self.refresh_btn = QPushButton("Refresh from Provider")
        self.refresh_btn.clicked.connect(self._refresh_metadata)
        btn_layout.addWidget(self.refresh_btn)
        
        info_layout.addLayout(btn_layout)
        
        header_layout.addLayout(info_layout, 1)
        meta_layout.addLayout(header_layout)
        
        # Details grid
        details_group = QGroupBox("Details")
        details_layout = QGridLayout(details_group)
        
        self.detail_labels = {}
        details = [
            ("Release Date", "release_date"),
            ("Developer(s)", "developers"),
            ("Publisher(s)", "publishers"),
            ("Genre(s)", "genres"),
            ("Platform(s)", "platforms"),
            ("Players", "players"),
            ("Source", "source"),
            ("Source ID", "source_id"),
            ("Confidence", "confidence"),
        ]
        
        for i, (label, key) in enumerate(details):
            lbl = QLabel(label + ":")
            lbl.setStyleSheet("color: #8a93a0;")
            val = QLabel("")
            val.setStyleSheet("color: #e8eef7;")
            val.setWordWrap(True)
            self.detail_labels[key] = val
            details_layout.addWidget(lbl, i, 0)
            details_layout.addWidget(val, i, 1)
        
        meta_layout.addWidget(details_group)
        
        self.detail_tabs.addTab(meta_tab, "Metadata")
        
        # Artwork tab
        art_tab = QWidget()
        art_layout = QVBoxLayout(art_tab)
        
        # Alternative covers
        cover_group = QGroupBox("Alternative Covers")
        cover_layout = QVBoxLayout(cover_group)
        
        self.covers_list = QListWidget()
        self.covers_list.setViewMode(QListWidget.IconMode)
        self.covers_list.setIconSize(QSize(120, 160))
        self.covers_list.setResizeMode(QListWidget.Adjust)
        self.covers_list.setMovement(QListWidget.Static)
        cover_layout.addWidget(self.covers_list)
        
        cover_btns = QHBoxLayout()
        add_cover_btn = QPushButton("Add Cover URL")
        add_cover_btn.clicked.connect(self._add_cover_url)
        cover_btns.addWidget(add_cover_btn)
        
        pick_cover_btn = QPushButton("Pick from Provider")
        pick_cover_btn.clicked.connect(lambda: self._pick_artwork("cover"))
        cover_btns.addWidget(pick_cover_btn)
        cover_layout.addLayout(cover_btns)
        
        art_layout.addWidget(cover_group)
        
        # Backgrounds
        bg_group = QGroupBox("Backgrounds")
        bg_layout = QVBoxLayout(bg_group)
        
        self.bg_list = QListWidget()
        self.bg_list.setViewMode(QListWidget.IconMode)
        self.bg_list.setIconSize(QSize(200, 120))
        bg_layout.addWidget(self.bg_list)
        
        bg_btns = QHBoxLayout()
        pick_bg_btn = QPushButton("Pick from Provider")
        pick_bg_btn.clicked.connect(lambda: self._pick_artwork("background"))
        bg_btns.addWidget(pick_bg_btn)
        bg_layout.addLayout(bg_btns)
        
        art_layout.addWidget(bg_group)
        
        art_layout.addStretch()
        self.detail_tabs.addTab(art_tab, "Artwork")
        
        right_layout.addWidget(self.detail_tabs)
        splitter.addWidget(right_widget)
        
        splitter.setSizes([350, 1050])
        layout.addWidget(splitter)
        
        # Status bar
        self.statusBar().showMessage("Ready")
    
    def _load_config(self):
        # Load saved window state, etc.
        pass
    
    def _scan_roms(self):
        self.scan_btn.setEnabled(False)
        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, 0)
        self.statusBar().showMessage("Scanning ROMs...")
        
        system = self.system_filter.currentText()
        if system == "All Systems":
            system = ""
        
        self.scan_worker = ScanWorker(self.config.get("roms_dir", "~/Games/ROMs"), system)
        self.scan_worker.finished.connect(self._on_scan_finished)
        self.scan_worker.start()
    
    def _on_scan_finished(self, roms: List[ROMInfo]):
        self.roms = roms
        self._filter_roms()
        self.scan_btn.setEnabled(True)
        self.fetch_btn.setEnabled(True)
        self.progress_bar.setVisible(False)
        self.statusBar().showMessage(f"Found {len(roms)} ROMs")
    
    def _filter_roms(self):
        self.rom_list.clear()
        system = self.system_filter.currentText()
        
        for rom in self.roms:
            if system != "All Systems" and rom.system != system:
                continue
            
            item = QListWidgetItem(f"[{rom.system.upper()}] {rom.name}")
            item.setData(Qt.UserRole, rom.path)
            self.rom_list.addItem(item)
    
    def _on_rom_selected(self, current, previous):
        if not current:
            return
        
        rom_path = current.data(Qt.UserRole)
        self._load_metadata(rom_path)
    
    def _load_metadata(self, rom_path: str):
        # Check current metadata
        if rom_path in self.current_metadata:
            meta = self.current_metadata[rom_path]
        else:
            meta = self.metadata_manager.get_cached(rom_path)
        
        if meta:
            self._display_metadata(meta)
        else:
            self._clear_display()
            self.game_title.setText("No metadata found")
            self.game_subtitle.setText("Click 'Fetch Metadata' to search online")
    
    def _display_metadata(self, meta: GameMetadata):
        self.current_metadata[meta.matched_rom_path] = meta
        
        self.game_title.setText(meta.name)
        
        subtitle_parts = []
        rom = next((r for r in self.roms if r.path == meta.matched_rom_path), None)
        if rom and rom.system:                                 # the details do not know their system; the ROM does
            subtitle_parts.append(rom.system.upper())
        if meta.release_date:
            subtitle_parts.append(meta.release_date[:4])
        if meta.genres:
            subtitle_parts.append(", ".join(meta.genres[:3]))
        self.game_subtitle.setText(" • ".join(subtitle_parts))
        
        if meta.rating > 0:
            self.rating_label.setText(f"⭐ {meta.rating:.1f}/100 ({meta.rating_count} ratings)")
        else:
            self.rating_label.setText("No rating")
        
        self.desc_label.setText(meta.description or "No description available.")
        
        # Details
        self.detail_labels["release_date"].setText(meta.release_date or "Unknown")
        self.detail_labels["developers"].setText(", ".join(meta.developers) or "Unknown")
        self.detail_labels["publishers"].setText(", ".join(meta.publishers) or "Unknown")
        self.detail_labels["genres"].setText(", ".join(meta.genres) or "Unknown")
        self.detail_labels["platforms"].setText(", ".join(meta.platforms) or "Unknown")
        self.detail_labels["players"].setText(meta.players or "Unknown")
        self.detail_labels["source"].setText(meta.source)
        self.detail_labels["source_id"].setText(meta.source_id)
        self.detail_labels["confidence"].setText(f"{meta.confidence:.0%}")
        
        # Cover
        if meta.local_cover and os.path.exists(meta.local_cover):
            pixmap = QPixmap(meta.local_cover)
            self.cover_preview.setPixmap(pixmap.scaled(200, 280, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        elif meta.cover_url:
            self.cover_preview.setText("🌐 Online")
        else:
            self.cover_preview.setText("📦 No Cover")
        
        # Artwork lists
        self._update_artwork_lists(meta)
    
    def _update_artwork_lists(self, meta: GameMetadata):
        # Covers
        self.covers_list.clear()
        for art in meta.alternative_covers:
            item = QListWidgetItem()
            item.setData(Qt.UserRole, art)
            if art.get("local_path") and os.path.exists(art["local_path"]):
                pixmap = QPixmap(art["local_path"])
                item.setIcon(QIcon(pixmap.scaled(120, 160, Qt.KeepAspectRatio, Qt.SmoothTransformation)))
            else:
                item.setText(art.get("source", "Unknown"))
            self.covers_list.addItem(item)
        
        # Backgrounds
        self.bg_list.clear()
        for art in meta.alternative_backgrounds:
            item = QListWidgetItem()
            item.setData(Qt.UserRole, art)
            if art.get("local_path") and os.path.exists(art["local_path"]):
                pixmap = QPixmap(art["local_path"])
                item.setIcon(QIcon(pixmap.scaled(200, 120, Qt.KeepAspectRatio, Qt.SmoothTransformation)))
            else:
                item.setText(art.get("source", "Unknown"))
            self.bg_list.addItem(item)
    
    def _clear_display(self):
        self.game_title.setText("Select a game")
        self.game_subtitle.setText("")
        self.rating_label.setText("")
        self.desc_label.setText("")
        self.cover_preview.setText("📦")
        for val in self.detail_labels.values():
            val.setText("")
        self.covers_list.clear()
        self.bg_list.clear()
    
    def _provider(self) -> str:
        """The chosen provider by the name the scraper uses, "" for all of them."""
        return "" if self.provider_filter.currentIndex() == 0 else self.provider_filter.currentText().lower()
    
    def _provider_is_set_up(self) -> bool:
        if not self._provider() or self.metadata_manager.has_provider(self._provider()):
            return True
        self.statusBar().showMessage(f"{self.provider_filter.currentText()} has no key in richy-metadata.json yet")
        return False
    
    def _use_artwork(self, rom_path: str, kind: str, art: Dict):
        self.statusBar().showMessage("Getting the picture...")
        PictureWorker(self.current_metadata[rom_path], kind, art, rom_path).begin(self._on_picture_ready)
    
    def _on_picture_ready(self, worker):
        if not worker.path or QPixmap(worker.path).isNull():
            self.statusBar().showMessage("Could not get that picture; the old one was kept")
            return
        meta = self.current_metadata.get(worker.rom_path, worker.metadata)
        use_picture(meta, worker.kind, worker.art.get("url") or worker.path, worker.path)
        self.metadata_manager.cache.update(worker.rom_path, meta)       # where the dock reads it
        self.statusBar().showMessage("Picture saved")
        current = self.rom_list.currentItem()
        if current and current.data(Qt.UserRole) == worker.rom_path:
            self._display_metadata(meta)
    
    def _fetch_metadata(self):
        if not self.roms or not self._provider_is_set_up():
            return
        
        self.fetch_btn.setEnabled(False)
        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, 0)
        self.statusBar().showMessage("Fetching metadata...")
        
        self.fetch_worker = FetchWorker(self.roms, self.config, self._provider())
        self.fetch_worker.finished.connect(self._on_fetch_finished)
        self.fetch_worker.start()
    
    def _on_fetch_finished(self, results: Dict[str, GameMetadata]):
        self.current_metadata.update(results)
        self.fetch_btn.setEnabled(True)
        self.download_art_btn.setEnabled(True)
        self.progress_bar.setVisible(False)
        self.statusBar().showMessage(f"Fetched metadata for {len(results)} games")
        
        # Refresh current selection
        current = self.rom_list.currentItem()
        if current:
            self._load_metadata(current.data(Qt.UserRole))
    
    def _download_artwork(self):
        if not self.current_metadata:
            return
        
        self.download_art_btn.setEnabled(False)
        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, 0)
        self.statusBar().showMessage("Downloading artwork...")
        
        self.artwork_worker = ArtworkDownloadWorker(self.current_metadata)
        self.artwork_worker.finished.connect(self._on_artwork_downloaded)
        self.artwork_worker.start()
    
    def _on_artwork_downloaded(self):
        self.download_art_btn.setEnabled(True)
        self.progress_bar.setVisible(False)
        self.statusBar().showMessage("Artwork downloaded")
        
        # Refresh current
        current = self.rom_list.currentItem()
        if current:
            rom_path = current.data(Qt.UserRole)
            if rom_path in self.current_metadata:
                self._display_metadata(self.current_metadata[rom_path])
    
    def _edit_metadata(self):
        current = self.rom_list.currentItem()
        if not current:
            return
        
        rom_path = current.data(Qt.UserRole)
        if rom_path not in self.current_metadata:
            return
        
        dialog = MetadataEditorDialog(self.current_metadata[rom_path], self)
        if dialog.exec() == QDialog.Accepted:
            self._display_metadata(self.current_metadata[rom_path])
    
    def _manage_artwork(self):
        current = self.rom_list.currentItem()
        if not current:
            return
        
        rom_path = current.data(Qt.UserRole)
        if rom_path not in self.current_metadata:
            return
        
        self._pick_artwork("cover")
    
    def _add_cover_url(self):
        current = self.rom_list.currentItem()
        if not current:
            return
        
        rom_path = current.data(Qt.UserRole)
        if rom_path not in self.current_metadata:
            return
        
        meta = self.current_metadata[rom_path]
        url, ok = QFileDialog.getOpenFileName(self, "Add Cover URL", "", "Images (*.png *.jpg *.jpeg)")
        if ok and url:
            meta.alternative_covers.insert(0, {"url": url, "source": "Manual", "local_path": url})
            self.metadata_manager.cache.update(rom_path, meta)
            self._update_artwork_lists(meta)
    
    def _pick_artwork(self, art_type: str):
        current = self.rom_list.currentItem()
        if not current:
            return
        
        rom_path = current.data(Qt.UserRole)
        if rom_path not in self.current_metadata:
            return
        
        dialog = ArtworkPickerDialog(self.current_metadata[rom_path], art_type, self)
        if dialog.exec() == QDialog.Accepted:
            art = dialog.get_selected()
            if art:
                self._use_artwork(rom_path, art_type, art)
    
    def _refresh_metadata(self):
        current = self.rom_list.currentItem()
        if not current:
            return
        
        rom_path = current.data(Qt.UserRole)
        rom = next((r for r in self.roms if r.path == rom_path), None)
        if not rom or not self._provider_is_set_up():
            return
        
        self.refresh_btn.setEnabled(False)
        self.metadata_before_refresh = self.metadata_manager.get_cached(rom_path)
        self.statusBar().showMessage("Looking the game up again...")
        self.refresh_worker = FetchWorker([rom], self.config, self._provider(), refresh=True)
        self.refresh_worker.finished.connect(self._on_refreshed)
        self.refresh_worker.start()
    
    def _on_refreshed(self, results: Dict[str, GameMetadata]):
        self.refresh_btn.setEnabled(True)
        rom_path = self.refresh_worker.roms[0].path
        old, new = self.metadata_before_refresh, results.get(rom_path)
        if new is None or (old and old.fetched_at == new.fetched_at):       # the scraper hands the saved details back
            self.statusBar().showMessage("Nothing found online; the saved details were kept")
            return
        self.current_metadata[rom_path] = new
        self.statusBar().showMessage(f"Refreshed from {new.source}")
        current = self.rom_list.currentItem()
        if current and current.data(Qt.UserRole) == rom_path:
            self._display_metadata(new)


def parse_args(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description="RichyOS Metadata Manager UI")
    parser.add_argument("--config", default="~/.config/richy-metadata.json", help="Config file")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    
    config_path = Path(args.config).expanduser()
    config = {}
    if config_path.exists():
        with open(config_path) as f:
            config = json.load(f)
    
    app = QApplication([sys.argv[0]])        # the options above are ours, not Qt's
    app.setStyleSheet(DARK_STYLE)
    app.setFont(QFont("JetBrains Mono", 10))
    
    window = MainWindow(config)
    window.show()
    
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
