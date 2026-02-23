"""Backup manager: periodic .bak sidecar files for crash recovery."""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from typing import Optional

from annotator.models.annotation import ImageAnnotations
from annotator.models.image_list import SUPPORTED_EXTENSIONS


BACKUP_DIR_NAME = ".annotator_backup"


class BackupManager:
    """Manages backup sidecar files in a hidden folder within the dataset."""

    def __init__(self, dataset_path: str):
        self.dataset_path = dataset_path
        self.backup_dir = os.path.join(dataset_path, BACKUP_DIR_NAME)

    def _ensure_dir(self):
        os.makedirs(self.backup_dir, exist_ok=True)

    def _backup_path(self, image_filename: str, schema_name: str) -> str:
        stem = Path(image_filename).stem
        return os.path.join(self.backup_dir, f"{stem}.{schema_name}.json.bak")

    def write_backup(self, image_filename: str, annotations: ImageAnnotations,
                     schema_name: str):
        """Write a backup sidecar for one image + schema."""
        self._ensure_dir()
        path = self._backup_path(image_filename, schema_name)
        data = annotations.to_dict()
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)

    def restore_backup(self, image_filename: str, schema_name: str
                       ) -> Optional[ImageAnnotations]:
        """Load a backup sidecar. Returns None if no backup exists."""
        path = self._backup_path(image_filename, schema_name)
        if not os.path.exists(path):
            return None
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return ImageAnnotations.from_dict(data)
        except (json.JSONDecodeError, KeyError, OSError):
            return None

    def clear_backup(self, image_filename: str, schema_name: str):
        """Remove a single backup file."""
        path = self._backup_path(image_filename, schema_name)
        if os.path.exists(path):
            os.remove(path)

    def clear_all(self):
        """Remove the entire backup directory."""
        if os.path.isdir(self.backup_dir):
            shutil.rmtree(self.backup_dir, ignore_errors=True)

    def check_for_backups(self, schema_names: list[str]
                          ) -> list[tuple[str, str]]:
        """Return list of (image_filename, schema_name) with orphaned backups.

        An orphaned backup is one where the backup is newer than the sidecar
        (or the sidecar doesn't exist), suggesting unsaved work.
        """
        if not os.path.isdir(self.backup_dir):
            return []

        results = []
        for bak_file in os.listdir(self.backup_dir):
            if not bak_file.endswith(".json.bak"):
                continue
            # Parse: stem.schema_name.json.bak
            base = bak_file[:-len(".json.bak")]  # stem.schema_name
            dot_idx = base.rfind(".")
            if dot_idx < 0:
                continue
            stem = base[:dot_idx]
            schema_name = base[dot_idx + 1:]
            if schema_name not in schema_names:
                continue

            # Find the original image file
            image_filename = None
            for ext in SUPPORTED_EXTENSIONS:
                candidate = stem + ext
                if os.path.exists(os.path.join(self.dataset_path, candidate)):
                    image_filename = candidate
                    break
            if not image_filename:
                continue

            # Check if backup is newer than sidecar
            bak_path = os.path.join(self.backup_dir, bak_file)
            sidecar_path = os.path.join(
                self.dataset_path, f"{stem}.{schema_name}.json"
            )
            if not os.path.exists(sidecar_path):
                results.append((image_filename, schema_name))
            elif os.path.getmtime(bak_path) > os.path.getmtime(sidecar_path):
                results.append((image_filename, schema_name))

        return results
