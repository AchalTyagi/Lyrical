"""Drop shelf island: park files or text, then drag them into another app."""

import os

from PySide6.QtCore import QFileInfo, QMimeData, QSize, Qt, QUrl
from PySide6.QtGui import QDrag, QIcon, QImageReader, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QFileIconProvider, QHBoxLayout, QLabel,
    QListView, QListWidget, QListWidgetItem, QMenu, QPushButton, QVBoxLayout,
)

from core.base import BaseIsland
from core.logging_config import get_logger

logger = get_logger(__name__)

MAX_ITEMS = 30
IMAGE_TYPES = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp"}


def thumbnail(path, provider):
    """A small picture for images (decoded at small size), else the file icon."""
    if os.path.splitext(path)[1].lower() in IMAGE_TYPES:
        reader = QImageReader(path)
        reader.setAutoTransform(True)
        size = reader.size()
        if size.isValid():
            reader.setScaledSize(size.scaled(QSize(96, 96), Qt.KeepAspectRatio))
            image = reader.read()
            if not image.isNull():
                return QIcon(QPixmap.fromImage(image))
    return provider.icon(QFileInfo(path))


class _ShelfList(QListWidget):
    """Tiles that can be dragged out. Always a copy, never a move."""

    def __init__(self, island, parent):
        super().__init__(parent)
        self.island = island
        self.setViewMode(QListView.IconMode)
        self.setMovement(QListView.Static)
        self.setResizeMode(QListView.Adjust)
        self.setIconSize(QSize(48, 48))
        self.setGridSize(QSize(80, 82))
        self.setTextElideMode(Qt.ElideMiddle)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setDragEnabled(True)
        self.setAcceptDrops(False)  # drops are handled by the island
        self.viewport().setAcceptDrops(False)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

    def startDrag(self, actions):
        items = self.selectedItems()
        if not items:
            return
        mime, urls, texts = QMimeData(), [], []
        for item in items:
            kind, value = item.data(Qt.UserRole)
            if kind == "file":
                urls.append(QUrl.fromLocalFile(value))
            else:
                texts.append(value)
        if urls:
            mime.setUrls(urls)
        if texts:
            mime.setText("\n".join(texts))
        drag = QDrag(self)
        drag.setMimeData(mime)
        drag.setPixmap(items[0].icon().pixmap(48, 48))
        self.island.dragging_out = True
        try:
            drag.exec(Qt.CopyAction)
        finally:
            self.island.dragging_out = False


