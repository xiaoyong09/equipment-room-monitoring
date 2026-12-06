import base64
import json
from datetime import UTC, datetime
from pathlib import Path

import cv2
import numpy as np

import main
from backend.models.model_registry import register_visual_model


def _encoded_image(value):
    frame = np.full((12, 12, 3), value, dtype=np.uint8)
    ok, encoded = cv2.imencode(".png", frame)
    assert ok
    return base64.b64encode(encoded.tobytes()).decode("ascii")


def test_indicator_calibration_api_requires_replay_then_applies(client, tmp_path):
    camera = client.post("/api/cameras", json={"name": "calibration-camera", "ip": "192.0.2.80"}).json()
    camera_id = camera["id"]
    configured = client.post(
        f"/api/cameras/{camera_id}/indicators",
        json=[{"id": "led-1", "name": "Run", "x": 0, "y": 0, "width": 12, "height": 12}],
    )
    assert configured.status_code == 200
    proposal = client.post(
        f"/api/cameras/{camera_id}/indicators/led-1/calibration-proposals",
        json={
            "operator": "engineer-a",
            "samples": [
                {"image_base64": _encoded_image((0, 255, 0)), "expected_state": "on"},
                {"image_base64": _encoded_image((5, 20, 5)), "expected_state": "off"},
            ],
        },
    )
    assert proposal.status_code == 200
    proposal_id = proposal.json()["proposal_id"]
    blocked = client.post(
        f"/api/cameras/{camera_id}/indicators/led-1/calibration-proposals/{proposal_id}/approve",
        json={"operator": "approver", "replay_evidence": {}},
    )
    assert blocked.status_code == 400
    replay = tmp_path / "indicator-replay.json"
    replay.write_text(json.dumps({"ready": True}), encoding="utf-8")
    applied = client.post(
        f"/api/cameras/{camera_id}/indicators/led-1/calibration-proposals/{proposal_id}/approve",
        json={
            "operator": "approver",
            "replay_evidence": {"sample_total": 2, "before_pass_rate": 0.98, "after_pass_rate": 0.99, "report_path": str(replay)},
        },
    )
    assert applied.status_code == 200
    assert applied.json()["proposal"]["status"] == "applied"
    assert applied.json()["indicator"]["hsv_calibrated"] is True


def test_shadow_api_registers_non_activating_run_and_observations(client, tmp_path, monkeypatch):
    registry_root = tmp_path / "registry"
    reference = tmp_path / "reference.pt"
    candidate = tmp_path / "candidate.pt"
    reference.write_bytes(b"reference")
    candidate.write_bytes(b"candidate")
    register_visual_model(registry_root, "reference-v1", reference, labels=["fire", "smoke"], stage="pilot")
    register_visual_model(registry_root, "candidate-v2", candidate, labels=["fire", "smoke"], stage="pilot")
    monkeypatch.setattr(main, "get_visual_model_registry_root", lambda: registry_root)
    started = client.post(
        "/api/system/visual-models/shadow-runs",
        json={"candidate_model": "candidate-v2", "reference_model": "reference-v1", "operator": "qa"},
    )
    assert started.status_code == 200
    run_id = started.json()["run_id"]
    observed = client.post(
        f"/api/system/visual-models/shadow-runs/{run_id}/observations",
        json={"observations": [{"camera_id": "cam-1", "reference_state": "normal", "candidate_state": "normal"}]},
    )
    assert observed.status_code == 200
    assert observed.json()["counters"]["sample_total"] == 1
    listed = client.get("/api/system/visual-models/shadow-runs")
    assert any(item["run_id"] == run_id for item in listed.json()["items"])
    registry = client.get("/api/system/visual-models").json()
    assert registry["active_model"] == "reference-v1"


