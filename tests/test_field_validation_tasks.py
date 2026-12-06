import json

from scripts.generate_field_validation_tasks import build_task_sheet, write_task_sheet


def test_field_validation_task_sheet_covers_all_monitoring_sources(tmp_path):
    payload = build_task_sheet("site-a", "pump-room")
    artifacts = write_task_sheet(payload, tmp_path)

    stored = json.loads((tmp_path / "field-validation-tasks-latest.json").read_text(encoding="utf-8"))
    assert payload["schema_version"] == "field-validation-tasks.v2"
    assert payload["context"] == {"site_id": "site-a", "room": "pump-room"}
    assert {item["area"] for item in payload["tasks"]} == {"sensor", "visual", "audio", "workflow", "data", "operations"}
    closure_task = next(item for item in payload["tasks"] if item["id"] == "alarm-closure-evidence")
    assert "100%" in closure_task["acceptance"]
    assert any(item["id"] == "seven-day-stability" for item in payload["tasks"])
    assert artifacts["json_path"].endswith(".json")
    assert stored["tasks"] == payload["tasks"]


def test_field_validation_task_sheet_expands_open_configuration_gaps():
    payload = build_task_sheet(
        configuration_audit={
            "source": "field-configuration-audit.json",
            "items": [
                {
                    "id": "indicator:camera-a:run-light",
                    "asset_type": "indicator",
                    "asset_id": "run-light",
                    "label": "Run light",
                    "status": "external_required",
                    "missing": ["hsv_calibrated", "brightness_on_threshold/brightness_off_threshold"],
                },
                {
                    "id": "camera:test:fire-smoke",
                    "asset_type": "camera",
                    "asset_id": "test",
                    "label": "E2E fixture",
                    "status": "excluded",
                    "missing": ["fire_min_area_ratio"],
                },
            ],
        }
    )

    tasks = {task["id"]: task for task in payload["tasks"]}
    gap = tasks["configuration-gap:indicator:camera-a:run-light"]
    assert gap["status"] == "open"
    assert gap["asset"] == {"type": "indicator", "id": "run-light", "label": "Run light"}
    assert "hsv_calibrated" in gap["missing_configuration"]
    assert payload["configuration_audit"]["external_required_task_count"] == 1
