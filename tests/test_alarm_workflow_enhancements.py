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


def test_get_sla_summary_counts_overdue_due_soon_and_unassigned(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    service = AlarmService(db)
    _seed_alarm(db, alarm_id="overdue", occurred_at=datetime.now() - timedelta(minutes=30))
    _seed_alarm(db, alarm_id="due-soon", occurred_at=datetime.now() - timedelta(minutes=8))
    _seed_alarm(db, alarm_id="unassigned", occurred_at=datetime.now() - timedelta(minutes=2))
    service.assign_alarm("overdue", assignee="shift-b", assigned_by="shift-a", due_minutes=5)
    service.assign_alarm("due-soon", assignee="shift-b", assigned_by="shift-a", due_minutes=10)

    summary = service.get_sla_summary(due_soon_minutes=5)

    assert summary["open_total"] == 3
    assert summary["overdue_total"] == 1
    assert summary["due_soon_total"] == 1
    assert summary["unassigned_total"] == 1
    assert summary["priority_total"] == 3
    assert summary["oldest_overdue_seconds"] > 0
    assert summary["overdue_items"][0]["id"] == "overdue"
    assert summary["overdue_items"][0]["workflow"]["sla_bucket"] == "overdue"
    assert summary["unassigned_items"][0]["id"] == "unassigned"
    assert summary["priority_items"][0]["workflow"]["sla_bucket"] == "overdue"
    assert summary["priority_items"][-1]["workflow"]["sla_bucket"] == "unassigned"


def test_alarm_sla_summary_endpoint_returns_open_risk_counts(client):
    import main
    from backend.models.alarm import create_system_alarm
    from tests.conftest import wait_for

    created = main.alarm_service.create_alarm(
        create_system_alarm(
            AlarmType.OTHER,
            title="sla endpoint alarm",
            description="needs overdue tracking",
            source_id="sla-endpoint",
            source_name="service",
        ),
        cooldown=0,
    )
    assert created is True
    assert wait_for(lambda: len(main.db_service.get_alarms(limit=10)) >= 1)
    alarm = main.db_service.get_alarms(limit=1)[0]
    alarm.occurred_at = datetime.now() - timedelta(minutes=30)
    main.db_service.save_alarm(alarm)
    assert main.alarm_service.assign_alarm(alarm.id, assignee="shift-b", assigned_by="shift-a", due_minutes=5)

    response = client.get("/api/alarms/sla/summary", params={"due_soon_minutes": 5})

    assert response.status_code == 200
    body = response.json()
    assert body["open_total"] >= 1
    assert body["overdue_total"] >= 1
    assert body["overdue_items"][0]["workflow"]["is_overdue"] is True
    assert body["priority_total"] >= 1
    assert body["priority_items"][0]["workflow"]["sla_bucket"] in {"overdue", "due_soon", "unassigned"}


def test_add_note_template_persists_template_library(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    service = AlarmService(db)
    _seed_alarm(db)

    assert service.apply_note_template("alarm-1", template_key="power_reset", note="已执行断电重启") is True

    stored = db.get_alarm("alarm-1")
    workflow = stored.data.get("workflow", {})
    assert workflow["note_template_key"] == "power_reset"
    assert stored.handle_note == "已执行断电重启"
