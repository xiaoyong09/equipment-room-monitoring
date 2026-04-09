from fastapi.testclient import TestClient

import main
from backend.models.camera import Camera, CameraStatus
from backend.models.config import SystemConfig
from backend.services.database import DatabaseService


class CapturingVoiceService:
    last_enabled = None

    def __init__(self, enabled=True, volume=0.8):
        type(self).last_enabled = enabled

    def start(self):
        return None

    def stop(self):
        return None


def test_lifespan_respects_tts_enabled_flag(tmp_path, monkeypatch):
    db_path = tmp_path / "monitor.db"
    model_path = tmp_path / "model.pt"
    model_path.write_bytes(b"placeholder")

    config = SystemConfig(
        db_path=str(db_path),
        model_path=str(model_path),
        use_gpu=False,
        enable_voice=True,
        tts_enabled=False,
        enable_push=False,
    )

    monkeypatch.setattr(main.SystemConfig, "load", classmethod(lambda cls, filepath: config))
    monkeypatch.setattr(main, "VoiceService", CapturingVoiceService)

    with TestClient(main.app):
        pass

    assert CapturingVoiceService.last_enabled is False

    main.db_service = None
    main.alarm_service = None
    main.camera_service = None
    main.sensor_service = None
    main.voice_service = None
    main.push_service = None
    main.config = None
    main.manager.active_connections.clear()


def test_lifespan_reconciles_stale_analyzing_camera_status(tmp_path, monkeypatch):
    db_path = tmp_path / "monitor.db"
    model_path = tmp_path / "model.pt"
    model_path.write_bytes(b"placeholder")

    seeded_db = DatabaseService(str(db_path))
    stale_camera = Camera(
        id="cam-stale",
        name="stale-camera",
        ip="192.0.2.30",
        status=CameraStatus.ANALYZING,
        rtsp_url="rtsp://192.0.2.30/live",
        rtsp_sub="rtsp://192.0.2.30/live",
        rtsp_main="rtsp://192.0.2.30/live",
    )
    seeded_db.save_camera(stale_camera)

    config = SystemConfig(
        db_path=str(db_path),
        model_path=str(model_path),
        use_gpu=False,
        enable_voice=False,
        tts_enabled=False,
        enable_push=False,
    )

    monkeypatch.setattr(main.SystemConfig, "load", classmethod(lambda cls, filepath: config))
    monkeypatch.setattr(main, "VoiceService", CapturingVoiceService)

    with TestClient(main.app):
        refreshed = DatabaseService(str(db_path)).get_camera(stale_camera.id)
        assert refreshed is not None
        assert refreshed.status == CameraStatus.ONLINE

    main.db_service = None
    main.alarm_service = None
    main.camera_service = None
    main.sensor_service = None
    main.voice_service = None
    main.push_service = None
    main.config = None
    main.manager.active_connections.clear()
