from backend.models.alarm import AlarmStatus, AlarmType, create_ai_alarm
from backend.services.alarm_service import AlarmService
from backend.services.database import DatabaseService


def _make_roi_alarm(alarm_id: str, roi_id: str, *, alarm_type=AlarmType.ABNORMAL, value=91.0):
    alarm = create_ai_alarm(
        "cam-1",
        "Camera A",
        alarm_type,
        [{"label": alarm_type.value, "roi_id": roi_id, "confidence": 0.91}],
        roi_payload={
            "camera_id": "cam-1",
            "roi_id": roi_id,
            "roi_name": roi_id,
            "roi_type": "meter",
            "current_value": value,
            "threshold": {"min": 10.0, "max": 80.0},
            "severity": "error",
        },
    )
    alarm.id = alarm_id
    return alarm


def test_open_alarm_refresh_preserves_workflow_and_latest_evidence(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    service = AlarmService(db)
    existing = _make_roi_alarm("alarm-existing", "roi-a", value=91.0)
    existing.status = AlarmStatus.HANDLING
    existing.data["workflow"] = {
        "assigned_to": "operator-a",
        "evidence": [{"id": "evidence-a", "type": "snapshot"}],
        "evidence_count": 1,
    }
    db.save_alarm(existing)

    incoming = _make_roi_alarm("alarm-incoming", "roi-a", value=96.0)
    assert service.create_alarm(incoming, cooldown=0, dedupe_open=True) is False

    stored = db.get_alarm(existing.id)
    assert stored is not None
    assert stored.status == AlarmStatus.HANDLING
    assert stored.trigger_value == 96.0
    assert stored.data["workflow"]["assigned_to"] == "operator-a"
    assert stored.data["workflow"]["evidence_count"] == 1
    assert stored.data["observation_count"] == 2
    assert stored.data["deduplication"]["reason"] == "open_alarm_merged"
    assert stored.data["deduplication"]["open_alarm_merge_count"] == 1
    assert stored.data["last_observed_at"]
    assert db.count_alarms(source_type="camera") == 1


def test_open_alarm_deduplication_does_not_merge_roi_or_alarm_type(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    service = AlarmService(db)
    existing = _make_roi_alarm("alarm-existing", "roi-a")
    db.save_alarm(existing)

    different_roi = _make_roi_alarm("alarm-roi-b", "roi-b")
    different_type = _make_roi_alarm(
        "alarm-fire-roi-a",
        "roi-a",
        alarm_type=AlarmType.FIRE,
    )

    assert service.create_alarm(different_roi, cooldown=0, dedupe_open=True) is True
    assert service.create_alarm(different_type, cooldown=0, dedupe_open=True) is True
    assert service.get_open_alarm_for(different_roi).id == different_roi.id
    assert service.get_open_alarm_for(different_type).id == different_type.id
    assert service.get_open_alarm_for(existing).id == existing.id


def test_closed_alarm_can_create_new_record_even_inside_previous_cooldown(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    service = AlarmService(db)
    first = _make_roi_alarm("alarm-first", "roi-a")

    assert service.create_alarm(first, cooldown=600, dedupe_open=True) is True
    service._handle_alarm(first)
    assert service.close_alarm(first.id) is True

    second = _make_roi_alarm("alarm-second", "roi-a", value=97.0)
    assert service.create_alarm(second, cooldown=600, dedupe_open=True) is True
    service._handle_alarm(second)

    assert db.get_alarm(first.id).status == AlarmStatus.CLOSED
    assert db.get_alarm(second.id).status == AlarmStatus.PENDING
    assert db.count_alarms(source_type="camera") == 2


def test_pending_in_memory_alarm_is_deduplicated_before_queue_processing(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    service = AlarmService(db)
    created_events = []
    updated_events = []
    service.subscribe("created", lambda alarm: created_events.append(alarm.id))
    service.subscribe("updated", lambda alarm: updated_events.append(alarm.id))

    first = _make_roi_alarm("alarm-first", "roi-a", value=91.0)
    second = _make_roi_alarm("alarm-second", "roi-a", value=99.0)
    assert service.create_alarm(first, cooldown=0, dedupe_open=True) is True
    assert service.create_alarm(second, cooldown=0, dedupe_open=True) is False

    assert service.get_open_alarm_for(first).id == first.id
    assert first.trigger_value == 99.0
    assert first.data["observation_count"] == 2
    assert first.data["deduplication"]["open_alarm_merge_count"] == 1
    assert updated_events == []
    service._handle_alarm(first)
    assert created_events == [first.id]
    assert db.count_alarms(source_type="camera") == 1
