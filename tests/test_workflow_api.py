from pathlib import Path

import main
from backend.models.alarm import AlarmType, create_system_alarm


def test_alarm_assignment_endpoint_persists_workflow(client):
    created = main.alarm_service.create_alarm(
        create_system_alarm(
            AlarmType.OTHER,
            title="workflow alarm",
            description="needs assignment",
            source_id="service",
            source_name="service",
        ),
        cooldown=0,
    )
    assert created is True

    from tests.conftest import wait_for

    assert wait_for(lambda: len(main.db_service.get_alarms(limit=10)) >= 1)
    alarm = main.db_service.get_alarms(limit=1)[0]

    response = client.post(f"/api/alarms/{alarm.id}/assign", json={
        "assignee": "shift-b",
        "assigned_by": "shift-a",
        "due_minutes": 15
    })

    assert response.status_code == 200
    refreshed = main.db_service.get_alarm(alarm.id)
    assert refreshed.data["workflow"]["assigned_to"] == "shift-b"


def test_diagnostics_export_endpoint_creates_archive(client):
    response = client.post("/api/system/diagnostics/export")
    assert response.status_code == 200
    archive_path = Path(response.json()["archive_path"])
    assert archive_path.exists()


def test_bulk_import_endpoints_accept_payloads(client):
    camera_response = client.post("/api/cameras/bulk/upsert", json={
        "items": [
            {"name": "cam-a", "ip": "192.0.2.10", "camera_type": "hikvision"},
            {"name": "cam-b", "ip": "192.0.2.11", "camera_type": "dahua"}
        ]
    })
    sensor_response = client.post("/api/sensors/bulk/upsert", json={
        "items": [
            {"name": "temp-a", "sensor_type": "temperature", "device_serial": "TEMP-01"},
            {"name": "temp-b", "sensor_type": "humidity", "device_serial": "TEMP-02"}
        ]
    })

    assert camera_response.status_code == 200
    assert camera_response.json()["created"] == 2
    assert sensor_response.status_code == 200
    assert sensor_response.json()["created"] == 2
