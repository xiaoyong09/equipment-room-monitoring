from pathlib import Path

import main

from tests.conftest import wait_for


def test_camera_alarm_creation_persists_snapshot_and_exposes_alarm_image(client, monkeypatch):
    created = client.post(
        "/api/cameras",
        json={
            "name": "snapshot-alarm-camera",
            "ip": "192.0.2.81",
            "room": "A01",
            "location": "rack-1",
            "rtsp_url": "rtsp://192.0.2.81/live",
        },
    )
    assert created.status_code == 200
    camera_id = created.json()["id"]

    monkeypatch.setattr(
        main.camera_service,
        "capture_snapshot",
        lambda requested_camera_id: "ZmFrZS1hbGFybS1pbWFnZQ==" if requested_camera_id == camera_id else None,
    )

    main.camera_service._alert_callback(camera_id, [{"label": "fire", "confidence": 0.98}])

    assert wait_for(lambda: len(main.db_service.get_alarms(limit=10)) >= 1)
    alarm = main.db_service.get_alarms(limit=1)[0]

    assert wait_for(
        lambda: (
            main.db_service.get_alarm(alarm.id).image_url == f"/api/alarms/{alarm.id}/image"
            and main.db_service.get_alarm(alarm.id).data.get("snapshot_status") == "captured"
        )
    )

    persisted = main.db_service.get_alarm(alarm.id)
    snapshot_path = Path(persisted.data["snapshot_path"])
    assert snapshot_path.exists()

    image_response = client.get(f"/api/alarms/{alarm.id}/image")
    assert image_response.status_code == 200
    assert image_response.content == b"fake-alarm-image"

