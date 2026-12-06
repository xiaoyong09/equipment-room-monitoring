"""Generate a fail-closed P2 operations and seven-day stability report."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.core.operations_acceptance import (
    collect_operational_alarm_metrics,
    validate_field_run_manifest,
    validate_shadow_release_report,
)
from backend.services.database import DatabaseService


def _load_dict(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def field_run_manifest_template() -> dict:
    return {
        "schema_version": "field-stability-manifest.v1",
        "site_id": "",
        "started_at": "",
        "ended_at": "",
        "daily_observations": [
            {
                "date": "YYYY-MM-DD",
                "operator": "",
                "evidence_uri": "",
                "metrics": {"system_healthy": False},
            }
        ],
        "property_review": {
            "reviewer": "",
            "reviewed_at": "",
            "decision": "accepted",
            "signature_reference": "",
        },
    }


def build_report(
    db_path: str | Path,
    *,
    days: int = 7,
    field_run_manifest_path: str | Path,
    shadow_report_path: str | Path,
) -> dict:
    db = DatabaseService(str(Path(db_path).resolve()))
    field_path = Path(field_run_manifest_path).resolve()
    shadow_path = Path(shadow_report_path).resolve()
    field_validation = validate_field_run_manifest(_load_dict(field_path))
    shadow_validation = validate_shadow_release_report(_load_dict(shadow_path))
    operations = collect_operational_alarm_metrics(db, days=days)
    requirements = {
        "shadow_seven_day_passed": shadow_validation["ready"],
        "field_seven_day_stability_passed": field_validation["ready"],
        "alarm_review_coverage_gte_95pct": operations["review_coverage_rate"] is not None and operations["review_coverage_rate"] >= 0.95,
        "evidence_retention_gte_90pct": operations["evidence_retention_rate"] is not None and operations["evidence_retention_rate"] >= 0.90,
        "repeat_alarm_rate_lte_5pct": operations["repeat_alarm_rate"] is not None and operations["repeat_alarm_rate"] <= 0.05,
        "critical_notification_latency_lte_30_seconds": (
            operations["critical_alarm_total"] > 0
            and operations["critical_notification_within_30_seconds_rate"] == 1.0
        ),
    }
    return {
        "schema_version": "operations-acceptance-report.v1",
        "generated_at": datetime.now(UTC).isoformat(),
        "period_days": int(days),
        "database_path": str(Path(db_path).resolve()),
        "field_run_manifest_path": str(field_path),
        "shadow_report_path": str(shadow_path),
        "field_stability": field_validation,
        "shadow_release": shadow_validation,
        "operations": operations,
        "acceptance": {
            "ready": all(requirements.values()),
            "requirements": requirements,
            "external_required": not all(requirements.values()),
            "note": "Missing production notifications, signed field observations, or seven-day shadow evidence are not treated as a pass.",
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate seven-day operations acceptance evidence.")
    parser.add_argument("--db", default=str(PROJECT_ROOT / "data" / "monitor.db"))
    parser.add_argument("--days", type=int, default=7)
    parser.add_argument("--field-run-manifest", default=str(PROJECT_ROOT / "logs" / "seven-day-stability" / "field-run-manifest.json"))
    parser.add_argument("--shadow-report", default=str(PROJECT_ROOT / "logs" / "shadow-release" / "shadow-evaluation-report.json"))
    parser.add_argument("--output-dir", default=str(PROJECT_ROOT / "logs" / "operations-acceptance"))
    parser.add_argument("--write-field-run-template", action="store_true")
    args = parser.parse_args(argv)
    field_path = Path(args.field_run_manifest).resolve()
    if args.write_field_run_template and not field_path.exists():
        field_path.parent.mkdir(parents=True, exist_ok=True)
        field_path.write_text(json.dumps(field_run_manifest_template(), ensure_ascii=False, indent=2), encoding="utf-8")
    report = build_report(
        args.db,
        days=max(1, int(args.days)),
        field_run_manifest_path=field_path,
        shadow_report_path=args.shadow_report,
    )
    output_dir = Path(args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%SZ")
    report_path = output_dir / f"operations-acceptance-{stamp}.json"
    latest_path = output_dir / "operations-acceptance-latest.json"
    content = json.dumps(report, ensure_ascii=False, indent=2)
    report_path.write_text(content, encoding="utf-8")
    latest_path.write_text(content, encoding="utf-8")
    print(json.dumps({"report_path": str(report_path), "latest_report_path": str(latest_path), "acceptance": report["acceptance"]}, ensure_ascii=False))
    return 0 if report["acceptance"]["ready"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
