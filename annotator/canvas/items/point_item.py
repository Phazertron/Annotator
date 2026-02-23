"""Moveable point annotation item with optional color swatch."""
from __future__ import annotations

from PyQt5.QtWidgets import QGraphicsEllipseItem, QGraphicsItem
from PyQt5.QtGui import QPen, QColor, QBrush, QPainter
from PyQt5.QtCore import QRectF, QPointF, Qt

from annotator.models.annotation import Annotation
from annotator.models.schema import AnnotationTypeDef


class PointAnnotationItem(QGraphicsEllipseItem):
    """Selectable, moveable point marker (circle) on the canvas."""

    def __init__(self, annotation: Annotation, type_def: AnnotationTypeDef):
        super().__init__()
        self.annotation = annotation
        self.type_def = type_def
        self._radius = type_def.radius
        self._display_scale = 1.0

        color = QColor(type_def.color)
        self.setPen(QPen(color, 2))
        self.setBrush(QBrush(color))

        self.setFlag(QGraphicsItem.ItemIsSelectable, True)
        self.setFlag(QGraphicsItem.ItemIsMovable, True)
        self.setFlag(QGraphicsItem.ItemSendsGeometryChanges, True)
        self.setZValue(2)

        self.sync_from_annotation()

    @property
    def _effective_radius(self) -> float:
        return self._radius * self._display_scale

    def update_display_scale(self, scale: float):
        self._display_scale = scale
        self.prepareGeometryChange()
        self.sync_from_annotation()

    def sync_from_annotation(self):
        r = self._effective_radius
        self.setPos(self.annotation.x - r, self.annotation.y - r)
        self.setRect(QRectF(0, 0, r * 2, r * 2))

    def sync_to_annotation(self):
        r = self._effective_radius
        pos = self.pos()
        self.annotation.x = pos.x() + r
        self.annotation.y = pos.y() + r

    @property
    def _swatch_size(self) -> int:
        return max(12, int(self._effective_radius * 2))

    def boundingRect(self) -> QRectF:
        r = self._effective_radius
        s = self._swatch_size
        base = QRectF(0, 0, r * 2, r * 2)
        if self.annotation.sampled_color:
            base = base.united(QRectF(r * 2 + 2, -1, s, s))
        return base.adjusted(-2, -2, 2, 2)

    def paint(self, painter: QPainter, option, widget=None):
        super().paint(painter, option, widget)
        if self.annotation.sampled_color:
            cr, cg, cb = self.annotation.sampled_color
            painter.setBrush(QBrush(QColor(cr, cg, cb)))
            painter.setPen(QPen(Qt.white, 1))
            r = self._effective_radius
            s = self._swatch_size
            painter.drawRect(int(r * 2 + 2), 0, s, s)

    def _get_clamp_bounds(self):
        """Return (min_x, min_y, max_x, max_y) for clamping the point center."""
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
                r = self._effective_radius
                # value is the item pos (top-left of circle), center = pos + r
                cx = max(min_x, min(value.x() + r, max_x)) - r
                cy = max(min_y, min(value.y() + r, max_y)) - r
                return QPointF(cx, cy)
        elif change == QGraphicsItem.ItemSelectedChange:
            color = QColor(self.type_def.color)
            if value:
                self.setPen(QPen(color, 3))
            else:
                self.setPen(QPen(color, 2))
        return super().itemChange(change, value)
