"""Standalone window for reading Lyrical application log files."""

import glob
import os
import sys
from PySide6.QtWidgets import (QApplication, QHBoxLayout, QMainWindow, QMessageBox, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget)
from PySide6.QtCore import QTimer
from core.logging_config import LOG_PATH


class LogViewer(QMainWindow):

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Lyrical Application Logs")
        self.resize(900, 600)

        root = QWidget()
        layout = QVBoxLayout(root)
        layout.setContentsMargins(12, 12, 12, 12)

        controls = QHBoxLayout()
        refresh = QPushButton("Refresh")
        refresh.clicked.connect(self.refresh_logs)
        copy_button = QPushButton("Copy")
        copy_button.clicked.connect(self.copy_logs)
        clear_button = QPushButton("Clear logs")
        clear_button.clicked.connect(self.clear_logs)
        folder_button = QPushButton("Open log folder")
        folder_button.clicked.connect(self.open_log_folder)
        controls.addWidget(refresh)
        controls.addWidget(copy_button)
        controls.addWidget(clear_button)
        controls.addWidget(folder_button)
        controls.addStretch()
        layout.addLayout(controls)

        self.editor = QPlainTextEdit()
        self.editor.setReadOnly(True)
        self.editor.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.editor.setPlaceholderText("No application log entries were found.")
        layout.addWidget(self.editor)
        self.setCentralWidget(root)

        self.refresh_logs()
        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self.refresh_logs)
        self.timer.start()

    def refresh_logs(self):
        pattern = LOG_PATH + "*"
        paths = sorted(glob.glob(pattern), key=self._log_order)
        text = []
        for path in paths:
            try:
                with open(path, "r", encoding="utf-8", errors="replace") as file:
                    content = file.read()
                if content:
                    heading = os.path.basename(path)
                    text.append(f"===== {heading} =====\n{content}")
            except OSError:
                continue

        value = "\n".join(text)
        if value == self.editor.toPlainText():
            return
        self.editor.setPlainText(value)
        scrollbar = self.editor.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    @staticmethod
    def _log_order(path):
        if path == LOG_PATH:
            return (2, "")
        suffix = path[len(LOG_PATH):].lstrip(".")
        try:
            number = int(suffix)
            return (1, -number)
        except (TypeError, ValueError):
            return (2, suffix)

    def copy_logs(self):
        QApplication.clipboard().setText(self.editor.toPlainText())

    def clear_logs(self):
        answer = QMessageBox.question(self, "Clear application logs?", "This permanently removes the active log and all rotated log copies.", QMessageBox.Yes | QMessageBox.No, QMessageBox.No,)
        if answer != QMessageBox.Yes:
            return

        removed = False
        for path in glob.glob(LOG_PATH + "*"):
            try:
                if path == LOG_PATH:
                    with open(path, "w", encoding="utf-8"):
                        pass
                else:
                    os.remove(path)
                removed = True
            except OSError:
                continue

        self.refresh_logs()
        if removed:
            QMessageBox.information(self,"Logs cleared", "Application log files were cleared.")

    def open_log_folder(self):
        folder = os.path.dirname(LOG_PATH)
        os.makedirs(folder, exist_ok=True)
        os.startfile(folder)


def main():
    app = QApplication.instance() or QApplication(sys.argv)
    viewer = LogViewer()
    viewer.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
