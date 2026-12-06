from __future__ import annotations

import argparse
import io
import json
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import requests
import yaml
from PIL import Image

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

DEFAULT_DATASET = "pyronear/pyro-sdis"
DEFAULT_OUTPUT_ROOT = PROJECT_ROOT / "data" / "vision-datasets"
TARGET_LABELS = ["fire", "smoke"]
TARGET_CLASS_NAME = "smoke"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Import smoke-focused samples from the Hugging Face pyro-sdis dataset.")
    parser.add_argument("--dataset", default=DEFAULT_DATASET, help="Hugging Face dataset id.")
    parser.add_argument("--output-root", default=str(DEFAULT_OUTPUT_ROOT), help="Output dataset root.")
    parser.add_argument("--dataset-name", default="pyro-sdis-smoke-yolo", help="Local output dataset folder name.")
    parser.add_argument("--timeout", type=int, default=120, help="Network timeout seconds.")
    parser.add_argument("--max-train", type=int, default=1200, help="Maximum train rows to import.")
    parser.add_argument("--max-val", type=int, default=200, help="Maximum validation rows to import.")
    parser.add_argument("--sample-step", type=int, default=10, help="Row sampling step while scanning source rows.")
    parser.add_argument("--overwrite", action="store_true", help="Replace existing output folder.")
    return parser


def _api_get_json(url: str, timeout: int) -> Any:
    response = requests.get(url, timeout=timeout, headers={"User-Agent": "codex-pyro-importer"})
    response.raise_for_status()
    return response.json()


def _download_bytes(url: str, timeout: int) -> bytes:
    response = requests.get(url, timeout=timeout, headers={"User-Agent": "codex-pyro-importer"})
    response.raise_for_status()
    return response.content


def _list_parquet_urls(dataset: str, timeout: int) -> dict[str, list[str]]:
    api_url = f"https://huggingface.co/api/datasets/{dataset}/parquet"
    payload = _api_get_json(api_url, timeout=timeout)
    config_name, splits = next(iter(payload.items()))
    result: dict[str, list[str]] = {}
    for split_name, urls in splits.items():
        result[split_name] = [str(url) for url in urls]
    result["_config"] = [config_name]
    return result


def _ensure_dependencies() -> None:
    missing = []
    try:
        import pyarrow  # noqa: F401
    except Exception:
        missing.append("pyarrow")
    if missing:
        raise RuntimeError(
            "Missing required dependency: "
            + ", ".join(missing)
            + ". Install with `pip install pyarrow` before importing pyro-sdis."
        )


def _iter_parquet_rows(parquet_bytes: bytes) -> list[dict[str, Any]]:
    import pyarrow.parquet as pq

    table = pq.read_table(io.BytesIO(parquet_bytes))
    return table.to_pylist()


def _parse_annotation_lines(raw: str) -> list[str]:
    lines = []
    for item in str(raw or "").splitlines():
        line = item.strip()
        if not line:
            continue
        parts = line.split()
        if len(parts) != 5:
            continue
        if parts[0] != "1":
            continue
        lines.append(" ".join(["1", *parts[1:]]))
    return lines


def _save_image(row: dict[str, Any], target_path: Path) -> tuple[int, int]:
    image_payload = row.get("image")
    if not isinstance(image_payload, dict) or "bytes" not in image_payload:
        raise ValueError("row image payload missing bytes")
    image_bytes = image_payload["bytes"]
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_bytes(image_bytes)
    with Image.open(io.BytesIO(image_bytes)) as image:
        width, height = image.size
    return width, height


def _write_data_yaml(dataset_root: Path) -> Path:
    data_yaml = dataset_root / "data.yaml"
    data_yaml.write_text(
        "\n".join(
            [
                f"path: {dataset_root.resolve().as_posix()}",
                "train: images/train",
                "val: images/val",
                'names: ["fire", "smoke"]',
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    return data_yaml


def import_dataset(
    dataset: str,
    output_root: Path,
    dataset_name: str,
    timeout: int,
    max_train: int,
    max_val: int,
    sample_step: int,
    overwrite: bool,
) -> dict:
    _ensure_dependencies()
    parquet_urls = _list_parquet_urls(dataset, timeout=timeout)
    dataset_root = output_root.resolve() / dataset_name

    if dataset_root.exists():
        if not overwrite:
            raise FileExistsError(f"Dataset already exists: {dataset_root}")
    else:
        dataset_root.mkdir(parents=True, exist_ok=False)

    split_targets = {"train": max_train, "val": max_val}
    split_stats: dict[str, dict[str, Any]] = {}
    total_box_counts: Counter[str] = Counter()

    for source_split, target_split in (("train", "train"), ("validation", "val")):
        target_limit = split_targets[target_split]
        selected = 0
        scanned = 0
        urls = parquet_urls.get(source_split, [])
        images_dir = dataset_root / "images" / target_split
        labels_dir = dataset_root / "labels" / target_split
        images_dir.mkdir(parents=True, exist_ok=True)
        labels_dir.mkdir(parents=True, exist_ok=True)
        split_box_counts: Counter[str] = Counter()

        for url in urls:
            parquet_bytes = _download_bytes(url, timeout=timeout)
            for index, row in enumerate(_iter_parquet_rows(parquet_bytes)):
                scanned += 1
                if sample_step > 1 and (index % sample_step) != 0:
                    continue
                label_lines = _parse_annotation_lines(row.get("annotations", ""))
                if not label_lines:
                    continue
                image_name = str(row.get("image_name") or f"{target_split}-{selected:06d}.jpg")
                stem = Path(image_name).stem
                image_target = images_dir / f"{stem}.jpg"
                label_target = labels_dir / f"{stem}.txt"
                _save_image(row, image_target)
                label_target.write_text("\n".join(label_lines) + "\n", encoding="utf-8")
                split_box_counts[TARGET_CLASS_NAME] += len(label_lines)
                total_box_counts[TARGET_CLASS_NAME] += len(label_lines)
                selected += 1
                if selected >= target_limit:
                    break
            if selected >= target_limit:
                break

        split_stats[target_split] = {
            "source_split": source_split,
            "parquet_shards_used": len(urls),
            "rows_scanned": scanned,
            "smoke_rows_selected": selected,
            "box_counts": dict(split_box_counts),
        }

    data_yaml = _write_data_yaml(dataset_root)
    manifest = {
        "schema_version": "1.0",
        "dataset_name": dataset_name,
        "source_dataset": dataset,
        "created_at": datetime.now(UTC).isoformat(),
        "labels": TARGET_LABELS,
        "dataset_root": str(dataset_root),
        "data_yaml": str(data_yaml),
        "sampling": {
            "target_class": TARGET_CLASS_NAME,
            "max_train": max_train,
            "max_val": max_val,
            "sample_step": sample_step,
        },
        "splits": split_stats,
        "box_counts": dict(total_box_counts),
    }
    (dataset_root / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def main() -> int:
    args = build_parser().parse_args()
    result = import_dataset(
        dataset=args.dataset,
        output_root=Path(args.output_root),
        dataset_name=args.dataset_name,
        timeout=args.timeout,
        max_train=args.max_train,
        max_val=args.max_val,
        sample_step=args.sample_step,
        overwrite=args.overwrite,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
