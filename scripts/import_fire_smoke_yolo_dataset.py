from __future__ import annotations

import argparse
import json
import random
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime
from pathlib import Path
from typing import Callable

import requests


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_REPO_ID = "betasecond/jimei-fire-smoke-yolo-dataset"
DEFAULT_DATASET_NAME = "jimei-fire-smoke-yolo"
DEFAULT_OUTPUT_ROOT = PROJECT_ROOT / "data" / "vision-datasets"
DEFAULT_SPLITS = {
    "train": "train",
    "valid": "val",
    "test": "test",
}
SOURCE_SPLITS = ("train", "valid", "test")
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Import a public Hugging Face fire/smoke YOLO dataset.")
    parser.add_argument("--repo-id", default=DEFAULT_REPO_ID, help="Hugging Face dataset repo id.")
    parser.add_argument("--revision", default="main", help="Dataset revision or branch.")
    parser.add_argument("--dataset-name", default=DEFAULT_DATASET_NAME, help="Local dataset folder name.")
    parser.add_argument("--output-root", default=str(DEFAULT_OUTPUT_ROOT), help="Local dataset output root.")
    parser.add_argument("--overwrite", action="store_true", help="Replace an existing local dataset folder.")
    parser.add_argument("--timeout", type=int, default=60, help="Per-request timeout in seconds.")
    parser.add_argument("--retries", type=int, default=3, help="Download retry count per file.")
    parser.add_argument("--workers", type=int, default=2, help="Concurrent download workers.")
    return parser


def _request_json(url: str, timeout: int) -> list[dict] | dict:
    response = requests.get(url, timeout=timeout, headers={"User-Agent": "codex-fire-smoke-importer"})
    response.raise_for_status()
    return response.json()


def list_repo_files(repo_id: str, revision: str, timeout: int) -> list[str]:
    paths: list[str] = []
    for split in SOURCE_SPLITS:
        for folder in ("images", "labels"):
            url = f"https://huggingface.co/api/datasets/{repo_id}/tree/{revision}/{split}/{folder}"
            payload = _request_json(url, timeout=timeout)
            if not isinstance(payload, list):
                raise ValueError(f"Unexpected Hugging Face tree response for {repo_id}/{split}/{folder}")
            paths.extend(str(item["path"]) for item in payload if item.get("type") == "file")
    return sorted(paths)


def group_yolo_files(paths: list[str]) -> dict[str, list[str]]:
    files_by_split: dict[str, list[str]] = {}
    for path in paths:
        parts = Path(path).parts
        if len(parts) < 3:
            continue
        split, folder = parts[0], parts[1]
        suffix = Path(path).suffix.lower()
        if folder == "images" and suffix in IMAGE_SUFFIXES:
            files_by_split.setdefault(split, []).append(path)
        elif folder == "labels" and suffix == ".txt":
            files_by_split.setdefault(split, []).append(path)
    return {split: sorted(files) for split, files in sorted(files_by_split.items())}


def _resolve_url(repo_id: str, revision: str, remote_path: str) -> str:
    return f"https://huggingface.co/datasets/{repo_id}/resolve/{revision}/{remote_path}"


def download_file(repo_id: str, revision: str, remote_path: str, destination: Path, timeout: int, retries: int) -> None:
    if destination.exists() and destination.stat().st_size > 0:
        return
    destination.parent.mkdir(parents=True, exist_ok=True)
    last_error: Exception | None = None
    url = _resolve_url(repo_id, revision, remote_path)
    for attempt in range(1, retries + 1):
        try:
            with requests.get(
                url,
                timeout=timeout,
                stream=True,
                headers={"User-Agent": "codex-fire-smoke-importer"},
            ) as response:
                response.raise_for_status()
                with destination.open("wb") as handle:
                    for chunk in response.iter_content(chunk_size=1024 * 1024):
                        if chunk:
                            handle.write(chunk)
            return
        except Exception as exc:  # pragma: no cover - exercised by real network retries
            last_error = exc
            if attempt < retries:
                status_code = getattr(getattr(exc, "response", None), "status_code", None)
                base_delay = min(2 * attempt, 8)
                if status_code == 429:
                    base_delay = max(base_delay, min(10 * attempt, 45))
                time.sleep(base_delay + random.uniform(0, 1.5))
    raise RuntimeError(f"Failed to download {remote_path}: {last_error}") from last_error


