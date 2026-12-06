import importlib.util
import json
from datetime import datetime, timedelta
from pathlib import Path

from backend.core.operations_acceptance import (
    collect_operational_alarm_metrics,
    validate_field_run_manifest,
    validate_shadow_release_report,
)
from backend.models.alarm import Alarm, AlarmLevel, AlarmType
from backend.models.notification import NotificationEvent
from backend.services.alarm_service import AlarmService
from backend.services.database import DatabaseService


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _load_operations_script():
    path = PROJECT_ROOT / "scripts" / "generate_operations_acceptance_report.py"
    spec = importlib.util.spec_from_file_location("generate_operations_acceptance_report", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _shadow_payload(start: datetime) -> dict:
    return {
        "candidate_model": "candidate-v2",
        "reference_model": "production-v1",
        "started_at": start.isoformat(),
        "ended_at": (start + timedelta(days=7, seconds=1)).isoformat(),
        "statistics": {"sample_total": 100, "agreement_rate": 0.98, "false_alarm_rate_delta": 0.01, "unavailable_rate_delta": 0.01},
        "rollback_conditions": {"min_agreement_rate": 0.95, "max_false_alarm_rate_delta": 0.05, "max_unavailable_rate_delta": 0.02},
        "production_activation_requested": False,
    }


def _field_payload(start: datetime) -> dict:
    return {
        "site_id": "site-a",
        "started_at": start.isoformat(),
        "ended_at": (start + timedelta(days=7, seconds=1)).isoformat(),
        "daily_observations": [
            {"date": (start + timedelta(days=index)).date().isoformat(), "operator": "property-a", "evidence_uri": f"archive://day-{index}", "metrics": {"system_healthy": True}}
            for index in range(7)
        ],
        "property_review": {"reviewer": "property-manager", "reviewed_at": (start + timedelta(days=7)).isoformat(), "decision": "accepted", "signature_reference": "signed://record-1"},
    }


def test_shadow_and_field_validation_fail_closed_and_detect_rollback_breach():
    start = datetime.now() - timedelta(days=8)
    assert validate_shadow_release_report(_shadow_payload(start))["ready"] is True
    breached = _shadow_payload(start)
    breached["statistics"]["agreement_rate"] = 0.4
    result = validate_shadow_release_report(breached)
    assert result["ready"] is False
    assert result["rollback_triggered"] is True
    assert result["promotion_action"] == "blocked"
    assert validate_field_run_manifest(_field_payload(start))["ready"] is True
    assert validate_field_run_manifest({})["status"] == "external_required"


def test_operations_report_requires_real_alarm_sla_evidence_and_signed_artifacts(tmp_path):
    start = datetime.now() - timedelta(days=8)
    db_path = tmp_path / "monitor.db"
    db = DatabaseService(str(db_path))
    service = AlarmService(db)
    for index in range(20):
        occurred_at = datetime.now() - timedelta(hours=3) + timedelta(minutes=index * 6)
        alarm = Alarm(
            id=f"critical-{index}",
            alarm_type=AlarmType.FIRE,
            level=AlarmLevel.CRITICAL,
            title="fire",
            source_type="camera",
            source_id=f"camera-{index}",
            occurred_at=occurred_at,
        )
        db.save_alarm(alarm)
        assert service.mark_false_positive(alarm.id, reviewer="property-a", reason="drill")
        assert service.add_evidence(alarm.id, evidence_type="drill", label="proof", uri=f"archive://{index}")
        db.save_notification_event(NotificationEvent(id=f"notice-{index}", alarm_id=alarm.id, status="sent", sent_at=occurred_at + timedelta(seconds=10)))
    metrics = collect_operational_alarm_metrics(db, days=7)
    assert metrics["review_coverage_rate"] == 1.0
    assert metrics["evidence_retention_rate"] == 1.0
    assert metrics["repeat_alarm_rate"] == 0.0
    assert metrics["critical_notification_within_30_seconds_rate"] == 1.0

    field_path = tmp_path / "field-run.json"
    shadow_path = tmp_path / "shadow.json"
    field_path.write_text(json.dumps(_field_payload(start)), encoding="utf-8")
    shadow_path.write_text(json.dumps(_shadow_payload(start)), encoding="utf-8")
    module = _load_operations_script()
    report = module.build_report(db_path, field_run_manifest_path=field_path, shadow_report_path=shadow_path)
    assert report["acceptance"]["ready"] is True
