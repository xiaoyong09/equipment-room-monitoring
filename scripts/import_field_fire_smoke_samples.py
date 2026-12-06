from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import cv2

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.services.annotation_service import AnnotationService
from backend.services.database import DatabaseService


IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Import a directory of field fire/smoke images into a local annotation project queue."
    )
    parser.add_argument("--project-id", default="", help="Existing annotation project id.")
    parser.add_argument("--project-name", default="", help="Create or reuse a project by this name when project-id is not given.")
    parser.add_argument("--project-description", default="", help="Optional description when creating a project.")
    parser.add_argument("--source-dir", required=True, help="Directory containing field images to import.")
    parser.add_argument("--camera-id", default="", help="Optional camera id to stamp onto imported items.")
    parser.add_argument("--source-type", default="field_import", help="Source type recorded for imported items.")
    parser.add_argument(
        "--db-path",
        default=os.environ.get("MONITOR_DB_PATH", str(PROJECT_ROOT / "data" / "monitor.db")),
        help="SQLite database path.",
    )
    parser.add_argument("--assets-root", default="", help="Optional annotation assets root override.")
    parser.add_argument("--recursive", action="store_true", help="Import images recursively.")
    parser.add_argument("--limit", type=int, default=0, help="Maximum number of images to import. 0 means no limit.")
    return parser


def _iter_images(source_dir: Path, recursive: bool) -> list[Path]:
    pattern = "**/*" if recursive else "*"
    return sorted(
        path for path in source_dir.glob(pattern)
        if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES
    )


def _resolve_project(service: AnnotationService, project_id: str, project_name: str, description: str):
    if project_id:
        project = service.get_project(project_id)
        if not project:
            raise ValueError(f"annotation project not found: {project_id}")
        return project

    if not project_name.strip():
        raise ValueError("either --project-id or --project-name is required")

    for project in service.list_projects():
        if project.name == project_name.strip():
            return project

    return service.create_project(
        name=project_name.strip(),
        description=description.strip(),
        labels=["fire", "smoke"],
    )


def _image_size(image_bytes: bytes) -> tuple[int | None, int | None]:
    image = cv2.imdecode(
        cv2.UMat(bytearray(image_bytes)).get() if False else None,  # pragma: no cover
        cv2.IMREAD_COLOR,
    )
    return None, None


def import_samples(
    project_id: str,
    project_name: str,
    project_description: str,
    source_dir: Path,
    camera_id: str,
    source_type: str,
    db_path: str,
    assets_root: str,
    recursive: bool,
    limit: int,
) -> dict:
    db = DatabaseService(db_path)
    service = AnnotationService(db, assets_root=Path(assets_root) if assets_root else None)
    project = _resolve_project(service, project_id, project_name, project_description)

    image_paths = _iter_images(source_dir, recursive=recursive)
    if limit > 0:
        image_paths = image_paths[:limit]

    imported = []
    for image_path in image_paths:
        image_bytes = image_path.read_bytes()
        image = cv2.imdecode(
            cv2.imdecode.__self__.frombuffer(image_bytes, dtype=None) if False else None,  # pragma: no cover
            cv2.IMREAD_COLOR,
        )
        width = None
        height = None
        if image is None:
            decoded = cv2.imdecode(
                __import__("numpy").frombuffer(image_bytes, dtype=__import__("numpy").uint8),
                cv2.IMREAD_COLOR,
            )
            if decoded is not None:
                height, width = decoded.shape[:2]
        else:  # pragma: no cover
            height, width = image.shape[:2]

        item = service.enqueue_item(
            project_id=project.id,
            camera_id=camera_id,
            filename=image_path.name,
            image_bytes=image_bytes,
            source_type=source_type,
            image_width=width,
            image_height=height,
        )
        imported.append(
            {
                "item_id": item.id,
                "filename": item.filename,
                "camera_id": item.camera_id,
                "status": item.status,
            }
        )

    return {
        "project_id": project.id,
        "project_name": project.name,
        "imported_count": len(imported),
        "source_dir": str(source_dir.resolve()),
        "items": imported,
    }


def main() -> int:
    args = build_parser().parse_args()
    result = import_samples(
        project_id=args.project_id,
        project_name=args.project_name,
        project_description=args.project_description,
        source_dir=Path(args.source_dir).resolve(),
        camera_id=args.camera_id,
        source_type=args.source_type,
        db_path=args.db_path,
        assets_root=args.assets_root,
        recursive=bool(args.recursive),
        limit=args.limit,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
