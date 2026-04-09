"""Export reviewed annotation items into a YOLO-style dataset."""

from __future__ import annotations

import json
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Dict, List

import cv2

from ..models.camera import DEFAULT_CAMERA_DETECT_TYPES


def _slugify(value: str) -> str:
    cleaned = "".join(ch if ch.isalnum() or ch in ("-", "_") else "-" for ch in str(value or "").strip().lower())
    cleaned = "-".join(part for part in cleaned.split("-") if part)
    return cleaned or "annotation-project"


def _resolve_image_size(item) -> tuple[int, int]:
    width = int(item.image_width or 0)
    height = int(item.image_height or 0)
    if width > 0 and height > 0:
        return width, height

    image = cv2.imread(str(item.image_path))
    if image is None:
        raise ValueError(f"Unable to read annotation image: {item.image_path}")
    height, width = image.shape[:2]
    return width, height


def _to_yolo_line(box, labels: List[str], image_width: int, image_height: int) -> str:
    class_id = labels.index(box.label)
    x_center = (float(box.x) + float(box.width) / 2.0) / float(image_width)
    y_center = (float(box.y) + float(box.height) / 2.0) / float(image_height)
    width = float(box.width) / float(image_width)
    height = float(box.height) / float(image_height)
    return f"{class_id} {x_center:.6f} {y_center:.6f} {width:.6f} {height:.6f}"


def export_annotation_dataset(annotation_service, project_id: str, output_root: str | Path) -> Dict:
    project = annotation_service.get_project(project_id)
    if not project:
        raise ValueError("annotation project not found")

    labels = [label for label in DEFAULT_CAMERA_DETECT_TYPES if label in (project.labels or [])]
    if not labels:
        labels = list(DEFAULT_CAMERA_DETECT_TYPES)

    timestamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%SZ")
    dataset_root = Path(output_root).resolve() / f"{_slugify(project.name)}-{timestamp}"
    images_train = dataset_root / "images" / "train"
    labels_train = dataset_root / "labels" / "train"
    images_train.mkdir(parents=True, exist_ok=False)
    labels_train.mkdir(parents=True, exist_ok=False)

    exported_items = []
    reviewed_items = [
        item for item in annotation_service.list_items(project_id=project_id, status="reviewed")
        if item.boxes
    ]

    for item in reviewed_items:
        image_width, image_height = _resolve_image_size(item)
        source_path = Path(item.image_path)
        target_image = images_train / (item.filename or source_path.name)
        shutil.copy2(source_path, target_image)

        label_lines = [
            _to_yolo_line(box, labels, image_width, image_height)
            for box in item.boxes
            if box.label in labels
        ]
        if not label_lines:
            target_image.unlink(missing_ok=True)
            continue

        label_path = labels_train / f"{target_image.stem}.txt"
        label_path.write_text("\n".join(label_lines) + "\n", encoding="utf-8")
        exported_items.append(
            {
                "item_id": item.id,
                "image": target_image.name,
                "label": label_path.name,
                "box_count": len(label_lines),
            }
        )

    data_yaml = dataset_root / "data.yaml"
    data_yaml.write_text(
        "\n".join(
            [
                f"path: {dataset_root.as_posix()}",
                "train: images/train",
                "val: images/train",
                f"names: {json.dumps(labels, ensure_ascii=False)}",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    manifest = {
        "project_id": project.id,
        "project_name": project.name,
        "created_at": datetime.now(UTC).isoformat(),
        "labels": labels,
        "exported_count": len(exported_items),
        "dataset_root": str(dataset_root),
        "data_yaml": str(data_yaml),
        "items": exported_items,
    }
    (dataset_root / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return {
        "project_id": project.id,
        "dataset_root": str(dataset_root),
        "data_yaml": str(data_yaml),
        "exported_count": len(exported_items),
        "labels": labels,
    }
