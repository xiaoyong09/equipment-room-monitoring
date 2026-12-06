"""Evidence-driven operational acceptance helpers.

These helpers deliberately fail closed: a missing field-run, shadow, or property
sign-off artifact is an external requirement, never evidence of a successful run.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any


SEVEN_DAYS_SECONDS = 7 * 24 * 60 * 60
SUCCESSFUL_NOTIFICATION_STATUSES = {"sent", "delivered", "success"}


def parse_timestamp(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return parsed.replace(tzinfo=None) if parsed.tzinfo else parsed


def _status(ready: bool, missing: bool = False) -> str:
    if ready:
        return "pass"
    return "external_required" if missing else "fail"


def validate_shadow_release_report(payload: dict) -> dict:
    """Validate a completed shadow run without allowing it to activate production."""
    report = dict(payload or {})
    start = parse_timestamp(report.get("started_at"))
    end = parse_timestamp(report.get("ended_at"))
    candidate = str(report.get("candidate_model") or "").strip()
    reference = str(report.get("reference_model") or "").strip()
    duration = (end - start).total_seconds() if start and end and end >= start else None
    statistics = report.get("statistics") if isinstance(report.get("statistics"), dict) else {}
    conditions = report.get("rollback_conditions") if isinstance(report.get("rollback_conditions"), dict) else {}
    agreement = statistics.get("agreement_rate")
    false_alarm_delta = statistics.get("false_alarm_rate_delta")
    unavailable_delta = statistics.get("unavailable_rate_delta")
    try:
        agreement = float(agreement)
    except (TypeError, ValueError):
        agreement = None
    try:
        false_alarm_delta = float(false_alarm_delta)
    except (TypeError, ValueError):
        false_alarm_delta = None
    try:
        unavailable_delta = float(unavailable_delta)
    except (TypeError, ValueError):
        unavailable_delta = None
    min_agreement = float(conditions.get("min_agreement_rate", 0.95) or 0.95)
    max_false_alarm_delta = float(conditions.get("max_false_alarm_rate_delta", 0.05) or 0.05)
    max_unavailable_delta = float(conditions.get("max_unavailable_rate_delta", 0.02) or 0.02)
    try:
        sample_total = int(statistics.get("sample_total") or 0)
    except (TypeError, ValueError):
        sample_total = 0
    min_sample_count = max(1, int(conditions.get("min_sample_count", 1) or 1))
    breach_reasons = []
    if agreement is not None and agreement < min_agreement:
        breach_reasons.append("agreement_rate")
    if false_alarm_delta is not None and false_alarm_delta > max_false_alarm_delta:
        breach_reasons.append("false_alarm_rate_delta")
    if unavailable_delta is not None and unavailable_delta > max_unavailable_delta:
        breach_reasons.append("unavailable_rate_delta")
    evidence_complete = bool(candidate and reference and start and end and statistics and conditions)
    duration_ready = duration is not None and duration >= SEVEN_DAYS_SECONDS
    metrics_ready = agreement is not None and false_alarm_delta is not None and unavailable_delta is not None
    rollback_triggered = bool(breach_reasons)
    checks = {
        "candidate_and_reference_recorded": bool(candidate and reference),
        "seven_day_shadow_duration": duration_ready,
        "statistics_complete": metrics_ready,
        "sample_count_sufficient": sample_total >= min_sample_count,
        "rollback_conditions_declared": bool(conditions),
        "rollback_not_triggered": not rollback_triggered,
        "promotion_requires_human_approval": report.get("production_activation_requested") is not True,
    }
    ready = evidence_complete and all(checks.values())
    return {
        "schema_version": "visual-model-shadow-validation.v1",
        "status": _status(ready, missing=not evidence_complete or duration is None),
        "ready": ready,
        "external_required": not ready and (not evidence_complete or duration is None or not duration_ready),
        "candidate_model": candidate,
        "reference_model": reference,
        "duration_seconds": int(duration) if duration is not None else None,
        "rollback_triggered": rollback_triggered,
        "rollback_reasons": breach_reasons,
        "sample_total": sample_total,
        "min_sample_count": min_sample_count,
        "promotion_action": "blocked" if rollback_triggered or not ready else "human_approval_required",
        "checks": checks,
    }


def validate_field_run_manifest(payload: dict) -> dict:
    """Validate seven sequential daily observations and property acceptance sign-off."""
    manifest = dict(payload or {})
    start = parse_timestamp(manifest.get("started_at"))
    end = parse_timestamp(manifest.get("ended_at"))
    duration = (end - start).total_seconds() if start and end and end >= start else None
    observations = manifest.get("daily_observations") if isinstance(manifest.get("daily_observations"), list) else []
    normalized_days: set[str] = set()
    parsed_days: set[date] = set()
    valid_observation_count = 0
    for item in observations:
        if not isinstance(item, dict):
            continue
        day = str(item.get("date") or "").strip()
        operator = str(item.get("operator") or "").strip()
        evidence_uri = str(item.get("evidence_uri") or "").strip()
        healthy = (item.get("metrics") or {}).get("system_healthy") is True if isinstance(item.get("metrics"), dict) else False
        if day and operator and evidence_uri and healthy:
            normalized_days.add(day)
            valid_observation_count += 1
            try:
                parsed_days.add(date.fromisoformat(day))
            except ValueError:
                pass
    sequential_days = False
    if len(parsed_days) >= 7:
        ordered_days = sorted(parsed_days)
        sequential_days = all((ordered_days[index] - ordered_days[index - 1]).days == 1 for index in range(1, len(ordered_days)))
    signoff = manifest.get("property_review") if isinstance(manifest.get("property_review"), dict) else {}
    signoff_ready = bool(
        str(signoff.get("reviewer") or "").strip()
        and parse_timestamp(signoff.get("reviewed_at"))
        and str(signoff.get("signature_reference") or "").strip()
        and str(signoff.get("decision") or "").strip().lower() == "accepted"
    )
    checks = {
        "site_identified": bool(str(manifest.get("site_id") or "").strip()),
        "seven_day_duration": duration is not None and duration >= SEVEN_DAYS_SECONDS,
        "seven_daily_observations": len(normalized_days) >= 7 and valid_observation_count >= 7 and sequential_days,
        "property_review_signed": signoff_ready,
    }
    ready = all(checks.values())
    return {
        "schema_version": "field-stability-validation.v1",
        "status": _status(ready, missing=not manifest or duration is None or not observations or not signoff),
        "ready": ready,
        "external_required": not ready and (not manifest or duration is None or not observations or not signoff),
        "duration_seconds": int(duration) if duration is not None else None,
        "daily_observation_count": len(normalized_days),
        "checks": checks,
        "property_review": {
            "reviewer": str(signoff.get("reviewer") or ""),
            "decision": str(signoff.get("decision") or ""),
            "signature_reference": str(signoff.get("signature_reference") or ""),
        },
    }


def collect_operational_alarm_metrics(db, days: int = 7, now: datetime | None = None) -> dict:
    """Calculate closure, duplicate and notification-latency metrics from runtime records."""
    now = now or datetime.now()
    cutoff = now - timedelta(days=max(1, int(days or 7)))
    alarms = [item for item in db.get_alarms(limit=1_000_000) if item.occurred_at >= cutoff]
    alarms.sort(key=lambda item: item.occurred_at)
    reviewed = 0
    reviewed_with_evidence = 0
    repeats = 0
    last_by_key: dict[tuple[str, str, str], datetime] = {}
    critical_ids: set[str] = set()
    for alarm in alarms:
        payload = alarm.data if isinstance(alarm.data, dict) else {}
        workflow = payload.get("workflow") if isinstance(payload.get("workflow"), dict) else {}
        review = workflow.get("review") if isinstance(workflow.get("review"), dict) else {}
        if review and str(review.get("classification") or "").strip():
            reviewed += 1
            evidence = workflow.get("evidence") if isinstance(workflow.get("evidence"), list) else []
            if evidence:
                reviewed_with_evidence += 1
        key = (str(getattr(alarm.alarm_type, "value", alarm.alarm_type) or ""), str(alarm.source_type or ""), str(alarm.source_id or ""))
        previous = last_by_key.get(key)
        if previous and (alarm.occurred_at - previous).total_seconds() <= 300:
            repeats += 1
        last_by_key[key] = alarm.occurred_at
        if str(getattr(alarm.level, "value", alarm.level) or "").lower() == "critical":
            critical_ids.add(alarm.id)
    first_sent: dict[str, datetime] = {}
    for event in db.list_notification_events():
        if event.alarm_id not in critical_ids or str(event.status or "").lower() not in SUCCESSFUL_NOTIFICATION_STATUSES:
            continue
        current = first_sent.get(event.alarm_id)
        if current is None or event.sent_at < current:
            first_sent[event.alarm_id] = event.sent_at
    critical_by_id = {item.id: item for item in alarms if item.id in critical_ids}
    latencies = [
        (sent - critical_by_id[alarm_id].occurred_at).total_seconds()
        for alarm_id, sent in first_sent.items()
        if sent >= critical_by_id[alarm_id].occurred_at
    ]
    notified_within_30 = sum(1 for value in latencies if value <= 30)
    return {
        "period_days": int(days),
        "alarm_total": len(alarms),
        "reviewed_total": reviewed,
        "review_coverage_rate": reviewed / len(alarms) if alarms else None,
        "reviewed_with_evidence_total": reviewed_with_evidence,
        "evidence_retention_rate": reviewed_with_evidence / reviewed if reviewed else None,
        "repeat_alarm_total": repeats,
        "repeat_alarm_rate": repeats / len(alarms) if alarms else None,
        "critical_alarm_total": len(critical_ids),
        "critical_notification_samples": len(latencies),
        "critical_notified_within_30_seconds": notified_within_30,
        "critical_notification_within_30_seconds_rate": notified_within_30 / len(critical_ids) if critical_ids else None,
        "notification_latency_seconds": {
            "max": round(max(latencies), 2) if latencies else None,
            "p95": round(sorted(latencies)[max(0, int(len(latencies) * 0.95) - 1)], 2) if latencies else None,
        },
    }
