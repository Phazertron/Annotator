"""Application factory with theme support."""
from __future__ import annotations

import os
import sys

from PyQt5.QtWidgets import QApplication
from PyQt5.QtGui import QIcon

from annotator.models.schema import SchemaConfig
from annotator.main_window import MainWindow
from annotator.theme import load_prefs, apply_theme


def create_app(schema_paths: list[str] | str, dataset_path: str) -> tuple[QApplication, MainWindow]:
    app = QApplication(sys.argv)
    app.setApplicationName("Annotator")

    # Application icon
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    icon_path = os.path.join(base_dir, "icons", "app_icon.png")
    if os.path.exists(icon_path):
        app.setWindowIcon(QIcon(icon_path))

    # Apply saved theme
    prefs = load_prefs()
    if prefs.get("dark_mode", False):
        apply_theme(app, True)

    # Load all schemas
    if isinstance(schema_paths, str):
        schema_paths = [schema_paths]
    schemas = [SchemaConfig.load(p) for p in schema_paths]

    window = MainWindow(schemas=schemas, dataset_path=dataset_path)
    window.show()
    return app, window
