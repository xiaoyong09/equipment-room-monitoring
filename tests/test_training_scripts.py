import json
import subprocess
import sys
from pathlib import Path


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
        cwd=Path(__file__).resolve().parents[1],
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
        cwd=Path(__file__).resolve().parents[1],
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
    manifest_path = Path(__file__).resolve().parents[1] / "samples" / "vision-eval" / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    labels = {item["label"] for item in manifest["samples"]}

    assert {"fire", "smoke", "water", "intrusion"}.issubset(labels)
    for item in manifest["samples"]:
        image_path = manifest_path.parent / item["image"]
        assert image_path.exists(), f"missing sample image: {image_path}"
        assert item.get("split") in {"smoke", "validation"}
