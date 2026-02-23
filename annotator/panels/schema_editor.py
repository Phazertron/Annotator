"""In-app schema editor for creating and editing annotation schemas."""
from __future__ import annotations

import os
import json
import shutil
from colorsys import hsv_to_rgb
from typing import Optional

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QSplitter, QGroupBox,
    QListWidget, QListWidgetItem, QPushButton, QLineEdit, QLabel,
    QComboBox, QSpinBox, QCheckBox, QScrollArea, QColorDialog,
    QFileDialog, QInputDialog, QMessageBox, QFormLayout, QGridLayout,
    QSizePolicy,
)
from PyQt5.QtGui import QColor, QPixmap, QIcon
from PyQt5.QtCore import pyqtSignal, Qt

from annotator.models.schema import (
    SchemaConfig, AnnotationTypeDef, AnnotationFlagDef,
    TagGroupDef, ImageFlagDef, GOLDEN_ANGLE,
)


# ---------------------------------------------------------------------------
# Scroll-safe widgets: ignore mouse wheel to prevent accidental changes
# ---------------------------------------------------------------------------

class _NoScrollSpinBox(QSpinBox):
    def wheelEvent(self, event):
        event.ignore()


class _NoScrollComboBox(QComboBox):
    def wheelEvent(self, event):
        event.ignore()


# ---------------------------------------------------------------------------
# Change-tracking style
# ---------------------------------------------------------------------------

_CHANGED_STYLE = "background-color: #FFFACD;"  # light yellow highlight


# ---------------------------------------------------------------------------
# Sub-widgets
# ---------------------------------------------------------------------------

class _FlagEditorRow(QWidget):
    """Editable row for an AnnotationFlagDef or ImageFlagDef."""
    removed = pyqtSignal(object)  # self

    def __init__(self, flag_id="", label="", default=False,
                 disables_color_sampling=False, parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 2, 0, 2)

        self.id_edit = QLineEdit(flag_id)
        self.id_edit.setPlaceholderText("flag_id")
        self.id_edit.setMaximumWidth(120)
        layout.addWidget(self.id_edit)

        self.label_edit = QLineEdit(label)
        self.label_edit.setPlaceholderText("Label")
        layout.addWidget(self.label_edit)

        self.default_cb = QCheckBox("Default")
        self.default_cb.setChecked(default)
        layout.addWidget(self.default_cb)

        self.disables_color_cb = QCheckBox("Disables color")
        self.disables_color_cb.setChecked(disables_color_sampling)
        layout.addWidget(self.disables_color_cb)

        rm_btn = QPushButton("x")
        rm_btn.setFixedWidth(24)
        rm_btn.clicked.connect(lambda: self.removed.emit(self))
        layout.addWidget(rm_btn)

    def to_flag_def(self) -> AnnotationFlagDef:
        return AnnotationFlagDef(
            id=self.id_edit.text().strip(),
            label=self.label_edit.text().strip(),
            default=self.default_cb.isChecked(),
            disables_color_sampling=self.disables_color_cb.isChecked(),
        )


