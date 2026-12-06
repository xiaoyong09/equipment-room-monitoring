from types import SimpleNamespace

from backend.copilot.persist_service import persist_prepared_apply


class FakeCameraService:
    def __init__(self, camera, *, save_results=None, sync_error=None):
        self.camera = camera
        self.save_results = list(save_results or [True])
        self.sync_error = sync_error
        self.saved_states = []
        self.synced = []

    def get_camera(self, camera_id):
        return self.camera if camera_id == self.camera.id else None

    def update_camera(self, camera):
        self.saved_states.append({
            "rois": list(camera.rois),
            "meters": list(camera.meters),
            "indicators": list(camera.indicators),
            "switches": list(camera.switches),
        })
        if self.save_results:
            return self.save_results.pop(0)
        return True

    def sync_runtime_config(self, camera_id):
        if self.sync_error:
            raise self.sync_error
        self.synced.append(camera_id)
        return {"synced": True, "camera_id": camera_id}


def make_camera():
    return SimpleNamespace(
        id="cam-1",
        rois=[{"id": "old-roi", "type": "meter"}],
        meters=[{"id": "old-meter"}],
        indicators=[],
        switches=[],
    )


def make_prepared_apply():
    return {
        "camera_id": "cam-1",
        "before": {
            "rois": [{"id": "old-roi", "type": "meter"}],
            "meters": [{"id": "old-meter"}],
            "indicators": [],
            "switches": [],
        },
        "after": {
            "rois": [{"id": "new-meter", "type": "meter"}],
            "meters": [{"id": "new-meter"}],
            "indicators": [],
            "switches": [],
        },
        "applied_changes": [{"collection": "meters", "id": "new-meter"}],
        "skipped_changes": [],
        "conflicts": [],
    }


def test_persist_prepared_apply_saves_and_syncs():
    camera = make_camera()
    service = FakeCameraService(camera)

    result = persist_prepared_apply(service, make_prepared_apply())

    assert result["persisted"] is True
    assert result["runtime_sync"]["synced"] is True
    assert service.synced == ["cam-1"]
    assert camera.meters == [{"id": "new-meter"}]
    assert camera.rois == [{"id": "new-meter", "type": "meter"}]


def test_persist_prepared_apply_rejects_conflicts_before_save():
    camera = make_camera()
    service = FakeCameraService(camera)
    prepared = make_prepared_apply()
    prepared["conflicts"] = [{"reason": "missing_id"}]

    try:
        persist_prepared_apply(service, prepared)
    except ValueError as exc:
        detail = exc.args[0]
    else:
        raise AssertionError("Expected conflict rejection")

    assert detail["code"] == "prepared_apply_conflicts"
    assert service.saved_states == []
    assert camera.meters == [{"id": "old-meter"}]


def test_persist_prepared_apply_rolls_back_when_save_returns_false():
    camera = make_camera()
    service = FakeCameraService(camera, save_results=[False, True])

    try:
        persist_prepared_apply(service, make_prepared_apply())
    except RuntimeError as exc:
        detail = exc.args[0]
    else:
        raise AssertionError("Expected persistence failure")

    assert detail["rollback_attempted"] is True
    assert detail["rollback_success"] is True
    assert camera.meters == [{"id": "old-meter"}]
    assert service.synced == []


def test_persist_prepared_apply_rolls_back_when_runtime_sync_fails():
    camera = make_camera()
    service = FakeCameraService(camera, save_results=[True, True], sync_error=RuntimeError("sync failed"))

    try:
        persist_prepared_apply(service, make_prepared_apply())
    except RuntimeError as exc:
        detail = exc.args[0]
    else:
        raise AssertionError("Expected sync failure")

    assert detail["rollback_attempted"] is True
    assert detail["rollback_success"] is True
    assert "sync failed" in detail["error"]
    assert camera.meters == [{"id": "old-meter"}]
