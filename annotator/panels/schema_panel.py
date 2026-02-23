"""Schema tool panel - one per loaded schema, shown in the left dock."""
from __future__ import annotations

import os
from typing import Optional

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGroupBox, QToolButton,
    QPushButton,
)
from PyQt5.QtGui import QIcon, QPixmap, QColor, QPainter, QPen
from PyQt5.QtCore import pyqtSignal, Qt, QSize

from annotator.models.schema import SchemaConfig, AnnotationTypeDef


class _ClickableGroupBox(QGroupBox):
    """QGroupBox that emits clicked() on mouse press."""
    clicked = pyqtSignal()

    def mousePressEvent(self, event):
        self.clicked.emit()
        super().mousePressEvent(event)


class SchemaPanel(QWidget):
    tool_selected = pyqtSignal(str, str)        # schema_name, type_id
    mark_empty_requested = pyqtSignal(str)      # schema_name
    schema_clicked = pyqtSignal(str)            # schema_name (just switch, no tool)

    def __init__(self, schema: SchemaConfig, parent=None):
        super().__init__(parent)
        self.schema = schema
        self._tool_buttons: dict[str, QToolButton] = {}
        self._is_active = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(2, 2, 2, 2)

        self._group = _ClickableGroupBox(schema.schema_name)
        self._group.clicked.connect(
            lambda: self.schema_clicked.emit(self.schema.schema_name)
        )
        group_layout = QVBoxLayout()

        # Tool buttons in a flow row
        btn_layout = QHBoxLayout()
        root_idx = 0
        for type_def in schema.annotation_types:
            btn = QToolButton()
            btn.setIconSize(QSize(28, 28))
            btn.setIcon(self._make_icon(type_def))
            if type_def.parent is None:
                root_idx += 1
                btn.setToolTip(f"{type_def.label} ({type_def.type}) — shortcut: {root_idx}")
            else:
                btn.setToolTip(f"{type_def.label} ({type_def.type}) — child of {type_def.parent}")
            btn.setCheckable(True)
            if type_def.parent is not None:
                btn.setEnabled(False)
            btn.clicked.connect(
                lambda checked, tid=type_def.id: self._on_tool_clicked(tid)
            )
            self._tool_buttons[type_def.id] = btn
            btn_layout.addWidget(btn)

        # Mark Empty toggle button
        mark_btn = QPushButton(self._load_system_icon("mark_empty"), "E")
        mark_btn.setToolTip(f"Toggle no-target / mark empty ({schema.schema_name}) (E)")
        mark_btn.setFixedWidth(34)
        mark_btn.clicked.connect(
            lambda: self.mark_empty_requested.emit(self.schema.schema_name)
        )
        btn_layout.addWidget(mark_btn)
        btn_layout.addStretch()

        group_layout.addLayout(btn_layout)
        self._group.setLayout(group_layout)
        layout.addWidget(self._group)

    def _on_tool_clicked(self, type_id: str):
        # Uncheck all other buttons in this panel
        for tid, btn in self._tool_buttons.items():
            if tid != type_id:
                btn.setChecked(False)
        self.tool_selected.emit(self.schema.schema_name, type_id)

    def _make_icon(self, type_def: AnnotationTypeDef) -> QIcon:
        """Build icon with colored border, same as MainWindow._load_type_icon."""
        border_color = QColor(type_def.color)
        size = 28
        inner_size = 22
        offset = (size - inner_size) // 2

        if type_def.icon and self.schema.schema_dir:
            icon_path = os.path.join(self.schema.schema_dir, type_def.icon)
            if os.path.exists(icon_path):
                inner_px = QPixmap(icon_path).scaled(
                    inner_size, inner_size, Qt.KeepAspectRatio, Qt.SmoothTransformation
                )
            else:
                inner_px = QPixmap(inner_size, inner_size)
                inner_px.fill(border_color)
        else:
            inner_px = QPixmap(inner_size, inner_size)
            inner_px.fill(border_color)

        result = QPixmap(size, size)
        result.fill(Qt.transparent)
        painter = QPainter(result)
        painter.drawPixmap(offset, offset, inner_px)
        painter.setPen(QPen(border_color, 2))
        painter.setBrush(Qt.NoBrush)
        painter.drawRect(0, 0, size - 1, size - 1)
        painter.end()
        return QIcon(result)

    def _load_system_icon(self, name: str) -> QIcon:
        base_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        icon_path = os.path.join(base_dir, "icons", "system", f"{name}.png")
        if os.path.exists(icon_path):
            return QIcon(icon_path)
        return QIcon()

    def set_active_parent(self, uid: Optional[str], disabled_children: set[str] = None):
        """Enable/disable child tool buttons based on active parent."""
        if disabled_children is None:
            disabled_children = set()
        for type_def in self.schema.annotation_types:
            btn = self._tool_buttons.get(type_def.id)
            if btn and type_def.parent is not None:
                enabled = uid is not None and type_def.id not in disabled_children
                btn.setEnabled(enabled)

    def deselect_all(self):
        """Uncheck all tool buttons."""
        for btn in self._tool_buttons.values():
            btn.setChecked(False)

    def set_active(self, active: bool):
        """Visual indication of whether this schema is the active one."""
        self._is_active = active
        if active:
            self._group.setStyleSheet(
                "QGroupBox { border: 2px solid palette(highlight); "
                "font-weight: bold; }"
            )
        else:
            self._group.setStyleSheet("")
            self.deselect_all()
