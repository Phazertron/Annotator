"""Right dock panel: image flags, annotation flags, tags, tool info."""
from __future__ import annotations

from typing import Optional, TYPE_CHECKING

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QCheckBox, QGroupBox, QLabel, QComboBox,
)
from PyQt5.QtCore import pyqtSignal

if TYPE_CHECKING:
    from annotator.models.schema import SchemaConfig


class ToolOptionsPanel(QWidget):
    flag_changed = pyqtSignal(str, bool)  # image flag_id, value
    annotation_flag_changed = pyqtSignal(str, str, bool)  # ann_uid, flag_id, value
    annotation_tag_changed = pyqtSignal(str, str, str)  # ann_uid, group_id, selected

    def __init__(self, schema: SchemaConfig, parent=None):
        super().__init__(parent)
        self.schema = schema
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)

        # Image flags (if any defined in schema)
        if schema.image_flags:
            flags_group = QGroupBox("Image Flags")
            flags_layout = QVBoxLayout()
            self._flag_checkboxes: dict[str, QCheckBox] = {}
            for flag_def in schema.image_flags:
                cb = QCheckBox(flag_def.label)
                cb.setChecked(flag_def.default)
                cb.toggled.connect(
                    lambda checked, fid=flag_def.id: self._on_flag_toggled(fid, checked)
                )
                self._flag_checkboxes[flag_def.id] = cb
                flags_layout.addWidget(cb)
            flags_group.setLayout(flags_layout)
            layout.addWidget(flags_group)
        else:
            self._flag_checkboxes = {}

        # Annotation flags (shown when a parent annotation is selected)
        self._ann_flags_group = QGroupBox("Annotation Flags")
        self._ann_flags_layout = QVBoxLayout()
        self._ann_flags_group.setLayout(self._ann_flags_layout)
        self._ann_flags_group.setVisible(False)
        layout.addWidget(self._ann_flags_group)
        self._ann_flag_checkboxes: dict[str, QCheckBox] = {}
        self._current_ann_uid: Optional[str] = None

        # Tags (shown when a parent annotation is selected)
        self._tags_group = QGroupBox("Tags")
        self._tags_layout = QVBoxLayout()
        self._tags_group.setLayout(self._tags_layout)
        self._tags_group.setVisible(False)
        layout.addWidget(self._tags_group)
        self._tag_combos: dict[str, QComboBox] = {}
        self._tag_labels: list[QLabel] = []

        # Current tool
        self.tool_label = QLabel("Tool: Select")
        layout.addWidget(self.tool_label)

        # Active parent
        self.parent_label = QLabel("Parent: None")
        layout.addWidget(self.parent_label)

        # Key help
        help_group = QGroupBox("Shortcuts")
        help_layout = QVBoxLayout()
        help_layout.addWidget(QLabel("V: Select tool"))
        help_layout.addWidget(QLabel("1-9: Select Nth annotation tool"))
        help_layout.addWidget(QLabel("Tab: Cycle schema"))
        help_layout.addWidget(QLabel("Space: Toggle no-target"))
        help_layout.addWidget(QLabel("N: Next untagged image"))
        help_layout.addWidget(QLabel("Ctrl+←/→: Prev/next image"))
        help_layout.addWidget(QLabel("Ctrl+R: Rotate right"))
        help_layout.addWidget(QLabel("Ctrl+Shift+R: Rotate left"))
        help_layout.addWidget(QLabel("F: Fit view"))
        help_layout.addWidget(QLabel("[/]: Annotation size"))
        help_layout.addWidget(QLabel("Ctrl+Z/Y: Undo/Redo"))
        help_layout.addWidget(QLabel("Ctrl+S: Save"))
        help_layout.addWidget(QLabel("Del: Delete selected"))
        help_layout.addWidget(QLabel("Arrows: Nudge (Shift=10px)"))
        help_layout.addWidget(QLabel("Wheel: Zoom | Mid-click: Pan"))
        help_group.setLayout(help_layout)
        layout.addWidget(help_group)

        layout.addStretch()

    # --- Image flags ---

    def set_flags(self, flags: dict[str, bool]):
        for flag_id, value in flags.items():
            cb = self._flag_checkboxes.get(flag_id)
            if cb:
                cb.blockSignals(True)
                cb.setChecked(value)
                cb.blockSignals(False)

    def get_flags(self) -> dict[str, bool]:
        return {fid: cb.isChecked() for fid, cb in self._flag_checkboxes.items()}

    def _on_flag_toggled(self, flag_id: str, checked: bool):
        self.flag_changed.emit(flag_id, checked)

    # --- Annotation flags ---

    def set_annotation_flags(self, ann_uid: str, type_id: str, flags: dict[str, bool]):
        self._current_ann_uid = ann_uid

        # Clear old checkboxes
        for cb in self._ann_flag_checkboxes.values():
            self._ann_flags_layout.removeWidget(cb)
            cb.deleteLater()
        self._ann_flag_checkboxes.clear()

        type_def = self.schema.get_type(type_id)
        if not type_def.annotation_flags:
            self._ann_flags_group.setVisible(False)
            return

        for fdef in type_def.annotation_flags:
            cb = QCheckBox(fdef.label)
            cb.setChecked(flags.get(fdef.id, fdef.default))
            cb.toggled.connect(
                lambda checked, fid=fdef.id: self._on_ann_flag_toggled(fid, checked)
            )
            self._ann_flag_checkboxes[fdef.id] = cb
            self._ann_flags_layout.addWidget(cb)
        self._ann_flags_group.setVisible(True)

    def clear_annotation_flags(self):
        self._current_ann_uid = None
        self._ann_flags_group.setVisible(False)
        for cb in self._ann_flag_checkboxes.values():
            self._ann_flags_layout.removeWidget(cb)
            cb.deleteLater()
        self._ann_flag_checkboxes.clear()

    def _on_ann_flag_toggled(self, flag_id: str, checked: bool):
        if self._current_ann_uid:
            self.annotation_flag_changed.emit(self._current_ann_uid, flag_id, checked)

    # --- Annotation tags ---

    def set_annotation_tags(self, ann_uid: str, type_id: str, tags: dict[str, str]):
        self._current_ann_uid = ann_uid

        # Clear old tag widgets
        for combo in self._tag_combos.values():
            self._tags_layout.removeWidget(combo)
            combo.deleteLater()
        for lbl in self._tag_labels:
            self._tags_layout.removeWidget(lbl)
            lbl.deleteLater()
        self._tag_combos.clear()
        self._tag_labels.clear()

        type_def = self.schema.get_type(type_id)
        if not type_def.tag_groups:
            self._tags_group.setVisible(False)
            return

        for tg in type_def.tag_groups:
            label = QLabel(f"{tg.label}:")
            self._tag_labels.append(label)
            self._tags_layout.addWidget(label)

            combo = QComboBox()
            combo.addItems(tg.options)
            current = tags.get(tg.id, tg.default)
            idx = tg.options.index(current) if current in tg.options else 0
            combo.setCurrentIndex(idx)
            combo.currentTextChanged.connect(
                lambda text, gid=tg.id: self._on_tag_changed(gid, text)
            )
            self._tag_combos[tg.id] = combo
            self._tags_layout.addWidget(combo)

        self._tags_group.setVisible(True)

    def clear_annotation_tags(self):
        self._tags_group.setVisible(False)
        for combo in self._tag_combos.values():
            self._tags_layout.removeWidget(combo)
            combo.deleteLater()
        for lbl in self._tag_labels:
            self._tags_layout.removeWidget(lbl)
            lbl.deleteLater()
        self._tag_combos.clear()
        self._tag_labels.clear()

    def _on_tag_changed(self, group_id: str, selected: str):
        if self._current_ann_uid:
            self.annotation_tag_changed.emit(self._current_ann_uid, group_id, selected)

    # --- Labels ---

    def set_schema(self, schema: SchemaConfig):
        """Switch which schema's types are used for flag/tag display."""
        self.schema = schema

    def set_tool_text(self, text: str):
        self.tool_label.setText(f"Tool: {text}")

    def set_parent_text(self, text: str):
        self.parent_label.setText(f"Parent: {text}")
