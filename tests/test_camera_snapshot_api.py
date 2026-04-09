def test_camera_snapshot_endpoint_returns_unavailable_payload_for_existing_camera(client):
    created = client.post(
        "/api/cameras",
        json={
            "name": "watchboard-camera",
            "ip": "192.0.2.70",
            "rtsp_url": "rtsp://192.0.2.70/live",
        },
    )
    assert created.status_code == 200

    camera_id = created.json()["id"]
    response = client.get(f"/api/cameras/{camera_id}/snapshot")

    assert response.status_code == 200
    payload = response.json()
    assert payload["available"] is False
    assert payload["image"] is None
    assert payload["reason"] == "camera_not_analyzing"
    assert payload["status"] == "offline"


def test_camera_snapshot_endpoint_returns_image_payload_when_snapshot_exists(client, monkeypatch):
    created = client.post(
        "/api/cameras",
        json={
            "name": "snapshot-camera",
            "ip": "192.0.2.71",
            "rtsp_url": "rtsp://192.0.2.71/live",
        },
    )
    assert created.status_code == 200

    camera_id = created.json()["id"]
    monkeypatch.setattr(
        "main.camera_service.capture_snapshot",
        lambda requested_camera_id: "ZmFrZS1pbWFnZQ==" if requested_camera_id == camera_id else None,
    )

    response = client.get(f"/api/cameras/{camera_id}/snapshot")

    assert response.status_code == 200
    payload = response.json()
    assert payload["available"] is True
    assert payload["image"] == "ZmFrZS1pbWFnZQ=="
    assert payload["reason"] is None
    assert payload["status"] == "offline"
