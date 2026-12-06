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


TARGET_LABELS = ["fire", "smoke"]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Analyze fire/smoke dataset balance and smoke gap risk.")
    parser.add_argument("--dataset", required=True, help="Path to YOLO dataset root or data.yaml.")
    parser.add_argument("--min-smoke-boxes", type=int, default=800, help="Recommended minimum smoke box count.")
    parser.add_argument("--min-smoke-images", type=int, default=300, help="Recommended minimum smoke image count.")
    parser.add_argument("--min-smoke-share", type=float, default=0.3, help="Recommended minimum smoke share among all boxes.")
    return parser


def _resolve_dataset_root(dataset_arg: str) -> tuple[Path, Path]:
    input_path = Path(dataset_arg).resolve()
    if input_path.is_file():
        dataset_root = input_path.parent
        data_yaml = input_path
    else:
        dataset_root = input_path
        data_yaml = dataset_root / "data.yaml"
    if not data_yaml.exists():
        raise FileNotFoundError(f"data.yaml not found: {data_yaml}")
    return dataset_root, data_yaml


def _load_labels(data_yaml: Path) -> list[str]:
    payload = yaml.safe_load(data_yaml.read_text(encoding="utf-8")) or {}
    names = payload.get("names") or []
    if isinstance(names, dict):
        names = [names[key] for key in sorted(names.keys())]
    labels = [str(item) for item in names]
    if labels != TARGET_LABELS:
        raise ValueError(f"dataset labels must be exactly {TARGET_LABELS}, got {labels}")
    return labels


def _iter_split_label_files(dataset_root: Path, split: str) -> list[Path]:
    return sorted((dataset_root / "labels" / split).glob("*.txt"))


def analyze_dataset(dataset_root: Path, min_smoke_boxes: int, min_smoke_images: int, min_smoke_share: float) -> dict:
    summary: dict[str, dict] = {}
    all_box_counts: Counter[str] = Counter()
    total_smoke_images = 0

    for split in ("train", "val", "test"):
        split_box_counts: Counter[str] = Counter()
        split_smoke_images = 0
        split_fire_images = 0
        split_negative_images = 0
        label_files = _iter_split_label_files(dataset_root, split)
        for label_file in label_files:
            classes = []
            for raw_line in label_file.read_text(encoding="utf-8").splitlines():
                line = raw_line.strip()
                if not line:
                    continue
                class_id = int(line.split()[0])
                label = TARGET_LABELS[class_id]
                classes.append(label)
                split_box_counts[label] += 1
                all_box_counts[label] += 1
            class_set = set(classes)
            if not class_set:
                split_negative_images += 1
            if "smoke" in class_set:
                split_smoke_images += 1
            if "fire" in class_set:
                split_fire_images += 1
        total_smoke_images += split_smoke_images
        summary[split] = {
            "label_files": len(label_files),
            "box_counts": dict(split_box_counts),
            "smoke_images": split_smoke_images,
            "fire_images": split_fire_images,
            "negative_images": split_negative_images,
        }

    total_boxes = sum(all_box_counts.values())
    smoke_boxes = all_box_counts.get("smoke", 0)
    fire_boxes = all_box_counts.get("fire", 0)
    smoke_share = (smoke_boxes / total_boxes) if total_boxes else 0.0

    risks = []
    if smoke_boxes < min_smoke_boxes:
        risks.append(f"smoke_boxes_low:{smoke_boxes}<{min_smoke_boxes}")
    if total_smoke_images < min_smoke_images:
        risks.append(f"smoke_images_low:{total_smoke_images}<{min_smoke_images}")
    if smoke_share < min_smoke_share:
        risks.append(f"smoke_share_low:{smoke_share:.4f}<{min_smoke_share:.4f}")

    return {
        "dataset_root": str(dataset_root),
        "labels": TARGET_LABELS,
        "splits": summary,
        "overall": {
            "box_counts": dict(all_box_counts),
            "smoke_images": total_smoke_images,
            "total_boxes": total_boxes,
            "smoke_share": smoke_share,
            "fire_to_smoke_ratio": (fire_boxes / smoke_boxes) if smoke_boxes else None,
        },
        "risk_flags": risks,
        "recommended_action": (
            "prioritize_smoke_collection"
            if risks
            else "dataset_smoke_balance_acceptable"
        ),
    }


def main() -> int:
    args = build_parser().parse_args()
    dataset_root, data_yaml = _resolve_dataset_root(args.dataset)
    _load_labels(data_yaml)
    result = analyze_dataset(
        dataset_root=dataset_root,
        min_smoke_boxes=args.min_smoke_boxes,
        min_smoke_images=args.min_smoke_images,
        min_smoke_share=args.min_smoke_share,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
