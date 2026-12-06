from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


CANONICAL_LABELS = ["fire", "smoke"]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Validate an exported fire/smoke annotation dataset before training.")
    parser.add_argument("--dataset", required=True, help="Path to exported dataset root or data.yaml")
    parser.add_argument("--min-images", type=int, default=50, help="Minimum exported image count")
    parser.add_argument("--min-fire-boxes", type=int, default=10, help="Minimum fire box count")
    parser.add_argument("--min-smoke-boxes", type=int, default=10, help="Minimum smoke box count")
    return parser


def _resolve_dataset_root(dataset_arg: str) -> tuple[Path, Path]:
    input_path = Path(dataset_arg).resolve()
    if input_path.is_dir():
        dataset_root = input_path
        data_yaml = dataset_root / "data.yaml"
    else:
        data_yaml = input_path
        dataset_root = data_yaml.parent
    if not data_yaml.exists():
        raise FileNotFoundError(f"data.yaml not found: {data_yaml}")
    return dataset_root, data_yaml


def _load_yaml(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def _iter_label_files(labels_dir: Path) -> list[Path]:
    if not labels_dir.exists():
        return []
    return sorted(labels_dir.glob("*.txt"))


def _count_boxes(label_files: list[Path], labels: list[str]) -> tuple[Counter, list[str]]:
    counts: Counter = Counter()
    errors: list[str] = []
    for label_file in label_files:
        for line_no, raw_line in enumerate(label_file.read_text(encoding="utf-8").splitlines(), start=1):
            line = raw_line.strip()
            if not line:
                continue
            parts = line.split()
            if len(parts) != 5:
                errors.append(f"{label_file.name}:{line_no} format invalid")
                continue
            try:
                class_id = int(parts[0])
            except ValueError:
                errors.append(f"{label_file.name}:{line_no} class id invalid")
                continue
            if class_id < 0 or class_id >= len(labels):
                errors.append(f"{label_file.name}:{line_no} class id out of range")
                continue
            counts[labels[class_id]] += 1
    return counts, errors


def main() -> int:
    args = build_parser().parse_args()
    dataset_root, data_yaml = _resolve_dataset_root(args.dataset)
    payload = _load_yaml(data_yaml)
    labels = payload.get("names") or []
    if isinstance(labels, dict):
        labels = [labels[key] for key in sorted(labels.keys())]
    labels = [str(item) for item in labels]

    images_train = dataset_root / "images" / "train"
    labels_train = dataset_root / "labels" / "train"
    images_val = dataset_root / "images" / "val"
    manifest_path = dataset_root / "manifest.json"

    image_files = []
    for pattern in ("*.jpg", "*.jpeg", "*.png", "*.bmp", "*.webp"):
        image_files.extend(images_train.glob(pattern))
    image_files = sorted({path.resolve() for path in image_files})
    label_files = _iter_label_files(labels_train)
    box_counts, parse_errors = _count_boxes(label_files, labels)

    warnings: list[str] = []
    failures: list[str] = []

    if labels != CANONICAL_LABELS:
        failures.append(f"labels must be exactly {CANONICAL_LABELS}, got {labels}")
    if len(image_files) < args.min_images:
        warnings.append(f"exported images too few: {len(image_files)} < {args.min_images}")
    if not images_train.exists():
        failures.append("images/train missing")
    if not labels_train.exists():
        failures.append("labels/train missing")
    if not images_val.exists():
        warnings.append("images/val missing; current export likely reuses train as val, split validation set before formal training")
    if len(label_files) != len(image_files):
        warnings.append(f"image/label count mismatch: images={len(image_files)} labels={len(label_files)}")
    if box_counts.get("fire", 0) < args.min_fire_boxes:
        warnings.append(f"fire boxes too few: {box_counts.get('fire', 0)} < {args.min_fire_boxes}")
    if box_counts.get("smoke", 0) < args.min_smoke_boxes:
        warnings.append(f"smoke boxes too few: {box_counts.get('smoke', 0)} < {args.min_smoke_boxes}")
    if parse_errors:
        failures.extend(parse_errors[:20])
        if len(parse_errors) > 20:
            failures.append(f"... and {len(parse_errors) - 20} more parse errors")
    if not manifest_path.exists():
        warnings.append("manifest.json missing")

    result = {
        "dataset_root": str(dataset_root),
        "data_yaml": str(data_yaml),
        "labels": labels,
        "image_count": len(image_files),
        "label_count": len(label_files),
        "box_counts": dict(box_counts),
        "warnings": warnings,
        "failures": failures,
        "ready_for_training": not failures,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
