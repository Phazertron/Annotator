"""Abstract base tool interface."""
from __future__ import annotations

from typing import TYPE_CHECKING

from PyQt5.QtCore import QPointF
from PyQt5.QtGui import QMouseEvent

if TYPE_CHECKING:
    from annotator.main_window import MainWindow


class BaseTool:
    # If True, mouse events are also forwarded to QGraphicsView's default handler
    # (enables built-in item selection and movement).
    pass_through = False

    def __init__(self, main_window: MainWindow, annotation_type_id: str = ""):
        self.main_window = main_window
        self.annotation_type_id = annotation_type_id

    def activate(self):
        pass

    def deactivate(self):
        pass

    def mouse_press(self, event: QMouseEvent, scene_pos: QPointF):
        pass

    def mouse_move(self, event: QMouseEvent, scene_pos: QPointF):
        pass

    def mouse_release(self, event: QMouseEvent, scene_pos: QPointF):
        pass

    def key_press(self, event) -> bool:
        """Return True if the event was handled."""
        return False
