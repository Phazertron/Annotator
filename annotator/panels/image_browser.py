"""Left dock panel: image list with filter dropdown and schema-aware labels."""
from __future__ import annotations

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QListWidget, QListWidgetItem,
    QComboBox, QLabel, QHBoxLayout, QLineEdit,
)
from PyQt5.QtGui import QColor
from PyQt5.QtCore import pyqtSignal

from annotator.models.image_list import ImageListModel, FilterMode


class ImageBrowserPanel(QWidget):
    image_selected = pyqtSignal(str)  # filename

    def __init__(self, dataset_path: str, schema_names: list[str] | str = "",
                 parent=None):
        super().__init__(parent)
        # Normalize to list
        if isinstance(schema_names, str):
            self._schema_names = [schema_names] if schema_names else []
        else:
            self._schema_names = list(schema_names)

        self.model = ImageListModel(dataset_path, self._schema_names)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)

        # Filter row
        filter_layout = QHBoxLayout()
        filter_layout.addWidget(QLabel("Filter:"))
        self.filter_combo = QComboBox()
        if self._schema_names:
            tag_label = ", ".join(self._schema_names)
            self.filter_combo.addItems([
                "All Images",
                f"Untagged ({tag_label})",
                f"Tagged ({tag_label})",
            ])
        else:
            self.filter_combo.addItems(["All Images", "Untagged Only", "Tagged Only"])
        self.filter_combo.currentIndexChanged.connect(self._on_filter_changed)
        filter_layout.addWidget(self.filter_combo)
        layout.addLayout(filter_layout)

        # Search box
        self._search_edit = QLineEdit()
        self._search_edit.setPlaceholderText("Search filename...")
        self._search_edit.setClearButtonEnabled(True)
        self._search_edit.textChanged.connect(self._on_search_changed)
        layout.addWidget(self._search_edit)
        self._search_text = ""

        # Count
        self.count_label = QLabel()
        layout.addWidget(self.count_label)

        # List
        self.list_widget = QListWidget()
        self.list_widget.currentItemChanged.connect(self._on_item_changed)
        layout.addWidget(self.list_widget)

        self._current_filter = FilterMode.ALL
        self._populate_list()

    def _on_filter_changed(self, index: int):
        modes = [FilterMode.ALL, FilterMode.UNTAGGED, FilterMode.TAGGED]
        self._current_filter = modes[index]
        self._populate_list()

    def _on_search_changed(self, text: str):
        self._search_text = text.strip().lower()
        self._populate_list()

    def _populate_list(self):
        current_text = None
        if self.list_widget.currentItem():
            current_text = self.list_widget.currentItem().text()

        self.list_widget.blockSignals(True)
        self.list_widget.clear()
        entries = self.model.get_filtered(self._current_filter)

        # Apply filename search filter
        if self._search_text:
            entries = [e for e in entries if self._search_text in e.filename.lower()]

        reselect_row = -1
        schema_names = self.model.schema_names
        multi_schema = len(schema_names) > 1

        for i, entry in enumerate(entries):
            item = QListWidgetItem(entry.filename)
            if multi_schema and entry.sidecar_status:
                all_tagged = all(
                    entry.sidecar_status.get(s, False) for s in schema_names
                )
                any_tagged = any(
                    entry.sidecar_status.get(s, False) for s in schema_names
                )
                if all_tagged:
                    item.setForeground(QColor("#88CC88"))  # green
                elif any_tagged:
                    item.setForeground(QColor("#CCCC44"))  # yellow
                # else: default color (grey/none)
            elif entry.has_sidecar:
                item.setForeground(QColor("#88CC88"))
            self.list_widget.addItem(item)
            if entry.filename == current_text:
                reselect_row = i

        self.count_label.setText(f"{len(entries)} images")

        if reselect_row >= 0:
            self.list_widget.setCurrentRow(reselect_row)
        self.list_widget.blockSignals(False)

    def _on_item_changed(self, current: QListWidgetItem, previous: QListWidgetItem):
        if current:
            self.image_selected.emit(current.text())

    def refresh(self):
        self.model.refresh()
        self._populate_list()

    def select_image(self, filename: str):
        for i in range(self.list_widget.count()):
            item = self.list_widget.item(i)
            if item.text() == filename:
                self.list_widget.setCurrentItem(item)
                return
