import json
from pathlib import Path


def _write_json(path: Path, payload: dict) -> Path:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


def test_p2_operations_readiness_is_fail_closed_without_field_reports(tmp_path):
    from scripts.generate_p2_operations_readiness import collect_p2_operations_readiness

    result = collect_p2_operations_readiness(project_root=tmp_path)

    assert result["ready"] is False
    assert result["external_required"] is True
    assert result["summary"]["external_required"] == result["summary"]["total"]


def test_p2_operations_readiness_passes_only_when_all_operational_evidence_is_ready(tmp_path):
    from scripts.generate_p2_operations_readiness import collect_p2_operations_readiness, write_reports

    monthly = _write_json(
        tmp_path / "monthly.json",
        {
            "acceptance": {"ready": True, "requirements": {"all": True}},
            "metrics": {
                "stratification": {
                    "dimensions": {
                        "room": {}, "camera": {}, "roi": {}, "roi_type": {},
                        "day_night": {}, "load_mode": {}, "fault_type": {},
                    }
                },
                "distribution_drift": {"status": "pass", "drift_detected": False},
                "model_drift": {"status": "pass", "drift_detected": False},
            },
        },
    )
    operations = _write_json(
        tmp_path / "operations.json",
        {
            "acceptance": {
                "ready": True,
                "requirements": {
                    "field_seven_day_stability_passed": True,
                    "shadow_seven_day_passed": True,
                    "alarm_review_coverage_gte_95pct": True,
                    "evidence_retention_gte_90pct": True,
                    "repeat_alarm_rate_lte_5pct": True,
                    "critical_notification_latency_lte_30_seconds": True,
                },
            },
            "operations": {"review_coverage_rate": 0.98, "evidence_retention_rate": 0.95, "repeat_alarm_rate": 0.02, "notification_latency_seconds": 12},
        },
    )
    shadow = _write_json(tmp_path / "shadow.json", {"ready": True, "promotion_action": "human_approval_required"})
    rollback = _write_json(tmp_path / "rollback.json", {"ready": True})

    result = collect_p2_operations_readiness(
        project_root=tmp_path,
        monthly_report_path=monthly,
        operations_report_path=operations,
        shadow_validation_path=shadow,
        rollback_drill_path=rollback,
    )

    assert result["ready"] is True
    assert result["summary"]["pass"] == result["summary"]["total"]
    assert result["summary"]["external_required"] == 0
    artifacts = write_reports(result, tmp_path / "output")
    assert Path(artifacts["json_report_path"]).exists()
    assert Path(artifacts["markdown_report_path"]).exists()
