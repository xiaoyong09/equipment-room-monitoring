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


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Evaluate or register metrics for a local visual model.")
    parser.add_argument("--model", required=True, help="Path to a trained visual model")
    parser.add_argument("--model-name", required=True, help="Logical model name")
    parser.add_argument("--output-root", default=str(PROJECT_ROOT / "assets" / "models" / "metrics"), help="Directory for metrics outputs")
    parser.add_argument("--registry-root", default=str(PROJECT_ROOT / "assets" / "models" / "registry"), help="Registry directory")
    parser.add_argument("--evaluation-set", default="", help="Optional visual evaluation manifest path")
    parser.add_argument("--stage", choices=["pilot", "production"], default="pilot", help="Registry stage for the evaluated model")
    parser.add_argument("--dry-run", action="store_true", help="Skip real evaluation and emit placeholder metrics")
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


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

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
    }

    if args.dry_run:
        metrics.update(
            {
                "mAP50": 0.0,
                "precision": 0.0,
                "recall": 0.0,
            }
        )
    else:
        from ultralytics import YOLO

        evaluator = YOLO(str(model_path))
        result = evaluator.val()
        metrics.update(
            {
                "mAP50": float(getattr(result.box, "map50", 0.0)),
                "precision": float(getattr(result.box, "mp", 0.0)),
                "recall": float(getattr(result.box, "mr", 0.0)),
            }
        )

    metrics_path.write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")

    register_visual_model(
        registry_root=args.registry_root,
        model_name=args.model_name,
        model_path=model_path,
        labels=None,
        metrics_path=metrics_path,
        evaluation_report_path=metrics_path,
        source_dataset_path="",
        stage=args.stage,
    )

    print(json.dumps({"model_name": args.model_name, "metrics_path": str(metrics_path), "stage": args.stage, "dry_run": bool(args.dry_run)}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
