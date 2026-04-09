import base64

import main


def test_annotation_api_creates_project_queues_camera_sample_and_saves_review(client, monkeypatch):
    project = client.post(
        "/api/annotations/projects",
        json={
            "name": "Water Leakage",
            "description": "review leak samples",
            "labels": ["fire", "smoke", "water_leak", "intrusion"],
        },
    )

    assert project.status_code == 200
    project_body = project.json()

    camera = client.post(
        "/api/cameras",
        json={
            "name": "annotation-camera",
            "ip": "192.0.2.40",
            "camera_type": "hikvision",
        },
    )
    assert camera.status_code == 200
    camera_id = camera.json()["id"]

    monkeypatch.setattr(
        main.camera_service,
        "capture_snapshot",
        lambda requested_camera_id: base64.b64encode(f"snapshot:{requested_camera_id}".encode("utf-8")).decode("ascii"),
    )

    sample = client.post(
        f"/api/cameras/{camera_id}/annotation-sample",
        json={
            "project_id": project_body["id"],
            "filename": "water-sample.jpg",
        },
    )

    assert sample.status_code == 200
    sample_body = sample.json()
    assert sample_body["project_id"] == project_body["id"]
    assert sample_body["status"] == "queued"

    queued_items = client.get(
        "/api/annotations/items",
        params={
            "project_id": project_body["id"],
            "status": "queued",
        },
    )
    assert queued_items.status_code == 200
    queued_body = queued_items.json()
    assert len(queued_body["items"]) == 1
    assert queued_body["items"][0]["id"] == sample_body["id"]

    reviewed = client.post(
        f"/api/annotations/items/{sample_body['id']}/review",
        json={
            "reviewer": "operator-a",
            "status": "reviewed",
            "boxes": [
                {
                    "label": "water_leak",
                    "x": 10,
                    "y": 20,
                    "width": 120,
                    "height": 80,
                }
            ],
        },
    )
    assert reviewed.status_code == 200
    reviewed_body = reviewed.json()
    assert reviewed_body["status"] == "reviewed"
    assert reviewed_body["reviewer"] == "operator-a"
    assert reviewed_body["boxes"][0]["label"] == "water_leak"
