"""Right dock panel: tree view of annotations with selective delete."""
from __future__ import annotations

from typing import Optional, TYPE_CHECKING

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QTreeWidget, QTreeWidgetItem,
    QPushButton, QHBoxLayout,
)
from PyQt5.QtGui import QColor, QIcon, QPixmap, QFont, QPainter, QPen
from PyQt5.QtCore import pyqtSignal, Qt

if TYPE_CHECKING:
    from annotator.models.schema import SchemaConfig
    from annotator.models.annotation import ImageAnnotations, Annotation


class _DragDropTree(QTreeWidget):
    """QTreeWidget subclass that intercepts drops for reparenting."""

    drop_reparent = pyqtSignal(str, str)  # child_uid, new_parent_uid

    def __init__(self, uid_map_ref, parent=None):
        super().__init__(parent)
        self._uid_map_ref = uid_map_ref  # reference to panel's _item_uid_map
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDragDropMode(QTreeWidget.DragDrop)
        self.setDefaultDropAction(Qt.MoveAction)

    def dropEvent(self, event):
        dragged = self.currentItem()
        target = self.itemAt(event.pos())
        if not dragged or not target or dragged is target:
            event.ignore()
            return

        dragged_uid = self._uid_map_ref.get(id(dragged))
        target_uid = self._uid_map_ref.get(id(target))
        if dragged_uid and target_uid:
            event.ignore()
            self.drop_reparent.emit(dragged_uid, target_uid)
        else:
            event.ignore()


