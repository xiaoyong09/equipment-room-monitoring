import main

from backend.models.camera import CameraStatus
from backend.models.camera import Camera
from backend.models.camera import CameraSwitch
from backend.models.camera import CameraType
from backend.models.config import SystemConfig
from backend.core.video_processor import AIEngine, ProcessorConfig, VideoProcessor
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


def test_start_camera_analysis_api_returns_actionable_stream_error(client):
    created = client.post(
        "/api/cameras",
        json={
            "name": "field-rtsp-camera",
            "ip": "192.0.2.90",
            "rtsp_url": "rtsp://192.0.2.90/live",
        },
    )
    assert created.status_code == 200
    camera_id = created.json()["id"]
    main.camera_service._ai_engine = FailingAIEngine()

    response = client.post(f"/api/cameras/{camera_id}/start")

    assert response.status_code == 400
    assert "RTSP" in response.json()["detail"]


def test_start_camera_analysis_api_reports_retry_count_and_masks_stream_secret(client):
    created = client.post(
        "/api/cameras",
        json={
            "name": "field-rtsp-camera-secret",
            "ip": "192.0.2.91",
            "rtsp_url": "rtsp://admin:secret@192.0.2.91/live",
        },
    )
    assert created.status_code == 200
    camera_id = created.json()["id"]
    main.camera_service._ai_engine = FailingAIEngine()

    response = client.post(f"/api/cameras/{camera_id}/start")

    detail = response.json()["detail"]
    assert response.status_code == 400
    assert "secret" not in detail
    assert "admin:***@192.0.2.91" in detail
    assert "Start attempts: 3" in detail


