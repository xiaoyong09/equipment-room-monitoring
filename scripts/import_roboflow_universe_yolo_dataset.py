from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import UTC, datetime
from pathlib import Path
from zipfile import ZipFile

import requests
import yaml


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT_ROOT = PROJECT_ROOT / "data" / "vision-datasets"
DEFAULT_WORKSPACE = "nautilus"
DEFAULT_PROJECT = "smoke-and-fire"
DEFAULT_VERSION = 1
DEFAULT_DATASET_NAME = "roboflow-smoke-and-fire-nautilus"
EXPECTED_LABELS = {"fire", "smoke"}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Import a Roboflow Universe YOLO dataset for fire/smoke training.")
    parser.add_argument("--workspace", default=DEFAULT_WORKSPACE, help="Roboflow workspace slug.")
    parser.add_argument("--project", default=DEFAULT_PROJECT, help="Roboflow project slug.")
    parser.add_argument("--version", type=int, default=DEFAULT_VERSION, help="Roboflow dataset version.")
    parser.add_argument("--format", default="yolov8", help="Roboflow export format. Recommended: yolov8")
    parser.add_argument("--dataset-name", default=DEFAULT_DATASET_NAME, help="Local dataset folder name.")
    parser.add_argument("--output-root", default=str(DEFAULT_OUTPUT_ROOT), help="Local dataset output root.")
    parser.add_argument("--api-key", default="", help="Optional Roboflow API key. Falls back to ROBOFLOW_API_KEY.")
    parser.add_argument("--overwrite", action="store_true", help="Replace an existing local dataset folder.")
    parser.add_argument("--timeout", type=int, default=120, help="HTTP request timeout in seconds.")
    return parser


def build_download_url(workspace: str, project: str, version: int, export_format: str, api_key: str) -> str:
    token = f"?api_key={api_key}" if str(api_key or "").strip() else ""
    return f"https://universe.roboflow.com/{workspace}/{project}/dataset/{version}/download/{export_format}{token}"


def _request_download(workspace: str, project: str, version: int, export_format: str, api_key: str, timeout: int) -> requests.Response:
    url = build_download_url(workspace, project, version, export_format, api_key)
    response = requests.get(
        url,
        timeout=timeout,
        allow_redirects=True,
        stream=True,
        headers={"User-Agent": "codex-roboflow-fire-smoke-importer"},
    )
    response.raise_for_status()
    return response


def _download_zip(response: requests.Response, target_path: Path) -> Path:
    target_path.parent.mkdir(parents=True, exist_ok=True)
    with target_path.open("wb") as handle:
        for chunk in response.iter_content(chunk_size=1024 * 1024):
            if chunk:
                handle.write(chunk)
    return target_path


def _find_data_yaml(extract_root: Path) -> Path:
    direct = extract_root / "data.yaml"
    if direct.exists():
        return direct
    matches = sorted(extract_root.rglob("data.yaml"))
    if not matches:
        raise FileNotFoundError("Roboflow export did not contain data.yaml")
    return matches[0]


