"""Generate a fail-closed P2 operations readiness report.

P2 readiness is an evidence aggregator. It does not create field evidence or
turn missing samples into a pass; it only reports whether the required monthly,
seven-day, shadow, rollback, review, evidence, duplicate-alert and notification
latency gates are closed.
"""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
REPORT_JSON_FILENAME = "p2-operations-readiness.json"
REPORT_MARKDOWN_FILENAME = "p2-operations-readiness.md"
MONTHLY_REPORT_NAMES = (
    "monthly-monitoring-quality-latest.json",
    "monthly-monitoring-quality-report-latest.json",
)


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _load_json_dict(path: str | Path | None) -> dict:
    if not path:
        return {}
    candidate = Path(path)
    if not candidate.exists() or not candidate.is_file():
        return {}
    try:
        payload = json.loads(candidate.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _latest_named_report(root: Path, names: tuple[str, ...] | str) -> Path | None:
    if not root.exists():
        return None
    wanted = {names} if isinstance(names, str) else set(names)
    matches = [path for path in root.rglob("*") if path.is_file() and path.name in wanted]
    if not matches:
        return None
    return max(matches, key=lambda path: path.stat().st_mtime)


def _get_path(payload: dict, dotted_path: str, default: Any = None) -> Any:
    value: Any = payload
    for part in dotted_path.split("."):
        if not isinstance(value, dict) or part not in value:
            return default
        value = value[part]
    return value


def _check(check_id: str, label: str, ready: bool, evidence: Any = None, missing: list[str] | None = None) -> dict:
    return {
        "id": check_id,
        "label": label,
        "status": "pass" if ready else "external_required",
        "ready": bool(ready),
        "evidence": evidence,
        "missing": list(missing or []),
    }


def _monthly_checks(monthly: dict, monthly_path: Path | None) -> list[dict]:
    dims = _get_path(monthly, "metrics.stratification.dimensions", {}) if monthly else {}
    required_dimensions = ("room", "camera", "roi", "roi_type", "day_night", "load_mode", "fault_type")
    missing_dimensions = [name for name in required_dimensions if name not in dims]
    acceptance = _get_path(monthly, "acceptance.requirements", {}) if monthly else {}
    distribution_drift = _get_path(monthly, "metrics.distribution_drift", {}) if monthly else {}
    model_drift = _get_path(monthly, "metrics.model_drift", {}) if monthly else {}
    return [
        _check(
            "monthly_report_exists",
            "Monthly monitoring quality report exists",
            bool(monthly),
            str(monthly_path or ""),
            ["monthly monitoring report"] if not monthly else [],
        ),
        _check(
            "monthly_stratification_dimensions",
            "Monthly report includes room/camera/ROI/day-night/load/fault stratification",
            bool(monthly) and not missing_dimensions,
            sorted(dims.keys()) if isinstance(dims, dict) else [],
            missing_dimensions,
        ),
        _check(
            "monthly_acceptance_ready",
            "Monthly report acceptance gate is ready",
            _get_path(monthly, "acceptance.ready") is True,
            acceptance,
            [key for key, value in acceptance.items() if value is not True] if isinstance(acceptance, dict) else ["acceptance.requirements"],
        ),
        _check(
            "distribution_drift_not_detected",
            "Distribution drift monitor is pass",
            distribution_drift.get("status") == "pass" and distribution_drift.get("drift_detected") is False,
            distribution_drift,
            ["distribution_drift pass"] if not (distribution_drift.get("status") == "pass" and distribution_drift.get("drift_detected") is False) else [],
        ),
        _check(
            "roi_model_drift_not_detected",
            "ROI replay drift monitor is pass",
            model_drift.get("status") == "pass" and model_drift.get("drift_detected") is False,
            model_drift,
            ["model_drift pass"] if not (model_drift.get("status") == "pass" and model_drift.get("drift_detected") is False) else [],
        ),
    ]


def _operations_checks(operations: dict, operations_path: Path | None) -> list[dict]:
    requirements = _get_path(operations, "acceptance.requirements", {}) if operations else {}
    ops = operations.get("operations") if isinstance(operations.get("operations"), dict) else {}
    return [
        _check(
            "operations_acceptance_exists",
            "Operations acceptance report exists",
            bool(operations),
            str(operations_path or ""),
            ["operations acceptance report"] if not operations else [],
        ),
        _check(
            "seven_day_stability_passed",
            "Seven-day field stability and sign-off passed",
            requirements.get("field_seven_day_stability_passed") is True,
            operations.get("field_stability") if isinstance(operations, dict) else {},
            ["field_seven_day_stability_passed"] if requirements.get("field_seven_day_stability_passed") is not True else [],
        ),
        _check(
            "shadow_seven_day_passed",
            "Shadow run passed seven-day validation",
            requirements.get("shadow_seven_day_passed") is True,
            operations.get("shadow_release") if isinstance(operations, dict) else {},
            ["shadow_seven_day_passed"] if requirements.get("shadow_seven_day_passed") is not True else [],
        ),
        _check(
            "alarm_review_coverage_gte_95pct",
            "Property review coverage is at least 95%",
            requirements.get("alarm_review_coverage_gte_95pct") is True,
            ops.get("review_coverage_rate"),
            ["alarm_review_coverage_gte_95pct"] if requirements.get("alarm_review_coverage_gte_95pct") is not True else [],
        ),
        _check(
            "evidence_retention_gte_90pct",
            "Disposition evidence retention is at least 90%",
            requirements.get("evidence_retention_gte_90pct") is True,
            ops.get("evidence_retention_rate"),
            ["evidence_retention_gte_90pct"] if requirements.get("evidence_retention_gte_90pct") is not True else [],
        ),
        _check(
            "repeat_alarm_rate_lte_5pct",
            "Five-minute repeat alarm rate is at most 5%",
            requirements.get("repeat_alarm_rate_lte_5pct") is True,
            ops.get("repeat_alarm_rate"),
            ["repeat_alarm_rate_lte_5pct"] if requirements.get("repeat_alarm_rate_lte_5pct") is not True else [],
        ),
        _check(
            "critical_notification_latency_lte_30_seconds",
            "Critical alert notifications are within 30 seconds",
            requirements.get("critical_notification_latency_lte_30_seconds") is True,
            ops.get("notification_latency_seconds"),
            ["critical_notification_latency_lte_30_seconds"] if requirements.get("critical_notification_latency_lte_30_seconds") is not True else [],
        ),
    ]


def _shadow_and_rollback_checks(shadow_validation: dict, shadow_path: Path | None, rollback: dict, rollback_path: Path | None) -> list[dict]:
    return [
        _check(
            "shadow_validation_report_exists",
            "Shadow validation report exists",
            bool(shadow_validation),
            str(shadow_path or ""),
            ["shadow validation report"] if not shadow_validation else [],
        ),
        _check(
            "shadow_validation_ready",
            "Shadow validation passed and requires human promotion approval",
            shadow_validation.get("ready") is True and shadow_validation.get("promotion_action") == "human_approval_required",
            shadow_validation,
            ["shadow ready human_approval_required"] if not (shadow_validation.get("ready") is True and shadow_validation.get("promotion_action") == "human_approval_required") else [],
        ),
        _check(
            "rollback_drill_ready",
            "Rollback drill passed",
            rollback.get("ready") is True,
            str(rollback_path or ""),
            ["rollback drill ready"] if rollback.get("ready") is not True else [],
        ),
    ]


def collect_p2_operations_readiness(
    *,
    project_root: str | Path = PROJECT_ROOT,
    monthly_report_path: str | Path | None = None,
    operations_report_path: str | Path | None = None,
    shadow_validation_path: str | Path | None = None,
    rollback_drill_path: str | Path | None = None,
) -> dict:
    root = Path(project_root).resolve()
    monthly_path = Path(monthly_report_path).resolve() if monthly_report_path else _latest_named_report(root / "logs", MONTHLY_REPORT_NAMES)
    operations_path = (
        Path(operations_report_path).resolve()
        if operations_report_path
        else _latest_named_report(root / "logs", "operations-acceptance-latest.json")
    )
    shadow_path = (
        Path(shadow_validation_path).resolve()
        if shadow_validation_path
        else _latest_named_report(root / "logs", "shadow-evaluation-validation-latest.json")
    )
    rollback_path = (
        Path(rollback_drill_path).resolve()
        if rollback_drill_path
        else _latest_named_report(root / "logs", "visual-model-rollback-drill-latest.json")
    )
    monthly = _load_json_dict(monthly_path) if monthly_path else {}
    operations = _load_json_dict(operations_path) if operations_path else {}
    shadow_validation = _load_json_dict(shadow_path) if shadow_path else {}
    rollback = _load_json_dict(rollback_path) if rollback_path else {}
    checks = [
        *_monthly_checks(monthly, monthly_path),
        *_operations_checks(operations, operations_path),
        *_shadow_and_rollback_checks(shadow_validation, shadow_path, rollback, rollback_path),
    ]
    ready = all(item["ready"] for item in checks)
    by_status = {
        "pass": sum(item["status"] == "pass" for item in checks),
        "external_required": sum(item["status"] == "external_required" for item in checks),
        "fail": 0,
        "total": len(checks),
    }
    return {
        "schema_version": "p2-operations-readiness.v1",
        "generated_at": _utc_now(),
        "ready": ready,
        "external_required": not ready,
        "summary": {
            **by_status,
            "monthly_ready": all(item["ready"] for item in checks if item["id"].startswith("monthly") or item["id"].endswith("drift_not_detected")),
            "operations_ready": _get_path(operations, "acceptance.ready") is True,
            "shadow_ready": shadow_validation.get("ready") is True,
            "rollback_ready": rollback.get("ready") is True,
        },
        "checks": checks,
        "inputs": {
            "project_root": str(root),
            "monthly_report_path": str(monthly_path or ""),
            "operations_report_path": str(operations_path or ""),
            "shadow_validation_path": str(shadow_path or ""),
            "rollback_drill_path": str(rollback_path or ""),
        },
        "monthly_report": monthly,
        "operations_acceptance": operations,
        "shadow_validation": shadow_validation,
        "rollback_drill": rollback,
    }


def render_markdown_report(payload: dict) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), dict) else {}
    lines = [
        "# P2 Operations Readiness",
        "",
        f"- Ready: {payload.get('ready')}",
        f"- External required: {payload.get('external_required')}",
        f"- Generated at: {payload.get('generated_at', '')}",
        f"- Summary: pass {summary.get('pass', 0)}, external_required {summary.get('external_required', 0)}",
        "",
        "## Checks",
        "",
    ]
    for item in list(payload.get("checks") or []):
        missing = "; ".join(str(value) for value in list(item.get("missing") or [])) or "-"
        lines.append(f"- {item.get('status')}: {item.get('id')} - {item.get('label')} (missing: {missing})")
    return "\n".join(lines) + "\n"


