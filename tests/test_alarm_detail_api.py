import main
import pytest
from fastapi.testclient import TestClient

from backend.models.config import SystemConfig
from tests.conftest import wait_for
from tests.test_alarm_notifications import CapturingPushService, CapturingVoiceService


@pytest.fixture
def alarm_detail_client(tmp_path, monkeypatch):
    db_path = tmp_path / "monitor.db"
    model_path = tmp_path / "model.pt"
    model_path.write_bytes(b"model")

    config = SystemConfig(
        db_path=str(db_path),
        model_path=str(model_path),
        use_gpu=False,
        enable_voice=False,
        tts_enabled=False,
        enable_push=True,
        push_webhook="https://monitor.example.com/webhook",
        alarm_cooldown=1,
        auth_enabled=False,
    )
    config.alarm_contacts = [
        {
            "id": "ops-lead",
            "name": "Ops Lead",
            "role": "oncall",
            "webhook_url": "https://callbacks.example.com/ops-lead",
            "wechat_openid": "openid-ops-lead",
            "enabled": True,
        }
    ]
    config.alarm_dispatch_rules = [
        {
            "id": "temp-high-a01",
            "name": "Temp High A01",
            "alarm_type": "temp_high",
            "room": "A01",
            "source_type": "sensor",
            "contact_ids": ["ops-lead"],
            "priority": "critical",
            "due_minutes": 5,
            "enabled": True,
        }
    ]

    monkeypatch.setattr(main.SystemConfig, "load", classmethod(lambda cls, filepath: config))
    monkeypatch.setattr(main, "VoiceService", CapturingVoiceService)
    monkeypatch.setattr(main, "PushService", CapturingPushService, raising=False)

    CapturingVoiceService.initialized.clear()
    CapturingVoiceService.spoken_alarm_types.clear()
    CapturingPushService.initialized.clear()
    CapturingPushService.sent_events.clear()
    CapturingPushService.targeted_events.clear()

    with TestClient(main.app) as client:
        yield client

    main.db_service = None
    main.alarm_service = None
    main.annotation_service = None
    main.camera_service = None
    main.sensor_service = None
    main.voice_service = None
    main.push_service = None
    main.alarm_delivery_service = None
    main.operations_service = None
    main.config = None
    main.manager.active_connections.clear()


def test_alarm_detail_returns_alarm_workorder_and_notifications(alarm_detail_client):
    sensor_payload = {
        "name": "temperature-sensor-detail",
        "sensor_type": "temperature",
        "device_serial": "TEMP-DETAIL",
        "room": "A01",
        "location": "rack-3",
        "unit": "C",
        "warning_high": 30,
        "critical_high": 35,
    }

    create_response = alarm_detail_client.post("/api/sensors", json=sensor_payload)
    assert create_response.status_code == 200
    sensor_id = create_response.json()["id"]

    report_response = alarm_detail_client.post(f"/api/sensors/{sensor_id}/report", json={"value": 36})
    assert report_response.status_code == 200

    assert wait_for(lambda: len(main.db_service.get_alarms(limit=10)) >= 1)
    alarm = main.db_service.get_alarms(limit=1)[0]

    response = alarm_detail_client.get(f"/api/alarms/{alarm.id}/detail")
    assert response.status_code == 200

    payload = response.json()
    assert payload["alarm"]["id"] == alarm.id
    assert payload["work_order"]["alarm_id"] == alarm.id
    assert payload["work_order"]["priority"] == "critical"
    assert payload["work_order"]["assignee_id"] == "ops-lead"
    assert payload["notifications"][0]["recipient_id"] == "ops-lead"
    assert payload["notifications"][0]["status"] == "sent"
