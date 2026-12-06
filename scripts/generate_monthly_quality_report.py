"""Generate a non-fabricated monthly monitoring quality report from runtime data."""

from __future__ import annotations

import argparse
import json
import math
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.models.config import SystemConfig
from backend.models.model_registry import load_visual_model_registry
from backend.services.alarm_service import AlarmService
from backend.services.database import DatabaseService


def _iso_now() -> str:
    return datetime.now(UTC).isoformat()


def _alarm_metrics(db: DatabaseService, days: int) -> dict:
    service = AlarmService(db)
    stats = service.get_stats(days=days)
    alarms = db.get_alarms(limit=1_000_000)
    cutoff = datetime.now() - timedelta(days=days)
    scoped = [alarm for alarm in alarms if alarm.occurred_at >= cutoff]
    response_seconds = [
        (alarm.handle_time - alarm.occurred_at).total_seconds()
        for alarm in scoped
        if alarm.handle_time and alarm.handle_time >= alarm.occurred_at
    ]
    review = dict(stats.get("review") or {})
    evidence = dict(stats.get("evidence") or {})
    quality = dict(stats.get("quality") or {})
    total = int(stats.get("total") or 0)
    reviewed = int(review.get("reviewed_total") or 0)
    repeat_window_seconds = 300
    repeat_total = 0
    last_by_key: dict[tuple[str, str, str], datetime] = {}
    for alarm in sorted(scoped, key=lambda item: item.occurred_at):
        key = (
            str(getattr(alarm.alarm_type, "value", alarm.alarm_type) or ""),
            str(alarm.source_type or ""),
            str(alarm.source_id or ""),
        )
        previous = last_by_key.get(key)
        if previous is not None and (alarm.occurred_at - previous).total_seconds() <= repeat_window_seconds:
            repeat_total += 1
        last_by_key[key] = alarm.occurred_at
    return {
        "total": total,
        "reviewed_total": reviewed,
        "review_coverage_rate": reviewed / total if total else None,
        "false_positive_total": int(review.get("false_positive_total") or 0),
        "false_positive_rate": float(review.get("false_positive_rate") or 0.0) if reviewed else None,
        "evidence_total": int(evidence.get("evidence_total") or 0),
        "evidence_retention_rate": float(evidence.get("review_evidence_coverage_rate") or 0.0) if reviewed else None,
        "response_samples": len(response_seconds),
        "mean_response_seconds": round(sum(response_seconds) / len(response_seconds), 2) if response_seconds else None,
        "max_response_seconds": round(max(response_seconds), 2) if response_seconds else None,
        "repeat_window_seconds": repeat_window_seconds,
        "repeat_alarm_total": repeat_total,
        "repeat_alarm_rate": repeat_total / total if total else None,
        "open_alarm_merge_total": int(quality.get("open_alarm_merge_total") or 0),
        "merged_observation_total": int(quality.get("merged_observation_total") or 0),
        "external_delivery_suppressed_total": int(quality.get("external_delivery_suppressed_total") or 0),
    }


def _sensor_metrics(db: DatabaseService, days: int) -> dict:
    cutoff = (datetime.now() - timedelta(days=days)).isoformat()
    with db._get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """SELECT quality, COUNT(*) AS total FROM sensor_data_history
               WHERE timestamp >= ? GROUP BY quality""",
            (cutoff,),
        )
        rows = cursor.fetchall()
    counts = {str(row[0] or "unknown"): int(row[1] or 0) for row in rows}
    total = sum(counts.values())
    good = int(counts.get("good", 0))
    unknown = total - good
    now = datetime.now()
    calibration_items = []
    overdue_total = 0
    due_soon_total = 0
    missing_schedule_total = 0
    for sensor in db.get_all_sensors():
        calibrated_at = getattr(sensor, "calibrated_at", None)
        interval_days = max(1, int(getattr(sensor, "calibration_interval_days", 365) or 365))
        if calibrated_at is None:
            missing_schedule_total += 1
            calibration_items.append({"sensor_id": sensor.id, "status": "unscheduled", "due_at": None})
            continue
        due_at = calibrated_at + timedelta(days=interval_days)
        status = "current"
        if due_at < now:
            status = "overdue"
            overdue_total += 1
        elif due_at <= now + timedelta(days=30):
            status = "due_soon"
            due_soon_total += 1
        calibration_items.append({"sensor_id": sensor.id, "status": status, "due_at": due_at.isoformat()})

    return {
        "sample_total": total,
        "quality_counts": counts,
        "effective_data_rate": good / total if total else None,
        "unknown_or_rejected_rate": unknown / total if total else None,
        "traceability_required_qualities": ["stale", "clock_skew", "out_of_order", "uncertain", "bad"],
        "calibration": {
            "sensor_total": len(calibration_items),
            "overdue_total": overdue_total,
            "due_soon_total": due_soon_total,
            "missing_schedule_total": missing_schedule_total,
            "items": calibration_items,
        },
    }


