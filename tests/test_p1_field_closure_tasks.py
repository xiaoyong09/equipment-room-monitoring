import json
from pathlib import Path

from scripts.generate_p1_field_closure_tasks import (
    build_p1_field_closure_tasks,
    render_markdown_report,
    write_reports,
)


def test_p1_field_closure_tasks_expand_blocked_assets_and_release_gate(tmp_path):
    readiness = {
        "schema_version": "p1-recognition-readiness.v1",
        "ready": False,
        "generated_at": "2026-07-25T00:00:00+00:00",
        "capabilities": [
            {
                "id": "indicator_calibration_approval",
                "label": "indicator calibration",
                "ready": False,
                "software_ready": True,
                "field_ready": False,
                "release_ready": True,
                "field": {
                    "blocked_items": [
                        {
                            "id": "indicator:cam-a:run",
                            "asset_type": "indicator",
                            "asset_id": "run",
                            "label": "Run",
                            "missing": ["hsv_calibrated"],
                        }
                    ]
                },
                "missing": ["field:indicator:cam-a:run:hsv_calibrated"],
            },
            {
                "id": "fire_smoke_tracking_negative_retraining",
                "label": "fire smoke",
                "ready": False,
                "software_ready": True,
                "field_ready": True,
                "release_ready": False,
                "field": {"blocked_items": []},
                "missing": ["production_activation_ready"],
            },
        ],
    }

    result = build_p1_field_closure_tasks(readiness)

    assert result["ready"] is False
    assert result["summary"] == {"total_open_tasks": 2, "field_calibration": 1, "release_gate": 1, "software_gap": 0}
    by_type = {task["type"]: task for task in result["tasks"]}
    assert by_type["field_calibration"]["asset"]["readiness_item_id"] == "indicator:cam-a:run"
    assert "HSV and brightness hysteresis proposal" in by_type["field_calibration"]["required_evidence"]
    assert by_type["release_gate"]["missing"] == ["production_activation_ready"]
    assert "Open tasks: 2" in render_markdown_report(result)


def test_p1_field_closure_tasks_report_ready_when_no_tasks():
    result = build_p1_field_closure_tasks({"schema_version": "p1-recognition-readiness.v1", "ready": True, "capabilities": []})

    assert result["ready"] is True
    assert result["summary"]["total_open_tasks"] == 0


def test_p1_field_closure_tasks_writes_json_and_markdown(tmp_path):
    payload = build_p1_field_closure_tasks({"schema_version": "p1-recognition-readiness.v1", "ready": True, "capabilities": []})

    artifacts = write_reports(payload, tmp_path)

    assert Path(artifacts["json_report_path"]).exists()
    assert Path(artifacts["markdown_report_path"]).exists()
    saved = json.loads(Path(artifacts["json_report_path"]).read_text(encoding="utf-8"))
    assert saved["artifacts"]["json_report_path"] == artifacts["json_report_path"]
