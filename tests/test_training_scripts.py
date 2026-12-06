import json
import importlib.util
import subprocess
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _load_fire_smoke_import_module():
    script_path = PROJECT_ROOT / "scripts" / "import_fire_smoke_yolo_dataset.py"
    spec = importlib.util.spec_from_file_location("import_fire_smoke_yolo_dataset", script_path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _load_roboflow_import_module():
    script_path = PROJECT_ROOT / "scripts" / "import_roboflow_universe_yolo_dataset.py"
    spec = importlib.util.spec_from_file_location("import_roboflow_universe_yolo_dataset", script_path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _load_script_module(script_name: str, module_name: str):
    script_path = PROJECT_ROOT / "scripts" / script_name
    spec = importlib.util.spec_from_file_location(module_name, script_path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_train_visual_model_script_validates_dataset_and_writes_registry_metadata(tmp_path):
    dataset_root = tmp_path / "dataset"
    dataset_root.mkdir(parents=True)
    data_yaml = dataset_root / "data.yaml"
    data_yaml.write_text(
        "\n".join(
            [
                f"path: {dataset_root.as_posix()}",
                "train: images/train",
                "val: images/train",
                'names: ["fire", "smoke"]',
            ]
        ),
        encoding="utf-8",
    )

    registry_root = tmp_path / "registry"
    output_root = tmp_path / "training-output"

    result = subprocess.run(
        [
            sys.executable,
            "scripts/train_visual_model.py",
            "--dataset",
            str(data_yaml),
            "--model-name",
            "fire-smoke-v1",
            "--output-root",
            str(output_root),
            "--registry-root",
            str(registry_root),
            "--stage",
            "pilot",
            "--dry-run",
        ],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        timeout=300,
    )

    assert result.returncode == 0
    body = json.loads(result.stdout)
    assert Path(body["model_path"]).exists()
    assert body["model_name"] == "fire-smoke-v1"
    assert body["dry_run"] is True

    registry = json.loads((registry_root / "index.json").read_text(encoding="utf-8"))
    assert registry["active_model"] == "fire-smoke-v1"
    assert registry["active_stage"] == "pilot"
    assert registry["models"]["fire-smoke-v1"]["labels"] == ["fire", "smoke"]
    assert registry["models"]["fire-smoke-v1"]["stage"] == "pilot"
    assert Path(registry["models"]["fire-smoke-v1"]["training_output_dir"]).exists()
    assert Path(registry["models"]["fire-smoke-v1"]["labels_path"]).exists()


def test_train_visual_model_parser_accepts_ultralytics_training_options():
    script = _load_script_module("train_visual_model.py", "train_visual_model")
    args = script.build_parser().parse_args(
        [
            "--dataset",
            "data.yaml",
            "--model-name",
            "fire-smoke-v1",
            "--epochs",
            "3",
            "--imgsz",
            "416",
            "--batch",
            "2",
            "--device",
            "cpu",
            "--workers",
            "0",
        ]
    )

    assert args.epochs == 3
    assert args.imgsz == 416
    assert args.batch == 2
    assert args.device == "cpu"
    assert args.workers == 0


def test_train_visual_model_writes_ultralytics_yaml_with_resolved_dataset_root(tmp_path):
    script = _load_script_module("train_visual_model.py", "train_visual_model")
    dataset_root = tmp_path / "dataset"
    dataset_root.mkdir()
    data_yaml = dataset_root / "data.yaml"
    data_yaml.write_text(
        "\n".join(["path: .", "train: images/train", "val: images/val", 'names: ["fire", "smoke"]']),
        encoding="utf-8",
    )

    generated = script._write_ultralytics_dataset_yaml(data_yaml, ["fire", "smoke"])
    payload = generated.read_text(encoding="utf-8")

    assert f"path: {dataset_root.as_posix()}" in payload
    assert "train: images/train" in payload
    assert "val: images/val" in payload


def test_evaluate_visual_model_script_writes_metrics_json(tmp_path):
    model_path = tmp_path / "models" / "fire-smoke-v1.pt"
    model_path.parent.mkdir(parents=True)
    model_path.write_bytes(b"trained-model")

    registry_root = tmp_path / "registry"
    output_root = tmp_path / "evaluation-output"

    result = subprocess.run(
        [
            sys.executable,
            "scripts/evaluate_visual_model.py",
            "--model",
            str(model_path),
            "--model-name",
            "fire-smoke-v1",
            "--output-root",
            str(output_root),
            "--registry-root",
            str(registry_root),
            "--evaluation-set",
            str(Path("samples") / "vision-eval" / "manifest.json"),
            "--stage",
            "production",
            "--dry-run",
        ],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        timeout=300,
    )

    assert result.returncode == 0
    body = json.loads(result.stdout)
    metrics_path = Path(body["metrics_path"])
    assert metrics_path.exists()
    metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
    assert metrics["model_name"] == "fire-smoke-v1"
    assert metrics["dry_run"] is True
    assert metrics["evaluation_set"]["sample_count"] >= 4
    assert {"fire", "smoke", "water", "intrusion"}.issubset(set(metrics["evaluation_set"]["label_counts"]))

    registry = json.loads((registry_root / "index.json").read_text(encoding="utf-8"))
    assert registry["models"]["fire-smoke-v1"]["stage"] == "production"
    assert registry["models"]["fire-smoke-v1"]["metrics_path"] == str(metrics_path)
    assert registry["models"]["fire-smoke-v1"]["evaluation_report_path"] == str(metrics_path)


def test_generic_vision_eval_fixture_covers_required_classes():
    manifest_path = PROJECT_ROOT / "samples" / "vision-eval" / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    labels = {item["label"] for item in manifest["samples"]}
    sources = {item.get("source") for item in manifest["samples"]}

    assert {"fire", "smoke", "water", "intrusion"}.issubset(labels)
    assert "field_deidentified" in sources
    for item in manifest["samples"]:
        image_path = manifest_path.parent / item["image"]
        assert image_path.exists(), f"missing sample image: {image_path}"
        assert item.get("split") in {"smoke", "validation"}


def test_append_vision_eval_sample_imports_deidentified_field_image(tmp_path):
    manifest_path = tmp_path / "manifest.json"
    image_root = tmp_path / "images"
    source_image = tmp_path / "source.png"
    manifest_path.write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "name": "tmp-eval",
                "labels": ["fire", "smoke", "water", "intrusion"],
                "samples": [],
            }
        ),
        encoding="utf-8",
    )
    source_image.write_bytes(
        bytes.fromhex(
            "89504e470d0a1a0a0000000d4948445200000001000000010802000000907753de0000000c4944415408d763f8ffff3f0005fe02fea73581e40000000049454e44ae426082"
        )
    )

    result = subprocess.run(
        [
            sys.executable,
            "scripts/append_vision_eval_sample.py",
            "--manifest",
            str(manifest_path),
            "--image-root",
            str(image_root),
            "--source-image",
            str(source_image),
            "--sample-id",
            "field_water_999",
            "--label",
            "water",
            "--split",
            "validation",
            "--bbox",
            "0,0,1,1",
        ],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        timeout=300,
    )

    assert result.returncode == 0
    body = json.loads(result.stdout)
    imported_image = manifest_path.parent / body["image"]
    assert imported_image.exists()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["samples"][0]["id"] == "field_water_999"
    assert manifest["samples"][0]["source"] == "field_deidentified"


