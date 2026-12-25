"""ElidedLabel — a QLabel that replaces overflowing text with an ellipsis."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import QLabel


class ElidedLabel(QLabel):
    """Label that keeps a full tooltip while painting only the visible ellipsized text."""
    """Keep a full string while displaying only the part that fits."""

    def __init__(self, parent):
        super().__init__(parent)
        self.full_text = None

    def set_full_text(self, text):
        """Store the original text and redraw a width-safe shortened version."""
        if text == self.full_text:
            return
        self.full_text = text
        self.setText(
            QFontMetrics(self.font()).elidedText(text, Qt.ElideRight, self.width())
        )

    def change_font(self, font):
        self.setFont(font)
        text, self.full_text = self.full_text, None
        self.set_full_text(text or "")