def _split_name(source_split: str) -> str:
    return DEFAULT_SPLITS.get(source_split, source_split)


def _stem(path: str) -> str:
    return Path(path).stem


def _copy_or_download_pair(
    image_path: str,
    label_path: str,
    split: str,
    dataset_root: Path,
    downloader: Callable[[str, Path], None],
) -> None:
    image_target = dataset_root / "images" / split / Path(image_path).name
    label_target = dataset_root / "labels" / split / Path(label_path).name
    downloader(image_path, image_target)
    downloader(label_path, label_target)


def _build_split_manifest(
    files: list[str],
    split: str,
    dataset_root: Path,
    downloader: Callable[[str, Path], None],
    workers: int = 1,
) -> dict:
    images = [path for path in files if "/images/" in path and Path(path).suffix.lower() in IMAGE_SUFFIXES]
    labels = [path for path in files if "/labels/" in path and Path(path).suffix.lower() == ".txt"]
    labels_by_stem = {_stem(path): path for path in labels}

    pairs = []
    for image in sorted(images):
        label = labels_by_stem.get(_stem(image))
        if not label:
            continue
        pairs.append({"image": image, "label": label})

    if pairs:
        with ThreadPoolExecutor(max_workers=max(1, workers)) as executor:
            futures = [
                executor.submit(_copy_or_download_pair, pair["image"], pair["label"], split, dataset_root, downloader)
                for pair in pairs
            ]
            for future in as_completed(futures):
                future.result()

    return {
        "source_images": len(images),
        "source_labels": len(labels),
        "pairs": len(pairs),
        "missing_labels": len(images) - len(pairs),
    }


def _write_data_yaml(dataset_root: Path) -> Path:
    data_yaml = dataset_root / "data.yaml"
    data_yaml.write_text(
        "\n".join(
            [
                "path: .",
                "train: images/train",
                "val: images/val",
                "test: images/test",
                'names: ["fire", "smoke"]',
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    return data_yaml


def import_dataset(
    output_root: Path,
    dataset_name: str,
    repo_id: str,
    revision: str,
    files_by_split: dict[str, list[str]],
    downloader: Callable[[str, Path], None],
    overwrite: bool,
    workers: int = 1,
) -> dict:
    dataset_root = output_root.resolve() / dataset_name
    if dataset_root.exists():
        if not overwrite:
            raise FileExistsError(f"Dataset already exists: {dataset_root}. Pass --overwrite to replace it.")
    else:
        dataset_root.mkdir(parents=True, exist_ok=False)

    split_summary = {}
    for source_split, files in sorted(files_by_split.items()):
        split = _split_name(source_split)
        split_summary[split] = _build_split_manifest(files, split, dataset_root, downloader, workers=workers)

    data_yaml = _write_data_yaml(dataset_root)
    manifest = {
        "schema_version": "1.0",
        "dataset_name": dataset_name,
        "source_repo": repo_id,
        "source_revision": revision,
        "source_url": f"https://huggingface.co/datasets/{repo_id}",
        "created_at": datetime.now(UTC).isoformat(),
        "labels": ["fire", "smoke"],
        "dataset_root": str(dataset_root),
        "data_yaml": str(data_yaml),
        "splits": split_summary,
    }
    (dataset_root / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def main() -> int:
    args = build_parser().parse_args()
    output_root = Path(args.output_root)
    files = list_repo_files(args.repo_id, args.revision, timeout=args.timeout)
    files_by_split = group_yolo_files(files)
    if not files_by_split:
        raise SystemExit(f"No YOLO images/labels found in Hugging Face dataset: {args.repo_id}")

    def downloader(remote_path: str, destination: Path) -> None:
        download_file(
            repo_id=args.repo_id,
            revision=args.revision,
            remote_path=remote_path,
            destination=destination,
            timeout=args.timeout,
            retries=args.retries,
        )

    result = import_dataset(
        output_root=output_root,
        dataset_name=args.dataset_name,
        repo_id=args.repo_id,
        revision=args.revision,
        files_by_split=files_by_split,
        downloader=downloader,
        overwrite=args.overwrite,
        workers=args.workers,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
