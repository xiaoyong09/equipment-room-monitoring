from types import SimpleNamespace

from backend.copilot.execution_service import CopilotExecutionService


METER_HIGH_MESSAGE = "\u5e2e\u6211\u76d1\u6d4b\u914d\u7535\u623f\u6e29\u5ea6\u8868\uff0c\u8d85\u8fc7 35 \u5ea6\u62a5\u8b66"


class FakeCameraService:
    def __init__(self, camera):
        self.camera = camera
        self.saved = 0
        self.synced = []

    def get_all_cameras(self):
        return [self.camera]

    def get_camera(self, camera_id):
        return self.camera if camera_id == self.camera.id else None

    def update_camera(self, camera):
        self.saved += 1
        return True

    def sync_runtime_config(self, camera_id):
        self.synced.append(camera_id)
        return {"synced": True, "camera_id": camera_id}


def make_camera():
    return SimpleNamespace(
        id="cam-1",
        name="cam",
        room="\u914d\u7535\u623f",
        location="",
        config=SimpleNamespace(scene_name="", cabinet_name=""),
        rois=[],
        indicators=[],
        meters=[],
        switches=[],
    )


def test_execute_prepares_non_persistent_apply_report():
    camera = make_camera()
    service = CopilotExecutionService(FakeCameraService(camera))
    dry_run = service.execute({"message": METER_HIGH_MESSAGE, "camera_id": "cam-1", "dry_run": True})

    prepared = service.execute(
        {
            "message": METER_HIGH_MESSAGE,
            "camera_id": "cam-1",
            "dry_run": False,
            "confirm_apply": True,
            "apply_token": dry_run["apply_token"],
            "mode": "append_only",
        }
    )

    assert prepared["dry_run"] is False
    assert prepared["will_write"] is False
    assert prepared["safety"]["ok"] is True
    assert prepared["prepared_apply"]["will_persist"] is False
    assert prepared["prepared_apply"]["applied_changes"][0]["collection"] == "meters"
    assert camera.meters == []
    assert service.camera_service.saved == 0
    assert service.camera_service.synced == []


def test_execute_persists_only_when_enable_persist_is_true():
    camera = make_camera()
    camera_service = FakeCameraService(camera)
    service = CopilotExecutionService(camera_service)
    dry_run = service.execute({"message": METER_HIGH_MESSAGE, "camera_id": "cam-1", "dry_run": True})

    persisted = service.execute(
        {
            "message": METER_HIGH_MESSAGE,
            "camera_id": "cam-1",
            "dry_run": False,
            "confirm_apply": True,
            "apply_token": dry_run["apply_token"],
            "mode": "append_only",
            "enable_persist": True,
        }
    )

    assert persisted["dry_run"] is False
    assert persisted["will_write"] is True
    assert persisted["persist_enabled"] is True
    assert persisted["persist_result"]["persisted"] is True
    assert camera_service.saved == 1
    assert camera_service.synced == ["cam-1"]
    assert camera.meters[0]["id"].startswith("copilot-meter-")


def test_execute_rejects_non_dry_run_without_required_safety_fields():
    camera = make_camera()
    service = CopilotExecutionService(FakeCameraService(camera))

    try:
        service.execute({"message": METER_HIGH_MESSAGE, "camera_id": "cam-1", "dry_run": False})
    except ValueError as exc:
        detail = exc.args[0]
    else:
        raise AssertionError("Expected safety validation failure")

    codes = {error["code"] for error in detail["safety"]["errors"]}
    assert detail["message"] == "Copilot execute safety validation failed."
    assert "confirm_apply_required" in codes
    assert "apply_token_required" in codes
