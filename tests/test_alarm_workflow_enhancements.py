from datetime import datetime, timedelta

from backend.models.alarm import Alarm, AlarmLevel, AlarmStatus, AlarmType
from backend.services.alarm_service import AlarmService
from backend.services.database import DatabaseService


def _seed_alarm(db: DatabaseService, alarm_id: str = "alarm-1", occurred_at: datetime | None = None) -> Alarm:
    alarm = Alarm(
        id=alarm_id,
        alarm_type=AlarmType.OTHER,
        level=AlarmLevel.WARNING,
        title="workflow alarm",
        source_type="system",
        source_id="system",
        source_name="system",
        occurred_at=occurred_at or datetime.now(),
    )
    db.save_alarm(alarm)
    return alarm


def test_assign_alarm_persists_workflow_metadata(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    service = AlarmService(db)
    _seed_alarm(db)

    assert service.assign_alarm("alarm-1", assignee="shift-b", assigned_by="shift-a", due_minutes=15) is True

    stored = db.get_alarm("alarm-1")
    workflow = stored.data.get("workflow", {})
    assert workflow["assigned_to"] == "shift-b"
    assert workflow["assigned_by"] == "shift-a"
    assert workflow["due_at"]


def test_get_alarms_with_workflow_marks_overdue(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    service = AlarmService(db)
    _seed_alarm(db, occurred_at=datetime.now() - timedelta(minutes=30))
    service.assign_alarm("alarm-1", assignee="shift-b", assigned_by="shift-a", due_minutes=5)

    alarms = service.get_alarms_with_workflow()

    assert len(alarms) == 1
    assert alarms[0]["workflow"]["is_overdue"] is True


def test_add_note_template_persists_template_library(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    service = AlarmService(db)
    _seed_alarm(db)

    assert service.apply_note_template("alarm-1", template_key="power_reset", note="已执行断电重启") is True

    stored = db.get_alarm("alarm-1")
    workflow = stored.data.get("workflow", {})
    assert workflow["note_template_key"] == "power_reset"
    assert stored.handle_note == "已执行断电重启"

