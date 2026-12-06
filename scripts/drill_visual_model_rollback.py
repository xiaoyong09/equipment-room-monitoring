"""Run a rollback drill against a disposable registry copy.

The production registry is copied before any activation/rollback action.  This
provides auditable proof that rollback is executable without risking the active
deployment.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import UTC, datetime
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.models.model_registry import load_visual_model_registry, rollback_visual_model


def run_drill(registry_root: str | Path, work_dir: str | Path) -> dict:
    source = Path(registry_root).resolve()
    target_root = Path(work_dir).resolve() / f"registry-copy-{datetime.now(UTC).strftime('%Y%m%d-%H%M%S%fZ')}"
    if not (source / "index.json").exists():
        return {
            "schema_version": "visual-model-rollback-drill.v1",
            "ready": False,
            "status": "external_required",
            "reason": "registry index is unavailable",
            "source_registry": str(source),
        }
    target_root.mkdir(parents=True, exist_ok=False)
    # Only the registry index is needed for activation history; copying model
    # artifacts into a drill directory wastes storage and is unnecessary.
    shutil.copy2(source / "index.json", target_root / "index.json")
    before = load_visual_model_registry(target_root)
    try:
        after = rollback_visual_model(target_root)
    except ValueError as exc:
        return {
            "schema_version": "visual-model-rollback-drill.v1",
            "ready": False,
            "status": "external_required",
            "reason": str(exc),
            "source_registry": str(source),
            "drill_registry": str(target_root),
            "active_before": str(before.get("active_model") or ""),
        }
    restored = str(after.get("active_model") or "") != str(before.get("active_model") or "")
    unchanged_source = load_visual_model_registry(source)
    source_unchanged = (
        str(unchanged_source.get("active_model") or "") == str(before.get("active_model") or "")
        and str(unchanged_source.get("active_stage") or "") == str(before.get("active_stage") or "")
    )
    ready = restored and source_unchanged
    return {
        "schema_version": "visual-model-rollback-drill.v1",
        "ready": ready,
        "status": "pass" if ready else "fail",
        "source_registry": str(source),
        "drill_registry": str(target_root),
        "active_before": str(before.get("active_model") or ""),
        "active_after": str(after.get("active_model") or ""),
        "source_unchanged": source_unchanged,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Execute a safe visual-model rollback drill.")
    parser.add_argument("--registry-root", default=str(PROJECT_ROOT / "assets" / "models" / "registry"))
    parser.add_argument("--work-dir", default=str(PROJECT_ROOT / "logs" / "rollback-drill" / "work"))
    parser.add_argument("--output-dir", default=str(PROJECT_ROOT / "logs" / "rollback-drill"))
    args = parser.parse_args(argv)
    result = run_drill(args.registry_root, args.work_dir)
    result["drilled_at"] = datetime.now(UTC).isoformat()
    output_dir = Path(args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / "visual-model-rollback-drill-latest.json"
    output_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"report_path": str(output_path), **result}, ensure_ascii=False))
    return 0 if result["ready"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
