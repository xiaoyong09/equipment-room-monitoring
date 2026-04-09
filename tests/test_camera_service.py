from backend.models.camera import CameraStatus
from backend.models.camera import Camera
from backend.models.camera import CameraType
from backend.models.config import SystemConfig
from backend.core.video_processor import VideoProcessor
from backend.services.alarm_service import AlarmService
from backend.services.camera_service import CameraService
from backend.services.database import DatabaseService


class FailingAIEngine:
    def add_camera(self, camera_id, stream_url, config, alert_callback=None):
        return False

    def get_processor(self, camera_id):
        return None

    def remove_camera(self, camera_id):
        return False


def test_start_analysis_does_not_mark_camera_analyzing_when_engine_start_fails(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    alarms = AlarmService(db)
    service = CameraService(db, alarms)
    service._ai_engine = FailingAIEngine()

    camera = service.create_camera(
        name="测试摄像头",
        ip="192.0.2.10",
        room="A01",
        location="门口",
    )

    result = service.start_analysis(camera.id)
    refreshed = service.get_camera(camera.id)

    assert result is False
    assert refreshed is not None
    assert refreshed.status == CameraStatus.ERROR


def test_start_analysis_marks_camera_error_when_model_load_fails(tmp_path, monkeypatch):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    alarms = AlarmService(db)
    service = CameraService(
        db,
        alarms,
        system_config=SystemConfig(
            db_path=str(tmp_path / "monitor.db"),
            model_path=str(tmp_path / "missing-model.pt"),
            use_gpu=False,
            enable_voice=False,
            enable_push=False,
        ),
    )

    start_called = {"value": False}

    def fake_start(self):
        start_called["value"] = True

    monkeypatch.setattr(VideoProcessor, "probe_stream", lambda self: True)
    monkeypatch.setattr(VideoProcessor, "start", fake_start)

    camera = service.create_camera(
        name="camera-model-failure",
        ip="192.0.2.20",
        room="A01",
        location="rack-1",
        rtsp_url="rtsp://192.0.2.20/live",
    )

    result = service.start_analysis(camera.id)
    refreshed = service.get_camera(camera.id)

    assert result is False
    assert refreshed is not None
    assert refreshed.status == CameraStatus.ERROR
    assert start_called["value"] is False


def test_start_analysis_marks_camera_error_when_stream_probe_fails(tmp_path, monkeypatch):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    alarms = AlarmService(db)
    model_path = tmp_path / "model.pt"
    model_path.write_bytes(b"placeholder")
    service = CameraService(
        db,
        alarms,
        system_config=SystemConfig(
            db_path=str(tmp_path / "monitor.db"),
            model_path=str(model_path),
            use_gpu=False,
            enable_voice=False,
            enable_push=False,
        ),
    )

    start_called = {"value": False}

    def fake_start(self):
        start_called["value"] = True

    monkeypatch.setattr(VideoProcessor, "load_model", lambda self, path: True)
    monkeypatch.setattr(VideoProcessor, "probe_stream", lambda self: False)
    monkeypatch.setattr(VideoProcessor, "start", fake_start)

    camera = service.create_camera(
        name="camera-stream-failure",
        ip="192.0.2.21",
        room="A01",
        location="rack-2",
        rtsp_url="rtsp://192.0.2.21/live",
    )

    result = service.start_analysis(camera.id)
    refreshed = service.get_camera(camera.id)

    assert result is False
    assert refreshed is not None
    assert refreshed.status == CameraStatus.ERROR
    assert start_called["value"] is False


def test_reconcile_runtime_state_updates_status_without_full_camera_save():
    updated = []

    class FakeDb:
        def get_all_cameras(self, enabled_only=False):
            return [
                Camera(
                    id="cam-stale",
                    name="stale-camera",
                    ip="192.0.2.40",
                    status=CameraStatus.ANALYZING,
                )
            ]

        def update_camera_status(self, camera_id, status):
            updated.append((camera_id, status))
            return True

        def save_camera(self, camera):
            raise AssertionError("reconcile_runtime_state should not call save_camera")

    class FakeAlarmService:
        pass

    service = CameraService(FakeDb(), FakeAlarmService())
    reconciled = service.reconcile_runtime_state()

    assert reconciled == 1
    assert updated == [("cam-stale", CameraStatus.ONLINE)]


def test_start_analysis_updates_error_status_without_full_camera_save():
    updated = []
    camera = Camera(
        id="cam-failure",
        name="failure-camera",
        ip="192.0.2.50",
        rtsp_url="rtsp://192.0.2.50/live",
        rtsp_sub="rtsp://192.0.2.50/live",
        rtsp_main="rtsp://192.0.2.50/live",
    )

    class FakeDb:
        def get_camera(self, camera_id):
            return camera if camera_id == camera.id else None

        def update_camera_status(self, camera_id, status):
            updated.append((camera_id, status))
            return True

        def save_camera(self, _camera):
            raise AssertionError("start_analysis should not call save_camera for status-only changes")

    class FailingEngine:
        def add_camera(self, camera_id, stream_url, config, alert_callback=None, roi_update_callback=None):
            return False

        def get_processor(self, camera_id):
            return None

        def remove_camera(self, camera_id):
            return False

    class FakeAlarmService:
        pass

    service = CameraService(FakeDb(), FakeAlarmService())
    service._ai_engine = FailingEngine()

    result = service.start_analysis(camera.id)

    assert result is False
    assert updated == [(camera.id, CameraStatus.ERROR)]


def test_start_analysis_updates_analyzing_status_without_full_camera_save():
    updated = []
    camera = Camera(
        id="cam-success",
        name="success-camera",
        ip="192.0.2.51",
        rtsp_url="rtsp://192.0.2.51/live",
        rtsp_sub="rtsp://192.0.2.51/live",
        rtsp_main="rtsp://192.0.2.51/live",
    )
    processor = object()

    class FakeDb:
        def get_camera(self, camera_id):
            return camera if camera_id == camera.id else None

        def update_camera_status(self, camera_id, status):
            updated.append((camera_id, status))
            return True

        def save_camera(self, _camera):
            raise AssertionError("start_analysis should not call save_camera for status-only changes")

    class RunningEngine:
        def add_camera(self, camera_id, stream_url, config, alert_callback=None, roi_update_callback=None):
            return True

        def get_processor(self, camera_id):
            return processor

        def remove_camera(self, camera_id):
            return True

    class FakeAlarmService:
        pass

    service = CameraService(FakeDb(), FakeAlarmService())
    service._ai_engine = RunningEngine()

    result = service.start_analysis(camera.id)

    assert result is True
    assert service._processors[camera.id] is processor
    assert updated == [(camera.id, CameraStatus.ANALYZING)]


def test_stop_analysis_updates_online_status_without_full_camera_save():
    updated = []
    camera = Camera(
        id="cam-stop",
        name="stop-camera",
        ip="192.0.2.52",
        status=CameraStatus.ANALYZING,
    )

    class FakeDb:
        def get_camera(self, camera_id):
            return camera if camera_id == camera.id else None

        def update_camera_status(self, camera_id, status):
            updated.append((camera_id, status))
            return True

        def save_camera(self, _camera):
            raise AssertionError("stop_analysis should not call save_camera for status-only changes")

    class FakeAlarmService:
        pass

    class FakeEngine:
        def remove_camera(self, camera_id):
            return True

    service = CameraService(FakeDb(), FakeAlarmService())
    service._ai_engine = FakeEngine()
    service._processors[camera.id] = object()

    result = service.stop_analysis(camera.id)

    assert result is True
    assert updated == [(camera.id, CameraStatus.ONLINE)]
    assert camera.id not in service._processors


def test_start_analysis_passes_runtime_use_gpu_setting_to_ai_engine(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    captured = {}
    camera = Camera(
        id="cam-gpu",
        name="gpu-camera",
        ip="192.0.2.60",
        rtsp_url="rtsp://192.0.2.60/live",
        rtsp_sub="rtsp://192.0.2.60/live",
        rtsp_main="rtsp://192.0.2.60/live",
    )

    class FakeDb:
        def get_camera(self, camera_id):
            return camera if camera_id == camera.id else None

        def update_camera_status(self, camera_id, status):
            return True

    class FakeAlarmService:
        pass

    class CapturingEngine:
        def add_camera(self, camera_id, stream_url, config, alert_callback=None, roi_update_callback=None):
            captured["config"] = dict(config)
            return True

        def get_processor(self, camera_id):
            return object()

        def remove_camera(self, camera_id):
            return True

    service = CameraService(
        FakeDb(),
        FakeAlarmService(),
        system_config=SystemConfig(
            db_path=str(tmp_path / "monitor.db"),
            model_path=str(tmp_path / "model.pt"),
            use_gpu=False,
            enable_voice=False,
            enable_push=False,
        ),
    )
    service._ai_engine = CapturingEngine()

    result = service.start_analysis(camera.id)

    assert result is True
    assert captured["config"]["use_gpu"] is False


def test_create_camera_generates_vendor_specific_rtsp_url(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    alarms = AlarmService(db)
    service = CameraService(db, alarms)

    camera = service.create_camera(
        name="大华摄像头",
        ip="192.0.2.61",
        camera_type=CameraType.DAHUA,
        username="admin",
        password="secret123",
        room="A01",
        location="rack-3",
    )

    assert "cam/realmonitor" in camera.rtsp_url
    assert "subtype=1" in camera.rtsp_url
