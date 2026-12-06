from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


DEFAULT_OUTPUT_ROOT = PROJECT_ROOT / "data" / "vision-datasets"
DEFAULT_WORKSPACE = "nautilus"
DEFAULT_PROJECT = "smoke-and-fire"
DEFAULT_VERSION = 1
DEFAULT_DATASET_NAME = "roboflow-smoke-and-fire-nautilus"
DEFAULT_MODEL_NAME = "fire-smoke-nautilus-v1"
DEFAULT_HF_REPO_ID = "betasecond/jimei-fire-smoke-yolo-dataset"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Bootstrap a fire/smoke model from Roboflow Universe and train it locally.")
    parser.add_argument("--source", choices=["roboflow", "huggingface"], default="roboflow", help="Dataset source provider.")
    parser.add_argument("--workspace", default=DEFAULT_WORKSPACE, help="Roboflow workspace slug.")
    parser.add_argument("--project", default=DEFAULT_PROJECT, help="Roboflow project slug.")
    parser.add_argument("--version", type=int, default=DEFAULT_VERSION, help="Roboflow dataset version.")
    parser.add_argument("--format", default="yolov8", help="Roboflow export format.")
    parser.add_argument("--repo-id", default=DEFAULT_HF_REPO_ID, help="Hugging Face dataset repo id when --source=huggingface.")
    parser.add_argument("--revision", default="main", help="Hugging Face dataset revision when --source=huggingface.")
    parser.add_argument("--dataset-name", default=DEFAULT_DATASET_NAME, help="Local dataset folder name.")
    parser.add_argument("--model-name", default=DEFAULT_MODEL_NAME, help="Logical model name to register.")
    parser.add_argument("--dataset-output-root", default=str(DEFAULT_OUTPUT_ROOT), help="Directory for imported datasets.")
    parser.add_argument("--model-output-root", default=str(PROJECT_ROOT / "assets" / "models" / "registry"), help="Training output root.")
    parser.add_argument("--registry-root", default=str(PROJECT_ROOT / "assets" / "models" / "registry"), help="Registry directory.")
    parser.add_argument("--stage", choices=["pilot", "production"], default="pilot", help="Activation stage.")
    parser.add_argument("--base-model", default=str(PROJECT_ROOT / "assets" / "models" / "yolov8n.pt"), help="Base YOLO model path.")
    parser.add_argument("--epochs", type=int, default=100, help="Training epochs.")
    parser.add_argument("--imgsz", type=int, default=640, help="Training image size.")
    parser.add_argument("--batch", type=int, default=16, help="Training batch size.")
    parser.add_argument("--device", default="", help="Training device.")
    parser.add_argument("--workers", type=int, default=8, help="Training workers.")
    parser.add_argument("--api-key", default="", help="Optional Roboflow API key. Falls back to ROBOFLOW_API_KEY.")
    parser.add_argument("--overwrite-dataset", action="store_true", help="Replace existing imported dataset.")
    parser.add_argument("--dry-run", action="store_true", help="Skip actual training and write placeholder weights.")
    return parser


def _run_json_command(command: list[str], cwd: Path) -> dict:
    completed = subprocess.run(command, cwd=cwd, capture_output=True, text=True, timeout=1800)
    if completed.returncode != 0:
        raise RuntimeError(f"Command failed ({completed.returncode}): {' '.join(command)}\nSTDOUT:\n{completed.stdout}\nSTDERR:\n{completed.stderr}")
    try:
        return json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Command did not return JSON: {' '.join(command)}\nSTDOUT:\n{completed.stdout}") from exc


def bootstrap_pipeline(args: argparse.Namespace) -> dict:
    if args.source == "roboflow":
        import_command = [
            sys.executable,
            "scripts/import_roboflow_universe_yolo_dataset.py",
            "--workspace",
            args.workspace,
            "--project",
            args.project,
            "--version",
            str(args.version),
            "--format",
            args.format,
            "--dataset-name",
            args.dataset_name,
            "--output-root",
            args.dataset_output_root,
        ]
        if args.api_key:
            import_command.extend(["--api-key", args.api_key])
        if args.overwrite_dataset:
            import_command.append("--overwrite")
    else:
        import_command = [
            sys.executable,
            "scripts/import_fire_smoke_yolo_dataset.py",
            "--repo-id",
            args.repo_id,
            "--revision",
            args.revision,
            "--dataset-name",
            args.dataset_name,
            "--output-root",
            args.dataset_output_root,
        ]
        if args.overwrite_dataset:
            import_command.append("--overwrite")

    import_result = _run_json_command(import_command, PROJECT_ROOT)
    dataset_yaml = str(Path(import_result["data_yaml"]).resolve())

    train_command = [
        sys.executable,
        "scripts/train_visual_model.py",
        "--dataset",
        dataset_yaml,
        "--model-name",
        args.model_name,
        "--output-root",
        args.model_output_root,
        "--registry-root",
        args.registry_root,
        "--stage",
        args.stage,
        "--base-model",
        args.base_model,
        "--epochs",
        str(args.epochs),
        "--imgsz",
        str(args.imgsz),
        "--batch",
        str(args.batch),
        "--workers",
        str(args.workers),
    ]
    if args.device:
        train_command.extend(["--device", args.device])
    if args.dry_run:
        train_command.append("--dry-run")

    train_result = _run_json_command(train_command, PROJECT_ROOT)
    return {
        "dataset": import_result,
        "training": train_result,
        "pipeline": {
            "source": args.source,
            "workspace": args.workspace,
            "project": args.project,
            "repo_id": args.repo_id,
            "version": args.version,
            "model_name": args.model_name,
            "stage": args.stage,
            "dry_run": bool(args.dry_run),
        },
    }


def main() -> int:
    args = build_parser().parse_args()
    result = bootstrap_pipeline(args)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
