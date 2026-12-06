from __future__ import annotations

import argparse
import json
import random
import shutil
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


TARGET_LABELS = ["fire", "smoke"]
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Build a smoke-augmented YOLO dataset by adding smoke-only samples to the primary train split."
    )
    parser.add_argument("--primary", required=True, help="Primary YOLO dataset root or data.yaml path.")
    parser.add_argument("--smoke-source", required=True, help="Smoke-source YOLO dataset root or data.yaml path.")
    parser.add_argument("--output", required=True, help="Output dataset root.")
    parser.add_argument("--max-smoke-train", type=int, default=200, help="Maximum smoke-source train images to add.")
    parser.add_argument("--seed", type=int, default=42, help="Random seed.")
    return parser


def _load_yaml(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def _resolve_dataset_root(dataset_arg: str) -> Path:
    input_path = Path(dataset_arg).resolve()
    root = input_path.parent if input_path.is_file() else input_path
    data_yaml = root / "data.yaml"
    if not data_yaml.exists():
        raise FileNotFoundError(f"data.yaml not found: {data_yaml}")
    payload = _load_yaml(data_yaml)
    labels = payload.get("names") or []
    if isinstance(labels, dict):
        labels = [labels[key] for key in sorted(labels.keys())]
    labels = [str(item) for item in labels]
    if labels != TARGET_LABELS:
        raise ValueError(f"dataset labels must be exactly {TARGET_LABELS}, got {labels}")
    return root


def _iter_images(image_dir: Path) -> list[Path]:
    files: list[Path] = []
    for pattern in ("*.jpg", "*.jpeg", "*.png", "*.bmp", "*.webp"):
        files.extend(image_dir.glob(pattern))
    return sorted(path for path in files if path.suffix.lower() in IMAGE_SUFFIXES)


def _read_label_lines(label_path: Path) -> list[str]:
    if not label_path.exists():
        return []
    return [line.strip() for line in label_path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _collect_split_items(dataset_root: Path, split: str) -> list[dict]:
    images_dir = dataset_root / "images" / split
    labels_dir = dataset_root / "labels" / split
    items: list[dict] = []
    for image_path in _iter_images(images_dir):
        label_path = labels_dir / f"{image_path.stem}.txt"
        label_lines = _read_label_lines(label_path)
        items.append(
            {
                "image_path": image_path,
                "label_path": label_path,
                "label_lines": label_lines,
            }
        )
    return items


def _copy_items(items: list[dict], output_root: Path, split: str, prefix: str, start_index: int = 0) -> None:
    images_dir = output_root / "images" / split
    labels_dir = output_root / "labels" / split
    images_dir.mkdir(parents=True, exist_ok=True)
    labels_dir.mkdir(parents=True, exist_ok=True)
    for offset, item in enumerate(items, start=1):
        index = start_index + offset
        stem = f"{prefix}-{split}-{index:06d}"
        image_target = images_dir / f"{stem}{item['image_path'].suffix.lower()}"
        label_target = labels_dir / f"{stem}.txt"
        shutil.copy2(item["image_path"], image_target)
        label_target.write_text(
            ("\n".join(item["label_lines"]) + "\n") if item["label_lines"] else "",
            encoding="utf-8",
        )


def _count_boxes(items: list[dict]) -> dict[str, int]:
    counts: Counter[str] = Counter()
    for item in items:
        for line in item["label_lines"]:
            class_id = int(line.split()[0])
            counts[TARGET_LABELS[class_id]] += 1
    return dict(counts)


def _write_data_yaml(output_root: Path) -> Path:
    data_yaml = output_root / "data.yaml"
    data_yaml.write_text(
        "\n".join(
            [
                f"path: {output_root.resolve().as_posix()}",
                "train: images/train",
                "val: images/val",
                "test: images/test",
                f"names: {json.dumps(TARGET_LABELS, ensure_ascii=False)}",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    return data_yaml


def build_dataset(primary_root: Path, smoke_root: Path, output_root: Path, max_smoke_train: int, seed: int) -> dict:
    if output_root.exists():
        raise FileExistsError(f"output dataset already exists: {output_root}")

    rng = random.Random(seed)
    primary_train = _collect_split_items(primary_root, "train")
    primary_val = _collect_split_items(primary_root, "val")
    primary_test = _collect_split_items(primary_root, "test")
    smoke_train = _collect_split_items(smoke_root, "train")
    rng.shuffle(smoke_train)
    smoke_train = smoke_train[:max_smoke_train]

    output_root.mkdir(parents=True, exist_ok=False)
    _copy_items(primary_train, output_root, "train", "primary", start_index=0)
    _copy_items(smoke_train, output_root, "train", "smoke-aug", start_index=len(primary_train))
    _copy_items(primary_val, output_root, "val", "primary", start_index=0)
    _copy_items(primary_test, output_root, "test", "primary", start_index=0)
    data_yaml = _write_data_yaml(output_root)

    train_items = primary_train + smoke_train
    manifest = {
        "schema_version": "1.0",
        "dataset_name": output_root.name,
        "created_at": datetime.now(UTC).isoformat(),
        "labels": TARGET_LABELS,
        "dataset_root": str(output_root.resolve()),
        "data_yaml": str(data_yaml.resolve()),
        "source_datasets": {
            "primary": str(primary_root.resolve()),
            "smoke_source": str(smoke_root.resolve()),
        },
        "strategy": {
            "augment_train_only": True,
            "max_smoke_train": max_smoke_train,
            "seed": seed,
        },
        "splits": {
            "train": {
                "primary_images": len(primary_train),
                "smoke_augmented_images": len(smoke_train),
                "total_images": len(train_items),
                "box_counts": _count_boxes(train_items),
            },
            "val": {
                "primary_images": len(primary_val),
                "total_images": len(primary_val),
                "box_counts": _count_boxes(primary_val),
            },
            "test": {
                "primary_images": len(primary_test),
                "total_images": len(primary_test),
                "box_counts": _count_boxes(primary_test),
            },
        },
    }
    (output_root / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def main() -> int:
    args = build_parser().parse_args()
    result = build_dataset(
        primary_root=_resolve_dataset_root(args.primary),
        smoke_root=_resolve_dataset_root(args.smoke_source),
        output_root=Path(args.output).resolve(),
        max_smoke_train=args.max_smoke_train,
        seed=args.seed,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