class _TagGroupEditorRow(QWidget):
    """Editable row for a TagGroupDef."""
    removed = pyqtSignal(object)

    def __init__(self, tag_id="", label="", options=None, default="",
                 disables_children=None, child_type_ids=None, parent=None):
        super().__init__(parent)
        self._child_type_ids = child_type_ids or []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 2, 0, 2)

        # Top row: id, label, remove
        top = QHBoxLayout()
        self.id_edit = QLineEdit(tag_id)
        self.id_edit.setPlaceholderText("tag_id")
        self.id_edit.setMaximumWidth(120)
        top.addWidget(self.id_edit)
        self.label_edit = QLineEdit(label)
        self.label_edit.setPlaceholderText("Label")
        top.addWidget(self.label_edit)
        rm_btn = QPushButton("x")
        rm_btn.setFixedWidth(24)
        rm_btn.clicked.connect(lambda: self.removed.emit(self))
        top.addWidget(rm_btn)
        layout.addLayout(top)

        # Options row
        opts_layout = QHBoxLayout()
        opts_layout.addWidget(QLabel("Options (comma-separated):"))
        self.options_edit = QLineEdit(", ".join(options or []))
        self.options_edit.textChanged.connect(self._on_options_changed)
        opts_layout.addWidget(self.options_edit)
        layout.addLayout(opts_layout)

        # Default dropdown
        def_layout = QHBoxLayout()
        def_layout.addWidget(QLabel("Default:"))
        self.default_combo = _NoScrollComboBox()
        self.default_combo.setMinimumWidth(100)
        def_layout.addWidget(self.default_combo)
        def_layout.addStretch()
        layout.addLayout(def_layout)

        # Disables children matrix
        self._matrix_group = QGroupBox("Disables Children")
        self._matrix_layout = QGridLayout()
        self._matrix_group.setLayout(self._matrix_layout)
        layout.addWidget(self._matrix_group)

        # Store initial disables_children data
        self._disables_children = disables_children or {}
        self._matrix_checkboxes: dict[tuple[str, str], QCheckBox] = {}

        # Populate
        self._populate_options(options or [], default)
        self._rebuild_matrix()

    def _on_options_changed(self, text: str):
        options = [o.strip() for o in text.split(",") if o.strip()]
        current_default = self.default_combo.currentText()
        self.default_combo.clear()
        self.default_combo.addItems(options)
        if current_default in options:
            self.default_combo.setCurrentText(current_default)
        self._rebuild_matrix()

    def _populate_options(self, options: list[str], default: str):
        self.default_combo.clear()
        self.default_combo.addItems(options)
        if default and default in options:
            self.default_combo.setCurrentText(default)

    def _rebuild_matrix(self):
        # Clear old
        for cb in self._matrix_checkboxes.values():
            cb.setParent(None)
        self._matrix_checkboxes.clear()
        # Clear layout
        while self._matrix_layout.count():
            item = self._matrix_layout.takeAt(0)
            w = item.widget()
            if w:
                w.setParent(None)

        options = [o.strip() for o in self.options_edit.text().split(",") if o.strip()]
        children = self._child_type_ids

        if not options or not children:
            self._matrix_group.setVisible(False)
            return
        self._matrix_group.setVisible(True)

        # Column headers
        for col, child_id in enumerate(children):
            lbl = QLabel(child_id)
            lbl.setStyleSheet("font-size: 10px;")
            self._matrix_layout.addWidget(lbl, 0, col + 1)

        # Rows
        for row, opt in enumerate(options):
            self._matrix_layout.addWidget(QLabel(opt), row + 1, 0)
            disabled_list = self._disables_children.get(opt, [])
            for col, child_id in enumerate(children):
                cb = QCheckBox()
                cb.setChecked(child_id in disabled_list)
                self._matrix_checkboxes[(opt, child_id)] = cb
                self._matrix_layout.addWidget(cb, row + 1, col + 1)

    def update_child_types(self, child_type_ids: list[str]):
        self._child_type_ids = child_type_ids
        self._rebuild_matrix()

    def to_tag_group_def(self) -> TagGroupDef:
        options = [o.strip() for o in self.options_edit.text().split(",") if o.strip()]
        disables: dict[str, list[str]] = {}
        for (opt, child_id), cb in self._matrix_checkboxes.items():
            if cb.isChecked():
                disables.setdefault(opt, []).append(child_id)
        return TagGroupDef(
            id=self.id_edit.text().strip(),
            label=self.label_edit.text().strip(),
            options=options,
            default=self.default_combo.currentText(),
            disables_children=disables,
        )


