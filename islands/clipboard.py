"""In-memory clipboard history island for text, images, and copied files."""

from PySide6.QtCore import (
    QBuffer, QByteArray, QEasingCurve, QIODevice, QMimeData, QPoint, QRect, QRectF, QSize, Qt, QTimer, QUrl,
    QPropertyAnimation,
)
from PySide6.QtGui import QColor, QFont, QIcon, QImage, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QHBoxLayout, QLabel, QListWidget,
    QListWidgetItem, QPushButton, QToolButton, QVBoxLayout, QWidget,
    QGraphicsOpacityEffect,
)
from core.base import BaseIsland
from core.icons import make_icon


_CLIPBOARD_HISTORY = []

# The hover preview is 236 x 176; twice that stays sharp on high-DPI screens.
PREVIEW_SIZE = QSize(472, 352)


def pack_image(image):
    """Keep a copied image as lossless PNG data instead of raw pixels.

    Raw pixels take 4 bytes each (about 8 MB for a 1080p screenshot). The PNG
    holds exactly the same picture and is usually many times smaller.
    """
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.WriteOnly)
    # For PNG, "quality" only chooses compression effort; 80 favours speed.
    if not image.convertToFormat(QImage.Format_ARGB32).save(buffer, "PNG", 80):
        return None
    return {
        "kind": "image",
        "png": bytes(data),
        "size": (image.width(), image.height()),
        "thumb": image.scaled(72, 72, Qt.KeepAspectRatio, Qt.SmoothTransformation),
    }


def unpack_image(png):
    return QImage.fromData(png, "PNG")


