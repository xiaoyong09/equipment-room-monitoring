from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.models.camera import normalize_detect_types
from backend.models.config import SystemConfig
from backend.models.model_registry import (
    describe_visual_model_activation_readiness,
    register_visual_model,
    set_active_visual_model,
)

FIRE_SMOKE_DETECT_TYPES = {"fire", "smoke"}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Register a complete visual model artifact package.")
    parser.add_argument("--package-root", required=True, help="Directory containing model, labels, evaluation and training outputs")
    parser.add_argument("--model-name", default="", help="Logical model name, default: package directory name")
    parser.add_argument("--stage", choices=["pilot", "production"], default="pilot", help="Register as pilot or production")
    parser.add_argument("--registry-root", default=str(PROJECT_ROOT / "assets" / "models" / "registry"), help="Registry directory")
    parser.add_argument("--model", default="", help="Model file override")
    parser.add_argument("--labels", default="", help="Labels JSON override")
    parser.add_argument("--metrics", default="", help="Metrics JSON override")
    parser.add_argument("--evaluation-report", default="", help="Evaluation report JSON/Markdown override")
    parser.add_argument("--source-dataset", default="", help="Optional source dataset path")
    parser.add_argument("--field-replay-report", default="", help="Optional field ROI replay report JSON override")
    parser.add_argument("--field-coverage-report", default="", help="Optional field ROI coverage report JSON override")
    parser.add_argument("--activate", action="store_true", help="Activate this model after registration")
    parser.add_argument(
        "--config",
        default=os.environ.get("MONITOR_CONFIG_PATH", str(PROJECT_ROOT / "config" / "system.json")),
        help="System config path to update when --activate is used",
    )
    return parser


def _first_existing(package_root: Path, candidates: list[str], pattern: str = "") -> Path | None:
    for relative in candidates:
        path = package_root / relative
        if path.exists():
            return path.resolve()
    if pattern:
        matches = sorted(package_root.rglob(pattern))
        if matches:
            return matches[0].resolve()
    return None


def _load_labels(labels_path: Path) -> list[str]:
    payload = json.loads(labels_path.read_text(encoding="utf-8"))
    if isinstance(payload, list):
        return [str(item) for item in payload]
    if isinstance(payload, dict):
        labels = payload.get("labels") or payload.get("names") or []
        if isinstance(labels, dict):
            labels = [labels[key] for key in sorted(labels.keys())]
        return [str(item) for item in labels]
    return []


def resolve_package_paths(args: argparse.Namespace) -> dict:
    package_root = Path(args.package_root).resolve()
    if not package_root.exists():
        raise FileNotFoundError(f"package root does not exist: {package_root}")
    if not package_root.is_dir():
        raise ValueError(f"package root is not a directory: {package_root}")

    model_path = Path(args.model).resolve() if args.model else _first_existing(
        package_root,
        ["weights/best.pt", "weights/last.pt", "model.pt", "best.pt"],
        pattern="*.pt",
    )
    labels_path = Path(args.labels).resolve() if args.labels else _first_existing(
        package_root,
        ["labels.json", "classes.json", "data.yaml"],
    )
    metrics_path = Path(args.metrics).resolve() if args.metrics else _first_existing(
        package_root,
        ["evaluation/metrics.json", "metrics.json", "results.json"],
    )
    report_path = Path(args.evaluation_report).resolve() if args.evaluation_report else _first_existing(
        package_root,
        ["evaluation/report.md", "evaluation/report.json", "report.md", "report.json"],
    )

    missing = []
    if not model_path or not model_path.exists():
        missing.append("model file")
    if not labels_path or not labels_path.exists():
        missing.append("labels file")
    if not metrics_path or not metrics_path.exists():
        missing.append("metrics JSON")
    if missing:
        raise FileNotFoundError(f"model package is incomplete: missing {', '.join(missing)}")

    return {
        "package_root": package_root,
        "model_path": model_path,
        "labels_path": labels_path,
        "metrics_path": metrics_path,
        "report_path": report_path or metrics_path,
    }


