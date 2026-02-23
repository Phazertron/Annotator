"""Click-drag tool for drawing bounding boxes."""
from __future__ import annotations

from typing import Optional, TYPE_CHECKING

from PyQt5.QtWidgets import QGraphicsRectItem
from PyQt5.QtGui import QPen, QColor, QBrush
from PyQt5.QtCore import QPointF, Qt, QRectF

from annotator.tools.base_tool import BaseTool
from annotator.models.annotation import Annotation

if TYPE_CHECKING:
    from annotator.main_window import MainWindow

MIN_BOX_SIZE = 5


class BoxDrawTool(BaseTool):
    def __init__(self, main_window: MainWindow, annotation_type_id: str,
                 parent_uid: Optional[str] = None):
        super().__init__(main_window, annotation_type_id)
        self.parent_uid = parent_uid
        self._start_pos: Optional[QPointF] = None
        self._rubber_band: Optional[QGraphicsRectItem] = None

    def activate(self):
        self.main_window.view.setCursor(Qt.CrossCursor)

    def deactivate(self):
        self._cleanup_rubber_band()
        self.main_window.view.setCursor(Qt.ArrowCursor)

    def mouse_press(self, event, scene_pos: QPointF):
        if event.button() != Qt.LeftButton:
            return
        self._start_pos = scene_pos
        type_def = self.main_window.schema.get_type(self.annotation_type_id)
        color = QColor(type_def.color)

        self._rubber_band = QGraphicsRectItem()
        pen = QPen(color, 1, Qt.DashLine)
        self._rubber_band.setPen(pen)
        fill = QColor(color)
        fill.setAlpha(40)
        self._rubber_band.setBrush(QBrush(fill))
        self._rubber_band.setZValue(100)
        self.main_window.scene.addItem(self._rubber_band)

    def mouse_move(self, event, scene_pos: QPointF):
        if self._start_pos and self._rubber_band:
            x = min(self._start_pos.x(), scene_pos.x())
            y = min(self._start_pos.y(), scene_pos.y())
            w = abs(scene_pos.x() - self._start_pos.x())
            h = abs(scene_pos.y() - self._start_pos.y())
            self._rubber_band.setRect(QRectF(x, y, w, h))

    def mouse_release(self, event, scene_pos: QPointF):
        if event.button() != Qt.LeftButton or not self._start_pos:
            return

        self._cleanup_rubber_band()

        x = min(self._start_pos.x(), scene_pos.x())
        y = min(self._start_pos.y(), scene_pos.y())
        w = abs(scene_pos.x() - self._start_pos.x())
        h = abs(scene_pos.y() - self._start_pos.y())
        self._start_pos = None

        # Clamp to parent bounds (if child) or image bounds
        parent_bounds = self.main_window.scene.parent_bounds(self.parent_uid)
        if parent_bounds:
            bx, by, bw, bh = parent_bounds
            x = max(bx, x)
            y = max(by, y)
            w = min(w, bx + bw - x)
            h = min(h, by + bh - y)
        else:
            bounds = self.main_window.scene.image_bounds()
            if bounds:
                _, _, img_w, img_h = bounds
                x = max(0, x)
                y = max(0, y)
                w = min(w, img_w - x)
                h = min(h, img_h - y)

        if w < MIN_BOX_SIZE or h < MIN_BOX_SIZE:
            return

        annotation = Annotation(
            type_id=self.annotation_type_id,
            parent_uid=self.parent_uid,
            x=x, y=y, w=w, h=h,
        )
        self.main_window.on_annotation_added(annotation)

    def _cleanup_rubber_band(self):
        if self._rubber_band:
            self.main_window.scene.removeItem(self._rubber_band)
            self._rubber_band = None
