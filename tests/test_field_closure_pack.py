import json
from datetime import UTC, datetime
from pathlib import Path

from scripts.generate_field_closure_pack import (
    build_closure_pack,
    build_closure_submission_template,
    validate_closure_submission,
    write_closure_submission_validation,
    write_closure_pack,
)


def _reports():
    configuration_audit = {
        "items": [
            {
                "id": "indicator:cam-a:led-a",
                "asset_type": "indicator",
                "asset_id": "led-a",
                "label": "Run light",
                "status": "external_required",
                "missing": ["hsv_calibrated", "brightness_on_threshold/brightness_off_threshold"],
            },
            {
                "id": "camera:cam-b:fire-smoke",
                "asset_type": "camera",
                "asset_id": "cam-b",
                "label": "Fire camera",
                "status": "external_required",
                "missing": ["enable_roi_diagnostics", "fire_min_area_ratio"],
            },
        ]
    }
    validation_tasks = {"tasks": [{"id": "seven-day-stability"}]}
    monthly_report = {
        "metrics": {"sensors": {"calibration": {"items": [{"sensor_id": "temp-a", "status": "unscheduled"}]}}},
        "acceptance": {"requirements": {"alarm_review_coverage_gte_95pct": False}},
    }
    operations_report = {
        "acceptance": {
            "requirements": {
                "shadow_seven_day_passed": False,
                "field_seven_day_stability_passed": False,
                "alarm_review_coverage_gte_95pct": False,
            }
        }
    }
    return configuration_audit, validation_tasks, monthly_report, operations_report


def test_field_closure_pack_expands_blockers_and_writes_templates(tmp_path):
    configuration_audit, validation_tasks, monthly_report, operations_report = _reports()
    pack = build_closure_pack(
        configuration_audit=configuration_audit,
        validation_tasks=validation_tasks,
        monthly_report=monthly_report,
        operations_report=operations_report,
    )
    assert pack["summary"]["configuration_gap_actions"] == 2
    assert pack["summary"]["sensor_calibration_actions"] == 1
    assert pack["summary"]["operations_actions"] == 3
    assert pack["summary"]["ready"] is False
    indicator = next(item for item in pack["actions"] if item["area"] == "indicator")
    assert "calibration-proposals" in indicator["api_hint"]["propose"]
    assert indicator["do_not_autofill"] is True

    artifacts = write_closure_pack(pack, tmp_path)
    assert Path(artifacts["latest_json_report_path"]).exists()
    assert Path(artifacts["latest_markdown_report_path"]).exists()
    assert Path(artifacts["template_paths"]["shadow-run-template.json"]).exists()
    stored = json.loads(Path(artifacts["latest_json_report_path"]).read_text(encoding="utf-8"))
    assert stored["schema_version"] == "field-closure-pack.v1"
    assert Path(artifacts["template_paths"]["field-closure-submission-template.json"]).exists()


def test_field_closure_submission_requires_evidence_and_passing_upstream_reports(tmp_path):
    configuration_audit, validation_tasks, monthly_report, operations_report = _reports()
    pack = build_closure_pack(
        configuration_audit=configuration_audit,
        validation_tasks=validation_tasks,
        monthly_report=monthly_report,
        operations_report=operations_report,
    )
    submission = build_closure_submission_template(pack)

    blocked = validate_closure_submission(pack, submission, project_root=tmp_path)
    assert blocked["ready"] is False
    assert blocked["summary"]["blocked_actions"] == len(pack["actions"])
    assert "status_not_completed" in blocked["items"][0]["errors"]

    config_pass = {
        "items": [
            {"id": "indicator:cam-a:led-a", "status": "pass"},
            {"id": "camera:cam-b:fire-smoke", "status": "pass"},
        ]
    }
    monthly_pass = {"acceptance": {"requirements": {"sensor_calibration_schedule_complete": True}}}
    operations_pass = {
        "acceptance": {
            "requirements": {
                "shadow_seven_day_passed": True,
                "field_seven_day_stability_passed": True,
                "alarm_review_coverage_gte_95pct": True,
                "evidence_retention_gte_90pct": True,
                "repeat_alarm_rate_lte_5pct": True,
                "critical_notification_latency_lte_30_seconds": True,
            }
        }
    }
    config_path = tmp_path / "config-pass.json"
    monthly_path = tmp_path / "monthly-pass.json"
    operations_path = tmp_path / "operations-pass.json"
    config_path.write_text(json.dumps(config_pass), encoding="utf-8")
    monthly_path.write_text(json.dumps(monthly_pass), encoding="utf-8")
    operations_path.write_text(json.dumps(operations_pass), encoding="utf-8")

    for item in submission["actions"]:
        item["status"] = "completed"
        item["submitted_by"] = "operator-a"
        item["submitted_at"] = "2026-07-24T00:00:00+00:00"
        item["reviewed_by"] = "reviewer-a"
        item["review_decision"] = "approved"
        for index, evidence in enumerate(item["evidence"]):
            evidence_path = tmp_path / f"{item['action_id']}-{index}.txt"
            evidence_path.write_text(evidence["type"], encoding="utf-8")
            evidence["path"] = str(evidence_path)
        for report in item["validation_reports"]:
            report["path"] = str(
                {
                    "field_configuration_audit": config_path,
                    "monthly_quality_report": monthly_path,
                    "operations_acceptance": operations_path,
                }[report["report_key"]]
            )

    passed = validate_closure_submission(pack, submission, project_root=tmp_path)
    assert passed["ready"] is True
    assert passed["summary"]["ready_actions"] == len(pack["actions"])
    assert all(item["ready"] for item in passed["items"])

    artifacts = write_closure_submission_validation(passed, tmp_path / "validations")
    assert Path(artifacts["latest_report_path"]).exists()
    assert Path(artifacts["latest_markdown_report_path"]).exists()


