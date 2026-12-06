import main
import pytest
import subprocess
from pathlib import Path
from fastapi.testclient import TestClient

from backend.models.config import SystemConfig
from backend.models.alarm import AlarmType, create_system_alarm
from backend.models.notification import NotificationEvent
from tests.conftest import wait_for
from tests.test_audio_source_service import make_sine_pcm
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
        },
        {
            "id": "ops-backup",
            "name": "Ops Backup",
            "role": "oncall",
            "webhook_url": "https://callbacks.example.com/ops-backup",
            "wechat_openid": "openid-ops-backup",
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
            "contact_ids": ["ops-lead", "ops-backup"],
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
    main.audio_source_service = None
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

    for _ in range(3):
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


def test_alarm_notification_retry_endpoint_updates_failed_event(alarm_detail_client):
    alarm = create_system_alarm(
        AlarmType.TEMP_HIGH,
        title="temperature retry alarm",
        description="notification failed",
        source_id="TEMP-RETRY",
        source_name="temperature sensor",
    )
    alarm.room = "A01"
    alarm.source_type = "sensor"
    main.db_service.save_alarm(alarm)
    event = NotificationEvent(
        id="notify-retry-api",
        alarm_id=alarm.id,
        recipient_id="ops-lead",
        recipient_name="Ops Lead",
        status="failed",
        attempt_count=1,
        retry_count=0,
        request_payload={"alarm": alarm.to_dict(), "recipient": {"id": "ops-lead"}},
        error_message="temporary_network_error",
    )
    main.db_service.save_notification_event(event)

    response = alarm_detail_client.post(f"/api/alarms/{alarm.id}/notifications/{event.id}/retry")

    assert response.status_code == 200
    payload = response.json()
    assert payload["notification"]["id"] == event.id
    assert payload["notification"]["status"] == "sent"
    assert payload["notification"]["attempt_count"] == 2
    stored = main.db_service.get_notification_event(event.id)
    assert stored.status == "sent"
    assert stored.retry_count == 1


def test_alarm_escalation_endpoint_reassigns_to_next_contact(alarm_detail_client):
    sensor_payload = {
        "name": "temperature-sensor-escalate",
        "sensor_type": "temperature",
        "device_serial": "TEMP-ESCALATE",
        "room": "A01",
        "location": "rack-4",
        "unit": "C",
        "warning_high": 30,
        "critical_high": 35,
    }

    create_response = alarm_detail_client.post("/api/sensors", json=sensor_payload)
    assert create_response.status_code == 200
    sensor_id = create_response.json()["id"]

    for _ in range(3):
        report_response = alarm_detail_client.post(f"/api/sensors/{sensor_id}/report", json={"value": 36})
        assert report_response.status_code == 200

    assert wait_for(lambda: len(main.db_service.get_alarms(limit=10)) >= 1)
    alarm = main.db_service.get_alarms(limit=1)[0]

    response = alarm_detail_client.post(f"/api/alarms/{alarm.id}/escalate", json={"assigned_by": "shift-a"})

    assert response.status_code == 200
    payload = response.json()
    assert payload["assignee_id"] == "ops-backup"
    assert payload["rule_id"] == "temp-high-a01"

    stored_alarm = main.db_service.get_alarm(alarm.id)
    workflow = stored_alarm.data["workflow"]
    assert workflow["assigned_to"] == "ops-backup"
    assert stored_alarm.handler == "ops-backup"

    work_order = main.db_service.get_work_order_by_alarm(alarm.id)
    assert work_order.assignee_id == "ops-backup"
    assert work_order.assignee_name == "Ops Backup"


def test_alarm_detail_exposes_audio_url_and_audio_download(alarm_detail_client):
    def fake_runner(command, capture_output, text, timeout, check):
        return subprocess.CompletedProcess(
            args=command,
            returncode=0,
            stdout=make_sine_pcm(seconds=1, amplitude=0.5, frequency=2000),
            stderr=b"",
        )

    source = main.audio_source_service.create_audio_source(
        name="detail-audio-source",
        source_kind="rtsp",
        stream_url="rtsp://192.0.2.170/audio",
        room="A01",
        location="pump-room",
        sample_rate=16000,
        channel_count=1,
    )
    main.audio_source_service.update_baseline_profile(
        source.id,
        [
            {"rms": 0.010, "peak": 0.020},
            {"rms": 0.011, "peak": 0.021},
            {"rms": 0.009, "peak": 0.019},
            {"rms": 0.0105, "peak": 0.0205},
        ],
        threshold_sigma=2.0,
    )
    main.audio_source_service.update_audio_source(
        source.id,
        {
            "critical_threshold": 4.0,
            "consecutive_seconds": 2.0,
        },
    )

    main.audio_source_service.monitor_once(source.id, duration_seconds=1, runner=fake_runner, timeout_seconds=4)
    main.audio_source_service.monitor_once(source.id, duration_seconds=1, runner=fake_runner, timeout_seconds=4)

    assert wait_for(lambda: len(main.db_service.get_alarms(limit=10, source_type="audio")) >= 1)
    alarm = main.db_service.get_alarms(limit=1, source_type="audio")[0]

    detail_response = alarm_detail_client.get(f"/api/alarms/{alarm.id}/detail")
    assert detail_response.status_code == 200
    detail_payload = detail_response.json()
    assert detail_payload["alarm"]["audio_url"] == f"/api/alarms/{alarm.id}/audio"
    assert detail_payload["alarm"]["data"]["audio_clip_status"] == "captured"

    audio_response = alarm_detail_client.get(f"/api/alarms/{alarm.id}/audio")
    assert audio_response.status_code == 200
    assert audio_response.headers["content-type"].startswith("audio/wav")
    assert len(audio_response.content) > 44


def test_alarm_detail_audio_is_available_immediately_when_monitor_alarm_triggers(alarm_detail_client):
    captures = [
        make_sine_pcm(seconds=1, amplitude=0.5, frequency=1800),
        make_sine_pcm(seconds=1, amplitude=0.5, frequency=1800),
        make_sine_pcm(seconds=15, amplitude=0.3, frequency=600),
    ]

    def fake_runner(command, capture_output, text, timeout, check):
        return subprocess.CompletedProcess(
            args=command,
            returncode=0,
            stdout=captures.pop(0),
            stderr=b"",
        )

    source = main.audio_source_service.create_audio_source(
        name="detail-audio-immediate",
        source_kind="rtsp",
        stream_url="rtsp://192.0.2.171/audio",
        room="A01",
        location="pump-room",
        sample_rate=16000,
        channel_count=1,
    )
    main.audio_source_service.update_baseline_profile(
        source.id,
        [
            {"rms": 0.010, "peak": 0.020},
            {"rms": 0.011, "peak": 0.021},
            {"rms": 0.009, "peak": 0.019},
            {"rms": 0.0105, "peak": 0.0205},
        ],
        threshold_sigma=2.0,
    )
    main.audio_source_service.update_audio_source(
        source.id,
        {
            "critical_threshold": 4.0,
            "consecutive_seconds": 2.0,
        },
    )

    main.audio_source_service.monitor_once(source.id, duration_seconds=1, runner=fake_runner, timeout_seconds=4)
    result = main.audio_source_service.monitor_once(source.id, duration_seconds=1, runner=fake_runner, timeout_seconds=4)

    assert result["alarm_created"] is True
    assert result["alarm"]["data"]["audio_clip_status"] == "captured"
    assert wait_for(lambda: Path(result["alarm"]["data"]["audio_clip_path"]).exists())

    detail_response = alarm_detail_client.get(f"/api/alarms/{result['alarm']['id']}/detail")
    assert detail_response.status_code == 200
    detail_payload = detail_response.json()
    assert detail_payload["alarm"]["audio_url"] == f"/api/alarms/{result['alarm']['id']}/audio"
