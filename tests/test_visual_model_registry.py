import json
from pathlib import Path


def test_visual_model_registry_can_register_and_activate_models(tmp_path):
    from backend.models.model_registry import (
        load_visual_model_registry,
        register_visual_model,
        rollback_visual_model,
        set_active_visual_model,
    )

    registry_root = tmp_path / "registry"
    model_a = tmp_path / "models" / "fire-smoke-v1.pt"
    model_b = tmp_path / "models" / "fire-smoke-v2.pt"
    metrics_b = tmp_path / "metrics" / "fire-smoke-v2.json"
    labels_b = tmp_path / "models" / "fire-smoke-v2-labels.json"
    training_output_b = tmp_path / "training" / "fire-smoke-v2"
    model_a.parent.mkdir(parents=True)
    metrics_b.parent.mkdir(parents=True)
    training_output_b.mkdir(parents=True)
    model_a.write_bytes(b"model-a")
    model_b.write_bytes(b"model-b")
    metrics_b.write_text('{"mAP50": 0.81}', encoding="utf-8")
    labels_b.write_text(json.dumps(["fire", "smoke"], ensure_ascii=False), encoding="utf-8")

    register_visual_model(
        registry_root=registry_root,
        model_name="fire-smoke-v1",
        model_path=model_a,
        labels=["fire", "smoke"],
        metrics_path=None,
        source_dataset_path="C:/datasets/fire-smoke-v1/data.yaml",
        stage="production",
    )
    register_visual_model(
        registry_root=registry_root,
        model_name="fire-smoke-v2",
        model_path=model_b,
        labels=["fire", "smoke"],
        labels_path=labels_b,
        metrics_path=metrics_b,
        evaluation_report_path=metrics_b,
        source_dataset_path="C:/datasets/fire-smoke-v2/data.yaml",
        training_output_dir=training_output_b,
        stage="pilot",
    )
    set_active_visual_model(registry_root=registry_root, model_name="fire-smoke-v2", stage="pilot")

    registry = load_visual_model_registry(registry_root)

    assert registry["active_model"] == "fire-smoke-v2"
    assert registry["active_stage"] == "pilot"
    assert len(registry["models"]) == 2
    assert registry["models"]["fire-smoke-v2"]["model_path"] == str(model_b.resolve())
    assert registry["models"]["fire-smoke-v2"]["labels_path"] == str(labels_b.resolve())
    assert registry["models"]["fire-smoke-v2"]["metrics_path"] == str(metrics_b.resolve())
    assert registry["models"]["fire-smoke-v2"]["evaluation_report_path"] == str(metrics_b.resolve())
    assert registry["models"]["fire-smoke-v2"]["training_output_dir"] == str(training_output_b.resolve())
    assert registry["models"]["fire-smoke-v2"]["stage"] == "pilot"

    rollback_registry = rollback_visual_model(registry_root)

    assert rollback_registry["active_model"] == "fire-smoke-v1"
    assert rollback_registry["active_stage"] == "production"
    assert rollback_registry["activation_history"][-1]["model_name"] == "fire-smoke-v2"


def test_visual_model_registry_rejects_invalid_stage(tmp_path):
    from backend.models.model_registry import register_visual_model

    model_path = tmp_path / "models" / "vision.pt"
    model_path.parent.mkdir(parents=True)
    model_path.write_bytes(b"model")

    try:
        register_visual_model(
            registry_root=tmp_path / "registry",
            model_name="vision",
            model_path=model_path,
            labels=["fire"],
            stage="qa",
        )
    except ValueError as exc:
        assert "stage" in str(exc).lower()
    else:
        raise AssertionError("invalid model stage should fail")


