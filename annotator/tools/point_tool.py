"""Click-to-place point annotation tool with optional color sampling."""
from __future__ import annotations

from typing import Optional, TYPE_CHECKING

from PyQt5.QtCore import QPointF, Qt, QPoint
from PyQt5.QtGui import QCursor, QPixmap, QPainter, QPen, QColor

from annotator.tools.base_tool import BaseTool
from annotator.models.annotation import Annotation


def _make_dot_cursor() -> QCursor:
    """Create a small dot + crosshair cursor for precise point placement."""
    size = 21
    px = QPixmap(size, size)
    px.fill(Qt.transparent)
    p = QPainter(px)
    p.setRenderHint(QPainter.Antialiasing)
    center = size // 2
    # Thin crosshair lines
    p.setPen(QPen(Qt.white, 1))
    p.drawLine(center, 0, center, center - 4)
    p.drawLine(center, center + 4, center, size - 1)
    p.drawLine(0, center, center - 4, center)
    p.drawLine(center + 4, center, size - 1, center)
    # Center dot
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(255, 80, 80))
    p.drawEllipse(center - 2, center - 2, 5, 5)
    p.end()
    return QCursor(px, center, center)

if TYPE_CHECKING:
    from annotator.main_window import MainWindow


class PointPlaceTool(BaseTool):
    def __init__(self, main_window: MainWindow, annotation_type_id: str,
                 parent_uid: Optional[str] = None):
        super().__init__(main_window, annotation_type_id)
        self.parent_uid = parent_uid

    _dot_cursor = None

    def activate(self):
        if PointPlaceTool._dot_cursor is None:
            PointPlaceTool._dot_cursor = _make_dot_cursor()
        self.main_window.view.setCursor(PointPlaceTool._dot_cursor)

    def deactivate(self):
        self.main_window.view.setCursor(Qt.ArrowCursor)

    def mouse_press(self, event, scene_pos: QPointF):
        if event.button() != Qt.LeftButton:
            return

        type_def = self.main_window.schema.get_type(self.annotation_type_id)

        # Enforce max count per parent
        if type_def.max_count is not None and self.parent_uid:
            existing = self.main_window.current_annotations.get_children(self.parent_uid)
            same_type = [a for a in existing if a.type_id == self.annotation_type_id]
            if len(same_type) >= type_def.max_count:
                self.main_window.statusBar().showMessage(
                    f"Maximum {type_def.max_count} {type_def.label} per parent reached", 3000
                )
                return

        px, py = scene_pos.x(), scene_pos.y()

        # Clamp to parent bounds if child annotation
        parent_bounds = self.main_window.scene.parent_bounds(self.parent_uid)
        if parent_bounds:
            bx, by, bw, bh = parent_bounds
            px = max(bx, min(px, bx + bw))
            py = max(by, min(py, by + bh))
        else:
            # Clamp to image bounds
            bounds = self.main_window.scene.image_bounds()
            if bounds:
                _, _, img_w, img_h = bounds
                px = max(0, min(px, img_w))
                py = max(0, min(py, img_h))

        annotation = Annotation(
            type_id=self.annotation_type_id,
            parent_uid=self.parent_uid,
            x=px,
            y=py,
        )

        # Color sampling - check per-annotation flags on parent
        if type_def.sample_color:
            skip_color = False
            if self.parent_uid:
                parent_ann = self.main_window.current_annotations.find_by_uid(self.parent_uid)
                if parent_ann:
                    parent_type = self.main_window.schema.get_type(parent_ann.type_id)
                    for aflag in parent_type.annotation_flags:
                        if aflag.disables_color_sampling and parent_ann.flags.get(aflag.id, aflag.default):
                            skip_color = True
                            break
            if not skip_color:
                rgb = self.main_window.scene.sample_pixel_color(
                    int(scene_pos.x()), int(scene_pos.y())
                )
                if rgb:
                    annotation.sampled_color = rgb

        self.main_window.on_annotation_added(annotation)
