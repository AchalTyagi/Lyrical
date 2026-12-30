"""The list of hearted songs, with search and remove."""

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QPushButton, QVBoxLayout,
)

from core import favorites


class FavoritesCard(QGroupBox):
    def __init__(self):
        super().__init__("Favorite songs")
        layout = QVBoxLayout(self)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search your favorites")
        self.search.textChanged.connect(self._filter)
        self.list = QListWidget()
        self.list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.list.setMinimumHeight(180)
        self.list.itemSelectionChanged.connect(self._update_button)
        self.note = QLabel()
        self.note.setObjectName("muted")
        self.remove_button = QPushButton("Remove selected")
        self.remove_button.clicked.connect(self.remove_selected)
        row = QHBoxLayout()
        row.addWidget(self.note, 1)
        row.addWidget(self.remove_button)
        layout.addWidget(self.search)
        layout.addWidget(self.list)
        layout.addLayout(row)

        self.shown = None
        self.timer = QTimer(self)  # songs can be hearted while this is open
        self.timer.timeout.connect(self.refresh)
        self.refresh()

    def refresh(self):
        songs = favorites.all_songs()
        if songs == self.shown:
            return
        self.shown = songs
        self.list.clear()
        for key, label in songs:
            item = QListWidgetItem(label)
            item.setData(Qt.UserRole, key)
            self.list.addItem(item)
        self._filter(self.search.text())

    def _filter(self, text):
        wanted = text.strip().casefold()
        for index in range(self.list.count()):
            item = self.list.item(index)
            item.setHidden(wanted not in item.text().casefold())
        self._update_button()

    def _selected(self):
        return [i for i in self.list.selectedItems() if not i.isHidden()]

    def _update_button(self):
        self.remove_button.setEnabled(bool(self._selected()))
        count = self.list.count()
        self.note.setText(
            f"{count} saved" if count else "Heart a song on the Music Island to add it."
        )

    def remove_selected(self):
        favorites.remove([item.data(Qt.UserRole) for item in self._selected()])
        self.refresh()

    def showEvent(self, event):
        self.refresh()
        self.timer.start(2000)
        super().showEvent(event)

    def hideEvent(self, event):
        self.timer.stop()
        super().hideEvent(event)