def test_visual_model_registry_api_can_activate_pilot_and_rollback(tmp_path, monkeypatch):
    import main
    from fastapi.testclient import TestClient
    from backend.models.config import SystemConfig
    from backend.models.model_registry import register_visual_model, set_active_visual_model

    config_path = tmp_path / "config" / "system.json"
    registry_root = tmp_path / "assets" / "models" / "registry"
    production_model = tmp_path / "assets" / "models" / "fire-smoke-prod.pt"
    pilot_model = tmp_path / "assets" / "models" / "fire-smoke-pilot.pt"
    metrics_path = tmp_path / "assets" / "models" / "metrics" / "fire-smoke-pilot.json"
    production_model.parent.mkdir(parents=True, exist_ok=True)
    metrics_path.parent.mkdir(parents=True, exist_ok=True)
    production_model.write_bytes(b"prod")
    pilot_model.write_bytes(b"pilot")
    metrics_path.write_text(json.dumps({"mAP50": 0.82, "precision": 0.9}), encoding="utf-8")

    runtime_config = SystemConfig(
        db_path=str(tmp_path / "monitor.db"),
        visual_model_name="fire-smoke-prod",
        visual_model_path=str(production_model),
        visual_model_stage="production",
        visual_model_labels=["fire", "smoke"],
        use_gpu=False,
    )
    runtime_config.save(str(config_path))
    monkeypatch.setenv("MONITOR_CONFIG_PATH", str(config_path))
    monkeypatch.setattr(main, "config", runtime_config)

    register_visual_model(
        registry_root=registry_root,
        model_name="fire-smoke-prod",
        model_path=production_model,
        labels=["fire", "smoke"],
        stage="production",
    )
    register_visual_model(
        registry_root=registry_root,
        model_name="fire-smoke-pilot",
        model_path=pilot_model,
        labels=["fire", "smoke", "water"],
        metrics_path=metrics_path,
        evaluation_report_path=metrics_path,
        stage="pilot",
    )
    set_active_visual_model(registry_root=registry_root, model_name="fire-smoke-prod", stage="production")

    with TestClient(main.app) as client:
        activated = client.post(
            "/api/system/visual-models/activate",
            json={"model_name": "fire-smoke-pilot", "stage": "pilot"},
        )
        assert activated.status_code == 200
        assert activated.json()["active_stage"] == "pilot"
        assert activated.json()["config"]["visual_model_stage"] == "pilot"

        registry_payload = client.get("/api/system/visual-models")
        assert registry_payload.status_code == 200
        body = registry_payload.json()
        assert body["active_entry"]["model_name"] == "fire-smoke-pilot"
        assert body["active_entry"]["metrics"]["mAP50"] == 0.82

        rolled_back = client.post("/api/system/visual-models/rollback")
        assert rolled_back.status_code == 200
        assert rolled_back.json()["active_model"] == "fire-smoke-prod"
        assert rolled_back.json()["config"]["visual_model_stage"] == "production"
    main.config = None


def test_register_visual_model_package_script_registers_complete_package(tmp_path):
    import subprocess
    import sys

    package_root = tmp_path / "package" / "fire-smoke-water-v3"
    registry_root = tmp_path / "registry"
    model_path = package_root / "weights" / "best.pt"
    labels_path = package_root / "labels.json"
    metrics_path = package_root / "evaluation" / "metrics.json"
    report_path = package_root / "evaluation" / "report.md"
    model_path.parent.mkdir(parents=True)
    metrics_path.parent.mkdir(parents=True)
    model_path.write_bytes(b"model")
    labels_path.write_text(json.dumps(["fire", "smoke", "water", "intrusion"], ensure_ascii=False), encoding="utf-8")
    metrics_path.write_text(json.dumps({"mAP50": 0.77, "precision": 0.8}, ensure_ascii=False), encoding="utf-8")
    report_path.write_text("# Evaluation Report\n", encoding="utf-8")

    result = subprocess.run(
        [
            sys.executable,
            "scripts/register_visual_model_package.py",
            "--package-root",
            str(package_root),
            "--model-name",
            "fire-smoke-water-v3",
            "--stage",
            "production",
            "--registry-root",
            str(registry_root),
            "--activate",
        ],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        timeout=300,
    )

    assert result.returncode == 0
    body = json.loads(result.stdout)
    assert body["model_name"] == "fire-smoke-water-v3"
    assert body["stage"] == "production"
    assert body["activated"] is True

    registry = json.loads((registry_root / "index.json").read_text(encoding="utf-8"))
    entry = registry["models"]["fire-smoke-water-v3"]
    assert registry["active_model"] == "fire-smoke-water-v3"
    assert entry["model_path"] == str(model_path.resolve())
    assert entry["labels_path"] == str(labels_path.resolve())
    assert entry["metrics_path"] == str(metrics_path.resolve())
    assert entry["evaluation_report_path"] == str(report_path.resolve())
    assert entry["training_output_dir"] == str(package_root.resolve())
    assert entry["labels"] == ["fire", "smoke", "water_leak", "intrusion"]
