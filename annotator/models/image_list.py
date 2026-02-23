"""Image list model with filtering support and multi-schema awareness."""
from __future__ import annotations

import os
from enum import Enum
from pathlib import Path
from dataclasses import dataclass, field


class FilterMode(Enum):
    ALL = "all"
    UNTAGGED = "untagged"
    TAGGED = "tagged"


@dataclass
class ImageEntry:
    filename: str
    has_sidecar: bool
    sidecar_status: dict[str, bool] = field(default_factory=dict)  # schema_name -> has_sidecar


SUPPORTED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".tiff", ".webp"}


class ImageListModel:
    def __init__(self, dataset_path: str, schema_names: list[str] | str = ""):
        self.dataset_path = dataset_path
        # Support both old single-string and new list API
        if isinstance(schema_names, str):
            self.schema_names = [schema_names] if schema_names else []
        else:
            self.schema_names = list(schema_names)
        self.entries: list[ImageEntry] = []
        self.refresh()

    def refresh(self):
        self.entries.clear()
        if not os.path.isdir(self.dataset_path):
            return
        for fname in sorted(os.listdir(self.dataset_path)):
            ext = Path(fname).suffix.lower()
            if ext in SUPPORTED_EXTENSIONS:
                status = {}
                for sn in self.schema_names:
                    sidecar = self._sidecar_path(fname, sn)
                    status[sn] = os.path.exists(sidecar)
                has_any = any(status.values()) if status else False
                # Fallback for no schema names
                if not self.schema_names:
                    old_sidecar = self._sidecar_path(fname, "")
                    has_any = os.path.exists(old_sidecar)
                self.entries.append(ImageEntry(
                    filename=fname,
                    has_sidecar=has_any,
                    sidecar_status=status,
                ))

    def _sidecar_path(self, image_filename: str, schema_name: str = "") -> str:
        stem = Path(image_filename).stem
        if schema_name:
            return os.path.join(self.dataset_path, f"{stem}.{schema_name}.json")
        return os.path.join(self.dataset_path, f"{stem}.json")

    def get_filtered(self, mode: FilterMode) -> list[ImageEntry]:
        if mode == FilterMode.ALL:
            return list(self.entries)
        elif mode == FilterMode.UNTAGGED:
            return [e for e in self.entries if not e.has_sidecar]
        elif mode == FilterMode.TAGGED:
            return [e for e in self.entries if e.has_sidecar]
        return list(self.entries)

    def mark_tagged(self, filename: str):
        for e in self.entries:
            if e.filename == filename:
                e.has_sidecar = True
                break
