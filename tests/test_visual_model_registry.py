import json
import os
from pathlib import Path


def _write_ready_gate_evidence(root: Path, model_name: str, labels: list[str]):
    metrics_path = root / "metrics" / f"{model_name}.json"
    replay_path = root / "logs" / model_name / "roi-sample-replay-report.json"
    coverage_path = root / "logs" / model_name / "field-roi-coverage-summary.json"
    metrics_path.parent.mkdir(parents=True, exist_ok=True)
    replay_path.parent.mkdir(parents=True, exist_ok=True)
    coverage_path.parent.mkdir(parents=True, exist_ok=True)
    metrics_path.write_text(
        json.dumps(
            {
                "evaluation_set": {
                    "sample_count": max(8, len(labels) * 4),
                    "label_counts": {label: 4 for label in labels},
                },
                "mAP50": 0.82,
                "precision": 0.9,
                "recall": 0.87,
                "field_evaluation": {
                    "source": "field",
                    "sample_count": 8,
                    "label_counts": {"fire": 4, "smoke": 4},
                    "recall": 0.96,
                    "false_alarms_per_camera_day": 0.2,
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    replay_path.write_text(
        json.dumps(
            {
                "ok": True,
                "summary": {"total": 27, "passed": 27, "failed": 0, "skipped": 0},
                "metrics": {
                    "total": 27,
                    "evaluated": 27,
                    "passed": 27,
                    "failed": 0,
                    "skipped": 0,
                    "pass_rate": 1.0,
                    "by_roi_type": {
                        "indicator": {"pass_rate": 1.0},
                        "meter": {"pass_rate": 1.0},
                        "switch": {"pass_rate": 1.0},
                        "water_leak": {"pass_rate": 1.0},
                    },
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    coverage_path.write_text(
        json.dumps(
            {
                "summary": {
                    "total_samples": 27,
                    "roi_type_count": 4,
                    "coverage_gap_count": 0,
                    "sample_pool_issue_count": 0,
                }
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return metrics_path, replay_path, coverage_path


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
    metrics_a, replay_a, coverage_a = _write_ready_gate_evidence(tmp_path / "gate-a", "fire-smoke-v1", ["fire", "smoke"])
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
        metrics_path=metrics_a,
        field_replay_report_path=replay_a,
        field_coverage_report_path=coverage_a,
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


def test_visual_model_registry_builds_registration_gate_from_field_reports(tmp_path):
    from backend.models.model_registry import load_visual_model_registry, register_visual_model

    project_root = tmp_path / "project"
    registry_root = project_root / "assets" / "models" / "registry"
    model_path = project_root / "assets" / "models" / "multi-risk-v1.pt"
    metrics_path = project_root / "assets" / "models" / "metrics" / "multi-risk-v1.json"
    replay_path = project_root / "logs" / "roi-sample-replay" / "roi-sample-replay-report.json"
    coverage_path = project_root / "logs" / "field-roi-coverage" / "field-roi-coverage-summary.json"

    model_path.parent.mkdir(parents=True)
    metrics_path.parent.mkdir(parents=True)
    replay_path.parent.mkdir(parents=True)
    coverage_path.parent.mkdir(parents=True)
    model_path.write_bytes(b"model")
    metrics_path.write_text(
        json.dumps(
            {
                "evaluation_set": {
                    "sample_count": 8,
                    "label_counts": {
                        "fire": 2,
                        "smoke": 2,
                        "water": 2,
                        "person": 2,
                    },
                },
                "mAP50": 0.82,
                "precision": 0.91,
                "recall": 0.87,
                "field_evaluation": {
                    "source": "field",
                    "sample_count": 8,
                    "label_counts": {"fire": 4, "smoke": 4},
                    "recall": 0.96,
                    "false_alarms_per_camera_day": 0.2,
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    replay_path.write_text(
        json.dumps(
            {
                "ok": True,
                "summary": {"total": 27, "passed": 27, "failed": 0, "skipped": 1},
                "metrics": {
                    "total": 27,
                    "evaluated": 26,
                    "passed": 26,
                    "failed": 0,
                    "skipped": 1,
                    "pass_rate": 1.0,
                    "by_roi_type": {
                        "indicator": {"pass_rate": 1.0},
                        "meter": {"pass_rate": 1.0},
                        "switch": {"pass_rate": 1.0},
                        "water_leak": {"pass_rate": 1.0},
                    },
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    coverage_path.write_text(
        json.dumps(
            {
                "summary": {
                    "total_samples": 27,
                    "roi_type_count": 4,
                    "coverage_gap_count": 0,
                    "sample_pool_issue_count": 0,
                }
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    registry = register_visual_model(
        registry_root=registry_root,
        model_name="multi-risk-v1",
        model_path=model_path,
        labels=["fire", "smoke", "water", "person"],
        metrics_path=metrics_path,
        field_replay_report_path=replay_path,
        field_coverage_report_path=coverage_path,
        stage="pilot",
    )
    entry = registry["models"]["multi-risk-v1"]
    gate = entry["registration_gate"]
    checks = {item["key"]: item["status"] for item in gate["checks"]}

    assert gate["ready"] is True
    assert gate["status"] == "ready"
    assert checks == {
        "evaluation_sample_count": "pass",
        "label_coverage": "pass",
        "evaluation_performance": "pass",
        "fire_smoke_field_evaluation": "pass",
        "field_replay": "pass",
        "field_coverage": "pass",
    }
    assert gate["summary"]["missing_labels"] == []
    assert entry["labels"] == ["fire", "smoke", "water_leak", "intrusion"]
    assert entry["field_replay_report_path"] == str(replay_path.resolve())
    assert entry["field_coverage_report_path"] == str(coverage_path.resolve())

    saved_payload = json.loads((registry_root / "index.json").read_text(encoding="utf-8"))
    assert "registration_gate" not in saved_payload["models"]["multi-risk-v1"]
    loaded_registry = load_visual_model_registry(registry_root)
    assert loaded_registry["active_entry"]["registration_gate"]["ready"] is True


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


def test_visual_model_registry_blocks_unready_production_activation(tmp_path):
    from backend.models.model_registry import load_visual_model_registry, register_visual_model, set_active_visual_model

    registry_root = tmp_path / "registry"
    model_path = tmp_path / "models" / "pilot.pt"
    model_path.parent.mkdir(parents=True)
    model_path.write_bytes(b"model")

    register_visual_model(
        registry_root=registry_root,
        model_name="pilot-model",
        model_path=model_path,
        labels=["fire", "smoke"],
        stage="pilot",
    )

    pilot_registry = set_active_visual_model(registry_root, "pilot-model", stage="pilot")
    assert pilot_registry["active_model"] == "pilot-model"
    assert pilot_registry["active_stage"] == "pilot"

    try:
        set_active_visual_model(registry_root, "pilot-model", stage="production")
    except ValueError as exc:
        assert "registration gate" in str(exc)
    else:
        raise AssertionError("unready production activation should fail")

    registry = load_visual_model_registry(registry_root)
    assert registry["active_model"] == "pilot-model"
    assert registry["active_stage"] == "pilot"


def test_visual_model_registry_rejects_generic_roi_replay_as_fire_smoke_field_evidence(tmp_path):
    from backend.models.model_registry import register_visual_model, set_active_visual_model

    registry_root = tmp_path / "registry"
    model_path = tmp_path / "models" / "fire-smoke.pt"
    metrics_path = tmp_path / "metrics.json"
    model_path.parent.mkdir(parents=True)
    model_path.write_bytes(b"model")
    metrics_path.write_text(
        json.dumps(
            {
                "evaluation_set": {"sample_count": 8, "label_counts": {"fire": 4, "smoke": 4}},
                "mAP50": 0.9,
                "precision": 0.9,
                "recall": 0.9,
            }
        ),
        encoding="utf-8",
    )

    registry = register_visual_model(
        registry_root=registry_root,
        model_name="fire-smoke-no-field-evidence",
        model_path=model_path,
        labels=["fire", "smoke"],
        metrics_path=metrics_path,
        stage="pilot",
    )
    checks = {item["key"]: item["status"] for item in registry["models"]["fire-smoke-no-field-evidence"]["registration_gate"]["checks"]}

    assert checks["evaluation_performance"] == "pass"
    assert checks["fire_smoke_field_evaluation"] == "unknown"
    try:
        set_active_visual_model(registry_root, "fire-smoke-no-field-evidence", stage="production")
    except ValueError as exc:
        assert "fire_smoke_field_evaluation" in str(exc)
    else:
        raise AssertionError("production activation without dedicated fire/smoke field evidence should fail")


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
    prod_metrics_path, prod_replay_path, prod_coverage_path = _write_ready_gate_evidence(
        tmp_path / "prod-gate",
        "fire-smoke-prod",
        ["fire", "smoke"],
    )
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
        metrics_path=prod_metrics_path,
        field_replay_report_path=prod_replay_path,
        field_coverage_report_path=prod_coverage_path,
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
        assert activated.json()["config"]["fire_smoke_model_path"] == str(pilot_model)

        blocked = client.post(
            "/api/system/visual-models/activate",
            json={"model_name": "fire-smoke-pilot", "stage": "production"},
        )
        assert blocked.status_code == 400
        assert "registration gate" in blocked.json()["detail"]

        registry_payload = client.get("/api/system/visual-models")
        assert registry_payload.status_code == 200
        body = registry_payload.json()
        assert body["active_entry"]["model_name"] == "fire-smoke-pilot"
        assert body["active_entry"]["metrics"]["mAP50"] == 0.82

        rolled_back = client.post("/api/system/visual-models/rollback")
        assert rolled_back.status_code == 200
        assert rolled_back.json()["active_model"] == "fire-smoke-prod"
        assert rolled_back.json()["config"]["visual_model_stage"] == "production"
        assert rolled_back.json()["config"]["fire_smoke_model_path"] == str(production_model)

        release_records = client.get("/api/system/visual-models/releases")
        assert release_records.status_code == 200
        records = release_records.json()["items"]
        assert [item["action"] for item in records[:2]] == ["rollback", "activate"]
        assert records[0]["model_name"] == "fire-smoke-prod"
        assert records[0]["previous_model_name"] == "fire-smoke-pilot"
        assert records[0]["rollback_source_model"] == "fire-smoke-prod"
        assert records[1]["model_name"] == "fire-smoke-pilot"
        assert records[1]["stage"] == "pilot"
        assert records[1]["previous_model_name"] == "fire-smoke-prod"

        pilot_records = client.get("/api/system/visual-models/releases", params={"model_name": "fire-smoke-pilot"})
        assert pilot_records.status_code == 200
        assert len(pilot_records.json()["items"]) == 1
    main.config = None


def test_register_visual_model_package_script_registers_complete_package(tmp_path):
    import subprocess
    import sys

    package_root = tmp_path / "package" / "fire-smoke-water-v3"
    registry_root = tmp_path / "registry"
    config_path = tmp_path / "config" / "system.json"
    model_path = package_root / "weights" / "best.pt"
    labels_path = package_root / "labels.json"
    metrics_path = package_root / "evaluation" / "metrics.json"
    report_path = package_root / "evaluation" / "report.md"
    replay_path = tmp_path / "logs" / "package-replay" / "roi-sample-replay-report.json"
    coverage_path = tmp_path / "logs" / "package-coverage" / "field-roi-coverage-summary.json"
    model_path.parent.mkdir(parents=True)
    metrics_path.parent.mkdir(parents=True)
    replay_path.parent.mkdir(parents=True)
    coverage_path.parent.mkdir(parents=True)
    model_path.write_bytes(b"model")
    labels_path.write_text(json.dumps(["fire", "smoke", "water", "intrusion"], ensure_ascii=False), encoding="utf-8")
    metrics_path.write_text(
        json.dumps(
            {
                "evaluation_set": {
                    "sample_count": 8,
                    "label_counts": {"fire": 2, "smoke": 2, "water": 2, "intrusion": 2},
                },
                "mAP50": 0.77,
                "precision": 0.8,
                "recall": 0.86,
                "field_evaluation": {
                    "source": "field",
                    "sample_count": 8,
                    "label_counts": {"fire": 4, "smoke": 4},
                    "recall": 0.96,
                    "false_alarms_per_camera_day": 0.2,
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    report_path.write_text("# Evaluation Report\n", encoding="utf-8")
    replay_path.write_text(
        json.dumps(
            {
                "ok": True,
                "summary": {"total": 27, "passed": 27, "failed": 0, "skipped": 0},
                "metrics": {
                    "total": 27,
                    "evaluated": 27,
                    "passed": 27,
                    "failed": 0,
                    "skipped": 0,
                    "pass_rate": 1.0,
                    "by_roi_type": {
                        "indicator": {"pass_rate": 1.0},
                        "meter": {"pass_rate": 1.0},
                        "switch": {"pass_rate": 1.0},
                        "water_leak": {"pass_rate": 1.0},
                    },
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    coverage_path.write_text(
        json.dumps(
            {"summary": {"total_samples": 27, "roi_type_count": 4, "coverage_gap_count": 0, "sample_pool_issue_count": 0}},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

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
            "--field-replay-report",
            str(replay_path),
            "--field-coverage-report",
            str(coverage_path),
            "--registry-root",
            str(registry_root),
            "--activate",
        ],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        timeout=300,
        env={**os.environ, "MONITOR_CONFIG_PATH": str(config_path)},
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

    config_payload = json.loads(config_path.read_text(encoding="utf-8"))
    assert config_payload["visual_model_name"] == "fire-smoke-water-v3"
    assert config_payload["visual_model_path"] == str(model_path.resolve())
    assert config_payload["visual_model_stage"] == "production"
    assert config_payload["visual_model_labels"] == ["fire", "smoke", "water_leak", "intrusion"]
    assert config_payload["visual_model_metrics_path"] == str(metrics_path.resolve())
    assert config_payload["model_path"] == str(model_path.resolve())
    assert config_payload["fire_smoke_model_path"] == str(model_path.resolve())


def test_register_visual_model_package_script_reports_blocked_production_activation(tmp_path):
    import subprocess
    import sys

    package_root = tmp_path / "package" / "fire-smoke-unready"
    registry_root = tmp_path / "registry"
    config_path = tmp_path / "config" / "system.json"
    model_path = package_root / "weights" / "best.pt"
    labels_path = package_root / "labels.json"
    metrics_path = package_root / "evaluation" / "metrics.json"
    model_path.parent.mkdir(parents=True)
    metrics_path.parent.mkdir(parents=True)
    model_path.write_bytes(b"model")
    labels_path.write_text(json.dumps(["fire", "smoke"], ensure_ascii=False), encoding="utf-8")
    metrics_path.write_text(
        json.dumps(
            {
                "evaluation_set": {
                    "sample_count": 1,
                    "label_counts": {"fire": 1},
                },
                "mAP50": 0.5,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    result = subprocess.run(
        [
            sys.executable,
            "scripts/register_visual_model_package.py",
            "--package-root",
            str(package_root),
            "--model-name",
            "fire-smoke-unready",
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
        env={**os.environ, "MONITOR_CONFIG_PATH": str(config_path)},
    )

    assert result.returncode != 0
    body = json.loads(result.stdout)
    assert body["ok"] is False
    assert body["activated"] is False
    assert body["config_updated"] is False
    assert body["activation_readiness"]["ready"] is False
    assert body["activation_readiness"]["requires_registration_gate"] is True
    assert "evaluation_sample_count" in body["production_activation_block_text"]
    assert "label_coverage" in body["production_activation_block_text"]
    assert "field_replay" in body["production_activation_block_text"]
    assert body["registration_gate"]["status"] == "blocked"
    assert not config_path.exists()
