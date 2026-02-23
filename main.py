"""Image Annotation Tool - Entry Point."""
import sys
import argparse

from annotator.app import create_app


def main():
    parser = argparse.ArgumentParser(description="Modular Image Annotation Tool")
    parser.add_argument(
        "--schema", type=str, nargs="+", default=["schemas/feet.json"],
        help="Path(s) to schema JSON config file(s)",
    )
    parser.add_argument(
        "--dataset", type=str, default="./dataset",
        help="Path to image dataset directory",
    )
    parser.add_argument(
        "--migrate", type=str, default=None,
        help="Path to old pic.json to migrate to sidecar files",
    )
    args = parser.parse_args()

    if args.migrate:
        from annotator.io.migration import migrate_pic_json
        count = migrate_pic_json(args.migrate, args.dataset)
        print(f"Migrated {count} images.")
        return

    app, window = create_app(schema_paths=args.schema, dataset_path=args.dataset)
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
