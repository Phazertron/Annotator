"""Schema configuration loaded from JSON."""
from __future__ import annotations

import json
from colorsys import hsv_to_rgb
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

GOLDEN_ANGLE = 137.508


@dataclass
class AnnotationFlagDef:
    id: str
    label: str
    default: bool = False
    disables_color_sampling: bool = False


@dataclass
class TagGroupDef:
    id: str
    label: str
    options: list[str] = field(default_factory=list)
    default: str = ""
    disables_children: dict[str, list[str]] = field(default_factory=dict)


@dataclass
class AnnotationTypeDef:
    id: str
    label: str
    type: str  # "box" or "point"
    color: str = ""  # hex color e.g. "#00FF00", empty = auto-assign
    min_count: int = 0
    max_count: Optional[int] = None
    parent: Optional[str] = None
    children: list[str] = field(default_factory=list)
    radius: int = 5
    sample_color: bool = False
    sample_color_description: str = ""
    icon: Optional[str] = None  # path relative to schema dir
    annotation_flags: list[AnnotationFlagDef] = field(default_factory=list)
    tag_groups: list[TagGroupDef] = field(default_factory=list)


@dataclass
class ImageFlagDef:
    id: str
    label: str
    default: bool = False
    disables_color_sampling: bool = False


@dataclass
class SchemaConfig:
    schema_name: str
    schema_version: str
    description: str
    annotation_types: list[AnnotationTypeDef]
    image_flags: list[ImageFlagDef]
    schema_dir: str = ""

    @classmethod
    def load(cls, path: str) -> SchemaConfig:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)

        schema_dir = str(Path(path).parent)

        types = []
        for t in data.get("annotation_types", []):
            # Parse annotation flags
            ann_flags = []
            for af in t.get("annotation_flags", []):
                ann_flags.append(AnnotationFlagDef(
                    id=af["id"],
                    label=af["label"],
                    default=af.get("default", False),
                    disables_color_sampling=af.get("disables_color_sampling", False),
                ))

            # Parse tag groups
            tag_groups = []
            for tg in t.get("tag_groups", []):
                tag_groups.append(TagGroupDef(
                    id=tg["id"],
                    label=tg["label"],
                    options=tg.get("options", []),
                    default=tg.get("default", tg["options"][0] if tg.get("options") else ""),
                    disables_children=tg.get("disables_children", {}),
                ))

            types.append(AnnotationTypeDef(
                id=t["id"],
                label=t["label"],
                type=t["type"],
                color=t.get("color") or "",
                min_count=t.get("min_count", 0),
                max_count=t.get("max_count"),
                parent=t.get("parent"),
                children=t.get("children", []),
                radius=t.get("radius", 5),
                sample_color=t.get("sample_color", False),
                sample_color_description=t.get("sample_color_description", ""),
                icon=t.get("icon"),
                annotation_flags=ann_flags,
                tag_groups=tag_groups,
            ))

        # Auto-assign colors for types without one
        _auto_assign_colors(types)

        flags = []
        for fl in data.get("image_flags", []):
            flags.append(ImageFlagDef(
                id=fl["id"],
                label=fl["label"],
                default=fl.get("default", False),
                disables_color_sampling=fl.get("disables_color_sampling", False),
            ))

        return cls(
            schema_name=data["schema_name"],
            schema_version=data["schema_version"],
            description=data.get("description", ""),
            annotation_types=types,
            image_flags=flags,
            schema_dir=schema_dir,
        )

    def get_type(self, type_id: str) -> AnnotationTypeDef:
        for t in self.annotation_types:
            if t.id == type_id:
                return t
        raise KeyError(f"Unknown annotation type: {type_id}")

    def get_root_types(self) -> list[AnnotationTypeDef]:
        return [t for t in self.annotation_types if t.parent is None]

    def get_children_types(self, parent_id: str) -> list[AnnotationTypeDef]:
        return [t for t in self.annotation_types if t.parent == parent_id]

    def get_disabled_children(self, parent_type_id: str, tags: dict[str, str]) -> set[str]:
        """Given an annotation's tags, return child type_ids that should be disabled."""
        disabled: set[str] = set()
        type_def = self.get_type(parent_type_id)
        for tg in type_def.tag_groups:
            selected = tags.get(tg.id, tg.default)
            for child_id in tg.disables_children.get(selected, []):
                disabled.add(child_id)
        return disabled

    def to_dict(self) -> dict:
        """Serialize schema to JSON-compatible dict."""
        # Auto-compute children lists from parent references
        children_map: dict[str, list[str]] = {}
        for t in self.annotation_types:
            if t.parent:
                children_map.setdefault(t.parent, []).append(t.id)

        types_data = []
        for t in self.annotation_types:
            td: dict = {
                "id": t.id, "label": t.label, "type": t.type,
                "color": t.color, "min_count": t.min_count,
                "max_count": t.max_count, "parent": t.parent,
                "children": children_map.get(t.id, []),
                "radius": t.radius,
                "sample_color": t.sample_color,
                "sample_color_description": t.sample_color_description,
                "icon": t.icon,
            }
            if t.annotation_flags:
                td["annotation_flags"] = [
                    {"id": f.id, "label": f.label, "default": f.default,
                     "disables_color_sampling": f.disables_color_sampling}
                    for f in t.annotation_flags
                ]
            if t.tag_groups:
                td["tag_groups"] = [
                    {"id": g.id, "label": g.label, "options": g.options,
                     "default": g.default, "disables_children": g.disables_children}
                    for g in t.tag_groups
                ]
            types_data.append(td)

        return {
            "schema_name": self.schema_name,
            "schema_version": self.schema_version,
            "description": self.description,
            "annotation_types": types_data,
            "image_flags": [
                {"id": f.id, "label": f.label, "default": f.default,
                 "disables_color_sampling": f.disables_color_sampling}
                for f in self.image_flags
            ],
        }

    def save(self, path: str):
        """Write schema to JSON file."""
        data = self.to_dict()
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        self.schema_dir = str(Path(path).parent)


def _auto_assign_colors(types: list[AnnotationTypeDef]):
    """Assign colors using golden-angle hue spacing for types with no color."""
    need_color = [t for t in types if not t.color]
    for i, t in enumerate(need_color):
        hue = (i * GOLDEN_ANGLE) % 360
        r, g, b = hsv_to_rgb(hue / 360.0, 0.7, 0.9)
        t.color = f"#{int(r * 255):02X}{int(g * 255):02X}{int(b * 255):02X}"
