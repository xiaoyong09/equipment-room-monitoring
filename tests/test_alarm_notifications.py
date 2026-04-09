from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import main
from backend.models.config import SystemConfig
from backend.models.sensor import SensorType
from backend.services.alarm_service import AlarmService
from backend.services.camera_service import CameraService
from backend.services.database import DatabaseService
from backend.services.sensor_service import SensorService


class CapturingVoiceService:
    initialized = []
    spoken_alarm_types = []

    def __init__(self, enabled=True, volume=0.8):
        type(self).initialized.append({
            "enabled": enabled,
            "volume": volume,
        })

    def start(self):
        return None

    def stop(self):
        return None

    def speak_alarm(self, alarm_type: str):
        type(self).spoken_alarm_types.append(alarm_type)

    def speak(self, text: str):
        return None

    def test(self):
        return None


class CapturingPushService:
    initialized = []
    sent_events = []

    def __init__(self, enabled=True, webhook="", timeout_seconds=5.0):
        type(self).initialized.append({
            "enabled": enabled,
            "webhook": webhook,
            "timeout_seconds": timeout_seconds,
        })

    def send_alarm_event(self, event_type, alarm):
        type(self).sent_events.append({
            "event_type": event_type,
            "alarm_id": alarm.id,
            "alarm_type": alarm.alarm_type.value,
            "title": alarm.title,
        })
        return True


@pytest.fixture
def notification_client(tmp_path, monkeypatch):
    db_path = tmp_path / "monitor.db"
    model_path = tmp_path / "model.pt"
    model_path.write_bytes(b"model")

    config = SystemConfig(
        db_path=str(db_path),
        model_path=str(model_path),
        use_gpu=False,
        enable_voice=True,
        tts_enabled=True,
        enable_push=True,
        push_webhook="https://monitor.example.com/webhook",
        alarm_cooldown=42,
        auth_enabled=False,
    )

    monkeypatch.setattr(main.SystemConfig, "load", classmethod(lambda cls, filepath: config))
    monkeypatch.setattr(main, "VoiceService", CapturingVoiceService)
    monkeypatch.setattr(main, "PushService", CapturingPushService, raising=False)

    CapturingVoiceService.initialized.clear()
    CapturingVoiceService.spoken_alarm_types.clear()
    CapturingPushService.initialized.clear()
    CapturingPushService.sent_events.clear()

    with TestClient(main.app) as client:
        yield client

    main.db_service = None
    main.alarm_service = None
    main.camera_service = None
    main.sensor_service = None
    main.voice_service = None
    main.push_service = None
    main.config = None
    main.manager.active_connections.clear()


def test_sensor_alarm_triggers_voice_and_push_notifications(notification_client):
    sensor_payload = {
        "name": "温度传感器A",
        "sensor_type": "temperature",
        "device_serial": "TEMP-001",
        "room": "A01",
        "location": "机柜1",
        "unit": "℃",
        "warning_high": 30,
        "critical_high": 35,
    }

    create_response = notification_client.post("/api/sensors", json=sensor_payload)
    assert create_response.status_code == 200
    sensor_id = create_response.json()["id"]

    report_response = notification_client.post(f"/api/sensors/{sensor_id}/report", json={"value": 36})
    assert report_response.status_code == 200

    assert CapturingVoiceService.initialized[-1]["enabled"] is True
    assert CapturingPushService.initialized[-1]["enabled"] is True
    assert CapturingPushService.initialized[-1]["webhook"] == "https://monitor.example.com/webhook"

    from tests.conftest import wait_for

    assert wait_for(lambda: len(CapturingVoiceService.spoken_alarm_types) == 1)
    assert wait_for(lambda: len(CapturingPushService.sent_events) == 1)

    assert CapturingVoiceService.spoken_alarm_types == ["temp_high"]
    assert CapturingPushService.sent_events[0]["event_type"] == "created"
    assert CapturingPushService.sent_events[0]["alarm_type"] == "temp_high"


def test_camera_alarm_uses_runtime_alarm_cooldown(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))

    class FakeAlarmService:
        def __init__(self):
            self.calls = []

        def create_alarm(self, alarm, cooldown=60):
            self.calls.append({"alarm": alarm, "cooldown": cooldown})
            return True

    alarm_service = FakeAlarmService()
    service = CameraService(
        db,
        alarm_service,
        system_config=SystemConfig(
            db_path=str(tmp_path / "monitor.db"),
            model_path=str(tmp_path / "model.pt"),
            use_gpu=False,
            enable_voice=False,
            enable_push=False,
            alarm_cooldown=123,
        ),
    )

    camera = service.create_camera(
        name="camera-a",
        ip="192.0.2.10",
        room="A01",
        location="rack-1",
        rtsp_url="rtsp://192.0.2.10/live",
    )

    service._alert_callback(camera.id, [{"label": "fire", "confidence": 0.9}])

    assert len(alarm_service.calls) == 1
    assert alarm_service.calls[0]["cooldown"] == 123


def test_sensor_alarm_uses_runtime_alarm_cooldown(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))

    class FakeAlarmService:
        def __init__(self):
            self.calls = []

        def create_alarm(self, alarm, cooldown=60):
            self.calls.append({"alarm": alarm, "cooldown": cooldown})
            return True

    alarm_service = FakeAlarmService()
    service = SensorService(
        db,
        alarm_service,
        system_config=SystemConfig(
            db_path=str(tmp_path / "monitor.db"),
            model_path=str(tmp_path / "model.pt"),
            use_gpu=False,
            enable_voice=False,
            enable_push=False,
            alarm_cooldown=77,
        ),
    )

    sensor = service.create_sensor(
        name="温度A",
        sensor_type=SensorType.TEMPERATURE,
        device_serial="TEMP-001",
        room="A01",
        location="rack-1",
        unit="℃",
        warning_high=30,
        critical_high=35,
    )

    service.report_value(sensor.id, 36)

    assert len(alarm_service.calls) == 1
    assert alarm_service.calls[0]["cooldown"] == 77
