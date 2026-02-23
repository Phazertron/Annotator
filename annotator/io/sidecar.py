"""Per-image JSON sidecar file I/O with multi-schema support."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Optional

from annotator.models.annotation import ImageAnnotations


class SidecarIO:
    @staticmethod
    def sidecar_path(image_path: str, schema_name: str = "") -> str:
        p = Path(image_path)
        if schema_name:
            return str(p.with_suffix(f".{schema_name}.json"))
        return str(p.with_suffix(".json"))

    @staticmethod
    def exists(image_path: str, schema_name: str = "") -> bool:
        return os.path.exists(SidecarIO.sidecar_path(image_path, schema_name))

    @staticmethod
    def load(image_path: str, schema_name: str = "") -> Optional[ImageAnnotations]:
        sidecar = SidecarIO.sidecar_path(image_path, schema_name)
        if not os.path.exists(sidecar):
            # Backward compatibility: try old-style path without schema name
            if schema_name:
                old_path = SidecarIO.sidecar_path(image_path, "")
                if os.path.exists(old_path):
                    sidecar = old_path
                else:
                    return None
            else:
                return None
        with open(sidecar, "r", encoding="utf-8") as f:
            data = json.load(f)
        result = ImageAnnotations.from_dict(data)
        # Only use backward-compat sidecar if its schema matches what we asked for
        if schema_name and result.schema_name != schema_name:
            return None
        return result

    @staticmethod
    def save(image_path: str, annotations: ImageAnnotations, schema_name: str = ""):
        sidecar = SidecarIO.sidecar_path(image_path, schema_name)
        data = annotations.to_dict()
        with open(sidecar, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)

    @staticmethod
    def delete(image_path: str, schema_name: str = ""):
        """Remove the sidecar file if it exists."""
        sidecar = SidecarIO.sidecar_path(image_path, schema_name)
        if os.path.exists(sidecar):
            os.remove(sidecar)
