"""Clock island that hosts a selectable clock face."""

from core.base import BaseIsland
from widgets.clock_faces import CLOCK_FACE_NAMES, ClockFaceWidget


class ClockIsland(BaseIsland):

    FACES = CLOCK_FACE_NAMES

    def __init__(self, island_id, config):
        self.content_w = config.get("open_width", 260)
        self.content_h = config.get("open_height", 180)
        self.content = None
        self.face_widget = None
        self.clock_face = config.get("clock_face", "digital")
        self.clock_gap = config.get("clock_gap", 10)
        super().__init__(island_id, "clock", config)

    def build(self):
        if self.content is None:
            super().build()
        self.content.setGeometry(0, 0, self.content_w, self.content_h)
        self._build_face()

    def _build_face(self):
        self.face_widget = ClockFaceWidget(self.content, self.clock_face, self.text_color or "#ffffff")
        self.face_widget.setGeometry(0, 0, self.content_w, self.content_h)
        self.face_widget.show()

    def apply_text_color(self, name):
        if name == self.text_color:
            return
        self.text_color = name
        if self.face_widget is not None:
            self.face_widget.set_color(name)

    def closed_goal(self):
        return self.closed_w, self.closed_h

    def apply_settings(self):
        new_face = self.config.get("clock_face", "digital")
        if new_face not in self.FACES:
            new_face = "digital"
        face_changed = new_face != self.clock_face
        self.clock_face = new_face
        if face_changed:
            self._rebuild_face()
            self.text_color = None

        super().apply_settings()
        self.clock_gap = self.config.get("clock_gap", 10)
        self.content_w = self.config.get("open_width", 260)
        if self.is_open:
            self.resize(self.content_w, self.content_h)
            self.content.setGeometry(0, 0, self.content_w, self.content_h)

    def _rebuild_face(self):
        if self.face_widget is not None:
            self.face_widget.timer.stop()
            self.face_widget.hide()
            self.face_widget.deleteLater()
            self.face_widget = None
        self.content.setGeometry(0, 0, self.content_w, self.content_h)
        self._build_face()
