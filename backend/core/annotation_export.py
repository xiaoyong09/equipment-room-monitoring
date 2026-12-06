"""Export reviewed annotation items into a YOLO-style dataset."""

from __future__ import annotations

import json
import shutil
from collections import defaultdict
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


def _source_group(item) -> str:
    """Keep related frames out of both train and validation splits."""
    alarm_id = str(getattr(item, "alarm_id", "") or "").strip()
    if alarm_id:
        return f"alarm:{alarm_id}"
    camera_id = str(getattr(item, "camera_id", "") or "").strip()
    if camera_id:
        captured_day = getattr(item, "created_at", None)
        day = captured_day.strftime("%Y-%m-%d") if captured_day else "unknown-day"
        return f"camera-day:{camera_id}:{day}"
    return f"item:{getattr(item, 'id', '')}"


def _assign_splits(items: List[object]) -> Dict[str, str]:
    groups = defaultdict(list)
    for item in items:
        groups[_source_group(item)].append(item)
    if len(groups) < 2:
        raise ValueError(
            "At least two independent camera-day or alarm source groups are required "
            "to export a training dataset without validation leakage."
        )

    ordered_groups = sorted(groups, key=lambda key: (len(groups[key]), key))
    validation_group_count = max(1, round(len(ordered_groups) * 0.2))
    validation_groups = set(ordered_groups[-validation_group_count:])
    assignments = {}
    for group, members in groups.items():
        split = "val" if group in validation_groups else "train"
        for item in members:
            assignments[item.id] = split
    return assignments


def export_annotation_dataset(annotation_service, project_id: str, output_root: str | Path) -> Dict:
    project = annotation_service.get_project(project_id)
    if not project:
        raise ValueError("annotation project not found")

    labels = [label for label in DEFAULT_CAMERA_DETECT_TYPES if label in (project.labels or [])]
    if not labels:
        labels = list(DEFAULT_CAMERA_DETECT_TYPES)

    timestamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%SZ")
    dataset_root = Path(output_root).resolve() / f"{_slugify(project.name)}-{timestamp}"
    exported_items = []
    negative_items = 0
    reviewed_items = list(annotation_service.list_items(project_id=project_id, status="reviewed"))
    if not reviewed_items:
        raise ValueError("No reviewed annotation items are available for export.")
    assignments = _assign_splits(reviewed_items)
    for split in ("train", "val"):
        (dataset_root / "images" / split).mkdir(parents=True, exist_ok=False)
        (dataset_root / "labels" / split).mkdir(parents=True, exist_ok=False)

    for item in reviewed_items:
        image_width, image_height = _resolve_image_size(item)
        source_path = Path(item.image_path)
        split = assignments[item.id]
        target_image = dataset_root / "images" / split / (item.filename or source_path.name)
        shutil.copy2(source_path, target_image)

        label_lines = [
            _to_yolo_line(box, labels, image_width, image_height)
            for box in item.boxes
            if box.label in labels
        ]
        label_path = dataset_root / "labels" / split / f"{target_image.stem}.txt"
        if label_lines:
            label_path.write_text("\n".join(label_lines) + "\n", encoding="utf-8")
        else:
            label_path.write_text("", encoding="utf-8")
            negative_items += 1
        exported_items.append(
            {
                "item_id": item.id,
                "image": target_image.name,
                "label": label_path.name,
                "box_count": len(label_lines),
                "is_negative": len(label_lines) == 0,
                "split": split,
                "source_group": _source_group(item),
            }
        )

    data_yaml = dataset_root / "data.yaml"
    data_yaml.write_text(
        "\n".join(
            [
                f"path: {dataset_root.as_posix()}",
                "train: images/train",
                "val: images/val",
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
        "negative_count": negative_items,
        "split_counts": {
            "train": sum(1 for item in exported_items if item["split"] == "train"),
            "val": sum(1 for item in exported_items if item["split"] == "val"),
        },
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
        "negative_count": negative_items,
        "labels": labels,
        "split_counts": manifest["split_counts"],
    }