def _normalize_dataset_layout(data_yaml_path: Path, dataset_root: Path) -> tuple[Path, dict]:
    export_root = data_yaml_path.parent
    payload = yaml.safe_load(data_yaml_path.read_text(encoding="utf-8")) or {}
    names = payload.get("names") or []
    if isinstance(names, dict):
        names = [names[key] for key in sorted(names.keys())]
    labels = [str(item).strip().lower() for item in names if str(item).strip()]
    if not EXPECTED_LABELS.issubset(set(labels)):
        raise ValueError(f"Roboflow dataset labels do not include required fire/smoke classes: {labels}")

    if dataset_root.exists():
        shutil.rmtree(dataset_root)
    dataset_root.mkdir(parents=True, exist_ok=True)

    for split in ("train", "valid", "test"):
        image_source = export_root / split / "images"
        label_source = export_root / split / "labels"
        normalized_split = "val" if split == "valid" else split
        image_target = dataset_root / "images" / normalized_split
        label_target = dataset_root / "labels" / normalized_split
        image_target.parent.mkdir(parents=True, exist_ok=True)
        label_target.parent.mkdir(parents=True, exist_ok=True)
        if image_source.exists():
            shutil.copytree(image_source, image_target, dirs_exist_ok=True)
        else:
            image_target.mkdir(parents=True, exist_ok=True)
        if label_source.exists():
            shutil.copytree(label_source, label_target, dirs_exist_ok=True)
        else:
            label_target.mkdir(parents=True, exist_ok=True)

    normalized_yaml = dataset_root / "data.yaml"
    normalized_yaml.write_text(
        "\n".join(
            [
                "path: .",
                "train: images/train",
                "val: images/val",
                "test: images/test",
                f"names: {json.dumps(labels, ensure_ascii=False)}",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    return normalized_yaml, {"labels": labels, "source_payload": payload}


def _count_pairs(dataset_root: Path, split: str) -> dict:
    images_dir = dataset_root / "images" / split
    labels_dir = dataset_root / "labels" / split
    image_files = sorted([item for item in images_dir.glob("*") if item.is_file()]) if images_dir.exists() else []
    label_files = sorted([item for item in labels_dir.glob("*.txt") if item.is_file()]) if labels_dir.exists() else []
    labels_by_stem = {item.stem for item in label_files}
    pairs = sum(1 for item in image_files if item.stem in labels_by_stem)
    return {
        "images": len(image_files),
        "labels": len(label_files),
        "pairs": pairs,
        "missing_labels": max(len(image_files) - pairs, 0),
    }


def import_dataset(
    output_root: Path,
    dataset_name: str,
    workspace: str,
    project: str,
    version: int,
    export_format: str,
    api_key: str,
    overwrite: bool,
    timeout: int,
) -> dict:
    output_root = output_root.resolve()
    dataset_root = output_root / dataset_name
    if dataset_root.exists():
        if not overwrite:
            raise FileExistsError(f"Dataset already exists: {dataset_root}. Pass --overwrite to replace it.")
        shutil.rmtree(dataset_root)

    staging_root = output_root / f".tmp-{dataset_name}"
    if staging_root.exists():
        shutil.rmtree(staging_root)
    staging_root.mkdir(parents=True, exist_ok=True)
    archive_path = staging_root / f"{dataset_name}.zip"
    extract_root = staging_root / "extract"
    extract_root.mkdir(parents=True, exist_ok=True)

    response = _request_download(workspace, project, version, export_format, api_key, timeout)
    _download_zip(response, archive_path)
    with ZipFile(archive_path) as archive:
        archive.extractall(extract_root)

    data_yaml_path = _find_data_yaml(extract_root)
    normalized_yaml, metadata = _normalize_dataset_layout(data_yaml_path, dataset_root)
    split_summary = {split: _count_pairs(dataset_root, split) for split in ("train", "val", "test")}

    manifest = {
        "schema_version": "1.0",
        "dataset_name": dataset_name,
        "source_type": "roboflow_universe",
        "workspace": workspace,
        "project": project,
        "version": version,
        "format": export_format,
        "source_url": f"https://universe.roboflow.com/{workspace}/{project}",
        "created_at": datetime.now(UTC).isoformat(),
        "labels": metadata["labels"],
        "dataset_root": str(dataset_root),
        "data_yaml": str(normalized_yaml),
        "splits": split_summary,
    }
    (dataset_root / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    shutil.rmtree(staging_root, ignore_errors=True)
    return manifest


def main() -> int:
    args = build_parser().parse_args()
    api_key = str(args.api_key or "").strip()
    if not api_key:
        api_key = str(__import__("os").environ.get("ROBOFLOW_API_KEY", "")).strip()

    result = import_dataset(
        output_root=Path(args.output_root),
        dataset_name=args.dataset_name,
        workspace=args.workspace,
        project=args.project,
        version=args.version,
        export_format=args.format,
        api_key=api_key,
        overwrite=args.overwrite,
        timeout=args.timeout,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
