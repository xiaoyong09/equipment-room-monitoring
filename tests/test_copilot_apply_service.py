from types import SimpleNamespace

from backend.copilot.apply_service import build_append_only_after_state, build_camera_roi_snapshot


def make_camera(**overrides):
    values = {
        "id": "cam-1",
        "rois": [],
        "indicators": [],
        "meters": [],
        "switches": [],
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def test_build_camera_roi_snapshot_plain_dicts():
    camera = make_camera(
        rois=[SimpleNamespace(id="roi-1", type="meter", name="温度表")],
        meters=[{"id": "meter-1", "name": "温度表"}],
    )

    snapshot = build_camera_roi_snapshot(camera)

    assert snapshot["camera_id"] == "cam-1"
    assert snapshot["rois"][0]["id"] == "roi-1"
    assert snapshot["meters"][0]["name"] == "温度表"


def test_append_only_after_state_adds_meter_and_matching_roi_without_persisting():
    camera = make_camera()
    plan = {
        "payload": {
            "meters": [
                {
                    "id": "meter-1",
                    "name": "温度表",
                    "x": 10,
                    "y": 20,
                    "width": 100,
                    "height": 40,
                    "enabled": True,
                    "alarm_rules": [{"id": "rule-1", "condition": "value_gt", "threshold": 35}],
                }
            ],
            "indicators": [],
            "switches": [],
        }
    }

    result = build_append_only_after_state(camera, plan)

    assert result["will_persist"] is False
    assert result["applied_changes"][0]["collection"] == "meters"
    assert result["after"]["meters"][0]["id"] == "meter-1"
    assert result["after"]["rois"][0]["id"] == "meter-1"
    assert result["after"]["rois"][0]["type"] == "meter"
    assert camera.meters == []
    assert camera.rois == []


def test_append_only_after_state_skips_existing_active_rule():
    existing_meter = {
        "id": "meter-1",
        "name": "温度表",
        "alarm_rules": [{"id": "existing-rule", "enabled": True}],
    }
    camera = make_camera(
        meters=[existing_meter],
        rois=[{"id": "meter-1", "type": "meter", "name": "温度表"}],
    )
    plan = {
        "payload": {
            "meters": [{"id": "meter-1", "name": "温度表", "alarm_rules": [{"id": "new-rule"}]}],
            "indicators": [],
            "switches": [],
        }
    }

    result = build_append_only_after_state(camera, plan)

    assert result["applied_changes"] == []
    assert result["skipped_changes"][0]["reason"] == "active_rule_exists"
    assert result["after"]["meters"] == [existing_meter]


def test_append_only_after_state_adds_indicator_and_switch():
    camera = make_camera()
    plan = {
        "payload": {
            "indicators": [{"id": "indicator-1", "name": "故障灯", "x": 1, "y": 2, "width": 3, "height": 4}],
            "meters": [],
            "switches": [{"id": "switch-1", "name": "手自动开关", "x": 5, "y": 6, "width": 7, "height": 8}],
        }
    }

    result = build_append_only_after_state(camera, plan)

    assert [item["collection"] for item in result["applied_changes"]] == ["indicators", "switches"]
    roi_types = {item["id"]: item["type"] for item in result["after"]["rois"]}
    assert roi_types["indicator-1"] == "indicator"
    assert roi_types["switch-1"] == "switch"


def test_append_only_after_state_reports_missing_id_conflict():
    camera = make_camera()
    plan = {
        "payload": {
            "meters": [{"name": "温度表"}],
            "indicators": [],
            "switches": [],
        }
    }

    result = build_append_only_after_state(camera, plan)

    assert result["applied_changes"] == []
    assert result["conflicts"][0]["collection"] == "meters"
    assert result["conflicts"][0]["reason"] == "missing_id"
