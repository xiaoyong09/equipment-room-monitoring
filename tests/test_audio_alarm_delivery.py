import base64
from pathlib import Path

from backend.models.audio import AudioSource
from backend.models.camera import Camera
from backend.models.alarm import AlarmType, create_sound_anomaly_alarm, create_system_alarm
from backend.models.config import SystemConfig
from backend.models.notification import NotificationEvent
from backend.services.alarm_delivery_service import AlarmDeliveryService
from backend.services.alarm_snapshot_service import AlarmSnapshotService
from backend.services.database import DatabaseService


class FakeCameraService:
    def __init__(self, expected_camera_id):
        self.expected_camera_id = expected_camera_id
        self.requested_camera_ids = []

    def capture_snapshot(self, camera_id):
        self.requested_camera_ids.append(camera_id)
        if camera_id != self.expected_camera_id:
            return None
        return base64.b64encode(b"audio-linked-camera").decode("ascii")


class FlakyPushService:
    def __init__(self):
        self.calls = []

    def deliver_webhook(self, webhook_url, payload):
        self.calls.append({"webhook_url": webhook_url, "payload": payload})
        if len(self.calls) == 1:
            return {"ok": False, "response_excerpt": "", "error_message": "temporary_network_error"}
        return {"ok": True, "response_excerpt": "accepted", "error_message": ""}


def test_audio_alarm_delivery_captures_snapshot_from_linked_camera(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    camera = Camera(id="cam-audio", name="配电房摄像头", ip="192.0.2.81")
    db.save_camera(camera)
    source = AudioSource(
        id="audio-a",
        name="配电柜声纹",
        room="配电房",
        linked_camera_id=camera.id,
    )
    alarm = create_sound_anomaly_alarm(
        source,
        anomaly_score=4.2,
        warning_threshold=2.0,
        critical_threshold=4.0,
        severity="critical",
        features={"rms": 0.4},
    )
    db.save_alarm(alarm)

    camera_service = FakeCameraService(expected_camera_id=camera.id)
    delivery = AlarmDeliveryService(
        db=db,
        camera_service=camera_service,
        push_service=None,
        snapshot_service=AlarmSnapshotService(str(tmp_path / "snapshots")),
        work_order_service=None,
    )

    delivery.handle_created_alarm(alarm)
    persisted = db.get_alarm(alarm.id)

    assert camera_service.requested_camera_ids == [camera.id]
    assert persisted.image_url == f"/api/alarms/{alarm.id}/image"
    snapshot_path = Path(persisted.data["snapshot_path"])
    assert snapshot_path.exists()
    assert snapshot_path.read_bytes() == b"audio-linked-camera"


def test_alarm_delivery_retries_failed_webhook_and_records_attempts(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    config = SystemConfig(
        alarm_notification_retry_attempts=2,
        alarm_notification_retry_backoff_seconds=0,
        alarm_contacts=[
            {
                "id": "ops",
                "name": "值班工程师",
                "webhook_url": "https://hooks.example.test/ops",
                "enabled": True,
            }
        ],
        alarm_dispatch_rules=[
            {
                "id": "critical-service",
                "alarm_type": AlarmType.SERVICE_ANOMALY.value,
                "contact_ids": ["ops"],
                "due_minutes": 5,
                "enabled": True,
            }
        ],
    )
    alarm = create_system_alarm(
        AlarmType.SERVICE_ANOMALY,
        "runtime stalled",
        "analysis loop stopped",
        source_id="runtime",
        source_name="runtime monitor",
    )
    db.save_alarm(alarm)

    push_service = FlakyPushService()
    delivery = AlarmDeliveryService(
        db=db,
        camera_service=None,
        push_service=push_service,
        snapshot_service=None,
        work_order_service=None,
        system_config=config,
    )

    events = delivery.handle_created_alarm(alarm)
    persisted_events = db.list_notification_events(alarm_id=alarm.id)

    assert len(push_service.calls) == 2
    assert len(events) == 1
    assert events[0].status == "sent"
    assert events[0].attempt_count == 2
    assert events[0].retry_count == 1
    assert events[0].response_excerpt == "accepted"
    assert len(persisted_events) == 1
    assert persisted_events[0].attempt_count == 2
    assert persisted_events[0].retry_count == 1


def test_fire_alarm_delivery_waits_for_confirmation_then_dispatches_once(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    config = SystemConfig(
        alarm_contacts=[
            {
                "id": "fire-ops",
                "name": "消防值班",
                "webhook_url": "https://hooks.example.test/fire-ops",
                "enabled": True,
            }
        ],
        alarm_dispatch_rules=[
            {
                "id": "fire-rule",
                "alarm_type": AlarmType.FIRE.value,
                "contact_ids": ["fire-ops"],
                "due_minutes": 5,
                "enabled": True,
            }
        ],
    )
    alarm = create_system_alarm(
        AlarmType.FIRE,
        "single camera fire candidate",
        "awaiting confirmation",
        source_id="camera-a",
        source_name="camera-a",
    )
    db.save_alarm(alarm)
    push_service = FlakyPushService()
    delivery = AlarmDeliveryService(
        db=db,
        camera_service=None,
        push_service=push_service,
        snapshot_service=None,
        work_order_service=None,
        system_config=config,
    )

    assert delivery.handle_created_alarm(alarm) == []
    stored = db.get_alarm(alarm.id)
    assert stored.data["delivery"]["external_delivery_eligible"] is False
    assert stored.data["delivery"]["external_delivery_reason"] == "awaiting_confirmation"
    assert push_service.calls == []

    alarm.data["correlation"] = {"evidence_state": "multi_source_confirmed"}
    events = delivery.handle_updated_alarm(alarm)
    assert len(events) == 1
    assert len(push_service.calls) == 2
    assert db.get_alarm(alarm.id).data["delivery"]["external_delivery_reason"] == "multi_source_confirmed"

    assert delivery.handle_updated_alarm(alarm) == []
    assert len(push_service.calls) == 2


def test_alarm_delivery_manual_retry_updates_failed_notification_event(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    config = SystemConfig(
        alarm_notification_retry_attempts=2,
        alarm_notification_retry_backoff_seconds=0,
        alarm_contacts=[
            {
                "id": "ops",
                "name": "值班工程师",
                "webhook_url": "https://hooks.example.test/ops",
                "enabled": True,
            }
        ],
    )
    alarm = create_system_alarm(
        AlarmType.SERVICE_ANOMALY,
        "runtime stalled",
        "analysis loop stopped",
        source_id="runtime",
        source_name="runtime monitor",
    )
    db.save_alarm(alarm)
    event = NotificationEvent(
        id="notify-failed",
        alarm_id=alarm.id,
        recipient_id="ops",
        recipient_name="值班工程师",
        status="failed",
        attempt_count=1,
        retry_count=0,
        request_payload={"alarm": alarm.to_dict(), "recipient": {"id": "ops"}},
        error_message="temporary_network_error",
    )
    db.save_notification_event(event)

    push_service = FlakyPushService()
    delivery = AlarmDeliveryService(
        db=db,
        camera_service=None,
        push_service=push_service,
        snapshot_service=None,
        work_order_service=None,
        system_config=config,
    )

    retried = delivery.retry_notification_event(event.id)
    persisted = db.get_notification_event(event.id)

    assert len(push_service.calls) == 2
    assert retried.status == "sent"
    assert retried.attempt_count == 3
    assert retried.retry_count == 2
    assert retried.response_excerpt == "accepted"
    assert persisted.status == "sent"
    assert persisted.attempt_count == 3
    assert persisted.retry_count == 2
