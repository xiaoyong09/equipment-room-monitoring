import json
from pathlib import Path

import cv2
import numpy as np

from backend.services.annotation_service import AnnotationService
from backend.services.database import DatabaseService


def _encode_test_image(width: int = 200, height: int = 100) -> bytes:
    frame = np.zeros((height, width, 3), dtype=np.uint8)
    frame[:, :] = (30, 120, 220)
    ok, buffer = cv2.imencode(".jpg", frame)
    assert ok is True
    return buffer.tobytes()


def test_export_annotation_dataset_includes_reviewed_positive_and_negative_items_and_writes_data_yaml(tmp_path):
    from backend.core.annotation_export import export_annotation_dataset

    db = DatabaseService(str(tmp_path / "monitor.db"))
    service = AnnotationService(db, assets_root=tmp_path / "annotation-assets")
    project = service.create_project(
        name="Fire Smoke Export",
        description="dataset export",
        labels=["smoke", "fire", "water", "intrusion"],
    )

    reviewed = service.enqueue_item(
        project_id=project.id,
        camera_id="cam-reviewed",
        filename="reviewed.jpg",
        image_bytes=_encode_test_image(),
        image_width=200,
        image_height=100,
        source_type="camera_snapshot",
    )
    service.save_review(
        item_id=reviewed.id,
        reviewer="operator-a",
        status="reviewed",
        boxes=[
            {
                "label": "smoke",
                "x": 20,
                "y": 10,
                "width": 60,
                "height": 40,
            }
        ],
    )

    queued = service.enqueue_item(
        project_id=project.id,
        camera_id="cam-queued",
        filename="queued.jpg",
        image_bytes=_encode_test_image(),
        image_width=200,
        image_height=100,
        source_type="camera_snapshot",
    )
    negative = service.enqueue_item(
        project_id=project.id,
        camera_id="cam-negative",
        filename="negative.jpg",
        image_bytes=_encode_test_image(),
        image_width=200,
        image_height=100,
        source_type="camera_snapshot",
    )
    service.save_review(
        item_id=negative.id,
        reviewer="operator-b",
        status="reviewed",
        boxes=[],
    )

    export = export_annotation_dataset(
        annotation_service=service,
        project_id=project.id,
        output_root=tmp_path / "exports",
    )

    dataset_root = Path(export["dataset_root"])
    data_yaml = dataset_root / "data.yaml"
    images_train = dataset_root / "images" / "train"
    images_val = dataset_root / "images" / "val"
    labels_train = dataset_root / "labels" / "train"
    labels_val = dataset_root / "labels" / "val"
    manifest = json.loads((dataset_root / "manifest.json").read_text(encoding="utf-8"))

    assert export["exported_count"] == 2
    assert export["negative_count"] == 1
    assert data_yaml.exists()
    assert any((images_train / name).exists() or (images_val / name).exists() for name in ("reviewed.jpg", "negative.jpg"))
    assert any((labels_train / name).exists() or (labels_val / name).exists() for name in ("reviewed.txt", "negative.txt"))
    assert not (images_train / "queued.jpg").exists()
    assert not (images_val / "queued.jpg").exists()
    assert "fire" in data_yaml.read_text(encoding="utf-8")
    assert "smoke" in data_yaml.read_text(encoding="utf-8")
    assert "water_leak" in data_yaml.read_text(encoding="utf-8")
    assert "val: images/val" in data_yaml.read_text(encoding="utf-8")
    assert export["split_counts"] == {"train": 1, "val": 1}
    assert manifest["labels"] == ["fire", "smoke", "water_leak", "intrusion"]
    reviewed_entry = next(item for item in manifest["items"] if item["item_id"] == reviewed.id)
    negative_entry = next(item for item in manifest["items"] if item["item_id"] == negative.id)
    assert reviewed_entry["is_negative"] is False
    assert manifest["negative_count"] == 1
    assert negative_entry["is_negative"] is True
    assert reviewed_entry["split"] != negative_entry["split"]
    negative_label = dataset_root / "labels" / negative_entry["split"] / negative_entry["label"]
    assert negative_label.read_text(encoding="utf-8") == ""
    assert queued.id not in {item["item_id"] for item in manifest["items"]}