class _TypeEditorWidget(QGroupBox):
    """Collapsible editor for a single AnnotationTypeDef."""
    removed = pyqtSignal(object)
    move_up = pyqtSignal(object)
    move_down = pyqtSignal(object)

    def __init__(self, type_def: AnnotationTypeDef, all_type_ids: list[str],
                 schema_dir: str, is_new: bool = False, parent=None):
        title = f"{type_def.id} ({type_def.type})" if type_def.id else "New Type"
        super().__init__(title, parent)
        self.setCheckable(True)
        self.setChecked(True)
        self._schema_dir = schema_dir
        self._color = type_def.color or "#00FF00"

        layout = QVBoxLayout()

        # Top action buttons
        btn_row = QHBoxLayout()
        color_btn = QPushButton()
        color_btn.setFixedSize(24, 24)
        color_btn.setToolTip("Pick color")
        self._color_btn = color_btn
        self._update_color_btn()
        color_btn.clicked.connect(self._pick_color)
        btn_row.addWidget(color_btn)

        icon_btn = QPushButton("Load Icon")
        icon_btn.setToolTip("Load icon image file")
        icon_btn.clicked.connect(self._pick_icon)
        btn_row.addWidget(icon_btn)

        clear_icon_btn = QPushButton("Clear Icon")
        clear_icon_btn.setToolTip("Remove icon from this type")
        clear_icon_btn.clicked.connect(self._clear_icon)
        btn_row.addWidget(clear_icon_btn)

        up_btn = QPushButton("\u25b2")
        up_btn.setFixedWidth(24)
        up_btn.setToolTip("Move up")
        up_btn.clicked.connect(lambda: self.move_up.emit(self))
        btn_row.addWidget(up_btn)

        down_btn = QPushButton("\u25bc")
        down_btn.setFixedWidth(24)
        down_btn.setToolTip("Move down")
        down_btn.clicked.connect(lambda: self.move_down.emit(self))
        btn_row.addWidget(down_btn)

        btn_row.addStretch()

        rm_btn = QPushButton("Remove")
        rm_btn.clicked.connect(lambda: self.removed.emit(self))
        btn_row.addWidget(rm_btn)
        layout.addLayout(btn_row)

        # Form
        form = QFormLayout()

        self.id_edit = QLineEdit(type_def.id)
        if not is_new:
            self.id_edit.setReadOnly(True)
            self.id_edit.setStyleSheet("background: #eee;")
        form.addRow("ID:", self.id_edit)

        self.label_edit = QLineEdit(type_def.label)
        form.addRow("Label:", self.label_edit)

        self.type_combo = _NoScrollComboBox()
        self.type_combo.addItems(["box", "point"])
        self.type_combo.setCurrentText(type_def.type)
        self.type_combo.currentTextChanged.connect(self._on_type_changed)
        form.addRow("Type:", self.type_combo)

        self.parent_combo = _NoScrollComboBox()
        self.parent_combo.addItem("None")
        for tid in all_type_ids:
            if tid != type_def.id:
                self.parent_combo.addItem(tid)
        if type_def.parent:
            self.parent_combo.setCurrentText(type_def.parent)
        form.addRow("Parent:", self.parent_combo)

        self.max_count_spin = _NoScrollSpinBox()
        self.max_count_spin.setRange(0, 999)
        self.max_count_spin.setSpecialValueText("Unlimited")
        self.max_count_spin.setValue(type_def.max_count or 0)
        form.addRow("Max count:", self.max_count_spin)

        self.radius_spin = _NoScrollSpinBox()
        self.radius_spin.setRange(1, 50)
        self.radius_spin.setValue(type_def.radius)
        self._radius_label = QLabel("Radius:")
        form.addRow(self._radius_label, self.radius_spin)

        self.sample_color_cb = QCheckBox("Enable color sampling")
        self.sample_color_cb.setChecked(type_def.sample_color)
        form.addRow("", self.sample_color_cb)

        self.sample_desc_edit = QLineEdit(type_def.sample_color_description)
        self.sample_desc_edit.setPlaceholderText("Color sampling description")
        form.addRow("Sample desc:", self.sample_desc_edit)

        self.icon_path_label = QLabel(type_def.icon or "No icon")
        form.addRow("Icon:", self.icon_path_label)
        self._icon_path = type_def.icon

        layout.addLayout(form)

        # Annotation Flags
        flags_group = QGroupBox("Annotation Flags")
        self._flags_layout = QVBoxLayout()
        self._flag_rows: list[_FlagEditorRow] = []
        for f in type_def.annotation_flags:
            self._add_flag_row(f.id, f.label, f.default, f.disables_color_sampling)
        add_flag_btn = QPushButton("+ Add Flag")
        add_flag_btn.clicked.connect(lambda: self._add_flag_row())
        self._flags_layout.addWidget(add_flag_btn)
        flags_group.setLayout(self._flags_layout)
        layout.addWidget(flags_group)

        # Tag Groups
        tags_group = QGroupBox("Tag Groups")
        self._tags_layout = QVBoxLayout()
        self._tag_rows: list[_TagGroupEditorRow] = []
        for tg in type_def.tag_groups:
            self._add_tag_row(tg.id, tg.label, tg.options, tg.default,
                              tg.disables_children)
        add_tag_btn = QPushButton("+ Add Tag Group")
        add_tag_btn.clicked.connect(lambda: self._add_tag_row())
        self._tags_layout.addWidget(add_tag_btn)
        tags_group.setLayout(self._tags_layout)
        layout.addWidget(tags_group)

        self.setLayout(layout)
        self._on_type_changed(type_def.type)

        # --- Change tracking: store originals and connect signals ---
        self._orig_label = type_def.label
        self._orig_type = type_def.type
        self._orig_color = self._color
        self._orig_parent = type_def.parent or "None"
        self._orig_max_count = type_def.max_count or 0
        self._orig_radius = type_def.radius
        self._orig_sample_color = type_def.sample_color
        self._orig_sample_desc = type_def.sample_color_description

        self.label_edit.textChanged.connect(
            lambda v: self._highlight(self.label_edit, v != self._orig_label))
        self.type_combo.currentTextChanged.connect(
            lambda v: self._highlight(self.type_combo, v != self._orig_type))
        self.parent_combo.currentTextChanged.connect(
            lambda v: self._highlight(self.parent_combo, v != self._orig_parent))
        self.max_count_spin.valueChanged.connect(
            lambda v: self._highlight(self.max_count_spin, v != self._orig_max_count))
        self.radius_spin.valueChanged.connect(
            lambda v: self._highlight(self.radius_spin, v != self._orig_radius))
        self.sample_color_cb.toggled.connect(
            lambda v: self._highlight(self.sample_color_cb, v != self._orig_sample_color))
        self.sample_desc_edit.textChanged.connect(
            lambda v: self._highlight(self.sample_desc_edit, v != self._orig_sample_desc))

    @staticmethod
    def _highlight(widget, changed: bool):
        widget.setStyleSheet(_CHANGED_STYLE if changed else "")

    def _update_color_btn(self):
        px = QPixmap(20, 20)
        px.fill(QColor(self._color))
        self._color_btn.setIcon(QIcon(px))

    def _pick_color(self):
        color = QColorDialog.getColor(QColor(self._color), self, "Pick Type Color")
        if color.isValid():
            self._color = color.name()
            self._update_color_btn()
            self._highlight(self._color_btn, self._color != self._orig_color)

    def _pick_icon(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Select Icon", "", "Images (*.png *.jpg *.svg)"
        )
        if not path:
            return
        # Copy to schema icons dir
        icons_dir = os.path.join(self._schema_dir, "icons")
        os.makedirs(icons_dir, exist_ok=True)
        filename = os.path.basename(path)
        dest = os.path.join(icons_dir, filename)
        if os.path.abspath(path) != os.path.abspath(dest):
            shutil.copy2(path, dest)
        self._icon_path = f"icons/{filename}"
        self.icon_path_label.setText(self._icon_path)

    def _clear_icon(self):
        self._icon_path = None
        self.icon_path_label.setText("No icon")

    def _on_type_changed(self, type_name: str):
        is_point = type_name == "point"
        self.radius_spin.setVisible(is_point)
        self._radius_label.setVisible(is_point)

    def _add_flag_row(self, flag_id="", label="", default=False,
                      disables_color_sampling=False):
        row = _FlagEditorRow(flag_id, label, default, disables_color_sampling)
        row.removed.connect(self._remove_flag_row)
        self._flag_rows.append(row)
        # Insert before the "Add" button
        self._flags_layout.insertWidget(self._flags_layout.count() - 1, row)

    def _remove_flag_row(self, row):
        self._flag_rows.remove(row)
        row.setParent(None)

    def _add_tag_row(self, tag_id="", label="", options=None, default="",
                     disables_children=None):
        row = _TagGroupEditorRow(
            tag_id, label, options, default, disables_children,
            child_type_ids=self._get_child_type_ids(),
        )
        row.removed.connect(self._remove_tag_row)
        self._tag_rows.append(row)
        self._tags_layout.insertWidget(self._tags_layout.count() - 1, row)

    def _remove_tag_row(self, row):
        self._tag_rows.remove(row)
        row.setParent(None)

    def _get_child_type_ids(self) -> list[str]:
        """Get child type IDs - populated externally by the editor."""
        return getattr(self, "_child_ids_cache", [])

    def set_child_type_ids(self, child_ids: list[str]):
        self._child_ids_cache = child_ids
        for row in self._tag_rows:
            row.update_child_types(child_ids)

    def to_type_def(self) -> AnnotationTypeDef:
        parent = self.parent_combo.currentText()
        if parent == "None":
            parent = None
        max_count = self.max_count_spin.value()
        if max_count == 0:
            max_count = None
        return AnnotationTypeDef(
            id=self.id_edit.text().strip(),
            label=self.label_edit.text().strip(),
            type=self.type_combo.currentText(),
            color=self._color,
            min_count=0,
            max_count=max_count,
            parent=parent,
            children=[],  # auto-computed on save
            radius=self.radius_spin.value(),
            sample_color=self.sample_color_cb.isChecked(),
            sample_color_description=self.sample_desc_edit.text().strip(),
            icon=self._icon_path,
            annotation_flags=[r.to_flag_def() for r in self._flag_rows],
            tag_groups=[r.to_tag_group_def() for r in self._tag_rows],
        )


