"""QUndoCommand subclasses for annotation operations."""
from __future__ import annotations

from typing import TYPE_CHECKING

from PyQt5.QtWidgets import QUndoCommand

from annotator.models.annotation import Annotation

if TYPE_CHECKING:
    from annotator.main_window import MainWindow


class AddAnnotationCommand(QUndoCommand):
    def __init__(self, main_window: MainWindow, annotation: Annotation):
        super().__init__(f"Add {annotation.type_id}")
        self.main_window = main_window
        self.annotation = annotation

    def redo(self):
        self.main_window.current_annotations.add(self.annotation)
        self.main_window.scene.add_annotation_item(self.annotation)
        self.main_window._rebuild_tree()
        self.main_window._mark_dirty()

    def undo(self):
        self.main_window.current_annotations.remove(self.annotation.uid)
        self.main_window.scene.remove_annotation_item(self.annotation.uid)
        self.main_window._rebuild_tree()
        self.main_window._mark_dirty()


class RemoveAnnotationCommand(QUndoCommand):
    def __init__(self, main_window: MainWindow, uid: str):
        super().__init__("Delete annotation")
        self.main_window = main_window
        self.uid = uid
        self._removed: list[Annotation] = []

    def redo(self):
        # Collect entire subtree before removing
        self._removed = self.main_window.current_annotations._collect_tree(self.uid)
        for a in self._removed:
            self.main_window.scene.remove_annotation_item(a.uid)
        # Remove from model (this also removes children)
        self.main_window.current_annotations.remove(self.uid)
        self.main_window._rebuild_tree()
        self.main_window._mark_dirty()

    def undo(self):
        # Restore in order (parents first)
        for a in self._removed:
            self.main_window.current_annotations.add(a)
            self.main_window.scene.add_annotation_item(a)
        self.main_window._rebuild_tree()
        self.main_window._mark_dirty()


NUDGE_MERGE_ID = 1001


class MoveAnnotationCommand(QUndoCommand):
    def __init__(self, main_window: MainWindow, uid: str,
                 old_x: float, old_y: float, new_x: float, new_y: float):
        super().__init__("Move annotation")
        self.main_window = main_window
        self.uid = uid
        self.old_x, self.old_y = old_x, old_y
        self.new_x, self.new_y = new_x, new_y

    def id(self):
        return NUDGE_MERGE_ID

    def mergeWith(self, other: QUndoCommand) -> bool:
        if not isinstance(other, MoveAnnotationCommand):
            return False
        if other.uid != self.uid:
            return False
        # Merge: keep our old position, take their new position
        self.new_x = other.new_x
        self.new_y = other.new_y
        return True

    def redo(self):
        self._set_position(self.new_x, self.new_y)
        self.main_window._mark_dirty()

    def undo(self):
        self._set_position(self.old_x, self.old_y)
        self.main_window._mark_dirty()

    def _set_position(self, x, y):
        ann = self.main_window.current_annotations.find_by_uid(self.uid)
        if ann:
            ann.x = x
            ann.y = y
            item = self.main_window.scene.get_item(self.uid)
            if item:
                item.sync_from_annotation()
        self.main_window._rebuild_tree()


class ResizeAnnotationCommand(QUndoCommand):
    def __init__(self, main_window: MainWindow, uid: str,
                 old_x: float, old_y: float, old_w: float, old_h: float,
                 new_x: float, new_y: float, new_w: float, new_h: float):
        super().__init__("Resize annotation")
        self.main_window = main_window
        self.uid = uid
        self.old_x, self.old_y, self.old_w, self.old_h = old_x, old_y, old_w, old_h
        self.new_x, self.new_y, self.new_w, self.new_h = new_x, new_y, new_w, new_h

    def redo(self):
        self._apply(self.new_x, self.new_y, self.new_w, self.new_h)

    def undo(self):
        self._apply(self.old_x, self.old_y, self.old_w, self.old_h)

    def _apply(self, x, y, w, h):
        ann = self.main_window.current_annotations.find_by_uid(self.uid)
        if ann:
            ann.x, ann.y, ann.w, ann.h = x, y, w, h
            item = self.main_window.scene.get_item(self.uid)
            if item:
                item.sync_from_annotation()
        self.main_window._rebuild_tree()
        self.main_window._mark_dirty()
