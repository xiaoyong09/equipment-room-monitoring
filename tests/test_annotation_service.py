import importlib
from pathlib import Path

from backend.services.database import DatabaseService


def test_annotation_service_creates_project_queues_item_and_saves_review(tmp_path):
    annotation_service_module = importlib.import_module("backend.services.annotation_service")

    db = DatabaseService(str(tmp_path / "monitor.db"))
    assets_root = tmp_path / "annotation-assets"
    service = annotation_service_module.AnnotationService(db, assets_root=assets_root)

    project = service.create_project(
        name="Smoke Review",
        description="review smoke and fire detections",
        labels=["fire", "smoke", "water_leak", "intrusion"],
    )

    item = service.enqueue_item(
        project_id=project.id,
        camera_id="cam-1",
        filename="cam-1-sample.jpg",
        image_bytes=b"fake-image",
        source_type="camera_snapshot",
    )

    queued = service.list_items(project_id=project.id, status="queued")

    assert project.name == "Smoke Review"
    assert item.project_id == project.id
    assert item.status == "queued"
    assert Path(item.image_path).exists()
    assert len(queued) == 1
    assert queued[0].id == item.id

    reviewed = service.save_review(
        item_id=item.id,
        reviewer="alice",
        status="reviewed",
        boxes=[
            {
                "label": "smoke",
                "x": 12,
                "y": 24,
                "width": 100,
                "height": 60,
            }
        ],
    )

    assert reviewed.status == "reviewed"
    assert reviewed.reviewer == "alice"
    assert len(reviewed.boxes) == 1
    assert reviewed.boxes[0].label == "smoke"


def test_annotation_service_queues_reviewed_alarm_snapshot_once(tmp_path):
    annotation_service_module = importlib.import_module("backend.services.annotation_service")
    db = DatabaseService(str(tmp_path / "monitor.db"))
    service = annotation_service_module.AnnotationService(db, assets_root=tmp_path / "annotation-assets")
    snapshot_path = tmp_path / "alarm.jpg"
    snapshot_path.write_bytes(b"alarm-image")

    first, created = service.enqueue_alarm_review_snapshot(
        alarm_id="alarm-1",
        camera_id="camera-1",
        snapshot_path=snapshot_path,
    )
    second, repeated = service.enqueue_alarm_review_snapshot(
        alarm_id="alarm-1",
        camera_id="camera-1",
        snapshot_path=snapshot_path,
    )

    assert created is True
    assert repeated is False
    assert first is not None
    assert second is not None
    assert second.id == first.id
    assert first.source_type == "alarm_review_candidate"
    assert first.status == "queued"
    assert len(service.list_projects()) == 1
