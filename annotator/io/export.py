"""Export annotations to common ML formats (COCO JSON, YOLO TXT)."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Optional

from PIL import Image

from annotator.models.schema import SchemaConfig
from annotator.models.image_list import SUPPORTED_EXTENSIONS
from annotator.io.sidecar import SidecarIO


def _image_dimensions(image_path: str) -> tuple[int, int]:
    """Return (width, height) of an image without fully loading it."""
    with Image.open(image_path) as img:
        return img.size


def export_coco(dataset_path: str, schema: SchemaConfig,
                output_path: str, progress_cb=None) -> int:
    """Export annotations to COCO JSON format.

    Args:
        dataset_path: Path to the dataset folder.
        schema: The schema to export.
        output_path: Path for the output JSON file.
        progress_cb: Optional callback(current, total) for progress.

    Returns:
        Number of images with annotations exported.
    """
    sn = schema.schema_name

    # Build category mapping (only box and point types)
    categories = []
    cat_id_map: dict[str, int] = {}
    for i, td in enumerate(schema.annotation_types):
        cat_id = i + 1
        cat_id_map[td.id] = cat_id
        cat_entry = {
            "id": cat_id,
            "name": td.id,
            "supercategory": td.parent or "none",
        }
        if td.type == "point":
            cat_entry["keypoints"] = [td.id]
            cat_entry["skeleton"] = []
        categories.append(cat_entry)

    images_list = []
    annotations_list = []
    ann_id = 1
    exported = 0

    image_files = sorted(
        f for f in os.listdir(dataset_path)
        if Path(f).suffix.lower() in SUPPORTED_EXTENSIONS
    )

    for img_idx, img_file in enumerate(image_files):
        if progress_cb:
            progress_cb(img_idx, len(image_files))

        img_path = os.path.join(dataset_path, img_file)
        ann_data = SidecarIO.load(img_path, sn)
        if not ann_data or not ann_data.annotations:
            continue

        w, h = _image_dimensions(img_path)
        image_id = img_idx + 1
        images_list.append({
            "id": image_id,
            "file_name": img_file,
            "width": w,
            "height": h,
        })

        for ann in ann_data.annotations:
            cat_id = cat_id_map.get(ann.type_id)
            if cat_id is None:
                continue

            td = schema.get_type(ann.type_id)
            coco_ann: dict = {
                "id": ann_id,
                "image_id": image_id,
                "category_id": cat_id,
            }

            if td.type == "box":
                coco_ann["bbox"] = [ann.x, ann.y, ann.w, ann.h]
                coco_ann["area"] = ann.w * ann.h
                coco_ann["iscrowd"] = 0
            elif td.type == "point":
                # COCO keypoint: [x, y, visibility] visibility=2 means visible
                coco_ann["keypoints"] = [ann.x, ann.y, 2]
                coco_ann["num_keypoints"] = 1
                coco_ann["bbox"] = [ann.x - 1, ann.y - 1, 2, 2]
                coco_ann["area"] = 4

            # Store parent UID and tags as extra metadata
            if ann.parent_uid:
                coco_ann["parent_uid"] = ann.parent_uid
            if ann.tags:
                coco_ann["attributes"] = dict(ann.tags)
            if ann.sampled_color:
                coco_ann["sampled_color"] = list(ann.sampled_color)

            annotations_list.append(coco_ann)
            ann_id += 1

        exported += 1

    coco_data = {
        "images": images_list,
        "annotations": annotations_list,
        "categories": categories,
    }

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(coco_data, f, indent=2, ensure_ascii=False)

    return exported


def export_yolo(dataset_path: str, schema: SchemaConfig,
                output_dir: str, progress_cb=None) -> int:
    """Export box annotations to YOLO TXT format.

    Args:
        dataset_path: Path to the dataset folder.
        schema: The schema to export.
        output_dir: Directory for output .txt files and classes.txt.
        progress_cb: Optional callback(current, total) for progress.

    Returns:
        Number of images with annotations exported.
    """
    sn = schema.schema_name
    os.makedirs(output_dir, exist_ok=True)

    # Build class mapping (box types only)
    class_ids: dict[str, int] = {}
    class_names: list[str] = []
    for td in schema.annotation_types:
        if td.type == "box":
            class_ids[td.id] = len(class_names)
            class_names.append(td.id)

    # Write classes.txt
    classes_path = os.path.join(output_dir, "classes.txt")
    with open(classes_path, "w", encoding="utf-8") as f:
        for name in class_names:
            f.write(name + "\n")

    image_files = sorted(
        f for f in os.listdir(dataset_path)
        if Path(f).suffix.lower() in SUPPORTED_EXTENSIONS
    )

    exported = 0
    for img_idx, img_file in enumerate(image_files):
        if progress_cb:
            progress_cb(img_idx, len(image_files))

        img_path = os.path.join(dataset_path, img_file)
        ann_data = SidecarIO.load(img_path, sn)
        if not ann_data or not ann_data.annotations:
            continue

        w, h = _image_dimensions(img_path)
        if w == 0 or h == 0:
            continue

        lines = []
        for ann in ann_data.annotations:
            cls_id = class_ids.get(ann.type_id)
            if cls_id is None:
                continue  # Skip point types
            # YOLO format: class x_center y_center width height (normalized)
            x_center = (ann.x + ann.w / 2) / w
            y_center = (ann.y + ann.h / 2) / h
            bw = ann.w / w
            bh = ann.h / h
            lines.append(f"{cls_id} {x_center:.6f} {y_center:.6f} {bw:.6f} {bh:.6f}")

        if lines:
            txt_path = os.path.join(output_dir, Path(img_file).stem + ".txt")
            with open(txt_path, "w", encoding="utf-8") as f:
                f.write("\n".join(lines) + "\n")
            exported += 1

    return exported