def _annotation_metrics(db: DatabaseService) -> dict:
    with db._get_connection() as conn:
        cursor = conn.cursor()
        try:
            cursor.execute("SELECT status, COUNT(*) AS total FROM annotation_items GROUP BY status")
            rows = cursor.fetchall()
            cursor.execute(
                "SELECT COUNT(*) AS total FROM annotation_items WHERE source_type = 'alarm_review_candidate'"
            )
            candidate_row = cursor.fetchone()
            cursor.execute(
                """
                SELECT source_type, camera_id, status, created_at
                FROM annotation_items
                """
            )
            item_rows = cursor.fetchall()
        except Exception:
            return {"available": False, "status_counts": {}, "alarm_review_candidate_total": 0}
    status_counts = {str(row[0] or "unknown"): int(row[1] or 0) for row in rows}
    by_source_type: dict[str, dict[str, int]] = {}
    by_camera: dict[str, dict[str, int]] = {}
    oldest_queued_at = None
    for row in item_rows:
        source_type = str(row[0] or "unknown")
        camera_id = str(row[1] or "unassigned")
        status = str(row[2] or "unknown")
        by_source_type.setdefault(source_type, {})[status] = by_source_type.setdefault(source_type, {}).get(status, 0) + 1
        by_camera.setdefault(camera_id, {})[status] = by_camera.setdefault(camera_id, {}).get(status, 0) + 1
        if status == "queued":
            try:
                created_at = datetime.fromisoformat(str(row[3]))
            except (TypeError, ValueError):
                created_at = None
            if created_at and (oldest_queued_at is None or created_at < oldest_queued_at):
                oldest_queued_at = created_at
    return {
        "available": True,
        "status_counts": status_counts,
        "queued_total": int(status_counts.get("queued") or 0),
        "reviewed_total": int(status_counts.get("reviewed") or 0),
        "alarm_review_candidate_total": int(candidate_row[0] or 0) if candidate_row else 0,
        "by_source_type": by_source_type,
        "by_camera": by_camera,
        "oldest_queued_at": oldest_queued_at.isoformat() if oldest_queued_at else None,
        "oldest_queued_age_days": round((datetime.now() - oldest_queued_at).total_seconds() / 86400, 2) if oldest_queued_at else None,
    }


def _alarm_dimension_value(alarm, dimension: str) -> str:
    payload = alarm.data if isinstance(alarm.data, dict) else {}
    roi = payload.get("roi") if isinstance(payload.get("roi"), dict) else {}
    if dimension == "room":
        return str(alarm.room or alarm.location or "unassigned").strip() or "unassigned"
    if dimension == "camera":
        return str(alarm.source_id or "unassigned").strip() if str(alarm.source_type or "").lower() == "camera" else "not_camera"
    if dimension == "roi_type":
        return str(roi.get("type") or roi.get("roi_type") or payload.get("roi_type") or "not_roi").strip().lower() or "not_roi"
    if dimension == "roi":
        return (
            str(
                roi.get("id")
                or roi.get("roi_id")
                or payload.get("roi_id")
                or payload.get("roi_name")
                or "not_roi"
            )
            .strip()
            .lower()
            or "not_roi"
        )
    if dimension == "day_night":
        return "day" if 6 <= alarm.occurred_at.hour < 18 else "night"
    if dimension == "load_mode":
        return str(payload.get("load_mode") or payload.get("operating_mode") or payload.get("work_mode") or "unknown").strip().lower() or "unknown"
    if dimension == "fault_type":
        return str(getattr(alarm.alarm_type, "value", alarm.alarm_type) or "other").strip().lower() or "other"
    return "unknown"