# ---------------------------------------------------------------------------
# Main Schema Editor Widget
# ---------------------------------------------------------------------------

class SchemaEditorWidget(QWidget):
    schema_saved = pyqtSignal(str)            # schema_name
    schema_activated = pyqtSignal(str, bool)   # schema_name, active
    schema_created = pyqtSignal(str)           # schema_path
    schema_deleted = pyqtSignal(str)           # schema_name

    def __init__(self, schemas: list[SchemaConfig], schemas_dir: str, parent=None):
        super().__init__(parent)
        self._schemas = {s.schema_name: s for s in schemas}
        self._schemas_dir = schemas_dir
        self._current_schema_name: Optional[str] = None
        self._type_editors: list[_TypeEditorWidget] = []
        self._active_states: dict[str, bool] = {s.schema_name: True for s in schemas}

        layout = QHBoxLayout(self)
        splitter = QSplitter(Qt.Horizontal)

        # --- Left: schema list ---
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(4, 4, 4, 4)

        left_layout.addWidget(QLabel("Schemas"))
        self._schema_list = QListWidget()
        self._schema_list.currentItemChanged.connect(self._on_schema_selected)
        self._schema_list.itemChanged.connect(self._on_schema_check_changed)
        left_layout.addWidget(self._schema_list)

        new_btn = QPushButton("+ New Schema")
        new_btn.clicked.connect(self._on_new_schema)
        left_layout.addWidget(new_btn)

        clone_btn = QPushButton("Clone Selected")
        clone_btn.clicked.connect(self._on_clone_schema)
        left_layout.addWidget(clone_btn)

        del_btn = QPushButton("Delete Selected")
        del_btn.clicked.connect(self._on_delete_schema)
        left_layout.addWidget(del_btn)

        left.setMaximumWidth(220)
        splitter.addWidget(left)

        # --- Right: edit area (scroll) ---
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._edit_container = QWidget()
        self._edit_layout = QVBoxLayout(self._edit_container)
        self._edit_layout.setContentsMargins(8, 8, 8, 8)

        # Schema properties
        props_group = QGroupBox("Schema Properties")
        props_form = QFormLayout()
        self._name_edit = QLineEdit()
        self._name_edit.setReadOnly(True)
        self._name_edit.setStyleSheet("background: #eee;")
        props_form.addRow("Name:", self._name_edit)
        self._version_edit = QLineEdit()
        props_form.addRow("Version:", self._version_edit)
        self._desc_edit = QLineEdit()
        props_form.addRow("Description:", self._desc_edit)
        props_group.setLayout(props_form)
        self._edit_layout.addWidget(props_group)

        # Annotation types header + add button
        types_header = QHBoxLayout()
        types_header.addWidget(QLabel("Annotation Types"))
        types_header.addStretch()
        add_type_btn = QPushButton("+ Add Type")
        add_type_btn.clicked.connect(self._on_add_type)
        types_header.addWidget(add_type_btn)
        self._edit_layout.addLayout(types_header)

        # Container for type editors
        self._types_container = QVBoxLayout()
        self._edit_layout.addLayout(self._types_container)

        # Image flags
        img_flags_group = QGroupBox("Image Flags")
        self._img_flags_layout = QVBoxLayout()
        self._img_flag_rows: list[_FlagEditorRow] = []
        add_img_flag_btn = QPushButton("+ Add Image Flag")
        add_img_flag_btn.clicked.connect(lambda: self._add_img_flag_row())
        self._img_flags_layout.addWidget(add_img_flag_btn)
        img_flags_group.setLayout(self._img_flags_layout)
        self._edit_layout.addWidget(img_flags_group)

        # Action buttons
        action_row = QHBoxLayout()
        save_btn = QPushButton("Save Schema")
        save_btn.clicked.connect(self._on_save)
        action_row.addWidget(save_btn)
        revert_btn = QPushButton("Revert Changes")
        revert_btn.clicked.connect(self._on_revert)
        action_row.addWidget(revert_btn)
        action_row.addStretch()
        self._edit_layout.addLayout(action_row)

        self._edit_layout.addStretch()
        self._scroll.setWidget(self._edit_container)
        splitter.addWidget(self._scroll)

        splitter.setSizes([200, 600])
        layout.addWidget(splitter)

        # Populate schema list
        self._refresh_schema_list()

    # --- Schema list ---

    def _refresh_schema_list(self):
        self._schema_list.blockSignals(True)
        self._schema_list.clear()
        for name in sorted(self._schemas.keys()):
            item = QListWidgetItem(name)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            # Restore previous check state if known, default checked
            checked = self._active_states.get(name, True)
            item.setCheckState(Qt.Checked if checked else Qt.Unchecked)
            self._schema_list.addItem(item)
        self._schema_list.blockSignals(False)

    def add_schema(self, schema: SchemaConfig):
        """Add a schema to the editor (called by MainWindow after external load)."""
        self._schemas[schema.schema_name] = schema
        self._refresh_schema_list()

    def remove_schema(self, schema_name: str):
        """Remove a schema from the editor."""
        self._schemas.pop(schema_name, None)
        if self._current_schema_name == schema_name:
            self._current_schema_name = None
            self._clear_edit_area()
        self._refresh_schema_list()

    def _on_schema_selected(self, current, previous):
        if not current:
            return
        name = current.text()
        self._load_schema_into_editor(name)

    def _on_schema_check_changed(self, item: QListWidgetItem):
        name = item.text()
        active = item.checkState() == Qt.Checked
        self._active_states[name] = active
        self.schema_activated.emit(name, active)

    def _load_schema_into_editor(self, schema_name: str):
        schema = self._schemas.get(schema_name)
        if not schema:
            return
        self._current_schema_name = schema_name

        # Disconnect BEFORE setText to avoid stale lambdas setting yellow
        try:
            self._version_edit.textChanged.disconnect()
        except TypeError:
            pass
        try:
            self._desc_edit.textChanged.disconnect()
        except TypeError:
            pass

        self._name_edit.setText(schema.schema_name)
        self._version_edit.setText(schema.schema_version)
        self._desc_edit.setText(schema.description)

        # Reset styles to clean
        self._version_edit.setStyleSheet("")
        self._desc_edit.setStyleSheet("")

        # Change tracking for properties
        self._orig_version = schema.schema_version
        self._orig_desc = schema.description
        self._version_edit.textChanged.connect(
            lambda v: self._version_edit.setStyleSheet(
                _CHANGED_STYLE if v != self._orig_version else ""))
        self._desc_edit.textChanged.connect(
            lambda v: self._desc_edit.setStyleSheet(
                _CHANGED_STYLE if v != self._orig_desc else ""))

        # Clear type editors
        self._clear_type_editors()

        # Build type editors
        all_ids = [t.id for t in schema.annotation_types]
        for type_def in schema.annotation_types:
            self._add_type_editor(type_def, all_ids, schema.schema_dir)

        # Update child IDs on all type editors
        self._sync_child_ids()

        # Image flags
        self._clear_img_flags()
        for f in schema.image_flags:
            self._add_img_flag_row(f.id, f.label, f.default, f.disables_color_sampling)

    def _clear_edit_area(self):
        self._name_edit.clear()
        self._version_edit.clear()
        self._desc_edit.clear()
        self._clear_type_editors()
        self._clear_img_flags()

    # --- Type editors ---

    def _clear_type_editors(self):
        for editor in self._type_editors:
            editor.setParent(None)
        self._type_editors.clear()

    def _add_type_editor(self, type_def: AnnotationTypeDef,
                         all_ids: list[str], schema_dir: str,
                         is_new: bool = False):
        editor = _TypeEditorWidget(type_def, all_ids, schema_dir, is_new)
        editor.removed.connect(self._on_remove_type)
        editor.move_up.connect(self._on_move_type_up)
        editor.move_down.connect(self._on_move_type_down)
        self._type_editors.append(editor)
        self._types_container.addWidget(editor)

    def _on_add_type(self):
        if not self._current_schema_name:
            return
        schema = self._schemas.get(self._current_schema_name)
        if not schema:
            return
        # Auto-pick a unique color using golden angle hue spacing
        used_colors = {e._color.upper() for e in self._type_editors}
        new_color = ""
        for i in range(len(self._type_editors), len(self._type_editors) + 50):
            hue = (i * GOLDEN_ANGLE) % 360
            r, g, b = hsv_to_rgb(hue / 360.0, 0.7, 0.9)
            candidate = f"#{int(r * 255):02X}{int(g * 255):02X}{int(b * 255):02X}"
            if candidate not in used_colors:
                new_color = candidate
                break
        if not new_color:
            new_color = "#00FF00"
        new_type = AnnotationTypeDef(id="", label="", type="box", color=new_color)
        all_ids = [e.id_edit.text() for e in self._type_editors]
        self._add_type_editor(new_type, all_ids, schema.schema_dir, is_new=True)

    def _on_remove_type(self, editor):
        self._type_editors.remove(editor)
        editor.setParent(None)
        self._sync_child_ids()

    def _on_move_type_up(self, editor):
        idx = self._type_editors.index(editor)
        if idx <= 0:
            return
        self._type_editors[idx], self._type_editors[idx - 1] = (
            self._type_editors[idx - 1], self._type_editors[idx]
        )
        self._rebuild_types_layout()

    def _on_move_type_down(self, editor):
        idx = self._type_editors.index(editor)
        if idx >= len(self._type_editors) - 1:
            return
        self._type_editors[idx], self._type_editors[idx + 1] = (
            self._type_editors[idx + 1], self._type_editors[idx]
        )
        self._rebuild_types_layout()

    def _rebuild_types_layout(self):
        # Remove all from layout (without deleting)
        while self._types_container.count():
            self._types_container.takeAt(0)
        # Re-add in order
        for editor in self._type_editors:
            self._types_container.addWidget(editor)

    def _sync_child_ids(self):
        """Update each type editor's child type IDs based on parent references."""
        # Build map: type_id -> list of child type_ids
        type_ids = [e.id_edit.text().strip() for e in self._type_editors]
        parent_map: dict[str, list[str]] = {}
        for editor in self._type_editors:
            parent = editor.parent_combo.currentText()
            if parent != "None" and parent:
                parent_map.setdefault(parent, []).append(editor.id_edit.text().strip())

        for editor in self._type_editors:
            tid = editor.id_edit.text().strip()
            children = parent_map.get(tid, [])
            editor.set_child_type_ids(children)

    # --- Image flags ---

    def _clear_img_flags(self):
        for row in self._img_flag_rows:
            row.setParent(None)
        self._img_flag_rows.clear()

    def _add_img_flag_row(self, flag_id="", label="", default=False,
                          disables_color_sampling=False):
        row = _FlagEditorRow(flag_id, label, default, disables_color_sampling)
        row.removed.connect(self._remove_img_flag_row)
        self._img_flag_rows.append(row)
        self._img_flags_layout.insertWidget(self._img_flags_layout.count() - 1, row)

    def _remove_img_flag_row(self, row):
        self._img_flag_rows.remove(row)
        row.setParent(None)

    # --- Schema management ---

    def _on_new_schema(self):
        name, ok = QInputDialog.getText(self, "New Schema", "Schema name:")
        if not ok or not name.strip():
            return
        name = name.strip().replace(" ", "_").lower()
        if name in self._schemas:
            QMessageBox.warning(self, "Error", f"Schema '{name}' already exists.")
            return

        # Create minimal schema
        schema = SchemaConfig(
            schema_name=name,
            schema_version="1.0",
            description="",
            annotation_types=[],
            image_flags=[],
            schema_dir=self._schemas_dir,
        )
        path = os.path.join(self._schemas_dir, f"{name}.json")
        schema.save(path)

        self._schemas[name] = schema
        self._refresh_schema_list()
        self.schema_created.emit(path)

        # Select it
        for i in range(self._schema_list.count()):
            if self._schema_list.item(i).text() == name:
                self._schema_list.setCurrentRow(i)
                break

    def _on_clone_schema(self):
        if not self._current_schema_name:
            return
        source = self._schemas.get(self._current_schema_name)
        if not source:
            return

        name, ok = QInputDialog.getText(
            self, "Clone Schema", "New schema name:",
            text=f"{source.schema_name}_copy"
        )
        if not ok or not name.strip():
            return
        name = name.strip().replace(" ", "_").lower()
        if name in self._schemas:
            QMessageBox.warning(self, "Error", f"Schema '{name}' already exists.")
            return

        # Deep copy via dict
        data = source.to_dict()
        data["schema_name"] = name
        path = os.path.join(self._schemas_dir, f"{name}.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)

        new_schema = SchemaConfig.load(path)
        self._schemas[name] = new_schema
        self._refresh_schema_list()
        self.schema_created.emit(path)

    def _on_delete_schema(self):
        if not self._current_schema_name:
            return
        if len(self._schemas) <= 1:
            QMessageBox.warning(
                self, "Cannot Delete",
                "Cannot delete the last schema. At least one schema must exist."
            )
            return
        name = self._current_schema_name
        reply = QMessageBox.question(
            self, "Delete Schema",
            f"Delete schema '{name}'? This removes the JSON file.",
            QMessageBox.Yes | QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return

        schema = self._schemas.get(name)
        if schema:
            path = os.path.join(schema.schema_dir, f"{name}.json")
            if os.path.exists(path):
                os.remove(path)

        self._schemas.pop(name, None)
        self._current_schema_name = None
        self._clear_edit_area()
        self._refresh_schema_list()
        self.schema_deleted.emit(name)

    # --- Save / Revert ---

    def _on_save(self):
        if not self._current_schema_name:
            return
        schema = self._schemas.get(self._current_schema_name)
        if not schema:
            return

        # Collect data from form
        types = [e.to_type_def() for e in self._type_editors]
        img_flags = [r.to_flag_def() for r in self._img_flag_rows]

        # Validate
        errors = self._validate(types)
        if errors:
            QMessageBox.warning(self, "Validation Error", "\n".join(errors))
            return

        # Build updated schema
        new_schema = SchemaConfig(
            schema_name=self._current_schema_name,
            schema_version=self._version_edit.text().strip() or "1.0",
            description=self._desc_edit.text().strip(),
            annotation_types=types,
            image_flags=[ImageFlagDef(
                id=f.id, label=f.label, default=f.default,
                disables_color_sampling=f.disables_color_sampling,
            ) for f in img_flags],
            schema_dir=schema.schema_dir,
        )

        path = os.path.join(schema.schema_dir, f"{self._current_schema_name}.json")
        new_schema.save(path)

        # Reload to normalize (auto-assign colors etc.)
        reloaded = SchemaConfig.load(path)
        self._schemas[self._current_schema_name] = reloaded

        self.schema_saved.emit(self._current_schema_name)
        self._load_schema_into_editor(self._current_schema_name)

    def _on_revert(self):
        if self._current_schema_name:
            self._load_schema_into_editor(self._current_schema_name)

    def _validate(self, types: list[AnnotationTypeDef]) -> list[str]:
        errors = []
        ids_seen: set[str] = set()
        for t in types:
            if not t.id:
                errors.append("All annotation types must have an ID.")
            elif t.id in ids_seen:
                errors.append(f"Duplicate type ID: '{t.id}'")
            ids_seen.add(t.id)

            if not t.label:
                errors.append(f"Type '{t.id}' must have a label.")

            if t.parent and t.parent not in ids_seen and t.parent not in {
                tt.id for tt in types
            }:
                errors.append(f"Type '{t.id}' references unknown parent '{t.parent}'")

        return errors
