"""Graphics view with zoom/pan and tool delegation."""
from __future__ import annotations

from typing import Optional, TYPE_CHECKING

from PyQt5.QtWidgets import QGraphicsView
from PyQt5.QtGui import QPainter, QTransform
from PyQt5.QtCore import Qt, QPoint, pyqtSignal

if TYPE_CHECKING:
    from annotator.tools.base_tool import BaseTool
    from annotator.canvas.graphics_scene import AnnotationGraphicsScene


class AnnotationGraphicsView(QGraphicsView):
    ZOOM_IN_FACTOR = 1.15
    ZOOM_OUT_FACTOR = 1.0 / 1.15
    zoom_changed = pyqtSignal(float)  # current zoom factor

    def __init__(self, scene: AnnotationGraphicsScene, parent=None):
        super().__init__(scene, parent)
        self._zoom_factor = 1.0
        self._fitted = True  # True when at fit-to-view baseline
        self._active_tool: Optional[BaseTool] = None
        self._panning = False
        self._pan_start = QPoint()
        self._view_rotation = 0  # Display rotation in degrees

        self.setRenderHint(QPainter.Antialiasing)
        self.setRenderHint(QPainter.SmoothPixmapTransform)
        self.setDragMode(QGraphicsView.NoDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.AnchorUnderMouse)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setBackgroundBrush(Qt.darkGray)

    def set_tool(self, tool: Optional[BaseTool]):
        if self._active_tool:
            self._active_tool.deactivate()
        self._active_tool = tool
        if tool:
            tool.activate()

    def set_rotation(self, degrees: int):
        """Set the display rotation (0, 90, 180, 270) and refit."""
        self._view_rotation = degrees % 360
        self.fit_image()

    def fit_image(self):
        rect = self.sceneRect()
        if rect.isEmpty():
            return
        self.resetTransform()
        if self._view_rotation:
            self.rotate(self._view_rotation)
        self.fitInView(rect, Qt.KeepAspectRatio)
        # Extract scale factor from the combined transform
        t = self.transform()
        self._zoom_factor = (t.m11() ** 2 + t.m12() ** 2) ** 0.5
        self._fitted = True
        self.zoom_changed.emit(self._zoom_factor)

    def wheelEvent(self, event):
        if event.angleDelta().y() > 0:
            factor = self.ZOOM_IN_FACTOR
        else:
            factor = self.ZOOM_OUT_FACTOR
        self._zoom_factor *= factor
        self._fitted = False
        self.scale(factor, factor)
        self.zoom_changed.emit(self._zoom_factor)

    def mousePressEvent(self, event):
        # Middle button or Ctrl+Left -> pan
        if event.button() == Qt.MiddleButton or (
            event.button() == Qt.LeftButton
            and event.modifiers() & Qt.ControlModifier
        ):
            self._panning = True
            self._pan_start = event.pos()
            self.setCursor(Qt.ClosedHandCursor)
            event.accept()
            return

        if self._active_tool:
            scene_pos = self.mapToScene(event.pos())
            self._active_tool.mouse_press(event, scene_pos)
            # If tool uses pass-through, also let QGraphicsView handle it
            # (enables built-in item selection/movement)
            if self._active_tool.pass_through:
                super().mousePressEvent(event)
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._panning:
            delta = event.pos() - self._pan_start
            self._pan_start = event.pos()
            self.horizontalScrollBar().setValue(
                self.horizontalScrollBar().value() - delta.x()
            )
            self.verticalScrollBar().setValue(
                self.verticalScrollBar().value() - delta.y()
            )
            event.accept()
            return

        if self._active_tool:
            scene_pos = self.mapToScene(event.pos())
            self._active_tool.mouse_move(event, scene_pos)
            if self._active_tool.pass_through:
                super().mouseMoveEvent(event)
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._panning and event.button() in (Qt.MiddleButton, Qt.LeftButton):
            self._panning = False
            self.setCursor(Qt.ArrowCursor)
            event.accept()
            return

        if self._active_tool:
            scene_pos = self.mapToScene(event.pos())
            self._active_tool.mouse_release(event, scene_pos)
            if self._active_tool.pass_through:
                super().mouseReleaseEvent(event)
        else:
            super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        if self._active_tool:
            handled = self._active_tool.key_press(event)
            if handled:
                return
        super().keyPressEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._fitted:
            self.fit_image()
