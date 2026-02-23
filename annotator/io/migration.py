"""Migrate old pic.json to per-image sidecar files."""
from __future__ import annotations

import json
import os
from pathlib import Path

from annotator.models.annotation import Annotation, ImageAnnotations


def migrate_pic_json(
    pic_json_path: str,
    dataset_path: str,
    schema_name: str = "feet",
    schema_version: str = "1.0",
) -> int:
    """Convert old-format pic.json to per-image sidecar files.

    Returns the number of images migrated.
    """
    if not os.path.exists(pic_json_path):
        return 0

    with open(pic_json_path, "r", encoding="utf-8") as f:
        old_data = json.load(f)

    migrated = 0
    for image_filename, hands_list in old_data.items():
        image_anns = ImageAnnotations(
            image_filename=image_filename,
            schema_name=schema_name,
            schema_version=schema_version,
            flags={"sole_view": False},
        )

        for hand in hands_list:
            box = hand["box"]  # [x1, y1, x2, y2]
            x = min(box[0], box[2])
            y = min(box[1], box[3])
            w = abs(box[2] - box[0])
            h = abs(box[3] - box[1])

            foot_ann = Annotation(type_id="foot_box", x=x, y=y, w=w, h=h)
            image_anns.add(foot_ann)

            for tip in hand.get("tips", []):
                tip_ann = Annotation(
                    type_id="toe_tip",
                    parent_uid=foot_ann.uid,
                    x=tip[0],
                    y=tip[1],
                )
                image_anns.add(tip_ann)

        sidecar_path = os.path.join(
            dataset_path, Path(image_filename).stem + ".json"
        )
        with open(sidecar_path, "w", encoding="utf-8") as f:
            json.dump(image_anns.to_dict(), f, indent=2)
        migrated += 1

    # Rename old file
    os.rename(pic_json_path, pic_json_path + ".migrated")
    return migrated


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Migrate pic.json to sidecar files")
    parser.add_argument("--input", default="pic.json", help="Path to old pic.json")
    parser.add_argument("--dataset", default="./dataset", help="Dataset directory")
    args = parser.parse_args()
    count = migrate_pic_json(args.input, args.dataset)
    print(f"Migrated {count} images.")