def test_import_fire_smoke_yolo_dataset_writes_project_ready_manifest_and_yaml(tmp_path):
    module = _load_fire_smoke_import_module()
    source_root = tmp_path / "source"
    for split in ("train", "valid"):
        (source_root / split / "images").mkdir(parents=True)
        (source_root / split / "labels").mkdir(parents=True)
        (source_root / split / "images" / f"{split}-sample.jpg").write_bytes(b"image")
        (source_root / split / "labels" / f"{split}-sample.txt").write_text(
            "0 0.5 0.5 0.25 0.25\n",
            encoding="utf-8",
        )

    def fake_downloader(remote_path: str, destination: Path) -> None:
        source_path = source_root / remote_path
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(source_path.read_bytes())

    files_by_split = {
        "train": [
            "train/images/train-sample.jpg",
            "train/labels/train-sample.txt",
        ],
        "valid": [
            "valid/images/valid-sample.jpg",
            "valid/labels/valid-sample.txt",
        ],
    }

    result = module.import_dataset(
        output_root=tmp_path / "datasets",
        dataset_name="fire-smoke-test",
        repo_id="example/fire-smoke",
        revision="main",
        files_by_split=files_by_split,
        downloader=fake_downloader,
        overwrite=False,
    )

    dataset_root = Path(result["dataset_root"])
    assert (dataset_root / "images" / "train" / "train-sample.jpg").exists()
    assert (dataset_root / "labels" / "val" / "valid-sample.txt").exists()
    data_yaml = (dataset_root / "data.yaml").read_text(encoding="utf-8")
    assert "train: images/train" in data_yaml
    assert "val: images/val" in data_yaml
    assert 'names: ["fire", "smoke"]' in data_yaml
    manifest = json.loads((dataset_root / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["source_repo"] == "example/fire-smoke"
    assert manifest["splits"]["train"]["pairs"] == 1
    assert manifest["splits"]["val"]["pairs"] == 1


def test_import_roboflow_universe_dataset_normalizes_to_project_layout(tmp_path):
    module = _load_roboflow_import_module()
    export_root = tmp_path / "export"
    (export_root / "train" / "images").mkdir(parents=True)
    (export_root / "train" / "labels").mkdir(parents=True)
    (export_root / "valid" / "images").mkdir(parents=True)
    (export_root / "valid" / "labels").mkdir(parents=True)
    (export_root / "test" / "images").mkdir(parents=True)
    (export_root / "test" / "labels").mkdir(parents=True)
    (export_root / "train" / "images" / "train1.jpg").write_bytes(b"train")
    (export_root / "train" / "labels" / "train1.txt").write_text("0 0.5 0.5 0.2 0.2\n", encoding="utf-8")
    (export_root / "valid" / "images" / "val1.jpg").write_bytes(b"val")
    (export_root / "valid" / "labels" / "val1.txt").write_text("1 0.5 0.5 0.2 0.2\n", encoding="utf-8")
    (export_root / "test" / "images" / "test1.jpg").write_bytes(b"test")
    (export_root / "test" / "labels" / "test1.txt").write_text("0 0.5 0.5 0.2 0.2\n", encoding="utf-8")
    data_yaml = export_root / "data.yaml"
    data_yaml.write_text(
        "\n".join(
            [
                "train: train/images",
                "val: valid/images",
                "test: test/images",
                'names: ["fire", "smoke"]',
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    dataset_root = tmp_path / "dataset"
    normalized_yaml, metadata = module._normalize_dataset_layout(data_yaml, dataset_root)

    assert normalized_yaml.exists()
    assert metadata["labels"] == ["fire", "smoke"]
    assert (dataset_root / "images" / "train" / "train1.jpg").exists()
    assert (dataset_root / "labels" / "train" / "train1.txt").exists()
    assert (dataset_root / "images" / "val" / "val1.jpg").exists()
    assert (dataset_root / "labels" / "val" / "val1.txt").exists()
    assert (dataset_root / "images" / "test" / "test1.jpg").exists()
    assert (dataset_root / "labels" / "test" / "test1.txt").exists()


def test_import_roboflow_universe_dataset_rejects_missing_fire_smoke_labels(tmp_path):
    module = _load_roboflow_import_module()
    export_root = tmp_path / "export"
    export_root.mkdir()
    data_yaml = export_root / "data.yaml"
    data_yaml.write_text('names: ["flame"]\n', encoding="utf-8")

    try:
        module._normalize_dataset_layout(data_yaml, tmp_path / "dataset")
    except ValueError as exc:
        assert "fire/smoke classes" in str(exc)
    else:
        raise AssertionError("expected missing fire/smoke label validation to fail")


def test_bootstrap_fire_smoke_model_pipeline_builds_import_and_train_flow(monkeypatch, tmp_path):
    script = _load_script_module("bootstrap_fire_smoke_model.py", "bootstrap_fire_smoke_model")
    args = script.build_parser().parse_args(
        [
            "--workspace",
            "nautilus",
            "--project",
            "smoke-and-fire",
            "--version",
            "3",
            "--dataset-name",
            "rf-fire-smoke",
            "--model-name",
            "fire-smoke-rf-v3",
            "--dataset-output-root",
            str(tmp_path / "datasets"),
            "--model-output-root",
            str(tmp_path / "models"),
            "--registry-root",
            str(tmp_path / "registry"),
            "--stage",
            "pilot",
            "--base-model",
            str(tmp_path / "yolov8n.pt"),
            "--epochs",
            "5",
            "--imgsz",
            "512",
            "--batch",
            "4",
            "--workers",
            "2",
            "--device",
            "cpu",
            "--overwrite-dataset",
            "--dry-run",
        ]
    )

    calls = []

    def fake_run_json_command(command, cwd):
        calls.append((command, cwd))
        if "import_roboflow_universe_yolo_dataset.py" in command[1]:
            return {
                "dataset_root": str(tmp_path / "datasets" / "rf-fire-smoke"),
                "data_yaml": str(tmp_path / "datasets" / "rf-fire-smoke" / "data.yaml"),
            }
        return {
            "model_name": "fire-smoke-rf-v3",
            "model_path": str(tmp_path / "models" / "fire-smoke-rf-v3" / "weights" / "best.pt"),
            "stage": "pilot",
        }

    monkeypatch.setattr(script, "_run_json_command", fake_run_json_command)
    result = script.bootstrap_pipeline(args)

    assert len(calls) == 2
    assert "import_roboflow_universe_yolo_dataset.py" in calls[0][0][1]
    assert "--workspace" in calls[0][0]
    assert "train_visual_model.py" in calls[1][0][1]
    assert "--dataset" in calls[1][0]
    assert result["pipeline"]["model_name"] == "fire-smoke-rf-v3"
    assert result["pipeline"]["dry_run"] is True


def test_bootstrap_fire_smoke_model_pipeline_supports_huggingface_source(monkeypatch, tmp_path):
    script = _load_script_module("bootstrap_fire_smoke_model.py", "bootstrap_fire_smoke_model_hf")
    args = script.build_parser().parse_args(
        [
            "--source",
            "huggingface",
            "--repo-id",
            "example/fire-smoke-dataset",
            "--revision",
            "main",
            "--dataset-name",
            "hf-fire-smoke",
            "--model-name",
            "fire-smoke-hf-v1",
            "--dataset-output-root",
            str(tmp_path / "datasets"),
            "--model-output-root",
            str(tmp_path / "models"),
            "--registry-root",
            str(tmp_path / "registry"),
            "--dry-run",
        ]
    )

    calls = []

    def fake_run_json_command(command, cwd):
        calls.append((command, cwd))
        if "import_fire_smoke_yolo_dataset.py" in command[1]:
            return {
                "dataset_root": str(tmp_path / "datasets" / "hf-fire-smoke"),
                "data_yaml": str(tmp_path / "datasets" / "hf-fire-smoke" / "data.yaml"),
            }
        return {
            "model_name": "fire-smoke-hf-v1",
            "model_path": str(tmp_path / "models" / "fire-smoke-hf-v1" / "weights" / "best.pt"),
            "stage": "pilot",
        }

    monkeypatch.setattr(script, "_run_json_command", fake_run_json_command)
    result = script.bootstrap_pipeline(args)

    assert "import_fire_smoke_yolo_dataset.py" in calls[0][0][1]
    assert "--repo-id" in calls[0][0]
    assert result["pipeline"]["source"] == "huggingface"
    assert result["pipeline"]["repo_id"] == "example/fire-smoke-dataset"