def test_p1_tasks_require_evidence_and_capability_ready_report_before_closure(tmp_path):
    p1_tasks = {
        "schema_version": "p1-field-closure-tasks.v1",
        "tasks": [
            {
                "id": "p1-field:indicator_calibration_approval:indicator:cam-a:led-a",
                "type": "field_calibration",
                "capability_id": "indicator_calibration_approval",
                "capability_label": "Indicator calibration",
                "status": "open",
                "asset": {
                    "type": "indicator",
                    "id": "led-a",
                    "label": "Run light",
                    "readiness_item_id": "indicator:cam-a:led-a",
                },
                "missing": ["hsv_calibrated"],
                "objective": "Complete the indicator calibration.",
                "required_evidence": [
                    "labelled_samples",
                    "calibration_export",
                    "replay_report",
                    "approval_record",
                ],
                "acceptance": "P1 indicator capability is ready.",
            }
        ],
    }
    operations_report = {
        "acceptance": {
            "requirements": {
                "shadow_seven_day_passed": True,
                "field_seven_day_stability_passed": True,
                "alarm_review_coverage_gte_95pct": True,
                "evidence_retention_gte_90pct": True,
                "repeat_alarm_rate_lte_5pct": True,
                "critical_notification_latency_lte_30_seconds": True,
            }
        }
    }
    pack = build_closure_pack(
        configuration_audit={"items": []},
        validation_tasks={"tasks": []},
        monthly_report={"metrics": {"sensors": {"calibration": {"items": []}}}, "acceptance": {"requirements": {"alarm_review_coverage_gte_95pct": True}}},
        operations_report=operations_report,
        p1_tasks=p1_tasks,
    )

    assert pack["summary"]["p1_task_actions"] == 1
    action = pack["actions"][0]
    assert action["p1_capability_id"] == "indicator_calibration_approval"
    assert action["validation_rules"][0]["type"] == "p1_capability_ready"

    submission = build_closure_submission_template(pack)
    submitted = submission["actions"][0]
    submitted.update(
        {
            "status": "completed",
            "submitted_by": "property-operator",
            "submitted_at": "2026-07-25T00:00:00+00:00",
            "reviewed_by": "qa-reviewer",
            "review_decision": "approved",
        }
    )
    for index, evidence in enumerate(submitted["evidence"]):
        evidence_path = tmp_path / f"p1-{index}.txt"
        evidence_path.write_text(evidence["type"], encoding="utf-8")
        evidence["path"] = str(evidence_path)

    blocked_report = tmp_path / "p1-blocked.json"
    blocked_report.write_text(
        json.dumps(
            {
                "schema_version": "p1-recognition-readiness.v1",
                "generated_at": datetime.now(UTC).isoformat(),
                "capabilities": [{"id": "indicator_calibration_approval", "ready": False}],
            }
        ),
        encoding="utf-8",
    )
    submitted["validation_reports"][0]["path"] = str(blocked_report)
    blocked = validate_closure_submission(pack, submission, project_root=tmp_path)
    assert blocked["ready"] is False
    assert "validation_failed:p1_recognition_readiness" in blocked["items"][0]["errors"]
    assert blocked["items"][0]["evidence"][0]["sha256"]

    stale_report = tmp_path / "p1-stale.json"
    stale_report.write_text(
        json.dumps(
            {
                "schema_version": "p1-recognition-readiness.v1",
                "generated_at": "2000-01-01T00:00:00+00:00",
                "capabilities": [{"id": "indicator_calibration_approval", "ready": True}],
            }
        ),
        encoding="utf-8",
    )
    submitted["validation_reports"][0]["path"] = str(stale_report)
    stale = validate_closure_submission(pack, submission, project_root=tmp_path)
    assert stale["ready"] is False
    assert stale["items"][0]["validation"][0]["actual"]["fresh_after_evidence"] is False

    ready_report = tmp_path / "p1-ready.json"
    ready_report.write_text(
        json.dumps(
            {
                "schema_version": "p1-recognition-readiness.v1",
                "generated_at": datetime.now(UTC).isoformat(),
                "capabilities": [{"id": "indicator_calibration_approval", "ready": True}],
            }
        ),
        encoding="utf-8",
    )
    submitted["validation_reports"][0]["path"] = str(ready_report)
    passed = validate_closure_submission(pack, submission, project_root=tmp_path)
    assert passed["ready"] is True
    assert passed["summary"]["ready_actions"] == 1