class AnnotationTreePanel(QWidget):
    annotation_selected = pyqtSignal(str)  # uid
    delete_requested = pyqtSignal(str)     # uid
    reparent_requested = pyqtSignal(str, str)  # child_uid, new_parent_uid
    visibility_changed = pyqtSignal(str, bool)  # uid, visible

    def __init__(self, schema: SchemaConfig, parent=None):
        super().__init__(parent)
        self.schema = schema
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)

        self._item_uid_map: dict[int, str] = {}  # id(QTreeWidgetItem) -> uid
        self._hidden_uids: set[str] = set()
        # Multi-schema state
        self._schema_map: dict[str, SchemaConfig] = {}
        self._active_schema_name: str = schema.schema_name

        self.tree = _DragDropTree(self._item_uid_map, self)
        self.tree.setHeaderLabels(["", "Annotation", "Details"])
        self.tree.setColumnCount(3)
        self.tree.setColumnWidth(0, 30)
        # Eye icon for visibility column header
        self.tree.headerItem().setIcon(0, self._make_eye_icon())
        self.tree.setColumnWidth(1, 120)
        self.tree.itemClicked.connect(self._on_item_clicked)
        self.tree.itemChanged.connect(self._on_item_check_changed)
        self.tree.drop_reparent.connect(
            lambda child_uid, parent_uid: self.reparent_requested.emit(child_uid, parent_uid)
        )
        layout.addWidget(self.tree)

        btn_layout = QHBoxLayout()
        self.delete_btn = QPushButton("Delete Selected")
        self.delete_btn.setToolTip("Delete the selected annotation and its children (Del)")
        self.delete_btn.clicked.connect(self._on_delete_clicked)
        btn_layout.addWidget(self.delete_btn)

        self.show_all_btn = QPushButton("Show All")
        self.show_all_btn.setToolTip("Make all annotations visible on the canvas")
        self.show_all_btn.clicked.connect(self._on_show_all)
        btn_layout.addWidget(self.show_all_btn)

        self.hide_all_btn = QPushButton("Hide All")
        self.hide_all_btn.setToolTip("Hide all annotations from the canvas")
        self.hide_all_btn.clicked.connect(self._on_hide_all)
        btn_layout.addWidget(self.hide_all_btn)

        layout.addLayout(btn_layout)

    def rebuild(self, image_annotations: Optional[ImageAnnotations] = None):
        """Rebuild tree for a single schema (active schema)."""
        self.tree.blockSignals(True)
        self.tree.clear()
        self._item_uid_map.clear()
        if image_annotations is None:
            self.tree.blockSignals(False)
            return

        # Show "No Target" header when flagged, but still show annotations below
        if image_annotations.flags.get("no_target", False):
            header = QTreeWidgetItem(["", "NO TARGET", "Toggle E to resume annotating"])
            header.setDisabled(True)
            self.tree.addTopLevelItem(header)

        for ann in image_annotations.get_root_annotations():
            root_item = self._create_tree_item(ann, image_annotations, self.schema)
            self.tree.addTopLevelItem(root_item)
            root_item.setExpanded(True)
        self.tree.blockSignals(False)

    def rebuild_all(self, all_annotations: dict[str, Optional[ImageAnnotations]],
                    schema_map: dict[str, SchemaConfig],
                    active_schema_name: str):
        """Rebuild tree showing ALL schemas' annotations grouped by schema name."""
        self.tree.blockSignals(True)
        self.tree.clear()
        self._item_uid_map.clear()
        self._schema_map = schema_map
        self._active_schema_name = active_schema_name

        bold_font = QFont()
        bold_font.setBold(True)

        for schema_name, schema in schema_map.items():
            ann = all_annotations.get(schema_name)
            is_active = schema_name == active_schema_name

            # Count annotations
            ann_count = len(ann.annotations) if ann else 0
            no_target = ann.flags.get("no_target", False) if ann else False

            # Schema group header
            status = ""
            if no_target:
                status = "NO TARGET"
            elif ann_count > 0:
                status = f"{ann_count} annotations"
            else:
                status = "empty"

            group_item = QTreeWidgetItem(["", f"[{schema_name}]", status])
            if is_active:
                group_item.setFont(1, bold_font)
            else:
                group_item.setDisabled(True)
            self.tree.addTopLevelItem(group_item)

            if ann:
                for root_ann in ann.get_root_annotations():
                    child_item = self._create_tree_item(root_ann, ann, schema, not is_active)
                    group_item.addChild(child_item)

            group_item.setExpanded(is_active)
            if is_active:
                self._expand_recursive(group_item)

        self.tree.blockSignals(False)

    def _create_tree_item(
        self, ann: Annotation, image_annotations: ImageAnnotations,
        schema: SchemaConfig, greyed: bool = False
    ) -> QTreeWidgetItem:
        type_def = schema.get_type(ann.type_id)
        label = type_def.label

        if type_def.type == "box":
            details = f"({ann.x:.0f}, {ann.y:.0f}, {ann.w:.0f}x{ann.h:.0f})"
        else:
            details = f"({ann.x:.0f}, {ann.y:.0f})"
            if ann.sampled_color:
                r, g, b = ann.sampled_color
                details += f" RGB({r},{g},{b})"

        # Append tags
        if ann.tags:
            tag_str = ", ".join(ann.tags.values())
            details += f" [{tag_str}]"

        # Append flags
        active_flags = [k for k, v in ann.flags.items() if v]
        if active_flags:
            details += f" ({', '.join(active_flags)})"

        item = QTreeWidgetItem(["", label, details])

        if greyed:
            item.setDisabled(True)
        else:
            # Visibility checkbox (only for active schema)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            is_visible = ann.uid not in self._hidden_uids
            item.setCheckState(0, Qt.Checked if is_visible else Qt.Unchecked)

        # Type color icon (column 1)
        px = QPixmap(12, 12)
        px.fill(QColor(type_def.color))
        item.setIcon(1, QIcon(px))

        # Sampled color swatch (column 2)
        if ann.sampled_color:
            swatch = QPixmap(12, 12)
            swatch.fill(QColor(*ann.sampled_color))
            item.setIcon(2, QIcon(swatch))

        if not greyed:
            self._item_uid_map[id(item)] = ann.uid

        for child in image_annotations.get_children(ann.uid):
            child_item = self._create_tree_item(child, image_annotations, schema, greyed)
            item.addChild(child_item)

        return item

    def _on_item_clicked(self, item: QTreeWidgetItem, column: int):
        uid = self._item_uid_map.get(id(item))
        if uid and column != 0:  # Don't fire selection when clicking checkbox
            self.annotation_selected.emit(uid)

    def _on_item_check_changed(self, item: QTreeWidgetItem, column: int):
        if column != 0:
            return
        uid = self._item_uid_map.get(id(item))
        if uid:
            visible = item.checkState(0) == Qt.Checked
            if visible:
                self._hidden_uids.discard(uid)
            else:
                self._hidden_uids.add(uid)
            self.visibility_changed.emit(uid, visible)

    def _on_delete_clicked(self):
        current = self.tree.currentItem()
        if current:
            uid = self._item_uid_map.get(id(current))
            if uid:
                self.delete_requested.emit(uid)

    def _on_show_all(self):
        self._hidden_uids.clear()
        self._set_all_check_states(Qt.Checked)

    def _on_hide_all(self):
        for uid in self._item_uid_map.values():
            self._hidden_uids.add(uid)
        self._set_all_check_states(Qt.Unchecked)

    def _set_all_check_states(self, state):
        self.tree.blockSignals(True)
        self._set_check_recursive(self.tree.invisibleRootItem(), state)
        self.tree.blockSignals(False)
        # Emit for all items
        for uid in self._item_uid_map.values():
            self.visibility_changed.emit(uid, state == Qt.Checked)

    def _set_check_recursive(self, parent_item, state):
        for i in range(parent_item.childCount()):
            child = parent_item.child(i)
            if child.flags() & Qt.ItemIsUserCheckable:
                child.setCheckState(0, state)
            self._set_check_recursive(child, state)

    def _expand_recursive(self, item: QTreeWidgetItem):
        """Expand an item and all its children."""
        item.setExpanded(True)
        for i in range(item.childCount()):
            self._expand_recursive(item.child(i))

    @staticmethod
    def _make_eye_icon() -> QIcon:
        """Draw a small eye icon for the visibility column header."""
        size = 16
        px = QPixmap(size, size)
        px.fill(Qt.transparent)
        p = QPainter(px)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(120, 120, 120), 1.5))
        # Eye outline (two arcs)
        from PyQt5.QtCore import QRectF
        eye_rect = QRectF(1, 3, 14, 14)
        p.drawArc(eye_rect, 30 * 16, 120 * 16)   # top arc
        eye_rect2 = QRectF(1, -3, 14, 14)
        p.drawArc(eye_rect2, -150 * 16, 120 * 16)  # bottom arc
        # Pupil
        p.setBrush(QColor(120, 120, 120))
        p.drawEllipse(5, 5, 6, 6)
        p.end()
        return QIcon(px)

    def set_schema(self, schema: SchemaConfig):
        """Switch which schema's types are used for display."""
        self.schema = schema
        self._active_schema_name = schema.schema_name

    def select_annotation(self, uid: str):
        self._select_recursive(self.tree.invisibleRootItem(), uid)

    def _select_recursive(self, parent_item, uid: str) -> bool:
        for i in range(parent_item.childCount()):
            child = parent_item.child(i)
            if self._item_uid_map.get(id(child)) == uid:
                self.tree.blockSignals(True)
                self.tree.setCurrentItem(child)
                self.tree.blockSignals(False)
                return True
            if self._select_recursive(child, uid):
                return True
        return False