def _labels_include_fire_smoke(labels: list[str]) -> bool:
    return bool(set(normalize_detect_types(labels)) & FIRE_SMOKE_DETECT_TYPES)


def update_runtime_config_for_activation(config_path: str | Path, model_name: str, entry: dict, stage: str) -> dict:
    path = Path(config_path)
    config = SystemConfig.load(str(path)) if path.exists() else SystemConfig()
    labels = list(entry.get("labels") or [])
    model_path = str(entry.get("model_path") or "")

    config.visual_model_name = model_name
    config.visual_model_path = model_path
    config.visual_model_stage = stage
    config.visual_model_labels = labels
    config.visual_model_metrics_path = str(entry.get("metrics_path") or "")
    if model_path:
        config.model_path = model_path
    if model_path and _labels_include_fire_smoke(labels):
        config.fire_smoke_model_path = model_path
    config.save(str(path))
    return config.to_dict()


def _build_registration_result(
    args: argparse.Namespace,
    model_name: str,
    entry: dict,
    readiness: dict,
    *,
    activated: bool = False,
    config_payload: dict | None = None,
    activation_error: str = "",
) -> dict:
    return {
        "ok": not activation_error,
        "model_name": model_name,
        "stage": args.stage,
        "activated": bool(activated),
        "activation_error": activation_error,
        "activation_readiness": readiness,
        "production_activation_ready": bool(readiness.get("ready")),
        "production_activation_block_text": str(readiness.get("block_text") or ""),
        "registry_root": str(Path(args.registry_root).resolve()),
        "config_updated": bool(config_payload),
        "config_path": str(Path(args.config).resolve()) if activated and config_payload else "",
        "model_path": entry.get("model_path", ""),
        "labels_path": entry.get("labels_path", ""),
        "metrics_path": entry.get("metrics_path", ""),
        "evaluation_report_path": entry.get("evaluation_report_path", ""),
        "training_output_dir": entry.get("training_output_dir", ""),
        "labels": entry.get("labels", []),
        "registration_gate": entry.get("registration_gate", {}),
    }


def register_package(args: argparse.Namespace) -> dict:
    paths = resolve_package_paths(args)
    model_name = str(args.model_name or paths["package_root"].name).strip()
    if not model_name:
        raise ValueError("model name is required")
    labels = _load_labels(paths["labels_path"])
    registry = register_visual_model(
        registry_root=args.registry_root,
        model_name=model_name,
        model_path=paths["model_path"],
        labels=labels,
        labels_path=paths["labels_path"],
        metrics_path=paths["metrics_path"],
        evaluation_report_path=paths["report_path"],
        source_dataset_path=args.source_dataset,
        training_output_dir=paths["package_root"],
        field_replay_report_path=args.field_replay_report,
        field_coverage_report_path=args.field_coverage_report,
        stage=args.stage,
    )
    entry = (registry.get("models") or {}).get(model_name, {})
    readiness = describe_visual_model_activation_readiness(entry, args.stage)
    if args.activate and not readiness.get("ready"):
        return _build_registration_result(
            args,
            model_name,
            entry,
            readiness,
            activation_error=str(readiness.get("block_text") or "visual model activation is blocked"),
        )

    activation_error = ""
    config_payload = None
    activated = False
    if args.activate:
        try:
            registry = set_active_visual_model(args.registry_root, model_name, stage=args.stage)
        except ValueError as exc:
            activation_error = str(exc)
        else:
            activated = True

    entry = (registry.get("models") or {}).get(model_name, {})
    readiness = describe_visual_model_activation_readiness(entry, args.stage)
    if activated:
        config_payload = update_runtime_config_for_activation(args.config, model_name, entry, args.stage)
    return _build_registration_result(
        args,
        model_name,
        entry,
        readiness,
        activated=activated,
        config_payload=config_payload,
        activation_error=activation_error,
    )


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    result = register_package(args)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("ok", True) else 1


if __name__ == "__main__":
    raise SystemExit(main())
