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
        description="Build a hybrid fire/smoke YOLO dataset from a primary dataset plus a controlled supplemental dataset."
    )
    parser.add_argument("--primary", required=True, help="Primary YOLO dataset root or data.yaml path.")
    parser.add_argument("--supplemental", required=True, help="Supplemental YOLO dataset root or data.yaml path.")
    parser.add_argument("--output", required=True, help="Output hybrid dataset root.")
    parser.add_argument(
        "--max-supplemental-positives",
        type=int,
        default=0,
        help="Maximum supplemental positive train images to include. 0 means include all.",
    )
    parser.add_argument(
        "--negative-ratio",
        type=float,
        default=2.0,
        help="Maximum number of supplemental negative train images per selected supplemental positive image.",
    )
    parser.add_argument(
        "--max-supplemental-negatives",
        type=int,
        default=0,
        help="Hard cap for supplemental negative train images. 0 means ratio-only cap.",
    )
    parser.add_argument("--seed", type=int, default=42, help="Random seed for supplemental sampling.")
    return parser


def _load_yaml(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def _extract_labels(data_yaml: Path) -> list[str]:
    payload = _load_yaml(data_yaml)
    labels = payload.get("names") or []
    if isinstance(labels, dict):
        labels = [labels[key] for key in sorted(labels.keys())]
    return [str(item) for item in labels]


def _resolve_dataset_root(dataset_arg: str) -> Path:
    input_path = Path(dataset_arg).resolve()
    dataset_root = input_path.parent if input_path.is_file() else input_path
    data_yaml = dataset_root / "data.yaml"
    if not data_yaml.exists():
        raise FileNotFoundError(f"data.yaml not found: {data_yaml}")
    labels = _extract_labels(data_yaml)
    if labels != TARGET_LABELS:
        raise ValueError(f"dataset labels must be exactly {TARGET_LABELS}, got {labels} from {data_yaml}")
    return dataset_root


def _iter_image_files(image_dir: Path) -> list[Path]:
    files: list[Path] = []
    for pattern in ("*.jpg", "*.jpeg", "*.png", "*.bmp", "*.webp"):
        files.extend(image_dir.glob(pattern))
    return sorted(path for path in files if path.suffix.lower() in IMAGE_SUFFIXES)


def _read_label_lines(path: Path) -> list[str]:
    if not path.exists():
        return []
    return [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _collect_split_items(dataset_root: Path, split: str) -> list[dict]:
    image_dir = dataset_root / "images" / split
    label_dir = dataset_root / "labels" / split
    if not image_dir.exists() or not label_dir.exists():
        raise FileNotFoundError(f"split directories missing under {dataset_root}: {split}")
    items: list[dict] = []
    for image_path in _iter_image_files(image_dir):
        label_path = label_dir / f"{image_path.stem}.txt"
        label_lines = _read_label_lines(label_path)
        items.append(
            {
                "image_path": image_path,
                "label_path": label_path,
                "label_lines": label_lines,
                "is_negative": len(label_lines) == 0,
            }
        )
    return items


def _count_boxes(items: list[dict]) -> dict[str, int]:
    counts: Counter[str] = Counter()
    for item in items:
        for line in item["label_lines"]:
            class_id = int(line.split()[0])
            counts[TARGET_LABELS[class_id]] += 1
    return dict(counts)


def _copy_items(
    items: list[dict],
    output_root: Path,
    split: str,
    source_tag: str,
    start_index: int = 0,
) -> list[dict]:
    copied: list[dict] = []
    images_dir = output_root / "images" / split
    labels_dir = output_root / "labels" / split
    images_dir.mkdir(parents=True, exist_ok=True)
    labels_dir.mkdir(parents=True, exist_ok=True)

    for offset, item in enumerate(items, start=1):
        index = start_index + offset
        stem = f"{source_tag}-{split}-{index:06d}"
        image_target = images_dir / f"{stem}{item['image_path'].suffix.lower()}"
        label_target = labels_dir / f"{stem}.txt"
        shutil.copy2(item["image_path"], image_target)
        label_target.write_text(
            ("\n".join(item["label_lines"]) + "\n") if item["label_lines"] else "",
            encoding="utf-8",
        )
        copied.append(
            {
                "source_image": str(item["image_path"]),
                "source_label": str(item["label_path"]),
                "image": image_target.name,
                "label": label_target.name,
                "is_negative": item["is_negative"],
                "box_count": len(item["label_lines"]),
            }
        )
    return copied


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


def build_hybrid_dataset(
    primary_root: Path,
    supplemental_root: Path,
    output_root: Path,
    max_supplemental_positives: int,
    negative_ratio: float,
    max_supplemental_negatives: int,
    seed: int,
) -> dict:
    if output_root.exists():
        raise FileExistsError(f"output dataset already exists: {output_root}")

    rng = random.Random(seed)
    primary_train = _collect_split_items(primary_root, "train")
    primary_val = _collect_split_items(primary_root, "val")
    primary_test = _collect_split_items(primary_root, "test")
    supplemental_train = _collect_split_items(supplemental_root, "train")

    supplemental_positives = [item for item in supplemental_train if not item["is_negative"]]
    supplemental_negatives = [item for item in supplemental_train if item["is_negative"]]
    rng.shuffle(supplemental_positives)
    rng.shuffle(supplemental_negatives)

    if max_supplemental_positives > 0:
        supplemental_positives = supplemental_positives[:max_supplemental_positives]

    negative_limit = int(len(supplemental_positives) * max(negative_ratio, 0.0))
    if max_supplemental_negatives > 0:
        negative_limit = min(negative_limit, max_supplemental_negatives)
    supplemental_negatives = supplemental_negatives[:negative_limit]

    output_root.mkdir(parents=True, exist_ok=False)

    copied_primary_train = _copy_items(primary_train, output_root, "train", "primary", start_index=0)
    copied_supp_pos = _copy_items(
        supplemental_positives,
        output_root,
        "train",
        "supp-pos",
        start_index=len(copied_primary_train),
    )
    copied_supp_neg = _copy_items(
        supplemental_negatives,
        output_root,
        "train",
        "supp-neg",
        start_index=len(copied_primary_train) + len(copied_supp_pos),
    )
    copied_primary_val = _copy_items(primary_val, output_root, "val", "primary", start_index=0)
    copied_primary_test = _copy_items(primary_test, output_root, "test", "primary", start_index=0)

    data_yaml = _write_data_yaml(output_root)
    train_items = primary_train + supplemental_positives + supplemental_negatives
    manifest = {
        "schema_version": "1.0",
        "dataset_name": output_root.name,
        "created_at": datetime.now(UTC).isoformat(),
        "labels": TARGET_LABELS,
        "dataset_root": str(output_root.resolve()),
        "data_yaml": str(data_yaml.resolve()),
        "source_datasets": {
            "primary": str(primary_root.resolve()),
            "supplemental": str(supplemental_root.resolve()),
        },
        "strategy": {
            "augment_train_only": True,
            "max_supplemental_positives": max_supplemental_positives,
            "negative_ratio": negative_ratio,
            "max_supplemental_negatives": max_supplemental_negatives,
            "seed": seed,
        },
        "splits": {
            "train": {
                "primary_images": len(primary_train),
                "supplemental_positive_images": len(supplemental_positives),
                "supplemental_negative_images": len(supplemental_negatives),
                "total_images": len(train_items),
                "empty_labels": sum(1 for item in train_items if item["is_negative"]),
                "box_counts": _count_boxes(train_items),
            },
            "val": {
                "primary_images": len(primary_val),
                "total_images": len(primary_val),
                "empty_labels": sum(1 for item in primary_val if item["is_negative"]),
                "box_counts": _count_boxes(primary_val),
            },
            "test": {
                "primary_images": len(primary_test),
                "total_images": len(primary_test),
                "empty_labels": sum(1 for item in primary_test if item["is_negative"]),
                "box_counts": _count_boxes(primary_test),
            },
        },
    }
    (output_root / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def main() -> int:
    args = build_parser().parse_args()
    result = build_hybrid_dataset(
        primary_root=_resolve_dataset_root(args.primary),
        supplemental_root=_resolve_dataset_root(args.supplemental),
        output_root=Path(args.output).resolve(),
        max_supplemental_positives=args.max_supplemental_positives,
        negative_ratio=args.negative_ratio,
        max_supplemental_negatives=args.max_supplemental_negatives,
        seed=args.seed,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
