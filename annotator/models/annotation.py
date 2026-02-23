"""Annotation data model - pure data, no Qt dependencies."""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class Annotation:
    uid: str = field(default_factory=lambda: str(uuid.uuid4()))
    type_id: str = ""
    parent_uid: Optional[str] = None
    x: float = 0.0
    y: float = 0.0
    w: float = 0.0
    h: float = 0.0
    sampled_color: Optional[tuple[int, int, int]] = None
    flags: dict[str, bool] = field(default_factory=dict)
    tags: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict:
        d: dict = {"uid": self.uid, "type_id": self.type_id, "x": self.x, "y": self.y}
        if self.parent_uid:
            d["parent_uid"] = self.parent_uid
        if self.w > 0 or self.h > 0:
            d["w"] = self.w
            d["h"] = self.h
        if self.sampled_color is not None:
            d["sampled_color"] = list(self.sampled_color)
        if self.flags:
            d["flags"] = self.flags
        if self.tags:
            d["tags"] = self.tags
        return d

    @classmethod
    def from_dict(cls, d: dict) -> Annotation:
        sc = d.get("sampled_color")
        return cls(
            uid=d["uid"],
            type_id=d["type_id"],
            parent_uid=d.get("parent_uid"),
            x=d.get("x", 0.0),
            y=d.get("y", 0.0),
            w=d.get("w", 0.0),
            h=d.get("h", 0.0),
            sampled_color=tuple(sc) if sc else None,
            flags=d.get("flags", {}),
            tags=d.get("tags", {}),
        )


@dataclass
class ImageAnnotations:
    image_filename: str
    schema_name: str
    schema_version: str
    annotations: list[Annotation] = field(default_factory=list)
    flags: dict[str, bool] = field(default_factory=dict)

    def get_root_annotations(self) -> list[Annotation]:
        return [a for a in self.annotations if a.parent_uid is None]

    def get_children(self, parent_uid: str) -> list[Annotation]:
        return [a for a in self.annotations if a.parent_uid == parent_uid]

    def find_by_uid(self, uid: str) -> Optional[Annotation]:
        for a in self.annotations:
            if a.uid == uid:
                return a
        return None

    def add(self, annotation: Annotation) -> None:
        self.annotations.append(annotation)

    def remove(self, uid: str) -> list[Annotation]:
        """Remove annotation and all descendants. Returns removed list."""
        removed = self._collect_tree(uid)
        uids = {a.uid for a in removed}
        self.annotations = [a for a in self.annotations if a.uid not in uids]
        return removed

    def _collect_tree(self, uid: str) -> list[Annotation]:
        result = []
        ann = self.find_by_uid(uid)
        if ann:
            result.append(ann)
            for child in self.get_children(uid):
                result.extend(self._collect_tree(child.uid))
        return result

    def to_dict(self) -> dict:
        return {
            "image": self.image_filename,
            "schema": self.schema_name,
            "schema_version": self.schema_version,
            "flags": self.flags,
            "annotations": [a.to_dict() for a in self.annotations],
        }

    @classmethod
    def from_dict(cls, d: dict) -> ImageAnnotations:
        return cls(
            image_filename=d["image"],
            schema_name=d["schema"],
            schema_version=d["schema_version"],
            flags=d.get("flags", {}),
            annotations=[Annotation.from_dict(a) for a in d.get("annotations", [])],
        )