def _alarm_confidence(alarm) -> float | None:
    payload = alarm.data if isinstance(alarm.data, dict) else {}
    for value in (payload.get("confidence"), (payload.get("roi") or {}).get("confidence")):
        try:
            numeric = float(value)
        except (TypeError, ValueError):
            continue
        if 0.0 <= numeric <= 1.0:
            return numeric
    detections = payload.get("detections") if isinstance(payload.get("detections"), list) else []
    for item in detections:
        if not isinstance(item, dict):
            continue
        try:
            numeric = float(item.get("confidence"))
        except (TypeError, ValueError):
            continue
        if 0.0 <= numeric <= 1.0:
            return numeric
    return None


def _stratified_metrics(db: DatabaseService, days: int) -> dict:
    cutoff = datetime.now() - timedelta(days=days)
    dimensions = ("room", "camera", "roi", "roi_type", "day_night", "load_mode", "fault_type")
    buckets: dict[str, dict[str, dict]] = {name: {} for name in dimensions}
    for alarm in db.get_alarms(limit=1_000_000):
        if alarm.occurred_at < cutoff:
            continue
        payload = alarm.data if isinstance(alarm.data, dict) else {}
        workflow = payload.get("workflow") if isinstance(payload.get("workflow"), dict) else {}
        reviewed = isinstance(workflow.get("review"), dict) and bool(str((workflow.get("review") or {}).get("classification") or "").strip())
        confidence = _alarm_confidence(alarm)
        for dimension in dimensions:
            key = _alarm_dimension_value(alarm, dimension)
            bucket = buckets[dimension].setdefault(key, {"alarm_total": 0, "reviewed_total": 0, "confidence_values": []})
            bucket["alarm_total"] += 1
            bucket["reviewed_total"] += int(reviewed)
            if confidence is not None:
                bucket["confidence_values"].append(confidence)
    result = {}
    for dimension, entries in buckets.items():
        result[dimension] = {}
        for key, bucket in sorted(entries.items()):
            values = sorted(bucket.pop("confidence_values"))
            total = int(bucket["alarm_total"])
            result[dimension][key] = {
                "alarm_total": total,
                "reviewed_total": int(bucket["reviewed_total"]),
                "review_coverage_rate": bucket["reviewed_total"] / total if total else None,
                "confidence_p50": values[len(values) // 2] if values else None,
                "confidence_p95": values[max(0, math.ceil(len(values) * 0.95) - 1)] if values else None,
            }
    return {"period_days": int(days), "dimensions": result}


def _load_monthly_reports(project_root: Path) -> list[tuple[Path, dict]]:
    root = project_root / "logs"
    if not root.exists():
        return []
    reports = []
    for path in root.rglob("monthly-monitoring-quality-*.json"):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(payload, dict) and isinstance((payload.get("metrics") or {}).get("stratification"), dict):
            reports.append((path, payload))
    return sorted(reports, key=lambda item: (item[0].stat().st_mtime, str(item[0])))


def _population_stability_index(current: dict, baseline: dict) -> float | None:
    current_total = sum(int((item or {}).get("alarm_total") or 0) for item in current.values())
    baseline_total = sum(int((item or {}).get("alarm_total") or 0) for item in baseline.values())
    if current_total <= 0 or baseline_total <= 0:
        return None
    keys = set(current) | set(baseline)
    epsilon = 1e-6
    return sum(
        ((int((current.get(key) or {}).get("alarm_total") or 0) / current_total + epsilon) - (int((baseline.get(key) or {}).get("alarm_total") or 0) / baseline_total + epsilon))
        * math.log((int((current.get(key) or {}).get("alarm_total") or 0) / current_total + epsilon) / (int((baseline.get(key) or {}).get("alarm_total") or 0) / baseline_total + epsilon))
        for key in keys
    )


def _distribution_drift(project_root: Path, stratification: dict) -> dict:
    reports = _load_monthly_reports(project_root)
    if not reports:
        return {"status": "insufficient_history", "drift_detected": None, "threshold": 0.2, "dimensions": {}}
    baseline_path, baseline = reports[-1]
    baseline_dimensions = ((baseline.get("metrics") or {}).get("stratification") or {}).get("dimensions") or {}
    current_dimensions = stratification.get("dimensions") or {}
    details = {}
    for dimension, current in current_dimensions.items():
        psi = _population_stability_index(current, baseline_dimensions.get(dimension) or {})
        details[dimension] = {"psi": round(psi, 6) if psi is not None else None, "drift_detected": psi is not None and psi > 0.2}
    comparable = [item for item in details.values() if item["psi"] is not None]
    if not comparable:
        return {"status": "insufficient_history", "drift_detected": None, "threshold": 0.2, "baseline_report_path": str(baseline_path), "dimensions": details}
    detected = any(item["drift_detected"] for item in comparable)
    return {"status": "fail" if detected else "pass", "drift_detected": detected, "threshold": 0.2, "baseline_report_path": str(baseline_path), "dimensions": details}


def _load_replay_reports(project_root: Path) -> list[tuple[Path, dict]]:
    reports = []
    logs_root = project_root / "logs"
    if not logs_root.exists():
        return reports
    for path in logs_root.rglob("roi-sample-replay-report.json"):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(payload, dict) and isinstance(payload.get("metrics"), dict):
            reports.append((path, payload))
    return sorted(reports, key=lambda item: (item[0].stat().st_mtime, str(item[0])))


def _roi_replay_metrics(project_root: Path) -> tuple[dict, dict]:
    reports = _load_replay_reports(project_root)
    if not reports:
        unavailable = {
            "status": "unavailable",
            "report_path": "",
            "pass_rate": None,
            "unknown_or_unavailable_total": None,
            "potential_false_negative_total": None,
        }
        return unavailable, {"status": "insufficient_history", "drift_detected": None}

    latest_path, latest = reports[-1]
    results = list(latest.get("results") or [])
    unknown_total = 0
    potential_miss_total = 0
    for item in results:
        actual_state = str((item.get("actual") or {}).get("state") or "").strip().lower()
        expected_state = str((item.get("expected") or {}).get("state") or "").strip().lower()
        if actual_state in {"unknown", "unavailable", "quality_bad"}:
            unknown_total += 1
            if expected_state and expected_state not in {"unknown", "unavailable"}:
                potential_miss_total += 1
    replay = {
        "status": "available",
        "report_path": str(latest_path),
        "sample_set": str(latest.get("sample_set") or ""),
        "pass_rate": (latest.get("metrics") or {}).get("pass_rate"),
        "by_roi_type": (latest.get("metrics") or {}).get("by_roi_type") or {},
        "unknown_or_unavailable_total": unknown_total,
        "unknown_or_unavailable_rate": unknown_total / len(results) if results else None,
        "potential_false_negative_total": potential_miss_total,
        "state_accuracy_report": latest.get("state_accuracy_report") or {},
    }

    identity = (str(latest.get("sample_set") or ""), str(latest.get("manifest_path") or ""))
    comparable = [
        (path, report)
        for path, report in reports[:-1]
        if (str(report.get("sample_set") or ""), str(report.get("manifest_path") or "")) == identity
    ]
    if not comparable:
        return replay, {"status": "insufficient_history", "drift_detected": None, "threshold": 0.05}

    baseline_path, baseline = comparable[-1]
    current_rate = (latest.get("metrics") or {}).get("pass_rate")
    baseline_rate = (baseline.get("metrics") or {}).get("pass_rate")
    drop = None
    if current_rate is not None and baseline_rate is not None:
        drop = float(baseline_rate) - float(current_rate)
    baseline_results = list(baseline.get("results") or [])
    baseline_unknown = sum(
        1
        for item in baseline_results
        if str((item.get("actual") or {}).get("state") or "").strip().lower()
        in {"unknown", "unavailable", "quality_bad"}
    )
    baseline_unknown_rate = baseline_unknown / len(baseline_results) if baseline_results else None
    unknown_rate_increase = (
        replay["unknown_or_unavailable_rate"] - baseline_unknown_rate
        if replay["unknown_or_unavailable_rate"] is not None and baseline_unknown_rate is not None
        else None
    )
    threshold = 0.05
    drift_detected = bool(
        (drop is not None and drop > threshold)
        or (unknown_rate_increase is not None and unknown_rate_increase > threshold)
    )
    has_comparable_signal = drop is not None or unknown_rate_increase is not None
    return replay, {
        "status": "pass" if has_comparable_signal and not drift_detected else "fail",
        "drift_detected": drift_detected,
        "threshold": threshold,
        "pass_rate_drop": round(drop, 4) if drop is not None else None,
        "baseline_unknown_or_unavailable_rate": baseline_unknown_rate,
        "unknown_or_unavailable_rate_increase": round(unknown_rate_increase, 4) if unknown_rate_increase is not None else None,
        "baseline_report_path": str(baseline_path),
        "current_report_path": str(latest_path),
    }


def _model_release_metrics(project_root: Path) -> dict:
    registry_root = project_root / "assets" / "models" / "registry"
    index_path = registry_root / "index.json"
    if not index_path.exists():
        return {"available": False, "active_model": "", "active_stage": "", "registration_gate_ready": False}
    registry = load_visual_model_registry(registry_root)
    gate = registry.get("registration_gate") if isinstance(registry.get("registration_gate"), dict) else {}
    return {
        "available": True,
        "active_model": str(registry.get("active_model") or ""),
        "active_stage": str(registry.get("active_stage") or ""),
        "registration_gate_ready": gate.get("ready") is True,
        "registration_gate_status": str(gate.get("status") or "unknown"),
        "registration_gate_summary": str(gate.get("summary_text") or ""),
    }


def _acceptance(metrics: dict) -> dict:
    sensor_rate = metrics["sensors"]["effective_data_rate"]
    review_rate = metrics["alarms"]["review_coverage_rate"]
    evidence_rate = metrics["alarms"]["evidence_retention_rate"]
    calibration = metrics["sensors"]["calibration"]
    replay = metrics["roi_replay"]
    drift = metrics["model_drift"]
    distribution_drift = metrics["distribution_drift"]
    model_release = metrics["model_release"]
    requirements = {
        "sensor_effective_data_rate_gte_99pct": sensor_rate is not None and sensor_rate >= 0.99,
        "alarm_review_coverage_gte_95pct": review_rate is not None and review_rate >= 0.95,
        "alarm_evidence_retention_gte_90pct": evidence_rate is not None and evidence_rate >= 0.90,
        "sensor_calibration_overdue_eq_0": calibration["overdue_total"] == 0,
        "sensor_calibration_schedule_complete": calibration["missing_schedule_total"] == 0,
        "roi_replay_evidence_available": replay["status"] == "available",
        "model_drift_not_detected": drift["status"] == "pass" and drift["drift_detected"] is False,
        "stratified_distribution_drift_not_detected": (
            distribution_drift["status"] == "pass" and distribution_drift["drift_detected"] is False
        ),
        "active_production_model_gate_ready": (
            model_release["available"]
            and model_release["active_stage"] == "production"
            and model_release["registration_gate_ready"] is True
        ),
    }
    return {
        "ready": all(requirements.values()),
        "requirements": requirements,
        "external_required": not all(requirements.values()),
        "note": "This report never treats missing evidence as a pass. Fire/smoke recall, 24-hour audio false alarms, seven-day stability, and signed field acceptance still require independently archived field evidence.",
    }


def build_report(db_path: str, days: int = 30, project_root: str | Path = PROJECT_ROOT) -> dict:
    db = DatabaseService(str(Path(db_path).resolve()))
    replay, drift = _roi_replay_metrics(Path(project_root).resolve())
    root = Path(project_root).resolve()
    stratification = _stratified_metrics(db, days)
    metrics = {
        "alarms": _alarm_metrics(db, days),
        "sensors": _sensor_metrics(db, days),
        "roi_replay": replay,
        "model_drift": drift,
        "stratification": stratification,
        "distribution_drift": _distribution_drift(root, stratification),
        "model_release": _model_release_metrics(root),
        "active_learning": _annotation_metrics(db),
    }
    return {
        "schema_version": "monthly-monitoring-quality.v4",
        "generated_at": _iso_now(),
        "period_days": int(days),
        "database_path": str(Path(db_path).resolve()),
        "metrics": metrics,
        "acceptance": _acceptance(metrics),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate a monthly monitoring quality report from runtime records.")
    parser.add_argument("--db", default=str(PROJECT_ROOT / "data" / "monitor.db"))
    parser.add_argument("--days", type=int, default=30)
    parser.add_argument("--output-dir", default=str(PROJECT_ROOT / "logs" / "monthly-quality"))
    args = parser.parse_args(argv)
    report = build_report(args.db, days=max(1, int(args.days)))
    directory = Path(args.output_dir).resolve()
    directory.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%SZ")
    path = directory / f"monthly-monitoring-quality-{stamp}.json"
    latest = directory / "monthly-monitoring-quality-latest.json"
    content = json.dumps(report, ensure_ascii=False, indent=2)
    path.write_text(content, encoding="utf-8")
    latest.write_text(content, encoding="utf-8")
    print(json.dumps({"report_path": str(path), "latest_report_path": str(latest), "acceptance": report["acceptance"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
