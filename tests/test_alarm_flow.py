import main

from tests.conftest import wait_for


def test_sensor_threshold_report_creates_alarm_and_broadcasts_event(client, monkeypatch):
    events = []

    async def capture(message):
        events.append(message)

    monkeypatch.setattr(main.manager, "broadcast", capture)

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

    create_response = client.post("/api/sensors", json=sensor_payload)
    assert create_response.status_code == 200
    sensor_id = create_response.json()["id"]

    for _ in range(3):
        report_response = client.post(f"/api/sensors/{sensor_id}/report", json={"value": 36})
        assert report_response.status_code == 200
    body = report_response.json()
    assert body["alarm"] is not None
    assert body["alarm"]["alarm_type"] == "temp_high"

    alarms = []

    def pending_alarm_created():
        nonlocal alarms
        alarms_response = client.get("/api/alarms/pending")
        assert alarms_response.status_code == 200
        alarms = alarms_response.json()
        return len(alarms) == 1

    assert wait_for(pending_alarm_created)
    assert alarms[0]["alarm_type"] == "temp_high"

    assert wait_for(lambda: len(events) == 1)
    assert events[0]["type"] == "alarm_created"
    assert events[0]["alarm"]["source_id"] == sensor_id


def test_camera_roi_update_broadcasts_websocket_event(client, monkeypatch):
    events = []

    async def capture(message):
        events.append(message)

    monkeypatch.setattr(main.manager, "broadcast", capture)

    main.camera_service._roi_update_callback(
        "cam-roi",
        [
            {
                "roi_id": "meter-1",
                "roi_name": "Line Meter",
                "roi_type": "meter",
                "current_value": 88.4,
                "threshold": {
                    "min": 10.0,
                    "max": 80.0,
                },
                "severity": "error",
                "is_abnormal": True,
            }
        ],
    )

    assert wait_for(lambda: len(events) == 1)
    assert events[0]["type"] == "camera_roi_update"
    assert events[0]["camera_id"] == "cam-roi"
    assert events[0]["items"][0]["roi_id"] == "meter-1"
    assert events[0]["items"][0]["severity"] == "error"
