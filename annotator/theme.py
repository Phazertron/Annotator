"""Theme and preferences utilities."""
from __future__ import annotations

import json
from pathlib import Path

from PyQt5.QtWidgets import QApplication

PREFS_PATH = Path.home() / ".annotator_prefs.json"

DARK_QSS = """
QMainWindow, QWidget {
    background-color: #2b2b2b;
    color: #cccccc;
}
QDockWidget {
    color: #cccccc;
}
QDockWidget::title {
    background-color: #3c3f41;
    padding: 4px;
}
QTreeWidget, QListWidget {
    background-color: #313335;
    color: #cccccc;
    border: 1px solid #555555;
    alternate-background-color: #3c3f41;
}
QTreeWidget::item:selected, QListWidget::item:selected {
    background-color: #2d5f8a;
}
QToolBar {
    background-color: #3c3f41;
    border: none;
    spacing: 3px;
}
QToolBar QToolButton:checked {
    background-color: #4e5254;
    border: 1px solid #6a6a6a;
}
QPushButton {
    background-color: #4c5052;
    color: #cccccc;
    border: 1px solid #666666;
    padding: 4px 12px;
    border-radius: 3px;
}
QPushButton:hover {
    background-color: #5c6064;
}
QComboBox {
    background-color: #4c5052;
    color: #cccccc;
    border: 1px solid #666666;
    padding: 2px 6px;
}
QComboBox QAbstractItemView {
    background-color: #313335;
    color: #cccccc;
    selection-background-color: #2d5f8a;
}
QCheckBox {
    color: #cccccc;
}
QGroupBox {
    color: #aaaaaa;
    border: 1px solid #555555;
    margin-top: 6px;
    padding-top: 10px;
}
QGroupBox::title {
    subcontrol-origin: margin;
    padding: 0 3px;
}
QLabel {
    color: #cccccc;
}
QStatusBar {
    background-color: #3c3f41;
    color: #cccccc;
}
QMenuBar {
    background-color: #3c3f41;
    color: #cccccc;
}
QMenuBar::item:selected {
    background-color: #4e5254;
}
QHeaderView::section {
    background-color: #3c3f41;
    color: #cccccc;
    border: 1px solid #555555;
    padding: 2px;
}
"""


def load_prefs() -> dict:
    if PREFS_PATH.exists():
        try:
            with open(PREFS_PATH, "r") as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            return {}
    return {}


def save_prefs(prefs: dict):
    with open(PREFS_PATH, "w") as f:
        json.dump(prefs, f, indent=2)


def apply_theme(app: QApplication, dark: bool):
    if dark:
        app.setStyleSheet(DARK_QSS)
    else:
        app.setStyleSheet("")
