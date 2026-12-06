from types import SimpleNamespace

from backend.copilot.diff_builder import build_diff_preview
from backend.copilot.intent_parser import parse_copilot_message
from backend.copilot.plan_builder import build_copilot_plan
from backend.copilot.safety import validate_execute_safety
from backend.copilot.schemas import build_apply_token


class FakeCameraService:
    def __init__(self, cameras=None):
        self.cameras = {camera.id: camera for camera in (cameras or [])}

    def get_all_cameras(self):
        return list(self.cameras.values())

    def get_camera(self, camera_id):
        return self.cameras.get(camera_id)


def make_camera(**overrides):
    values = {
        "id": "cam-1",
        "name": "cam",
        "room": "配电房",
        "location": "",
        "config": SimpleNamespace(scene_name="", cabinet_name=""),
        "rois": [],
        "meters": [],
        "indicators": [],
        "switches": [],
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def build_meter_plan(camera_service=None, camera_id="cam-1"):
    intent = parse_copilot_message("帮我监测配电房温度表，超过 35 度报警", camera_id=camera_id)
    plan = build_copilot_plan(intent, camera_service)
    diff = build_diff_preview(plan, camera_service)
    return intent, plan, diff


def test_diff_preview_appends_new_roi():
    camera = make_camera()
    service = FakeCameraService([camera])

    _intent, _plan, diff = build_meter_plan(service)

    assert diff["append"][0]["collection"] == "meters"
    assert diff["append"][0]["reason"] == "new_roi"
    assert diff["append"][0]["message"]
    assert diff["impact_summary"]["append_count"] == 1
    assert diff["impact_summary"]["blocking_count"] == 0
    assert diff["impact_summary"]["requires_confirmation_count"] == 0
    assert diff["impact_summary"]["will_append"] is True
    assert diff["skip"] == []
    assert diff["conflicts"] == []


def test_diff_preview_conflicts_on_same_id_different_roi_type():
    camera = make_camera(rois=[SimpleNamespace(id="shared-id", name="Existing", type="switch")])
    service = FakeCameraService([camera])
    plan = {
        "target_camera": {"id": "cam-1"},
        "payload": {
            "meters": [{"id": "shared-id", "name": "温度表", "alarm_rules": []}],
            "indicators": [],
            "switches": [],
        },
    }

    diff = build_diff_preview(plan, service)

    assert diff["conflicts"][0]["collection"] == "meters"
    assert diff["conflicts"][0]["reason"] == "same_id_different_roi_type"
    assert diff["conflicts"][0]["blocking"] is True
    assert "人工处理" in diff["conflicts"][0]["message"]
    assert diff["impact_summary"]["has_blocking_conflicts"] is True
    assert diff["impact_summary"]["blocking_count"] == 1


def test_diff_preview_skips_existing_active_rule():
    existing = SimpleNamespace(
        id="meter-1",
        name="温度表",
        alarm_rules=[{"id": "rule-1", "enabled": True}],
    )
    camera = make_camera(meters=[existing], rois=[SimpleNamespace(id="meter-1", name="温度表", type="meter")])
    service = FakeCameraService([camera])
    plan = {
        "target_camera": {"id": "cam-1"},
        "payload": {
            "meters": [{"id": "meter-1", "name": "温度表", "alarm_rules": [{"id": "new-rule"}]}],
            "indicators": [],
            "switches": [],
        },
    }

    diff = build_diff_preview(plan, service)

    assert diff["append"] == []
    assert diff["skip"][0]["collection"] == "meters"
    assert diff["skip"][0]["reason"] == "active_rule_exists"
    assert diff["skip"][0]["requires_confirmation"] is True
    assert diff["skip"][0]["existing_active_rule_count"] == 1
    assert "避免重复告警" in diff["skip"][0]["message"]
    assert diff["impact_summary"]["skip_count"] == 1
    assert diff["impact_summary"]["requires_confirmation_count"] == 1
    assert diff["impact_summary"]["existing_active_rule_count"] == 1
    assert diff["impact_summary"]["will_skip_existing"] is True


def test_switch_plan_contains_calibrated_selector_config_and_diff_explanation():
    camera = make_camera()
    service = FakeCameraService([camera])
    intent = parse_copilot_message("水泵控制柜手自动开关必须保持自动状态，异常时报警", camera_id="cam-1")
    plan = build_copilot_plan(intent, service)
    diff = build_diff_preview(plan, service)

    switch = plan["payload"]["switches"][0]

    assert switch["detect_mode"] == "angle"
    assert switch["normal_state"] == "auto"
    assert switch["states"] == [
        {"code": "auto", "label": "自动", "angle": 90.0},
        {"code": "manual", "label": "手动", "angle": 270.0},
    ]
    assert diff["append"][0]["roi_type"] == "switch"
    assert diff["append"][0]["message"].startswith("将追加新的")


def test_safety_allows_confirmed_append_only_with_matching_token():
    camera = make_camera()
    service = FakeCameraService([camera])
    intent, plan, diff = build_meter_plan(service)
    token = build_apply_token(intent, plan)

    result = validate_execute_safety(
        {
            "dry_run": False,
            "confirm_apply": True,
            "camera_id": "cam-1",
            "apply_token": token,
            "mode": "append_only",
        },
        intent=intent,
        plan=plan,
        diff_preview=diff,
    )

    assert result["ok"] is True
    assert result["errors"] == []
    assert result["expected_apply_token"] == token


def test_safety_rejects_missing_confirmation_and_bad_token():
    camera = make_camera()
    service = FakeCameraService([camera])
    intent, plan, diff = build_meter_plan(service)

    result = validate_execute_safety(
        {
            "dry_run": False,
            "confirm_apply": False,
            "camera_id": "cam-1",
            "apply_token": "bad-token",
            "mode": "append_only",
        },
        intent=intent,
        plan=plan,
        diff_preview=diff,
    )

    codes = {error["code"] for error in result["errors"]}
    assert result["ok"] is False
    assert "confirm_apply_required" in codes
    assert "apply_token_mismatch" in codes


def test_safety_rejects_diff_conflicts():
    intent = {"message": "x", "camera_id": "cam-1"}
    plan = {"status": "ready", "payload": {}}
    token = build_apply_token(intent, plan)

    result = validate_execute_safety(
        {
            "dry_run": False,
            "confirm_apply": True,
            "camera_id": "cam-1",
            "apply_token": token,
        },
        intent=intent,
        plan=plan,
        diff_preview={"append": [], "skip": [], "replace": [], "conflicts": [{"code": "camera_not_found"}]},
    )

    assert result["ok"] is False
    assert result["errors"][0]["code"] == "camera_not_found"


def test_safety_dry_run_is_always_non_writing():
    result = validate_execute_safety(
        {"dry_run": True},
        intent={"message": "x"},
        plan={"status": "needs_input", "payload": {}},
        diff_preview={"conflicts": [{"code": "missing_camera"}]},
    )

    assert result["ok"] is True
    assert result["dry_run"] is True
    assert result["errors"] == []
