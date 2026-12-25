"""Application shortcut island with renameable, Android-style folders."""

import copy
import ctypes
import os
import sys

from core.logging_config import get_logger

logger = get_logger(__name__)

from PySide6.QtCore import (
    QEasingCurve, QEvent, QFileInfo, QPoint, QPointF, QRect, QRectF, QSize, Qt,
    QTimer, QVariantAnimation,
)
from PySide6.QtGui import QColor, QFont, QFontMetrics, QIcon, QPainter, QPen, QPixmap, QRegion
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QFileIconProvider, QGridLayout, QHBoxLayout,
    QLabel, QLineEdit, QMenu, QMessageBox, QStyle, QToolButton, QVBoxLayout,
    QWidget,
)

import settings
from core.base import BaseIsland
from core.icons import make_icon


class _AddAppButton(QToolButton):

    def __init__(self, parent, color):
        super().__init__(parent)
        self.color = QColor(color)
        self.hover = False
        self.setFixedSize(62, 68)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("Add an app or folder")
        self.setAccessibleName("Add application shortcut")

    def set_color(self, color):
        self.color = QColor(color)
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(9, 3, 44, 44)
        fill = QColor(255, 255, 255, 34 if self.hover else 16)
        outline = QColor(self.color)
        outline.setAlpha(170)
        painter.setBrush(fill)
        painter.setPen(QPen(outline, 1.5))
        painter.drawRoundedRect(rect, 12, 12)

        center = rect.center()
        painter.setPen(QPen(self.color, 2.5, Qt.SolidLine, Qt.RoundCap))
        painter.drawLine(QPointF(center.x() - 9, center.y()), QPointF(center.x() + 9, center.y()),)
        painter.drawLine(QPointF(center.x(), center.y() - 9), QPointF(center.x(), center.y() + 9),)

    def enterEvent(self, event):
        self.hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.hover = False
        self.update()
        super().leaveEvent(event)


def clean_paths(value):
    if not isinstance(value, list):
        return []
    return [os.path.abspath(p) for p in value if isinstance(p, str) and p.strip()]


def clean_folders(value):
    if not isinstance(value, list):
        return []
    return [
        {"name": str(f.get("name") or "Folder"), "apps": clean_paths(f.get("apps"))}
        for f in value if isinstance(f, dict)
    ]


def same_path(a, b):
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


class _Page(QWidget):
    """Holds the header and tiles; a click on empty space is reported."""

    def __init__(self, parent, clicked_outside):
        super().__init__(parent)
        self.clicked_outside = clicked_outside

    def mousePressEvent(self, event):
        self.clicked_outside()


class _FolderZoom(QWidget):
    """Draws a folder growing out of its tile, or shrinking back into it."""

    def __init__(self, parent, home, folder, tile):
        super().__init__(parent)
        self.home, self.folder, self.tile = home, folder, QRectF(tile)
        self.amount = 0.0  # 0 = home view, 1 = folder fully open

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        t = self.amount
        # The home view fades and shrinks slightly, as on Android.
        painter.setOpacity(max(0.0, 1.0 - t * 1.6))
        shrink = 1.0 - 0.08 * t
        width, height = self.home.width() * shrink, self.home.height() * shrink
        painter.drawPixmap(
            QRectF((self.width() - width) / 2, (self.home.height() - height) / 2, width, height),
            self.home, QRectF(self.home.rect()),
        )
        full = QRectF(0, 0, self.folder.width(), self.folder.height())
        start, end = self.tile, full.adjusted(6, 6, -6, -6)
        panel = QRectF(
            start.x() + (end.x() - start.x()) * t,
            start.y() + (end.y() - start.y()) * t,
            start.width() + (end.width() - start.width()) * t,
            start.height() + (end.height() - start.height()) * t,
        )
        painter.setOpacity(1.0)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(255, 255, 255, int(40 * (1.0 - t))))
        painter.drawRoundedRect(panel, 18, 18)
        painter.setOpacity(min(1.0, t * 1.4))
        target = QRectF(
            full.x() + (start.x() - full.x()) * (1 - t),
            full.y() + (start.y() - full.y()) * (1 - t),
            full.width() + (start.width() - full.width()) * (1 - t),
            full.height() + (start.height() - full.height()) * (1 - t),
        )
        painter.drawPixmap(target, self.folder, QRectF(self.folder.rect()))


