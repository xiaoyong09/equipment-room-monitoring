from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.core.annotation_export import export_annotation_dataset
from backend.services.annotation_service import AnnotationService
from backend.services.database import DatabaseService


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Export reviewed annotation items into a YOLO dataset.")
    parser.add_argument("--project-id", required=True, help="Annotation project id to export.")
    parser.add_argument(
        "--db-path",
        default=os.environ.get("MONITOR_DB_PATH", str(PROJECT_ROOT / "data" / "monitor.db")),
        help="SQLite database path.",
    )
    parser.add_argument(
        "--assets-root",
        default="",
        help="Optional annotation asset root override.",
    )
    parser.add_argument(
        "--output-root",
        default=str(PROJECT_ROOT / "data" / "annotation-exports"),
        help="Output directory for exported datasets.",
    )
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    db = DatabaseService(args.db_path)
    service = AnnotationService(db, assets_root=Path(args.assets_root) if args.assets_root else None)
    result = export_annotation_dataset(
        annotation_service=service,
        project_id=args.project_id,
        output_root=args.output_root,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
