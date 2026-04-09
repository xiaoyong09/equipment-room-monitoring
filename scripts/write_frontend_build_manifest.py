from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.core.deployment import write_frontend_build_manifest


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Write a source fingerprint manifest next to the built frontend assets.")
    parser.add_argument("--dist", required=True, help="Path to frontend dist directory.")
    parser.add_argument("--source", required=True, help="Path to frontend source directory.")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    manifest = write_frontend_build_manifest(
        dist_path=Path(args.dist),
        source_path=Path(args.source),
    )
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