def test_new_camera_defaults_to_online_instead_of_hard_offline_for_commissioning(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    alarms = AlarmService(db)
    service = CameraService(db, alarms)

    camera = service.create_camera(
        name="field-new-camera",
        ip="192.0.2.101",
        room="A01",
        location="cabinet-1",
        rtsp_url="rtsp://192.0.2.101/live",
    )

    assert camera.status == CameraStatus.ONLINE


def test_ai_engine_retries_stream_probe_until_later_attempt_succeeds(monkeypatch):
    probe_attempts = []
    started = []

    def fake_probe(self):
        probe_attempts.append(self.config.camera_id)
        return len(probe_attempts) == 3

    monkeypatch.setattr(VideoProcessor, "probe_stream", fake_probe)
    monkeypatch.setattr(VideoProcessor, "start", lambda self: started.append(self.config.camera_id))

    engine = AIEngine()

    result = engine.add_camera(
        camera_id="cam-warmup",
        stream_url="rtsp://192.0.2.92/live",
        config={
            "detect_types": [],
            "stream_probe_attempts": 3,
            "stream_probe_retry_delay": 0,
        },
    )

    assert result is True
    assert probe_attempts == ["cam-warmup", "cam-warmup", "cam-warmup"]
    assert started == ["cam-warmup"]
    assert "cam-warmup" in engine.processors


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
    camera.config.scene_name = "A01进线柜"
    camera.config.cabinet_name = "1号低压进线柜"
    camera.config.primary_task = "cabinet-status"
    camera.switches = [
        CameraSwitch(
            id="switch-1",
            name="转换开关",
            x=10,
            y=20,
            width=30,
            height=40,
            switch_type="selector",
            detect_mode="angle",
            states=[
                {"code": "auto", "label": "自动", "angle": 90.0},
                {"code": "manual", "label": "手动", "angle": 270.0},
            ],
            normal_state="auto",
        )
    ]

    result = service.start_analysis(camera.id)

    assert result is True
    assert captured["config"]["use_gpu"] is False
    assert captured["config"]["scene_name"] == "A01进线柜"
    assert captured["config"]["cabinet_name"] == "1号低压进线柜"
    assert captured["config"]["primary_task"] == "cabinet-status"
    assert captured["config"]["switches"][0]["switch_type"] == "selector"


def test_start_roi_preview_propagates_switches_to_processor(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    alarms = AlarmService(db)
    service = CameraService(db, alarms)
    camera = service.create_camera(name="preview-camera", ip="192.0.2.70", rtsp_url="rtsp://192.0.2.70/live")

    updates = {}

    class FakeProcessor:
        def update_config(self, **kwargs):
            updates.update(kwargs)

    service._processors[camera.id] = FakeProcessor()

    preview = service.start_roi_preview(
        camera.id,
        indicators=[],
        meters=[],
        switches=[
            {
                "id": "switch-preview-1",
                "name": "试跑开关",
                "x": 1,
                "y": 2,
                "width": 3,
                "height": 4,
                "switch_type": "breaker",
                "detect_mode": "endpoint",
                "states": [
                    {"code": "on", "label": "合", "y": 0.1},
                    {"code": "off", "label": "分", "y": 0.9},
                ],
            }
        ],
        duration_seconds=30,
    )

    assert preview["switches"][0]["switch_type"] == "breaker"
    assert updates["switches"][0]["detect_mode"] == "endpoint"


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


def test_start_analysis_uses_main_stream_when_sub_stream_disabled():
    captured = {}
    camera = Camera(
        id="cam-main-stream",
        name="main-stream-camera",
        ip="192.0.2.72",
        rtsp_url="rtsp://192.0.2.72/live",
        rtsp_main="rtsp://192.0.2.72/main",
        rtsp_sub="rtsp://192.0.2.72/sub",
    )
    camera.config.use_sub_stream = False
    processor = object()

    class FakeDb:
        def get_camera(self, camera_id):
            return camera if camera_id == camera.id else None

        def update_camera_status(self, camera_id, status):
            return True

    class FakeAlarmService:
        pass

    class CapturingEngine:
        def add_camera(self, camera_id, stream_url, config, alert_callback=None, roi_update_callback=None):
            captured["stream_url"] = stream_url
            captured["config"] = dict(config)
            return True

        def get_processor(self, camera_id):
            return processor

        def remove_camera(self, camera_id):
            return True

    service = CameraService(FakeDb(), FakeAlarmService())
    service._ai_engine = CapturingEngine()

    result = service.start_analysis(camera.id)

    assert result is True
    assert captured["stream_url"] == "rtsp://192.0.2.72/main"
    assert captured["config"]["use_sub_stream"] is False


def test_start_analysis_falls_back_to_main_stream_when_sub_stream_start_fails():
    attempted_streams = []
    camera = Camera(
        id="cam-stream-fallback",
        name="stream-fallback-camera",
        ip="192.0.2.72",
        rtsp_url="rtsp://192.0.2.72/live",
        rtsp_main="rtsp://192.0.2.72/main",
        rtsp_sub="rtsp://192.0.2.72/sub",
    )
    processor = object()

    class FakeDb:
        def get_camera(self, camera_id):
            return camera if camera_id == camera.id else None

        def update_camera_status(self, camera_id, status):
            return True

    class FakeAlarmService:
        pass

    class FallbackEngine:
        def __init__(self):
            self.active_stream = None

        def add_camera(self, camera_id, stream_url, config, alert_callback=None, roi_update_callback=None):
            attempted_streams.append(stream_url)
            if stream_url.endswith("/sub"):
                return False
            self.active_stream = stream_url
            return True

        def get_processor(self, camera_id):
            if self.active_stream and self.active_stream.endswith("/main"):
                return processor
            return None

        def remove_camera(self, camera_id):
            return True

    service = CameraService(FakeDb(), FakeAlarmService())
    service._ai_engine = FallbackEngine()

    result = service.start_analysis(camera.id)

    assert result is True
    assert attempted_streams == ["rtsp://192.0.2.72/sub", "rtsp://192.0.2.72/main"]
    assert service._processors[camera.id] is processor


def test_start_analysis_passes_room_risk_and_detect_types_to_runtime():
    captured = {}
    camera = Camera(
        id="cam-runtime-config",
        name="runtime-config-camera",
        ip="192.0.2.73",
        rtsp_url="rtsp://192.0.2.73/live",
        rtsp_main="rtsp://192.0.2.73/main",
        rtsp_sub="rtsp://192.0.2.73/sub",
    )
    camera.config.room_type = "water_pump"
    camera.config.risk_profile = "water_intrusion"
    camera.config.detect_types = ["water_leak", "intrusion"]
    processor = object()

    class FakeDb:
        def get_camera(self, camera_id):
            return camera if camera_id == camera.id else None

        def update_camera_status(self, camera_id, status):
            return True

    class FakeAlarmService:
        pass

    class CapturingEngine:
        def add_camera(self, camera_id, stream_url, config, alert_callback=None, roi_update_callback=None):
            captured["stream_url"] = stream_url
            captured["config"] = dict(config)
            return True

        def get_processor(self, camera_id):
            return processor

        def remove_camera(self, camera_id):
            return True

    service = CameraService(FakeDb(), FakeAlarmService())
    service._ai_engine = CapturingEngine()

    result = service.start_analysis(camera.id)

    assert result is True
    assert captured["config"]["room_type"] == "water_pump"
    assert captured["config"]["risk_profile"] == "water_intrusion"
    assert captured["config"]["detect_types"] == ["water_leak", "intrusion"]


def test_start_analysis_passes_fire_smoke_model_path_to_runtime():
    captured = {}
    runtime_config = SystemConfig()
    setattr(runtime_config, "fire_smoke_model_path", "./assets/models/fire-smoke.pt")
    camera = Camera(
        id="cam-fire-smoke-runtime",
        name="fire-smoke-runtime-camera",
        ip="192.0.2.74",
        rtsp_url="rtsp://192.0.2.74/live",
        rtsp_main="rtsp://192.0.2.74/main",
        rtsp_sub="rtsp://192.0.2.74/sub",
    )
    camera.config.detect_types = ["fire", "smoke"]
    processor = object()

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
            return processor

        def remove_camera(self, camera_id):
            return True

    service = CameraService(FakeDb(), FakeAlarmService(), system_config=runtime_config)
    service._ai_engine = CapturingEngine()

    result = service.start_analysis(camera.id)

    assert result is True
    assert captured["config"]["fire_smoke_model_path"] == "./assets/models/fire-smoke.pt"


def test_sync_runtime_config_hot_applies_reliability_fields_to_running_processor():
    camera = Camera(
        id="cam-runtime-sync",
        name="runtime-sync-camera",
        ip="192.0.2.80",
        rtsp_url="rtsp://192.0.2.80/sub",
        rtsp_sub="rtsp://192.0.2.80/sub",
        rtsp_main="rtsp://192.0.2.80/main",
    )
    camera.config.critical_mode = True
    camera.config.fire_confirmation_frames = 3
    camera.config.smoke_min_area_ratio = 0.02
    camera.config.motion_threshold = 0.3
    camera.config.detect_types = ["fire", "smoke", "intrusion"]

    processor = VideoProcessor(
        ProcessorConfig(
            camera_id=camera.id,
            stream_url=camera.rtsp_sub,
            detect_types=["fire", "smoke", "intrusion"],
            motion_threshold=0.1,
        )
    )
    processor.model = object()
    processor.fire_smoke_model = object()

    class FakeDb:
        def get_camera(self, camera_id):
            return camera if camera_id == camera.id else None

        def save_camera(self, _camera):
            return True

    class FakeAlarmService:
        pass

    service = CameraService(FakeDb(), FakeAlarmService())
    service._processors[camera.id] = processor

    result = service.sync_runtime_config(camera.id)

    assert result["processor_active"] is True
    assert result["applied"] is True
    assert result["restart_required"] is False
    assert processor.config.critical_mode is True
    assert processor.config.fire_confirmation_frames == 3
    assert processor.config.smoke_min_area_ratio == 0.02
    assert processor.motion_detector.threshold == 0.3


def test_sync_runtime_config_marks_restart_required_when_stream_source_changes():
    camera = Camera(
        id="cam-runtime-restart",
        name="runtime-restart-camera",
        ip="192.0.2.81",
        rtsp_url="rtsp://192.0.2.81/sub",
        rtsp_sub="rtsp://192.0.2.81/sub",
        rtsp_main="rtsp://192.0.2.81/main",
    )
    processor = VideoProcessor(
        ProcessorConfig(
            camera_id=camera.id,
            stream_url=camera.rtsp_sub,
            detect_types=["intrusion"],
            use_sub_stream=True,
        )
    )
    processor.model = object()
    service = CameraService(type("FakeDb", (), {"get_camera": lambda self, camera_id: camera if camera_id == camera.id else None})(), type("FakeAlarmService", (), {})())
    service._processors[camera.id] = processor

    camera.config.use_sub_stream = False
    result = service.sync_runtime_config(camera.id)

    assert result["processor_active"] is True
    assert result["restart_required"] is True
    assert "stream_source_changed" in result["restart_reasons"]
    assert processor.config.use_sub_stream is True
