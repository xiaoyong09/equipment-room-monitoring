"""Validate shadow-run evidence and emit a promotion/rollback decision record."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.core.operations_acceptance import validate_shadow_release_report


def _load(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except (OSError, json.JSONDecodeError):
        value = {}
    return value if isinstance(value, dict) else {}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate a seven-day visual-model shadow run.")
    parser.add_argument("--input", required=True, help="Shadow evaluation JSON produced by the shadow executor.")
    parser.add_argument("--output-dir", default=str(PROJECT_ROOT / "logs" / "shadow-release"))
    args = parser.parse_args(argv)
    source = Path(args.input).resolve()
    result = validate_shadow_release_report(_load(source))
    result["source_report_path"] = str(source)
    result["validated_at"] = datetime.now(UTC).isoformat()
    output_dir = Path(args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    result_path = output_dir / "shadow-evaluation-validation-latest.json"
    result_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"result_path": str(result_path), **result}, ensure_ascii=False))
    return 0 if result["ready"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
