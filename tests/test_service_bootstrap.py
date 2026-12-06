from fastapi.testclient import TestClient
import pytest
from starlette.websockets import WebSocketDisconnect

import main
from backend.models.camera import Camera, CameraStatus
from backend.models.config import SystemConfig
from backend.services.database import DatabaseService


class CapturingVoiceService:
    last_enabled = None
    tested = 0
    test_error = None

    def __init__(self, enabled=True, volume=0.8):
        type(self).last_enabled = enabled

    def start(self):
        return None

    def stop(self):
        return None

    def test(self):
        if type(self).test_error is not None:
            raise RuntimeError(type(self).test_error)
        type(self).tested += 1

    def get_status(self):
        return {
            "enabled": type(self).last_enabled,
            "engine_available": True,
            "queue_size": 0,
            "last_requested_at": "2026-05-23T00:00:00+00:00",
            "last_completed_at": "",
            "last_error": "",
            "volume": 0.8,
        }


def test_system_config_disables_voice_by_default():
    config = SystemConfig()

    assert config.enable_voice is False
    assert config.tts_enabled is False
    assert config.to_dict()["enable_voice"] is False
    assert config.to_dict()["tts_enabled"] is False


def test_system_config_keeps_copilot_persistence_disabled_by_default():
    config = SystemConfig()
    payload = config.to_dict()

    assert payload["copilot_enabled"] is True
    assert payload["copilot_persist_enabled"] is False
    assert payload["copilot_allowed_roles"] == ["admin"]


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


def test_voice_test_endpoint_reports_host_tts_target(tmp_path, monkeypatch):
    db_path = tmp_path / "monitor.db"
    model_path = tmp_path / "model.pt"
    model_path.write_bytes(b"placeholder")

    config = SystemConfig(
        db_path=str(db_path),
        model_path=str(model_path),
        use_gpu=False,
        enable_voice=True,
        tts_enabled=True,
        enable_push=False,
    )

    monkeypatch.setattr(main.SystemConfig, "load", classmethod(lambda cls, filepath: config))
    monkeypatch.setattr(main, "VoiceService", CapturingVoiceService)
    CapturingVoiceService.tested = 0
    CapturingVoiceService.test_error = None

    with TestClient(main.app) as client:
        response = client.post("/api/voice/test")
        assert response.status_code == 200
        payload = response.json()
        assert payload["target"] == "host_tts"
        assert payload["camera_delivery_supported"] is False
        assert payload["status"]["engine_available"] is True
        assert payload["status"]["queue_size"] == 0
        assert CapturingVoiceService.tested == 1

    main.db_service = None
    main.alarm_service = None
    main.camera_service = None
    main.sensor_service = None
    main.voice_service = None
    main.push_service = None
    main.config = None
    main.manager.active_connections.clear()


def test_voice_test_endpoint_returns_503_when_tts_unavailable(tmp_path, monkeypatch):
    db_path = tmp_path / "monitor.db"
    model_path = tmp_path / "model.pt"
    model_path.write_bytes(b"placeholder")

    config = SystemConfig(
        db_path=str(db_path),
        model_path=str(model_path),
        use_gpu=False,
        enable_voice=True,
        tts_enabled=True,
        enable_push=False,
    )

    monkeypatch.setattr(main.SystemConfig, "load", classmethod(lambda cls, filepath: config))
    monkeypatch.setattr(main, "VoiceService", CapturingVoiceService)
    CapturingVoiceService.tested = 0
    CapturingVoiceService.test_error = "TTS engine unavailable"

    with TestClient(main.app) as client:
        response = client.post("/api/voice/test")

    assert response.status_code == 503
    assert response.json()["detail"] == "TTS engine unavailable"
    assert CapturingVoiceService.tested == 0

    CapturingVoiceService.test_error = None
    main.db_service = None
    main.alarm_service = None
    main.camera_service = None
    main.sensor_service = None
    main.voice_service = None
    main.push_service = None
    main.config = None
    main.manager.active_connections.clear()


def test_voice_status_endpoint_reports_runtime_diagnostics(tmp_path, monkeypatch):
    db_path = tmp_path / "monitor.db"
    model_path = tmp_path / "model.pt"
    model_path.write_bytes(b"placeholder")

    config = SystemConfig(
        db_path=str(db_path),
        model_path=str(model_path),
        use_gpu=False,
        enable_voice=True,
        tts_enabled=True,
        enable_push=False,
    )

    monkeypatch.setattr(main.SystemConfig, "load", classmethod(lambda cls, filepath: config))
    monkeypatch.setattr(main, "VoiceService", CapturingVoiceService)

    with TestClient(main.app) as client:
        response = client.get("/api/voice/status")

    assert response.status_code == 200
    payload = response.json()
    assert payload["target"] == "host_tts"
    assert payload["camera_delivery_supported"] is False
    assert payload["status"]["enabled"] is True
    assert payload["status"]["engine_available"] is True
    assert payload["status"]["last_requested_at"] == "2026-05-23T00:00:00+00:00"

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


def test_websocket_accepts_then_closes_with_auth_expired_code(tmp_path, monkeypatch):
    db_path = tmp_path / "monitor.db"
    model_path = tmp_path / "model.pt"
    model_path.write_bytes(b"placeholder")

    config = SystemConfig(
        db_path=str(db_path),
        model_path=str(model_path),
        use_gpu=False,
        enable_voice=False,
        tts_enabled=False,
        enable_push=False,
        auth_enabled=True,
        auth_username="admin",
        auth_password_hash="configured",
        session_secret="field-session-secret",
    )

    monkeypatch.setattr(main.SystemConfig, "load", classmethod(lambda cls, filepath: config))
    monkeypatch.setattr(main, "VoiceService", CapturingVoiceService)

    with TestClient(main.app) as client:
        with pytest.raises(WebSocketDisconnect) as exc_info:
            with client.websocket_connect("/ws"):
                pass
        assert exc_info.value.code == 4401

    main.db_service = None
    main.alarm_service = None
    main.camera_service = None
    main.sensor_service = None
    main.voice_service = None
    main.push_service = None
    main.config = None
    main.manager.active_connections.clear()