def test_field_closure_pack_api_generates_actionable_pack(client, tmp_path):
    audit = tmp_path / "audit.json"
    tasks = tmp_path / "tasks.json"
    monthly = tmp_path / "monthly.json"
    operations = tmp_path / "operations.json"
    p1_tasks = tmp_path / "p1-tasks.json"
    audit.write_text(json.dumps({"items": [{"id": "camera:cam-a:fire-smoke", "asset_type": "camera", "asset_id": "cam-a", "status": "external_required", "missing": ["enable_roi_diagnostics"]}]}), encoding="utf-8")
    tasks.write_text(json.dumps({"tasks": []}), encoding="utf-8")
    monthly.write_text(json.dumps({"metrics": {"sensors": {"calibration": {"items": []}}}, "acceptance": {"requirements": {}}}), encoding="utf-8")
    operations.write_text(json.dumps({"acceptance": {"requirements": {"shadow_seven_day_passed": True, "field_seven_day_stability_passed": True, "alarm_review_coverage_gte_95pct": True}}}), encoding="utf-8")
    p1_tasks.write_text(
        json.dumps(
            {
                "tasks": [
                    {
                        "id": "p1-field:indicator:led-a",
                        "type": "field_calibration",
                        "capability_id": "indicator_calibration_approval",
                        "status": "open",
                        "asset": {
                            "type": "indicator",
                            "id": "led-a",
                            "label": "Run light",
                            "readiness_item_id": "indicator:cam-a:led-a",
                        },
                        "objective": "Calibrate the indicator.",
                        "required_evidence": ["labelled_samples", "approval_record"],
                        "acceptance": "P1 readiness is ready.",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    response = client.post(
        "/api/system/field-closure-pack",
        json={
            "configuration_audit": str(audit),
            "validation_tasks": str(tasks),
            "monthly_report": str(monthly),
            "operations_report": str(operations),
            "p1_tasks": str(p1_tasks),
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["summary"]["configuration_gap_actions"] == 1
    assert body["summary"]["p1_task_actions"] == 1
    assert body["actions"][0]["area"] == "camera"
    p1_action = next(item for item in body["actions"] if item.get("p1_capability_id") == "indicator_calibration_approval")
    assert p1_action["validation_rules"][0]["type"] == "p1_capability_ready"
    assert Path(body["artifacts"]["latest_json_report_path"]).exists()
    latest = client.get("/api/system/field-closure-pack/latest")
    assert latest.status_code == 200
    assert latest.json()["summary"]["configuration_gap_actions"] == 1


def test_field_closure_validation_api_rejects_incomplete_submission(client, tmp_path):
    pack_path = tmp_path / "field-closure-pack.json"
    pack_path.write_text(
        json.dumps(
            {
                "actions": [
                    {
                        "action_id": "field-test-action",
                        "area": "camera",
                        "asset_id": "cam-a",
                        "required_evidence": ["normal_scene_replay"],
                        "validation_rules": [],
                    }
                ],
                "completion_rule": "evidence and report checks must pass",
            }
        ),
        encoding="utf-8",
    )
    response = client.post(
        "/api/system/field-closure-pack/validate",
        json={
            "pack_path": str(pack_path),
            "submission": {
                "actions": [
                    {
                        "action_id": "field-test-action",
                        "status": "completed",
                        "submitted_by": "operator-a",
                        "submitted_at": "2026-07-24T00:00:00+00:00",
                        "reviewed_by": "reviewer-a",
                        "review_decision": "approved",
                        "evidence": [{"type": "normal_scene_replay", "path": "missing-replay.json"}],
                    }
                ]
            },
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["ready"] is False
    assert "evidence_missing:normal_scene_replay" in body["items"][0]["errors"]
    assert Path(body["artifacts"]["latest_report_path"]).exists()


def test_field_closure_validation_api_closes_p1_task_only_with_ready_capability_and_evidence(client, tmp_path):
    evidence_path = tmp_path / "indicator-calibration.json"
    evidence_path.write_text('{"approved": true}', encoding="utf-8")
    readiness_path = tmp_path / "p1-recognition-readiness.json"
    readiness_path.write_text(
        json.dumps(
            {
                "schema_version": "p1-recognition-readiness.v1",
                "generated_at": datetime.now(UTC).isoformat(),
                "capabilities": [{"id": "indicator_calibration_approval", "ready": True}],
            }
        ),
        encoding="utf-8",
    )
    pack_path = tmp_path / "field-closure-pack.json"
    pack_path.write_text(
        json.dumps(
            {
                "actions": [
                    {
                        "action_id": "p1-indicator-calibration",
                        "area": "indicator",
                        "asset_id": "led-a",
                        "required_evidence": ["calibration_export"],
                        "validation_rules": [
                            {
                                "report_key": "p1_recognition_readiness",
                                "type": "p1_capability_ready",
                                "capability_id": "indicator_calibration_approval",
                                "expected": True,
                            }
                        ],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    response = client.post(
        "/api/system/field-closure-pack/validate",
        json={
            "pack_path": str(pack_path),
            "submission": {
                "actions": [
                    {
                        "action_id": "p1-indicator-calibration",
                        "status": "completed",
                        "submitted_by": "property-operator",
                        "submitted_at": "2026-07-25T00:00:00+00:00",
                        "reviewed_by": "qa-reviewer",
                        "review_decision": "approved",
                        "evidence": [{"type": "calibration_export", "path": str(evidence_path)}],
                        "validation_reports": [
                            {"report_key": "p1_recognition_readiness", "path": str(readiness_path)}
                        ],
                    }
                ]
            },
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["ready"] is True
    assert body["summary"]["total_actions"] == 1
    assert body["summary"]["ready_actions"] == 1
    assert body["summary"]["blocked_actions"] == 0
    assert body["items"][0]["evidence"][0]["sha256"]


def test_field_closure_evidence_upload_is_traceable_but_not_accepted(client, tmp_path, monkeypatch):
    evidence_root = tmp_path / "field-evidence"
    monkeypatch.setattr(main, "get_field_closure_evidence_root", lambda: evidence_root)

    response = client.post(
        "/api/system/field-closure-pack/evidence",
        json={
            "captured_by": "property-operator",
            "captured_at": "2026-07-25T12:00:00+00:00",
            "source": "field",
            "files": [
                {
                    "name": "indicator-replay.json",
                    "content_type": "application/json",
                    "content_base64": base64.b64encode(b'{"sample_total": 12}').decode("ascii"),
                    "note": "field replay",
                }
            ],
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["closure_state"] == "not_accepted"
    item = payload["items"][0]
    assert item["status"] == "uploaded_not_accepted"
    assert item["source"] == "field"
    assert item["captured_by"] == "property-operator"
    assert Path(item["stored_path"]).is_file()
    assert Path(item["metadata_path"]).is_file()
    assert item["sha256"]


def test_field_closure_evidence_upload_rejects_non_field_source(client):
    response = client.post(
        "/api/system/field-closure-pack/evidence",
        json={
            "captured_by": "property-operator",
            "captured_at": "2026-07-25T12:00:00+00:00",
            "source": "synthetic",
            "files": [{"name": "evidence.json", "content_base64": base64.b64encode(b"{}").decode("ascii")}],
        },
    )

    assert response.status_code == 400
    assert "source" in response.json()["detail"]