def write_reports(payload: dict, output_dir: str | Path) -> dict:
    directory = Path(output_dir).resolve()
    directory.mkdir(parents=True, exist_ok=True)
    json_path = directory / REPORT_JSON_FILENAME
    markdown_path = directory / REPORT_MARKDOWN_FILENAME
    artifacts = {"json_report_path": str(json_path), "markdown_report_path": str(markdown_path)}
    payload_with_artifacts = dict(payload)
    payload_with_artifacts["artifacts"] = artifacts
    json_path.write_text(json.dumps(payload_with_artifacts, ensure_ascii=False, indent=2), encoding="utf-8")
    markdown_path.write_text(render_markdown_report(payload_with_artifacts), encoding="utf-8")
    return artifacts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate P2 operations readiness report.")
    parser.add_argument("--monthly-report", default="")
    parser.add_argument("--operations-report", default="")
    parser.add_argument("--shadow-validation", default="")
    parser.add_argument("--rollback-drill", default="")
    parser.add_argument("--output-dir", default=str(PROJECT_ROOT / "logs" / "p2-operations-readiness"))
    args = parser.parse_args(argv)
    payload = collect_p2_operations_readiness(
        monthly_report_path=args.monthly_report or None,
        operations_report_path=args.operations_report or None,
        shadow_validation_path=args.shadow_validation or None,
        rollback_drill_path=args.rollback_drill or None,
    )
    payload["artifacts"] = write_reports(payload, args.output_dir)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload["ready"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
