"""Moveable bounding box annotation item with resize handles."""
from __future__ import annotations

from PyQt5.QtWidgets import QGraphicsRectItem, QGraphicsItem
from PyQt5.QtGui import QPen, QColor, QBrush
from PyQt5.QtCore import QRectF, QPointF

from annotator.models.annotation import Annotation
from annotator.models.schema import AnnotationTypeDef
from annotator.canvas.items.resize_handle import ResizeHandle, HandlePosition


class BoxAnnotationItem(QGraphicsRectItem):
    """Selectable, moveable bounding box on the canvas."""

    def __init__(self, annotation: Annotation, type_def: AnnotationTypeDef):
        super().__init__()
        self.annotation = annotation
        self.type_def = type_def
        self._display_scale = 1.0

        color = QColor(type_def.color)
        self.setPen(QPen(color, 2))
        fill = QColor(color)
        fill.setAlpha(30)
        self.setBrush(QBrush(fill))

        self.setFlag(QGraphicsItem.ItemIsSelectable, True)
        self.setFlag(QGraphicsItem.ItemIsMovable, True)
        self.setFlag(QGraphicsItem.ItemSendsGeometryChanges, True)
        self.setZValue(1)

        # Create resize handles (hidden until selected)
        self._handles: list[ResizeHandle] = []
        for pos in HandlePosition:
            handle = ResizeHandle(pos, self)
            handle.setVisible(False)
            self._handles.append(handle)

        self.sync_from_annotation()

    def sync_from_annotation(self):
        self.setPos(self.annotation.x, self.annotation.y)
        self.setRect(QRectF(0, 0, self.annotation.w, self.annotation.h))
        self.update_handles()

    def sync_to_annotation(self):
        pos = self.pos()
        self.annotation.x = pos.x()
        self.annotation.y = pos.y()
        rect = self.rect()
        self.annotation.w = rect.width()
        self.annotation.h = rect.height()

    def update_handles(self):
        for handle in self._handles:
            handle.update_position()

    def update_display_scale(self, scale: float):
        self._display_scale = scale
        color = QColor(self.type_def.color)
        base_width = 3 if self.isSelected() else 2
        self.setPen(QPen(color, max(1, base_width * scale)))

    def _get_clamp_bounds(self):
        """Return (min_x, min_y, max_x, max_y) for clamping this box."""
        scene = self.scene()
        if not scene or not hasattr(scene, "parent_bounds"):
            return None
        # Use parent bounds if this is a child annotation
        pb = scene.parent_bounds(self.annotation.parent_uid)
        if pb:
            bx, by, bw, bh = pb
            return (bx, by, bx + bw, by + bh)
        # Otherwise use image bounds
        ib = scene.image_bounds()
        if ib:
            _, _, img_w, img_h = ib
            return (0, 0, img_w, img_h)
        return None

    def itemChange(self, change, value):
        if change == QGraphicsItem.ItemPositionChange:
            bounds = self._get_clamp_bounds()
            if bounds:
                min_x, min_y, max_x, max_y = bounds
                r = self.rect()
                x = max(min_x, min(value.x(), max_x - r.width()))
                y = max(min_y, min(value.y(), max_y - r.height()))
                return QPointF(x, y)
        elif change == QGraphicsItem.ItemSelectedChange:
            color = QColor(self.type_def.color)
            base_width = 3 if value else 2
            self.setPen(QPen(color, max(1, base_width * self._display_scale)))
            # Show/hide resize handles on selection
            for handle in self._handles:
                handle.setVisible(bool(value))
            if value:
                self.update_handles()
        return super().itemChange(change, value)
