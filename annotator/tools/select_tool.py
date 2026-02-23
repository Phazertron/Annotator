"""Select tool: click to select, drag to move, arrow keys to nudge."""
from __future__ import annotations

from typing import Optional, TYPE_CHECKING

from PyQt5.QtCore import QPointF, Qt

from annotator.tools.base_tool import BaseTool
from annotator.canvas.items.box_item import BoxAnnotationItem
from annotator.canvas.items.point_item import PointAnnotationItem

if TYPE_CHECKING:
    from annotator.main_window import MainWindow


class SelectTool(BaseTool):
    # Let QGraphicsView handle selection and item dragging natively
    pass_through = True

    def __init__(self, main_window: MainWindow):
        super().__init__(main_window, annotation_type_id="")
        # Track annotation-level coords (not item pos) to avoid offset bugs
        self._tracked_ann_coords: dict[str, tuple[float, float]] = {}  # uid -> (old_ann_x, old_ann_y)

    def activate(self):
        self.main_window.view.setCursor(Qt.ArrowCursor)

    def mouse_press(self, event, scene_pos: QPointF):
        if event.button() != Qt.LeftButton:
            return
        # Snapshot annotation-level coords before the move
        self._tracked_ann_coords.clear()
        item = self.main_window.scene.itemAt(scene_pos, self.main_window.view.transform())
        if item and isinstance(item, (BoxAnnotationItem, PointAnnotationItem)):
            # Track annotation coords (not item pos, which has radius offset for points)
            self._tracked_ann_coords[item.annotation.uid] = (
                item.annotation.x, item.annotation.y
            )
            # Sync with annotation tree
            self.main_window.annotation_tree.select_annotation(item.annotation.uid)
            # Set as active parent if it has children
            type_def = self.main_window.schema.get_type(item.annotation.type_id)
            if type_def.children:
                self.main_window.set_active_parent(item.annotation.uid)
            elif item.annotation.parent_uid:
                self.main_window.set_active_parent(item.annotation.parent_uid)
        else:
            self.main_window.set_active_parent(None)

    def mouse_release(self, event, scene_pos: QPointF):
        if event.button() != Qt.LeftButton:
            return
        # Check if any tracked items actually moved
        for uid, (old_ax, old_ay) in self._tracked_ann_coords.items():
            item = self.main_window.scene.get_item(uid)
            if item:
                item.sync_to_annotation()
                new_ax, new_ay = item.annotation.x, item.annotation.y
                if new_ax != old_ax or new_ay != old_ay:
                    self.main_window.on_annotation_moved(
                        uid, old_ax, old_ay, new_ax, new_ay,
                    )
        self._tracked_ann_coords.clear()

    def key_press(self, event) -> bool:
        selected = self.main_window.scene.selectedItems()
        if not selected:
            return False

        delta = 10 if event.modifiers() & Qt.ShiftModifier else 1
        dx, dy = 0, 0
        if event.key() == Qt.Key_Left:
            dx = -delta
        elif event.key() == Qt.Key_Right:
            dx = delta
        elif event.key() == Qt.Key_Up:
            dy = -delta
        elif event.key() == Qt.Key_Down:
            dy = delta
        else:
            return False

        for item in selected:
            if isinstance(item, (BoxAnnotationItem, PointAnnotationItem)):
                old_ax, old_ay = item.annotation.x, item.annotation.y
                item.moveBy(dx, dy)
                item.sync_to_annotation()
                self.main_window.on_annotation_moved(
                    item.annotation.uid,
                    old_ax, old_ay,
                    item.annotation.x, item.annotation.y,
                )
        return True