class ShelfIsland(BaseIsland):

    def __init__(self, island_id, config):
        config.setdefault("background_mode", "cover")
        self.content_w = config.get("open_width", 360)
        self.content_h = config.get("open_height", 270)
        self.items = []  # ("file", path) or ("text", string)
        self.dragging_out = False
        self.list = None
        self.icon_provider = QFileIconProvider()
        super().__init__(island_id, "shelf", config)
        self.setAcceptDrops(True)

    def build(self):
        super().build()
        outer = QVBoxLayout(self.content)
        outer.setContentsMargins(16, 14, 16, 16)
        header = QHBoxLayout()
        self.title = QLabel("Drop Shelf", self.content)
        self.clear_button = QPushButton("Clear", self.content)
        self.clear_button.setCursor(Qt.PointingHandCursor)
        self.clear_button.setFocusPolicy(Qt.NoFocus)
        self.clear_button.setFixedSize(58, 24)
        self.clear_button.clicked.connect(self.clear)
        header.addWidget(self.title, 1)
        header.addWidget(self.clear_button)
        outer.addLayout(header)
        self.empty = QLabel("Drop files or text here,\nthen drag them out anywhere.", self.content)
        self.empty.setAlignment(Qt.AlignCenter)
        self.list = _ShelfList(self, self.content)
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._show_menu)
        self.list.itemDoubleClicked.connect(self._open)
        outer.addWidget(self.empty, 1)
        outer.addWidget(self.list, 1)
        self._style()
        self._refresh()

    def _style(self):
        color = self.text_color or "#ffffff"
        self.title.setStyleSheet(f"color: {color}; font-size: 15px; font-weight: 600;")
        self.empty.setStyleSheet(
            f"color: {color}; border: 2px dashed #50ffffff; border-radius: 18px;"
        )
        self.clear_button.setStyleSheet(
            f"QPushButton {{ color: {color}; background: #1effffff; border: none; "
            "border-radius: 12px; } QPushButton:hover { background: #36ffffff; }"
        )
        self.list.setStyleSheet(
            f"QListWidget {{ background: transparent; border: none; color: {color}; "
            "font-size: 11px; outline: none; }"
            "QListWidget::item { border-radius: 12px; padding: 4px; }"
            "QListWidget::item:hover { background: rgba(255,255,255,28); }"
            "QListWidget::item:selected { background: rgba(255,255,255,48); "
            f"color: {color}; }}"
        )

    def apply_text_color(self, name):
        if name != self.text_color:
            self.text_color = name
            if self.list is not None:
                self._style()

    def apply_settings(self):
        self.content_w = self.config.get("open_width", 360)
        self.content_h = self.config.get("open_height", 270)
        super().apply_settings()

    def tick(self):
        busy = self.dragging_out or QApplication.activePopupWidget() is not None
        if self.is_open and busy:
            self.away = 0
        super().tick()

    # -- receiving ----------------------------------------------------------

    def _accepts(self, event):
        mime = event.mimeData()
        return event.source() is not self.list and (mime.hasUrls() or mime.hasText())

    def dragEnterEvent(self, event):
        if not self._accepts(event):
            event.ignore()
            return
        self.is_open = True  # hover-to-open ignores a held button, so open here
        self.away = 0
        event.setDropAction(Qt.CopyAction)
        event.accept()

    def dragMoveEvent(self, event):
        if self._accepts(event):
            self.away = 0
            event.setDropAction(Qt.CopyAction)
            event.accept()

    def dropEvent(self, event):
        if not self._accepts(event):
            return
        mime = event.mimeData()
        paths = [url.toLocalFile() for url in mime.urls() if url.isLocalFile()]
        if paths:
            for path in paths:
                self.add("file", os.path.normpath(path))
        elif mime.hasText() and mime.text().strip():
            self.add("text", mime.text())
        event.setDropAction(Qt.CopyAction)
        event.accept()

    # -- the list -----------------------------------------------------------

    def add(self, kind, value):
        entry = (kind, value)
        if entry in self.items:
            self.items.remove(entry)
        self.items.insert(0, entry)
        del self.items[MAX_ITEMS:]
        self._refresh()

    def clear(self):
        self.items = []
        self._refresh()

    def remove_selected(self):
        chosen = [item.data(Qt.UserRole) for item in self.list.selectedItems()]
        self.items = [e for e in self.items if list(e) not in [list(c) for c in chosen]]
        self._refresh()

    def _refresh(self):
        self.list.clear()
        for kind, value in self.items:
            if kind == "file":
                name = os.path.basename(value) or value
                icon = thumbnail(value, self.icon_provider)
                tip = value
            else:
                name = " ".join(value.split())[:40]
                icon = QIcon(self._text_picture(value))
                tip = value[:300]
            item = QListWidgetItem(icon, name)
            item.setData(Qt.UserRole, (kind, value))
            item.setToolTip(tip)
            item.setTextAlignment(Qt.AlignHCenter)
            self.list.addItem(item)
        self.empty.setVisible(not self.items)
        self.list.setVisible(bool(self.items))
        self.clear_button.setVisible(bool(self.items))
        self.title.setText(f"Drop Shelf · {len(self.items)}" if self.items else "Drop Shelf")

    def _text_picture(self, text):
        pixmap = QPixmap(96, 96)
        pixmap.fill(Qt.transparent)
        label = QLabel(text[:80])
        label.setWordWrap(True)
        label.setFixedSize(96, 96)
        label.setStyleSheet(
            "background: #f3efe6; color: #101418; border-radius: 14px; "
            "padding: 8px; font-size: 14px;"
        )
        label.render(pixmap)
        return pixmap

    def _open(self, item):
        kind, value = item.data(Qt.UserRole)
        if kind == "text":
            QApplication.clipboard().setText(value)
            return
        try:
            os.startfile(value)
        except (AttributeError, OSError):
            logger.warning("Could not open %s", value, exc_info=True)

    def _show_menu(self, position):
        if not self.list.selectedItems():
            return
        menu = QMenu(self)
        menu.addAction("Remove from shelf", self.remove_selected)
        menu.exec(self.list.viewport().mapToGlobal(position))
