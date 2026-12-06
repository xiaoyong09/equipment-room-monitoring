from __future__ import annotations

import argparse
import json
import shutil
import sys
from collections import Counter
from pathlib import Path

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


TARGET_LABELS = ["fire", "smoke"]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Prepare a fire/smoke-only YOLO dataset from a mixed-class YOLO export."
    )
    parser.add_argument("--source", required=True, help="Path to source YOLO dataset root.")
    parser.add_argument("--output", required=True, help="Path to output fire/smoke dataset root.")
    parser.add_argument(
        "--keep-negatives",
        action="store_true",
        help="Keep images that do not contain fire/smoke as empty-label negative samples.",
    )
    parser.add_argument(
        "--drop-mixed-with-other",
        action="store_true",
        help="Drop images that contain fire/smoke together with any other source classes.",
    )
    return parser


def _load_yaml(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def _resolve_split_dir(root: Path, split: str) -> tuple[Path, Path]:
    aliases = {
        "train": ["train"],
        "val": ["val", "valid"],
        "test": ["test"],
    }
    for name in aliases[split]:
        image_dir = root / name / "images"
        label_dir = root / name / "labels"
        if image_dir.exists() and label_dir.exists():
            return image_dir, label_dir
    raise FileNotFoundError(f"split not found: {split}")


def _iter_image_files(image_dir: Path) -> list[Path]:
    files: list[Path] = []
    for pattern in ("*.jpg", "*.jpeg", "*.png", "*.bmp", "*.webp"):
        files.extend(image_dir.glob(pattern))
    return sorted(files)


def _read_label_lines(path: Path) -> list[str]:
    if not path.exists():
        return []
    return [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def prepare_dataset(
    source_root: Path,
    output_root: Path,
    keep_negatives: bool,
    drop_mixed_with_other: bool,
) -> dict:
    data_yaml = source_root / "data.yaml"
    if not data_yaml.exists():
        raise FileNotFoundError(f"source data.yaml not found: {data_yaml}")

    data = _load_yaml(data_yaml)
    source_labels = [str(item) for item in data.get("names") or []]
    if "fire" not in source_labels or "smoke" not in source_labels:
        raise ValueError("source dataset must contain both fire and smoke labels")

    source_label_to_id = {label: idx for idx, label in enumerate(source_labels)}
    target_label_to_id = {label: idx for idx, label in enumerate(TARGET_LABELS)}

    if output_root.exists():
        raise FileExistsError(f"output dataset already exists: {output_root}")

    stats = {
        "source_root": str(source_root.resolve()),
        "output_root": str(output_root.resolve()),
        "source_labels": source_labels,
        "target_labels": TARGET_LABELS,
        "keep_negatives": bool(keep_negatives),
        "drop_mixed_with_other": bool(drop_mixed_with_other),
        "splits": {},
    }

    overall_box_counts: Counter[str] = Counter()
    output_root.mkdir(parents=True, exist_ok=False)

    for split in ("train", "val", "test"):
        source_images, source_labels_dir = _resolve_split_dir(source_root, split)
        target_images = output_root / "images" / split
        target_labels = output_root / "labels" / split
        target_images.mkdir(parents=True, exist_ok=True)
        target_labels.mkdir(parents=True, exist_ok=True)

        split_stats = {
            "source_images": 0,
            "exported_images": 0,
            "negative_images": 0,
            "dropped_no_target": 0,
            "dropped_mixed_with_other": 0,
            "box_counts": {},
        }
        split_box_counts: Counter[str] = Counter()

        for image_path in _iter_image_files(source_images):
            split_stats["source_images"] += 1
            label_path = source_labels_dir / f"{image_path.stem}.txt"
            raw_lines = _read_label_lines(label_path)
            fire_smoke_lines: list[str] = []
            seen_classes: set[str] = set()

            for line in raw_lines:
                parts = line.split()
                if len(parts) != 5:
                    continue
                class_id = int(parts[0])
                class_name = source_labels[class_id]
                seen_classes.add(class_name)
                if class_name not in target_label_to_id:
                    continue
                target_class_id = target_label_to_id[class_name]
                fire_smoke_lines.append(" ".join([str(target_class_id), *parts[1:]]))
                split_box_counts[class_name] += 1
                overall_box_counts[class_name] += 1

            contains_other = any(label not in target_label_to_id for label in seen_classes)
            has_target = bool(fire_smoke_lines)

            if drop_mixed_with_other and has_target and contains_other:
                split_stats["dropped_mixed_with_other"] += 1
                continue

            if not has_target and not keep_negatives:
                split_stats["dropped_no_target"] += 1
                continue

            shutil.copy2(image_path, target_images / image_path.name)
            target_label_path = target_labels / f"{image_path.stem}.txt"
            if fire_smoke_lines:
                target_label_path.write_text("\n".join(fire_smoke_lines) + "\n", encoding="utf-8")
            else:
                target_label_path.write_text("", encoding="utf-8")
                split_stats["negative_images"] += 1
            split_stats["exported_images"] += 1

        split_stats["box_counts"] = dict(split_box_counts)
        stats["splits"][split] = split_stats

    normalized_yaml = output_root / "data.yaml"
    normalized_yaml.write_text(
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

    stats["box_counts"] = dict(overall_box_counts)
    stats["data_yaml"] = str(normalized_yaml.resolve())
    (output_root / "manifest.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    return stats


def main() -> int:
    args = build_parser().parse_args()
    result = prepare_dataset(
        source_root=Path(args.source).resolve(),
        output_root=Path(args.output).resolve(),
        keep_negatives=bool(args.keep_negatives),
        drop_mixed_with_other=bool(args.drop_mixed_with_other),
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
