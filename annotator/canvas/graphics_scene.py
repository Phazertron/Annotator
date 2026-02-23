"""Graphics scene managing the background image and annotation items."""
from __future__ import annotations

from typing import Optional

from PyQt5.QtWidgets import QGraphicsScene, QGraphicsPixmapItem
from PyQt5.QtGui import QPixmap, QImage, QColor
from PyQt5.QtCore import pyqtSignal

from annotator.models.schema import SchemaConfig
from annotator.models.annotation import Annotation, ImageAnnotations
from annotator.canvas.items.box_item import BoxAnnotationItem
from annotator.canvas.items.point_item import PointAnnotationItem

# Union type for annotation items
AnnotationItem = BoxAnnotationItem | PointAnnotationItem


class AnnotationGraphicsScene(QGraphicsScene):
    # uid, old_x, old_y, old_w, old_h, new_x, new_y, new_w, new_h
    annotation_resized = pyqtSignal(str, float, float, float, float, float, float, float, float)

    def __init__(self, schema: SchemaConfig, parent=None):
        super().__init__(parent)
        self.schema = schema
        self._pixmap_item: Optional[QGraphicsPixmapItem] = None
        self._annotation_items: dict[str, AnnotationItem] = {}

    def set_schema(self, schema: SchemaConfig):
        """Switch the active schema used for type lookups."""
        self.schema = schema

    def set_image(self, pixmap: QPixmap):
        if self._pixmap_item:
            self.removeItem(self._pixmap_item)
        self._pixmap_item = QGraphicsPixmapItem(pixmap)
        self._pixmap_item.setZValue(0)
        self.addItem(self._pixmap_item)
        self.setSceneRect(0, 0, pixmap.width(), pixmap.height())

    def get_image(self) -> Optional[QPixmap]:
        if self._pixmap_item:
            return self._pixmap_item.pixmap()
        return None

    def add_annotation_item(self, annotation: Annotation) -> AnnotationItem:
        type_def = self.schema.get_type(annotation.type_id)
        if type_def.type == "box":
            item = BoxAnnotationItem(annotation, type_def)
        elif type_def.type == "point":
            item = PointAnnotationItem(annotation, type_def)
        else:
            raise ValueError(f"Unknown annotation type: {type_def.type}")
        self.addItem(item)
        self._annotation_items[annotation.uid] = item
        return item

    def remove_annotation_item(self, uid: str):
        item = self._annotation_items.pop(uid, None)
        if item:
            self.removeItem(item)

    def get_item(self, uid: str) -> Optional[AnnotationItem]:
        return self._annotation_items.get(uid)

    def clear_annotations(self):
        for uid in list(self._annotation_items.keys()):
            self.remove_annotation_item(uid)

    def rebuild_from_model(self, image_annotations: ImageAnnotations):
        self.clear_annotations()
        for ann in image_annotations.annotations:
            self.add_annotation_item(ann)

    def parent_bounds(self, parent_uid: Optional[str]) -> Optional[tuple[float, float, float, float]]:
        """Return (x, y, w, h) of a parent annotation's box, or None."""
        if not parent_uid:
            return None
        item = self._annotation_items.get(parent_uid)
        if item and isinstance(item, BoxAnnotationItem):
            ann = item.annotation
            return (ann.x, ann.y, ann.w, ann.h)
        return None

    def image_bounds(self) -> Optional[tuple[float, float, float, float]]:
        """Return (width, height) of the loaded image, or None."""
        if self._pixmap_item:
            pm = self._pixmap_item.pixmap()
            return (0, 0, pm.width(), pm.height())
        return None

    def sample_pixel_color(self, x: int, y: int) -> Optional[tuple[int, int, int]]:
        if not self._pixmap_item:
            return None
        image: QImage = self._pixmap_item.pixmap().toImage()
        if x < 0 or y < 0 or x >= image.width() or y >= image.height():
            return None
        color: QColor = image.pixelColor(x, y)
        return (color.red(), color.green(), color.blue())
