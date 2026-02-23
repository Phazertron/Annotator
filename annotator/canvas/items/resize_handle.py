"""Resize handles for box annotation items."""
from __future__ import annotations

from enum import Enum
from typing import TYPE_CHECKING

from PyQt5.QtWidgets import QGraphicsRectItem, QGraphicsItem
from PyQt5.QtGui import QPen, QColor, QBrush
from PyQt5.QtCore import QRectF, Qt, QPointF

if TYPE_CHECKING:
    from annotator.canvas.items.box_item import BoxAnnotationItem


class HandlePosition(Enum):
    TOP_LEFT = "tl"
    TOP_CENTER = "tc"
    TOP_RIGHT = "tr"
    MIDDLE_LEFT = "ml"
    MIDDLE_RIGHT = "mr"
    BOTTOM_LEFT = "bl"
    BOTTOM_CENTER = "bc"
    BOTTOM_RIGHT = "br"


class ResizeHandle(QGraphicsRectItem):
    HANDLE_SIZE = 8

    def __init__(self, position: HandlePosition, parent: BoxAnnotationItem):
        super().__init__(parent)
        self.position = position
        self._parent_box = parent

        self.setFlag(QGraphicsItem.ItemIsMovable, False)
        self.setFlag(QGraphicsItem.ItemIgnoresTransformations, True)

        half = self.HANDLE_SIZE / 2
        self.setRect(QRectF(-half, -half, self.HANDLE_SIZE, self.HANDLE_SIZE))

        color = QColor(parent.type_def.color)
        self.setPen(QPen(color.darker(150), 1))
        self.setBrush(QBrush(Qt.white))
        self.setZValue(10)
        self.setCursor(self._cursor_for_position())
        self.setAcceptHoverEvents(True)

        self._dragging = False
        self._drag_start_scene_pos = QPointF()
        self._drag_start_rect = QRectF()
        self._drag_start_box_pos = QPointF()
        self._old_ann_x = 0.0
        self._old_ann_y = 0.0
        self._old_ann_w = 0.0
        self._old_ann_h = 0.0

    def _cursor_for_position(self):
        diag = {HandlePosition.TOP_LEFT, HandlePosition.BOTTOM_RIGHT}
        anti_diag = {HandlePosition.TOP_RIGHT, HandlePosition.BOTTOM_LEFT}
        horiz = {HandlePosition.MIDDLE_LEFT, HandlePosition.MIDDLE_RIGHT}
        if self.position in diag:
            return Qt.SizeFDiagCursor
        elif self.position in anti_diag:
            return Qt.SizeBDiagCursor
        elif self.position in horiz:
            return Qt.SizeHorCursor
        return Qt.SizeVerCursor

    def update_position(self):
        """Position this handle at the correct point on the parent box."""
        rect = self._parent_box.rect()
        x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
        pos_map = {
            HandlePosition.TOP_LEFT: (x, y),
            HandlePosition.TOP_CENTER: (x + w / 2, y),
            HandlePosition.TOP_RIGHT: (x + w, y),
            HandlePosition.MIDDLE_LEFT: (x, y + h / 2),
            HandlePosition.MIDDLE_RIGHT: (x + w, y + h / 2),
            HandlePosition.BOTTOM_LEFT: (x, y + h),
            HandlePosition.BOTTOM_CENTER: (x + w / 2, y + h),
            HandlePosition.BOTTOM_RIGHT: (x + w, y + h),
        }
        px, py = pos_map[self.position]
        self.setPos(px, py)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._dragging = True
            self._drag_start_scene_pos = event.scenePos()
            self._drag_start_rect = QRectF(self._parent_box.rect())
            self._drag_start_box_pos = QPointF(self._parent_box.pos())
            ann = self._parent_box.annotation
            self._old_ann_x = ann.x
            self._old_ann_y = ann.y
            self._old_ann_w = ann.w
            self._old_ann_h = ann.h
            event.accept()

    def mouseMoveEvent(self, event):
        if not self._dragging:
            return
        delta = event.scenePos() - self._drag_start_scene_pos
        self._resize_parent(delta)
        event.accept()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self._dragging:
            self._dragging = False
            self._parent_box.sync_to_annotation()
            ann = self._parent_box.annotation
            # Emit resize signal through scene
            scene = self._parent_box.scene()
            if scene and hasattr(scene, "annotation_resized"):
                scene.annotation_resized.emit(
                    ann.uid,
                    self._old_ann_x, self._old_ann_y,
                    self._old_ann_w, self._old_ann_h,
                    ann.x, ann.y, ann.w, ann.h,
                )
            event.accept()

    def _resize_parent(self, delta: QPointF):
        r = QRectF(self._drag_start_rect)
        pos = QPointF(self._drag_start_box_pos)
        dx, dy = delta.x(), delta.y()
        MIN = 5

        # Left edge handles
        if self.position in (
            HandlePosition.TOP_LEFT, HandlePosition.MIDDLE_LEFT, HandlePosition.BOTTOM_LEFT
        ):
            new_w = r.width() - dx
            if new_w >= MIN:
                pos.setX(pos.x() + dx)
                r.setWidth(new_w)

        # Right edge handles
        if self.position in (
            HandlePosition.TOP_RIGHT, HandlePosition.MIDDLE_RIGHT, HandlePosition.BOTTOM_RIGHT
        ):
            new_w = r.width() + dx
            if new_w >= MIN:
                r.setWidth(new_w)

        # Top edge handles
        if self.position in (
            HandlePosition.TOP_LEFT, HandlePosition.TOP_CENTER, HandlePosition.TOP_RIGHT
        ):
            new_h = r.height() - dy
            if new_h >= MIN:
                pos.setY(pos.y() + dy)
                r.setHeight(new_h)

        # Bottom edge handles
        if self.position in (
            HandlePosition.BOTTOM_LEFT, HandlePosition.BOTTOM_CENTER, HandlePosition.BOTTOM_RIGHT
        ):
            new_h = r.height() + dy
            if new_h >= MIN:
                r.setHeight(new_h)

        # Clamp to parent bounds or image bounds
        bounds = self._parent_box._get_clamp_bounds()
        if bounds:
            min_x, min_y, max_x, max_y = bounds
            # Clamp left/top
            if pos.x() < min_x:
                r.setWidth(r.width() + (pos.x() - min_x))
                pos.setX(min_x)
            if pos.y() < min_y:
                r.setHeight(r.height() + (pos.y() - min_y))
                pos.setY(min_y)
            # Clamp right/bottom
            if pos.x() + r.width() > max_x:
                r.setWidth(max_x - pos.x())
            if pos.y() + r.height() > max_y:
                r.setHeight(max_y - pos.y())
            # Enforce min size after clamping
            if r.width() < MIN or r.height() < MIN:
                return

        self._parent_box.setPos(pos)
        self._parent_box.setRect(r)
        self._parent_box.update_handles()
