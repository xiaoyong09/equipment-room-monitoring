from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.models.model_registry import register_visual_model
from backend.models.camera import normalize_visual_label
from backend.core.vision_evaluation import evaluate_manifest, file_sha256
from backend.core.vision_quality_gate import evaluate_image_quality_gate, validate_quality_policy


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Evaluate or register metrics for a local visual model.")
    parser.add_argument("--model", required=True, help="Path to a trained visual model")
    parser.add_argument("--model-name", required=True, help="Logical model name")
    parser.add_argument("--output-root", default=str(PROJECT_ROOT / "assets" / "models" / "metrics"), help="Directory for metrics outputs")
    parser.add_argument("--registry-root", default=str(PROJECT_ROOT / "assets" / "models" / "registry"), help="Registry directory")
    parser.add_argument("--evaluation-set", default="", help="Optional visual evaluation manifest path")
    parser.add_argument("--stage", choices=["pilot", "production"], default="pilot", help="Registry stage for the evaluated model")
    parser.add_argument("--dry-run", action="store_true", help="Skip real evaluation and emit placeholder metrics")
    parser.add_argument("--split", choices=["all", "test", "validation", "smoke"], default="all")
    parser.add_argument("--confidence", type=float, default=0.6, help="Operating confidence threshold for precision/recall")
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--no-register", action="store_true", help="Write evidence without modifying model registry")
    parser.add_argument("--min-recall", type=float, default=None)
    parser.add_argument("--min-precision", type=float, default=None)
    parser.add_argument("--quality-policy", default="", help="JSON policy for per-room/per-label coverage and performance gates")
    return parser


def _summarize_evaluation_set(manifest_path: Path | None) -> dict:
    if not manifest_path:
        return {"path": "", "sample_count": 0, "label_counts": {}}
    resolved = manifest_path.resolve()
    if not resolved.exists():
        raise SystemExit(f"Evaluation set manifest does not exist: {resolved}")
    manifest = json.loads(resolved.read_text(encoding="utf-8"))
    label_counts: dict[str, int] = {}
    for item in list(manifest.get("samples") or []):
        label = str(item.get("label") or "").strip()
        if not label:
            continue
        label_counts[label] = label_counts.get(label, 0) + 1
    return {
        "path": str(resolved),
        "sample_count": sum(label_counts.values()),
        "label_counts": label_counts,
    }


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


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    if not 0 < args.confidence <= 1 or any(value is not None and not 0 <= value <= 1 for value in (args.min_recall, args.min_precision)):
        parser.error("confidence must be in (0,1]; precision/recall gates must be in [0,1]")
    if not args.dry_run and not args.evaluation_set:
        parser.error("real evaluation requires --evaluation-set; implicit model training data is not used")
    quality_policy = None
    if args.quality_policy:
        quality_policy = validate_quality_policy(json.loads(Path(args.quality_policy).read_text(encoding="utf-8-sig")))

    model_path = Path(args.model).resolve()
    if not model_path.exists():
        raise SystemExit(f"Model file does not exist: {model_path}")

    output_root = Path(args.output_root).resolve()
    output_root.mkdir(parents=True, exist_ok=True)
    metrics_path = output_root / f"{args.model_name}-metrics.json"

    metrics = {
        "model_name": args.model_name,
        "model_path": str(model_path),
        "evaluated_at": datetime.now(UTC).isoformat(),
        "evaluation_set": _summarize_evaluation_set(Path(args.evaluation_set) if args.evaluation_set else None),
        "dry_run": bool(args.dry_run),
        "model_sha256": file_sha256(model_path),
    }
    model_labels = None

    if args.dry_run:
        metrics.update(
            {
                "mAP50": 0.0,
                "precision": 0.0,
                "recall": 0.0,
            }
        )
    else:
        _allow_ultralytics_safe_globals()
        from ultralytics import YOLO

        evaluator = YOLO(str(model_path))
        names = evaluator.names
        model_labels = list(names.values()) if isinstance(names, dict) else list(names)

        def predict(frame):
            outputs = evaluator.predict(frame, conf=0.001, iou=0.45, device=args.device, verbose=False)
            return [{"label": names[int(box.cls[0])], "confidence": float(box.conf[0]),
                     "bbox": list(map(float, box.xyxy[0]))}
                    for output in outputs for box in output.boxes
                    if normalize_visual_label(names[int(box.cls[0])])]

        metrics.update(evaluate_manifest(args.evaluation_set, predict, names, split=args.split, confidence=args.confidence))

    checks = {name: metrics[name] >= threshold for name, threshold in
              (("recall", args.min_recall), ("precision", args.min_precision)) if threshold is not None}
    metrics["gate"] = {"enabled": bool(checks), "ready": bool(checks) and all(checks.values()) and not args.dry_run,
                       "checks": checks}
    if quality_policy is not None:
        metrics["gate"] = evaluate_image_quality_gate(metrics, quality_policy)
        for name, passed in checks.items():
            metrics["gate"]["checks"].append({"key": name, "actual": metrics[name], "passed": passed})
            if not passed:
                metrics["gate"]["blocked_checks"].append(name)
        metrics["gate"]["ready"] = metrics["gate"]["ready"] and all(checks.values())

    metrics_path.write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")

    if not args.no_register:
        register_visual_model(
            registry_root=args.registry_root,
            model_name=args.model_name,
            model_path=model_path,
            labels=model_labels,
            metrics_path=metrics_path,
            evaluation_report_path=metrics_path,
            source_dataset_path=args.evaluation_set,
            stage=args.stage,
        )

    print(json.dumps({"model_name": args.model_name, "metrics_path": str(metrics_path), "stage": args.stage, "dry_run": bool(args.dry_run)}, ensure_ascii=False, indent=2))
    return 1 if metrics["gate"]["enabled"] and not metrics["gate"]["ready"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