class ShortcutsIsland(BaseIsland):

    GRID_COLUMNS = 5
    TILE_W = 62
    TILE_H = 68
    SPACING = 6
    MARGIN = 12
    HEADER_H = 28

    def __init__(self, island_id, config):
        config.setdefault("background_mode", "cover")
        self.content_w = config.get("open_width", 360)
        self.content_h = 2 * self.MARGIN + self.HEADER_H + self.SPACING + self.TILE_H
        self.content = None
        self.folder = None  # index of the open folder, None on the home view
        self.shown = None   # what is currently on screen, to skip rebuilding
        self.editing = False  # True while a name is being typed
        self.editor = None
        self.animation = None
        self.zoom = None
        self.icon_provider = QFileIconProvider()
        super().__init__(island_id, "shortcuts", config)

    def build(self):
        super().build()
        self.page = _Page(self.content, self._clicked_outside)
        outer = QVBoxLayout(self.page)
        outer.setContentsMargins(self.MARGIN, self.MARGIN, self.MARGIN, self.MARGIN)
        outer.setSpacing(self.SPACING)

        header = QHBoxLayout()
        self.back_button = QToolButton(self.page)
        self.back_button.setFixedSize(58, self.HEADER_H)
        self.back_button.setToolButtonStyle(Qt.ToolButtonIconOnly)
        self.back_button.setIconSize(QSize(24, 24))
        self.back_button.setToolTip("Back")
        self.back_button.setAccessibleName("Back")
        self.back_button.setCursor(Qt.PointingHandCursor)
        self.back_button.clicked.connect(lambda: self._open_folder(None))
        self.title = QLineEdit(self.page)
        self.title.setFixedHeight(self.HEADER_H)
        self.title.setAlignment(Qt.AlignCenter)
        self.title.setMaxLength(24)
        self.title.setReadOnly(True)
        self.title.setFocusPolicy(Qt.NoFocus)
        self.title.setFont(QFont("Segoe UI", 13, QFont.DemiBold))
        self.title.setToolTip("Click to rename")
        self.title.setContextMenuPolicy(Qt.NoContextMenu)
        self.title.installEventFilter(self)
        self.balance = QLabel(self.page)  # keeps the title centered
        self.balance.setFixedSize(58, self.HEADER_H)
        header.addWidget(self.back_button)
        header.addWidget(self.title, stretch=1)
        header.addWidget(self.balance)
        outer.addLayout(header)

        self.grid = QGridLayout()
        self.grid.setSpacing(self.SPACING)
        self.grid.setAlignment(Qt.AlignTop | Qt.AlignHCenter)
        outer.addLayout(self.grid)
        outer.addStretch()

        self.add_button = _AddAppButton(self.page, self.text_color or "#ffffff")
        self.add_button.clicked.connect(self._add_clicked)
        self._populate()

    # -- appearance ---------------------------------------------------------

    def apply_text_color(self, name):
        if name == self.text_color:
            return
        self.text_color = name
        if getattr(self, "add_button", None) is not None:
            self.add_button.set_color(name)
            self.back_button.setIcon(make_icon("back", name))
            self._populate()

    def apply_settings(self):
        self.content_w = self.config.get("open_width", 360)
        super().apply_settings()
        if not self.editing and self.animation is None and self._state() != self.shown:
            self._populate()

    def tick(self):
        # Stay open while a menu, dialog or name field is in use.
        if self.is_open and (
            self.editing or QApplication.activePopupWidget()
            or QApplication.activeModalWidget()
        ):
            self.away = 0
        super().tick()
        if not self.is_open and self.expand <= 0.005:
            if self.editing:
                self._finish_edit(True)
            if self.folder is not None:
                self._open_folder(None, animate=False)

    # -- drawing the grid ---------------------------------------------------

    def _state(self):
        return (
            str(self.config.get("title") or "Shortcuts"),
            clean_paths(self.config.get("apps")),
            clean_folders(self.config.get("folders")),
            self.folder,
            self.text_color,
            self.content_w,
        )

    def _icon(self, path):
        icon = self.icon_provider.icon(QFileInfo(path))
        if icon.isNull():
            icon = self.style().standardIcon(QStyle.SP_ComputerIcon)
        return icon

    def _folder_icon(self, paths):
        """A rounded tile showing up to four of the folder's app icons."""
        pixmap = QPixmap(88, 88)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(255, 255, 255, 50))
        painter.drawRoundedRect(QRectF(0, 0, 88, 88), 22, 22)
        for index, path in enumerate(paths[:4]):
            self._icon(path).paint(
                painter, 10 + (index % 2) * 36, 10 + (index // 2) * 36, 32, 32
            )
        painter.end()
        return QIcon(pixmap)

    def _tile(self, name, icon, tooltip, clicked, menu):
        button = QToolButton(self.page)
        button.setFixedSize(self.TILE_W, self.TILE_H)
        button.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        button.setIcon(icon)
        button.setIconSize(QSize(40, 40))
        metrics = QFontMetrics(button.font())
        button.setText(metrics.elidedText(name, Qt.ElideRight, self.TILE_W - 6))
        button.setToolTip(tooltip)
        button.setAccessibleName(tooltip)
        button.setCursor(Qt.PointingHandCursor)
        button.setStyleSheet(
            "QToolButton { background: transparent; border: none; "
            f"border-radius: 10px; color: {self.text_color or '#ffffff'}; "
            "font-size: 8pt; }"
            "QToolButton:hover { background: rgba(255,255,255,24); }"
        )
        button.clicked.connect(lambda _=False: clicked())
        button.setContextMenuPolicy(Qt.CustomContextMenu)
        button.customContextMenuRequested.connect(
            lambda pos, b=button: menu(b.mapToGlobal(pos))
        )
        return button

    def _app_tile(self, path):
        name = QFileInfo(path).completeBaseName() or path
        return self._tile(
            name, self._icon(path), name,
            lambda: self._launch_application(path),
            lambda pos: self._show_app_menu(path, pos),
        )

    def _populate(self):
        self._end_animation()
        folders = clean_folders(self.config.get("folders"))
        if self.folder is not None and self.folder >= len(folders):
            self.folder = None

        while self.grid.count():
            widget = self.grid.takeAt(0).widget()
            if widget is not None and widget is not self.add_button:
                widget.hide()
                widget.deleteLater()

        if self.folder is None:
            title = str(self.config.get("title") or "Shortcuts")
            tiles = [
                self._tile(
                    folder["name"], self._folder_icon(folder["apps"]),
                    f"Open folder {folder['name']}",
                    lambda i=index: self._open_folder(i),
                    lambda pos, i=index: self._show_folder_menu(i, pos),
                )
                for index, folder in enumerate(folders)
            ]
            tiles += [self._app_tile(p) for p in clean_paths(self.config.get("apps"))]
        else:
            title = folders[self.folder]["name"]
            tiles = [self._app_tile(p) for p in folders[self.folder]["apps"]]

        self.back_button.setVisible(self.folder is not None)
        self.balance.setVisible(self.folder is not None)
        color = self.text_color or "#ffffff"
        self.title.setText(title)
        self.title.setFont(QFont("Segoe UI", 13, QFont.DemiBold))
        self.title.setStyleSheet(
            "QLineEdit { color: #dcffffff; background: transparent; border: none; "
            "font-family: 'Segoe UI'; font-size: 13pt; font-weight: 600; }"
        )
        self.back_button.setIcon(make_icon("back", color))
        self.back_button.setStyleSheet(
            f"QToolButton {{ color: {color}; background: transparent; border: none; }}"
        )

        tiles.append(self.add_button)
        for index, tile in enumerate(tiles):
            self.grid.addWidget(tile, index // self.GRID_COLUMNS, index % self.GRID_COLUMNS)
            tile.show()

        rows = (len(tiles) + self.GRID_COLUMNS - 1) // self.GRID_COLUMNS
        self.content_h = (
            2 * self.MARGIN + self.HEADER_H + self.SPACING
            + rows * self.TILE_H + (rows - 1) * self.SPACING
        )
        self.resize(self.content_w, self.content_h)
        self._set_height(self.content_h)
        self.page.layout().activate()
        self.shown = self._state()

    def _set_height(self, height):
        self.content_h = height
        self.resize(self.content_w, height)
        self.content.setGeometry(0, 0, self.content_w, height)
        self.page.setGeometry(0, 0, self.content_w, height)
        self.apply_shape()

    # -- folder animation ---------------------------------------------------

    def _snapshot(self):
        pixmap = QPixmap(self.page.size())
        pixmap.fill(Qt.transparent)
        self.page.render(pixmap, QPoint(), QRegion(), QWidget.DrawChildren)
        return pixmap

    def _tile_rect(self, index):
        item = self.grid.itemAt(index)
        if item is None:
            return QRect(self.content_w // 2 - 22, self.content_h // 2 - 22, 44, 44)
        return item.widget().geometry().adjusted(9, 2, -9, -22)

    def _open_folder(self, index, animate=True):
        """Open folder ``index``, or go home when it is None."""
        self._finish_edit(True)
        self._end_animation()
        previous = self.folder
        opening = index is not None
        if not animate or self.expand < 0.99 or opening == (previous is not None):
            self.folder = index
            self._populate()
            return

        before, before_h = self._snapshot(), self.content_h
        tile = self._tile_rect(index) if opening else None
        self.folder = index
        self._populate()
        after, after_h = self._snapshot(), self.content_h
        if not opening:
            tile = self._tile_rect(previous)

        home, folder = (before, after) if opening else (after, before)
        home_h, folder_h = (before_h, after_h) if opening else (after_h, before_h)
        tallest = max(home_h, folder_h)
        self.page.hide()
        self.zoom = _FolderZoom(self.content, home, folder, tile)
        self.zoom.setGeometry(0, 0, self.content_w, tallest)
        self.zoom.amount = 0.0 if opening else 1.0
        self.zoom.show()
        self.resize(self.content_w, tallest)
        self.content.setGeometry(0, 0, self.content_w, tallest)

        def step(amount):
            self.zoom.amount = amount
            self.content_h = round(home_h + (folder_h - home_h) * amount)
            self.apply_shape()
            self.zoom.update()

        self.animation = QVariantAnimation(self)
        self.animation.setStartValue(0.0 if opening else 1.0)
        self.animation.setEndValue(1.0 if opening else 0.0)
        self.animation.setDuration(260 if opening else 220)
        self.animation.setEasingCurve(QEasingCurve.InOutCubic)
        self.animation.valueChanged.connect(step)
        self.final_height = after_h
        self.animation.finished.connect(self._end_animation)
        self.animation.start()

    def _end_animation(self):
        if self.animation is None:
            return
        animation, self.animation = self.animation, None
        animation.stop()
        animation.deleteLater()
        self.zoom.hide()
        self.zoom.deleteLater()
        self.zoom = None
        self.page.show()
        self._set_height(self.final_height)

    # -- naming inside the island -------------------------------------------

    def _make_editor(self):
        """A borderless name box laid exactly over the title.

        The island never accepts keyboard focus, and changing that on a
        translucent window stops Windows from drawing it, so the typing
        happens in this overlay and the island is left untouched.
        """
        editor = QLineEdit()
        editor.setWindowFlags(Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        editor.setAttribute(Qt.WA_TranslucentBackground)
        editor.setAlignment(Qt.AlignCenter)
        editor.setMaxLength(24)
        editor.installEventFilter(self)
        editor.returnPressed.connect(lambda: self._finish_edit(True))
        return editor

    def _start_edit(self):
        if self.editing:
            return
        self._end_animation()
        if self.editor is None:
            self.editor = self._make_editor()
        self.editing = True
        self.old_name = self.title.text()
        self.title.clear()
        self.editor.setStyleSheet(
            "QLineEdit { background: rgb(28,28,32); color: #ffffff; "
            "border: 1px solid rgba(255,255,255,90); border-radius: 8px; "
            "font-weight: 600; }"
        )
        self.editor.setFont(self.title.font())
        self.editor.setText(self.old_name)
        self.editor.setGeometry(QRect(self.title.mapToGlobal(QPoint(0, 0)), self.title.size()))
        self.editor.show()
        self.editor.raise_()
        self.editor.activateWindow()
        if sys.platform == "win32":
            ctypes.windll.user32.SetForegroundWindow(ctypes.c_void_p(int(self.editor.winId())))
        self.editor.setFocus(Qt.MouseFocusReason)
        self.editor.selectAll()

    def _finish_edit(self, keep):
        if not self.editing:
            return
        self.editing = False
        name = self.editor.text().strip()
        self.editor.hide()
        self.title.setText(self.old_name)
        if not keep or not name or name == self.old_name:
            return
        folder = self.folder
        if folder is None:
            self._change(lambda island: island.update(title=name))
        else:
            self._change(lambda island: island["folders"][folder].update(name=name))

    def eventFilter(self, watched, event):
        kind = event.type()
        if watched is self.title:
            if kind == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
                self._start_edit()
                return True
        elif watched is self.editor and self.editing:
            if kind == QEvent.KeyPress and event.key() == Qt.Key_Escape:
                self._finish_edit(False)
                return True
            if kind == QEvent.WindowDeactivate:
                QTimer.singleShot(0, lambda: self._finish_edit(True))
        return super().eventFilter(watched, event)

    def hideEvent(self, event):
        self._finish_edit(False)
        super().hideEvent(event)

    def _clicked_outside(self):
        if self.editing:
            self._finish_edit(True)
        elif self.folder is not None:
            self._open_folder(None)

    def _rename_folder(self, index):
        self._open_folder(index)
        QTimer.singleShot(300, self._start_edit)  # after the zoom finishes

    def _new_folder(self):
        """Create a folder, open it and put the cursor in its name, like Android."""
        self._change(lambda island: island["folders"].append({"name": "Folder", "apps": []}))
        self._rename_folder(len(clean_folders(self.config.get("folders"))) - 1)

    # -- saving -------------------------------------------------------------

    def _change(self, edit):
        """Apply ``edit(island_config)`` to the saved settings and redraw."""
        data = settings.load()
        islands = data.get("islands", [])
        if not islands and self.manager is not None:
            islands = copy.deepcopy(self.manager.get_configs())
            data["islands"] = islands
        island = next(
            (i for i in islands
             if i.get("id") == self.island_id and i.get("type") == "shortcuts"),
            None,
        )
        if island is None:
            QMessageBox.critical(self, "Could not save", "The shortcuts island is missing from the settings.")
            return
        island["apps"] = clean_paths(island.get("apps"))
        island["folders"] = clean_folders(island.get("folders"))
        edit(island)
        try:
            settings.save(data)
        except OSError as error:
            logger.exception("Could not save shortcuts")
            QMessageBox.critical(self, "Could not save", str(error))
            return
        for key in ("title", "apps", "folders"):
            if key in island:
                self.config[key] = copy.deepcopy(island[key])
        self._populate()

    def _delete_folder(self, index):
        """Delete the folder; its apps move back to the home view."""
        def edit(island):
            island["apps"] += island["folders"].pop(index)["apps"]

        self.folder = None
        self._change(edit)

    def _move_app(self, path, target):
        """Move an app to folder ``target``, or to the home view if None."""
        def edit(island):
            groups = [island["apps"]] + [f["apps"] for f in island["folders"]]
            for group in groups:
                group[:] = [p for p in group if not same_path(p, path)]
            groups[0 if target is None else target + 1].append(path)

        self._change(edit)

    def _remove_application(self, path):
        def edit(island):
            for group in [island["apps"]] + [f["apps"] for f in island["folders"]]:
                group[:] = [p for p in group if not same_path(p, path)]

        self._change(edit)

    def _save_application(self, path):
        if not os.path.isfile(path) and not os.path.isdir(path):
            QMessageBox.warning(self, "Item not found", "Choose an existing application, shortcut, or folder.")
            return
        path = os.path.abspath(path)
        existing = clean_paths(self.config.get("apps"))
        for folder in clean_folders(self.config.get("folders")):
            existing += folder["apps"]
        if any(same_path(p, path) for p in existing):
            QMessageBox.information(self, "Already added", "That application is already in the island.")
            return
        target = self.folder

        def edit(island):
            group = island["apps"] if target is None else island["folders"][target]["apps"]
            group.append(path)

        self._change(edit)

    # -- menus and actions --------------------------------------------------

    def _add_clicked(self):
        self._choose_item()

    def _choose_item(self):
        self._choose_application()

    def _show_folder_menu(self, index, position):
        menu = QMenu(self)
        menu.addAction("Rename", lambda: self._rename_folder(index))
        menu.addAction("Delete folder (keep apps)", lambda: self._delete_folder(index))
        menu.exec(position)

    def _show_app_menu(self, path, position):
        menu = QMenu(self)
        move = menu.addMenu("Move to")
        if self.folder is not None:
            move.addAction("Home", lambda: self._move_app(path, None))
        for index, folder in enumerate(clean_folders(self.config.get("folders"))):
            if index != self.folder:
                move.addAction(folder["name"].replace("&", "&&"),
                               lambda i=index: self._move_app(path, i))
        move.setEnabled(bool(move.actions()))
        menu.addAction("Remove", lambda: self._remove_application(path))
        menu.exec(position)

    def _choose_application(self):
        path, _ = QFileDialog.getOpenFileName(self, "Add application shortcut", "", "Applications (*.exe *.lnk);;All files (*)")
        if path:
            self._save_application(path)

    def _choose_windows_folder(self):
        path = QFileDialog.getExistingDirectory(self, "Add Windows Folder")
        if path:
            self._save_application(path)

    def _launch_application(self, path):
        try:
            os.startfile(path)
        except OSError as error:
            logger.exception("Could not launch shortcut %r", path)
            QMessageBox.warning(self, "Could not launch application", str(error))

    def closed_goal(self):
        return self.closed_w, self.closed_h
