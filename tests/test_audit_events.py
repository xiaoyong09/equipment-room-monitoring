from datetime import datetime, timedelta

from backend.models.alarm import Alarm, AlarmLevel, AlarmType
from backend.models.audit_event import AuditEvent
from backend.services.alarm_service import AlarmService
from backend.services.database import DatabaseService


def _seed_alarm(db: DatabaseService, alarm_id: str = "alarm-audit") -> Alarm:
    alarm = Alarm(
        id=alarm_id,
        alarm_type=AlarmType.OTHER,
        level=AlarmLevel.WARNING,
        title="audit alarm",
        source_type="system",
        source_id="system",
        source_name="system",
    )
    db.save_alarm(alarm)
    return alarm


def test_alarm_actions_persist_audit_events(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    service = AlarmService(db)
    _seed_alarm(db)

    assert service.assign_alarm("alarm-audit", assignee="shift-b", assigned_by="shift-a", due_minutes=15) is True
    assert service.mark_false_positive("alarm-audit", reviewer="qa-user", reason="glare", note="reviewed") is True

    events = db.list_audit_events(resource_type="alarm", resource_id="alarm-audit")
    actions = {event.action for event in events}

    assert "alarm.assign" in actions
    assert "alarm.mark_false_positive" in actions


def test_audit_events_endpoint_lists_recent_events(client):
    response = client.get("/api/system/audit-events", params={"resource_type": "alarm", "limit": 20})

    assert response.status_code == 200
    body = response.json()
    assert "items" in body
    assert "total" in body


def test_config_update_writes_operation_audit_event(client):
    response = client.put("/api/config", json={"debug": False})
    assert response.status_code == 200

    audit_response = client.get(
        "/api/system/audit-events",
        params={"resource_type": "system_config", "limit": 10},
    )

    assert audit_response.status_code == 200
    actions = {item["action"] for item in audit_response.json()["items"]}
    assert "system.config.update" in actions


def test_audit_events_endpoint_filters_by_actor_action_outcome_and_date(client):
    import main

    now = datetime.now()
    main.db_service.save_audit_event(
        AuditEvent(
            id="audit-filter-hit",
            actor="admin-a",
            action="system.config.update",
            resource_type="system_config",
            resource_id="global",
            outcome="success",
            created_at=now,
        )
    )
    main.db_service.save_audit_event(
        AuditEvent(
            id="audit-filter-miss",
            actor="admin-b",
            action="alarm.assign",
            resource_type="alarm",
            resource_id="alarm-1",
            outcome="failed",
            created_at=now,
        )
    )

    response = client.get(
        "/api/system/audit-events",
        params={
            "actor": "admin-a",
            "action": "system.config.update",
            "outcome": "success",
            "resource_type": "system_config",
            "date_from": (now - timedelta(minutes=1)).isoformat(),
            "date_to": (now + timedelta(minutes=1)).isoformat(),
            "limit": 20,
        },
    )

    assert response.status_code == 200
    body = response.json()
    ids = {item["id"] for item in body["items"]}
    assert "audit-filter-hit" in ids
    assert "audit-filter-miss" not in ids
    assert body["total"] >= 1
    assert body["filters"]["actor"] == "admin-a"


def test_audit_events_export_returns_csv_with_active_filters(client):
    import main

    main.db_service.save_audit_event(
        AuditEvent(
            id="audit-export-hit",
            actor="auditor",
            action="gateway.reload",
            resource_type="gateway_protocol",
            resource_id="plugins",
            outcome="success",
            detail={"count": 2},
        )
    )

    response = client.get(
        "/api/system/audit-events/export",
        params={"actor": "auditor", "action": "gateway.reload"},
    )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert "audit-export-hit" in response.text
    assert "gateway.reload" in response.text
    assert "count" in response.text
