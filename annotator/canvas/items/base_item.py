"""Base mixin for annotation graphics items."""
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from annotator.models.annotation import Annotation
    from annotator.models.schema import AnnotationTypeDef


class BaseAnnotationItem:
    """Mixin that stores a reference to the Annotation data and type def."""

    def __init__(self, annotation: Annotation, type_def: AnnotationTypeDef):
        self.annotation = annotation
        self.type_def = type_def

    def sync_from_annotation(self):
        raise NotImplementedError

    def sync_to_annotation(self):
        raise NotImplementedError
