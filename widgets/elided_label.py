from PySide6.QtCore import Qt
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import QLabel
class ElidedLabel(QLabel):
    def __init__(self, parent):
        super().__init__(parent)
        self.full_text = None
    def set_full_text(self, text):
        if text == self.full_text:
            return
        self.full_text = text
        self.setText(QFontMetrics(self.font()).elidedText(text, Qt.ElideRight, self.width()))
    def change_font(self, font):
        self.setFont(font)
        text, self.full_text = self.full_text, None
        self.set_full_text(text or "")
