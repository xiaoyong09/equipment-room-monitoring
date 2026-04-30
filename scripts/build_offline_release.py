from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.core.distribution import build_offline_release_bundle


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Create an offline-ready release staging directory.")
    parser.add_argument(
        "--project-root",
        default=str(PROJECT_ROOT),
        help="Project root to package.",
    )
    parser.add_argument(
        "--output-root",
        default=str(PROJECT_ROOT / "deploy" / "output"),
        help="Output directory for the staged bundle.",
    )
    parser.add_argument(
        "--config-path",
        default="",
        help="Optional config path override.",
    )
    parser.add_argument(
        "--frontend-dist",
        default="",
        help="Optional frontend dist override.",
    )
    parser.add_argument(
        "--python-runtime-root",
        default="",
        help="Optional bundled Python runtime root override.",
    )
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    result = build_offline_release_bundle(
        project_root=args.project_root,
        output_root=args.output_root,
        config_path=args.config_path or None,
        frontend_dist=args.frontend_dist or None,
        python_runtime_root=args.python_runtime_root or None,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
