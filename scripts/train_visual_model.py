from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.models.model_registry import register_visual_model


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Train or register a local visual model.")
    parser.add_argument("--dataset", required=True, help="Path to YOLO data.yaml")
    parser.add_argument("--model-name", required=True, help="Logical model name")
    parser.add_argument("--output-root", default=str(PROJECT_ROOT / "assets" / "models" / "registry"), help="Output directory for trained models")
    parser.add_argument("--registry-root", default=str(PROJECT_ROOT / "assets" / "models" / "registry"), help="Registry directory")
    parser.add_argument("--base-model", default=str(PROJECT_ROOT / "assets" / "models" / "yolov8n.pt"), help="Base model path")
    parser.add_argument("--stage", choices=["pilot", "production"], default="pilot", help="Registry stage for the trained model")
    parser.add_argument("--epochs", type=int, default=100, help="Training epochs for Ultralytics YOLO")
    parser.add_argument("--imgsz", type=int, default=640, help="Training image size")
    parser.add_argument("--batch", type=int, default=16, help="Training batch size")
    parser.add_argument("--device", default="", help="Training device, for example cpu, 0, or 0,1")
    parser.add_argument("--workers", type=int, default=8, help="Data loader workers")
    parser.add_argument("--dry-run", action="store_true", help="Skip real training and write placeholder outputs")
    return parser


def _load_labels(dataset_path: Path) -> list[str]:
    data = yaml.safe_load(dataset_path.read_text(encoding="utf-8")) or {}
    names = data.get("names") or []
    if isinstance(names, dict):
        names = [names[key] for key in sorted(names.keys())]
    return [str(label) for label in names]


def _allow_ultralytics_safe_globals() -> None:
    try:
        import torch

        original_load = torch.load

        def compatible_load(*args, **kwargs):
            kwargs.setdefault("weights_only", False)
            return original_load(*args, **kwargs)

        torch.load = compatible_load
    except Exception:
        return


def _write_ultralytics_dataset_yaml(dataset_path: Path, labels: list[str]) -> Path:
    data = yaml.safe_load(dataset_path.read_text(encoding="utf-8")) or {}
    dataset_root = Path(data.get("path") or dataset_path.parent)
    if not dataset_root.is_absolute():
        dataset_root = (dataset_path.parent / dataset_root).resolve()
    payload = {
        "path": dataset_root.as_posix(),
        "train": str(data.get("train") or "images/train"),
        "val": str(data.get("val") or data.get("valid") or "images/val"),
        "test": str(data.get("test") or "images/test"),
        "names": labels,
    }
    temp_root = Path(tempfile.gettempdir()) / "monitoring-fire-smoke-yolo"
    temp_root.mkdir(parents=True, exist_ok=True)
    temp_path = temp_root / f"{dataset_path.stem}-{abs(hash(str(dataset_path.resolve())))}.yaml"
    temp_path.write_text(yaml.safe_dump(payload, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return temp_path


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    dataset_path = Path(args.dataset).resolve()
    if not dataset_path.exists():
      raise SystemExit(f"Dataset file does not exist: {dataset_path}")

    labels = _load_labels(dataset_path)
    model_output_dir = Path(args.output_root).resolve() / args.model_name
    model_output_dir.mkdir(parents=True, exist_ok=True)
    model_path = model_output_dir / f"{args.model_name}.pt"
    labels_path = model_output_dir / "labels.json"
    labels_path.write_text(json.dumps(labels, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.dry_run:
        model_path.write_bytes(b"dry-run-visual-model")
    else:
        _allow_ultralytics_safe_globals()
        from ultralytics import YOLO

        trainer = YOLO(args.base_model)
        train_dataset_path = _write_ultralytics_dataset_yaml(dataset_path, labels)
        train_kwargs = {
            "data": str(train_dataset_path),
            "project": str(Path(args.output_root).resolve()),
            "name": args.model_name,
            "epochs": args.epochs,
            "imgsz": args.imgsz,
            "batch": args.batch,
            "workers": args.workers,
            "exist_ok": True,
        }
        if str(args.device or "").strip():
            train_kwargs["device"] = str(args.device).strip()
        trainer.train(**train_kwargs)
        trained_path = model_output_dir / "weights" / "best.pt"
        if not trained_path.exists():
            raise SystemExit(f"Training completed without expected weights: {trained_path}")
        model_path = trained_path

    register_visual_model(
        registry_root=args.registry_root,
        model_name=args.model_name,
        model_path=model_path,
        labels=labels,
        labels_path=labels_path,
        metrics_path=None,
        source_dataset_path=dataset_path,
        training_output_dir=model_output_dir,
        stage=args.stage,
    )
    result = {
        "model_name": args.model_name,
        "model_path": str(model_path),
        "registry_root": str(Path(args.registry_root).resolve()),
        "dataset": str(dataset_path),
        "labels": labels,
        "labels_path": str(labels_path),
        "training_output_dir": str(model_output_dir),
        "stage": args.stage,
        "activated": False,
        "next_step": "Run independent evaluation and field replay, then activate through the approved model-release workflow.",
        "dry_run": bool(args.dry_run),
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