class _ImageHoverPreview(QWidget):
    def __init__(self, image, parent=None):
        super().__init__(parent)
        self.setWindowFlags(
            Qt.Tool | Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint | Qt.WindowTransparentForInput
        )
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.hide()

        if (image.width() > PREVIEW_SIZE.width()
                or image.height() > PREVIEW_SIZE.height()):
            image = image.scaled(PREVIEW_SIZE, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self.image = QPixmap.fromImage(image)

        self.fade = QGraphicsOpacityEffect(self)
        self.fade.setOpacity(0.0)
        self.setGraphicsEffect(self.fade)
        self.geometry_animation = QPropertyAnimation(self, b"geometry")
        self.geometry_animation.setDuration(180)
        self.geometry_animation.setEasingCurve(QEasingCurve.OutCubic)
        self.show_animation = QPropertyAnimation(self.fade, b"opacity")
        self.show_animation.setDuration(150)
        self.hide_animation = QPropertyAnimation(self.fade, b"opacity")
        self.hide_animation.setDuration(120)
        self.hide_animation.finished.connect(self.hide)
        self.hide_animation.finished.connect(self.deleteLater)  # free the picture

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        frame = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        shape = QPainterPath()
        shape.addRoundedRect(frame, 14, 14)
        painter.fillPath(shape, QColor(24, 25, 30, 248))
        painter.setClipPath(shape)
        image_area = frame.adjusted(10, 10, -10, -10)
        target = QRectF(self.image.rect())
        target.setSize(self.image.size().scaled(
            int(image_area.width()), int(image_area.height()), Qt.KeepAspectRatio
        ))
        target.moveCenter(image_area.center())
        painter.drawPixmap(target, self.image, QRectF(self.image.rect()))
        painter.setClipping(False)
        painter.setPen(QColor(255, 255, 255, 90))
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(shape)

    def show_preview(self, anchor):
        self.show_animation.stop()
        self.hide_animation.stop()
        self.geometry_animation.stop()
        target = QRect(
            anchor.x() - 250,
            anchor.y() - 100,
            256,
            196,
        )
        screen = QApplication.primaryScreen().availableGeometry()
        target.setLeft(max(screen.left(), target.left()))
        target.setTop(max(screen.top(), target.top()))
        if target.right() > screen.right():
            target.moveRight(screen.right())
        if target.bottom() > screen.bottom():
            target.moveBottom(screen.bottom())

        start = QRect(
            anchor.x() - 145,
            anchor.y() - 20,
            72,
            72,
        )
        self.setGeometry(start)
        self.fade.setOpacity(0.0)
        self.show()
        self.raise_()
        self.geometry_animation.setStartValue(start)
        self.geometry_animation.setEndValue(target)
        self.geometry_animation.start()
        self.show_animation.setStartValue(0.0)
        self.show_animation.setEndValue(1.0)
        self.show_animation.start()

    def hide_preview(self):
        if not self.isVisible():
            return
        self.show_animation.stop()
        self.hide_animation.stop()
        self.hide_animation.setStartValue(self.fade.opacity())
        self.hide_animation.setEndValue(0.0)
        self.hide_animation.start()


class _ClipboardThumbnail(QWidget):
    def __init__(self, pixmap):
        super().__init__()
        self.pixmap = pixmap
        self.hover_enter = None
        self.hover_leave = None
        self.setFixedSize(88, 80)

    def enterEvent(self, event):
        if self.hover_enter is not None:
            self.hover_enter()
        super().enterEvent(event)

    def leaveEvent(self, event):
        if self.hover_leave is not None:
            self.hover_leave()
        super().leaveEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        outer = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        shape = QPainterPath()
        shape.addRoundedRect(outer, 9, 9)
        painter.fillPath(shape, QColor(255, 255, 255, 18))
        painter.save()
        painter.setClipPath(shape)
        target = QRectF(self.pixmap.rect())
        target.setSize(self.pixmap.size().scaled(
            int(outer.width() - 8), int(outer.height() - 8), Qt.KeepAspectRatio
        ))
        target.moveCenter(outer.center())
        painter.drawPixmap(target, self.pixmap, QRectF(self.pixmap.rect()))
        painter.restore()
        painter.setPen(QColor(255, 255, 255, 55))
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(shape)


class _ClipboardRow(QWidget):
    def __init__(self, text, icon, image, delete_callback, text_color):
        super().__init__()
        self.png = image  # the preview is built only while hovering
        self.hover_preview = None
        self.hover_timer = QTimer(self)
        self.hover_timer.setSingleShot(True)
        self.preview_anchor = None
        self.hover_timer.timeout.connect(self._show_preview)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.setSpacing(10)

        if icon is not None:
            preview = _ClipboardThumbnail(icon)
            preview.hover_enter = self._schedule_preview
            preview.hover_leave = self._cancel_preview
            layout.addWidget(preview)

        label = QLabel(text)
        label.setWordWrap(True)
        label.setStyleSheet(f"color: {text_color}; background: transparent;")
        layout.addWidget(label, 1)

        delete_button = QToolButton()
        delete_button.setFixedSize(30, 30)
        delete_button.setToolTip("Delete item")
        delete_button.setAccessibleName("Delete clipboard item")
        delete_button.setIconSize(QSize(18, 18))
        delete_button.setIcon(make_icon("trash", text_color))
        delete_button.setCursor(Qt.PointingHandCursor)
        delete_button.clicked.connect(delete_callback)
        delete_button.setStyleSheet(
            "QToolButton { background: rgba(255,255,255,18); "
            "border: 1px solid rgba(255,255,255,32); border-radius: 8px; }"
            "QToolButton:hover { background: rgba(255,90,90,90); }"
        )
        layout.addWidget(delete_button)

        self.setObjectName("clipRow")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(
            "#clipRow { border-radius: 8px; }"
            "#clipRow:hover { background: rgba(255, 255, 255, 40); }"
        )

    def _show_preview(self):
        if self.preview_anchor is None or self.png is None:
            return
        if self.hover_preview is None:
            preview = _ImageHoverPreview(unpack_image(self.png), self)
            preview.destroyed.connect(self._forget_preview)
            self.hover_preview = preview
        self.hover_preview.show_preview(self.preview_anchor)

    def _forget_preview(self, *_):
        self.hover_preview = None

    def _schedule_preview(self):
        if self.png is not None:
            self.preview_anchor = self.mapToGlobal(
                QPoint(self.width(), self.height() // 2)
            )
            self.hover_timer.start(160)

    def _cancel_preview(self):
        self.hover_timer.stop()
        if self.hover_preview is not None:
            self.hover_preview.hide_preview()

    def leaveEvent(self, event):
        # Also covers the row vanishing without a thumbnail leave event
        self._cancel_preview()
        super().leaveEvent(event)


class ClipboardIsland(BaseIsland):
    MAX_HISTORY = 20

    def __init__(self, island_id, config):
        self.content_w = config.get("open_width", 360)
        self.content_h = config.get("open_height", 340)
        self.content = None
        self.history = _CLIPBOARD_HISTORY
        self.clipboard = QApplication.clipboard()
        self.heading = None
        self.history_list = None
        self.copy_button = None
        self.clear_button = None
        self.status = None
        super().__init__(island_id, "clipboard", config)
        self.clipboard.dataChanged.connect(self._capture_clipboard)
        QTimer.singleShot(0, self._capture_clipboard)

    def build(self):
        super().build()
        self.content.setGeometry(0, 0, self.content_w, self.content_h)

        layout = QVBoxLayout(self.content)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)

        header = QHBoxLayout()
        self.heading = QLabel("Clipboard", self.content)
        self.heading.setFont(QFont("Segoe UI", 13, QFont.DemiBold))
        header.addWidget(self.heading)
        header.addStretch()

        self.clear_button = QPushButton("Clear", self.content)
        self.clear_button.setCursor(Qt.PointingHandCursor)
        self.clear_button.clicked.connect(self._clear_history)
        header.addWidget(self.clear_button)
        layout.addLayout(header)

        self.history_list = QListWidget(self.content)
        self.history_list.setSelectionMode(QAbstractItemView.SingleSelection)
        self.history_list.setIconSize(QSize(36, 36))
        self.history_list.currentRowChanged.connect(lambda row: self.copy_button.setEnabled(row >= 0))
        self.history_list.itemDoubleClicked.connect(lambda: self._copy_selected())
        layout.addWidget(self.history_list, 1)

        footer = QHBoxLayout()
        self.status = QLabel("History is kept until Lyrical exits.", self.content)
        self.status.setWordWrap(True)
        footer.addWidget(self.status, 1)

        self.copy_button = QPushButton("Copy selected", self.content)
        self.copy_button.setCursor(Qt.PointingHandCursor)
        self.copy_button.setEnabled(False)
        self.copy_button.clicked.connect(self._copy_selected)
        footer.addWidget(self.copy_button)
        layout.addLayout(footer)

        self._refresh_list()

    def apply_text_color(self, name):
        if name == self.text_color:
            return
        self.text_color = name
        color = QColor(name).name()
        if self.heading is not None:
            self.heading.setStyleSheet(f"color: {color};")
            self.status.setStyleSheet(f"color: {color};")
            self.history_list.setStyleSheet(f"""
                QListWidget {{
                    color: {color};
                    background: rgba(255, 255, 255, 8);
                    border: 1px solid rgba(255, 255, 255, 28);
                    border-radius: 12px;
                    padding: 4px;
                }}
                QListWidget::item {{
                    padding: 0px;
                    border-radius: 8px;
                }}
                QListWidget::item:selected {{
                    background: rgba(255, 255, 255, 36);
                }}
            """)
            button_style = f"""
                QPushButton {{
                    color: {color};
                    background: rgba(255, 255, 255, 18);
                    border: 1px solid rgba(255, 255, 255, 32);
                    border-radius: 9px;
                    padding: 6px 12px;
                }}
                QPushButton:hover {{
                    background: rgba(255, 255, 255, 36);
                }}
                QPushButton:disabled {{
                    color: rgba(255, 255, 255, 110);
                }}
            """
            self.clear_button.setStyleSheet(button_style)
            self.copy_button.setStyleSheet(button_style)
            self._refresh_list()

    def closed_goal(self):
        return self.closed_w, self.closed_h

    @staticmethod
    def _entry_from_mime(mime):
        formats = {}
        if mime.hasText():
            formats["text"] = mime.text()
        if mime.hasHtml():
            formats["html"] = mime.html()

        if mime.hasImage():
            image_data = mime.imageData()
            if isinstance(image_data, QPixmap):
                image = image_data.toImage()
            elif isinstance(image_data, QImage):
                image = image_data.copy()
            else:
                image = QImage()
            if not image.isNull():
                entry = pack_image(image)
                if entry is not None:
                    return {**entry, **formats}

        if mime.hasUrls():
            urls = tuple(url.toString() for url in mime.urls())
            if urls:
                return {"kind": "files", "urls": urls, **formats}

        if mime.hasHtml():
            return {"kind": "html", **formats}
        if formats.get("text"):
            return {"kind": "text", **formats}
        return None

    @staticmethod
    def _same_entry(left, right):
        return (
            left["kind"] == right["kind"]
            and left.get("text") == right.get("text")
            and left.get("html") == right.get("html")
            and left.get("urls") == right.get("urls")
            and left.get("png") == right.get("png")
        )

    def _capture_clipboard(self):
        entry = self._entry_from_mime(self.clipboard.mimeData())
        if entry is None:
            return
        if self.history and self._same_entry(self.history[0], entry):
            return

        self.history[:] = [old for old in self.history if not self._same_entry(old, entry)]
        self.history.insert(0, entry)
        del self.history[self.MAX_HISTORY:]
        self._refresh_list()
        self.status.setText(f"Added {entry['kind']} to clipboard history.")

    def _preview(self, entry):
        if entry["kind"] == "image":
            width, height = entry["size"]
            return f"Image - {width} x {height}"
        if entry["kind"] == "files":
            names = [QUrl(url).fileName() or QUrl(url).toDisplayString() for url in entry["urls"]]
            return "Files - " + ", ".join(names[:3])
        text = " ".join(entry.get("text", "").split())
        if not text:
            return "Rich text"
        return text if len(text) <= 140 else text[:137] + "..."

    def _refresh_list(self):
        if self.history_list is None:
            return
        self.history_list.clear()
        text_color = getattr(self, "text_color", None) or "#ffffff"
        for index, entry in enumerate(self.history):
            item = QListWidgetItem()
            preview_pixmap = None
            original_image = None
            if entry["kind"] == "image":
                preview_pixmap = QPixmap.fromImage(entry["thumb"])
                original_image = entry["png"]
                item.setSizeHint(QSize(0, 96))
            else:
                item.setSizeHint(QSize(0, 60))
            self.history_list.addItem(item)
            row = _ClipboardRow(
                self._preview(entry),
                preview_pixmap,
                original_image,
                lambda checked=False, i=index: self._delete_item(i),
                text_color,
            )
            self.history_list.setItemWidget(item, row)
        self.copy_button.setEnabled(False)

    def _delete_item(self, index):
        if index < 0 or index >= len(self.history):
            return
        del self.history[index]
        self._refresh_list()
        self.status.setText("Deleted item from clipboard history.")

    def _copy_selected(self):
        index = self.history_list.currentRow()
        if index < 0 or index >= len(self.history):
            return

        entry = self.history[index]
        mime = QMimeData()
        if "png" in entry:
            mime.setImageData(unpack_image(entry["png"]))
        if "urls" in entry:
            mime.setUrls([QUrl(url) for url in entry["urls"]])
        if "text" in entry:
            mime.setText(entry["text"])
        if "html" in entry:
            mime.setHtml(entry["html"])

        self.clipboard.setMimeData(mime)
        self.status.setText("Copied selected item to clipboard.")

    def _clear_history(self):
        self.history.clear()
        self._refresh_list()
        self.status.setText("Clipboard history cleared.")

    def closeEvent(self, event):
        try:
            self.clipboard.dataChanged.disconnect(self._capture_clipboard)
        except TypeError:
            pass
        super().closeEvent(event)
