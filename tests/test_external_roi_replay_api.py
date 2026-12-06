import json
from pathlib import Path

from fastapi.testclient import TestClient

import main
from backend.models.config import SystemConfig


def _seed_runtime_config(tmp_path: Path) -> tuple[Path, SystemConfig]:
    config_path = tmp_path / "system.json"
    model_path = tmp_path / "model.pt"
    model_path.write_bytes(b"model")
    config = SystemConfig(
        db_path=str(tmp_path / "monitor.db"),
        model_path=str(model_path),
        log_path=str(tmp_path / "logs"),
        backup_path=str(tmp_path / "backups"),
        auth_enabled=False,
        enable_voice=False,
        enable_push=False,
    )
    config.save(str(config_path))
    return config_path, config


def test_external_roi_replay_report_endpoint_returns_report_and_artifacts(tmp_path, monkeypatch):
    config_path, runtime_config = _seed_runtime_config(tmp_path)
    monkeypatch.setenv("MONITOR_CONFIG_PATH", str(config_path))
    monkeypatch.setattr(main.SystemConfig, "load", classmethod(lambda cls, filepath: runtime_config))

    captured = {}

    def fake_run_external_roi_replay(args):
        captured["args"] = args
        return {
            "ok": True,
            "checked_at": "2026-07-13T00:00:00+00:00",
            "sample_set": "external-roi-service-synthetic-v1",
            "summary": {
                "total": 3,
                "passed": 3,
                "failed": 0,
                "service_errors": 0,
                "local_compare_enabled": True,
                "local_compare_total": 3,
                "local_compare_passed": 3,
                "local_compare_failed": 0,
                "local_compare_unavailable": 0,
                "local_compare_agreement": 3,
                "local_compare_disagreement": 0,
                "local_compare_coverage_rate": 1.0,
                "local_compare_agreement_rate": 1.0,
                "local_compare_quality_gate": {"enabled": True, "ready": True},
            },
            "failures": [],
        }

    def fake_write_report(report, output_dir):
        captured["output_dir"] = output_dir
        target = Path(output_dir)
        target.mkdir(parents=True, exist_ok=True)
        json_path = target / "external-roi-service-replay-report.json"
        markdown_path = target / "external-roi-service-replay-report.md"
        json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        markdown_path.write_text("# report", encoding="utf-8")
        return {"json": str(json_path), "markdown": str(markdown_path)}

    monkeypatch.setattr(main, "run_external_roi_replay", fake_run_external_roi_replay)
    monkeypatch.setattr(main, "write_external_roi_replay_report", fake_write_report)

    with TestClient(main.app) as client:
        response = client.post("/api/system/external-roi/replay-report", json={})

    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    assert body["summary"]["total"] == 3
    assert body["artifacts"]["json"].endswith("external-roi-service-replay-report.json")
    assert captured["args"].include_local is True
    assert captured["args"].per_sample is True
    assert captured["output_dir"].endswith("external-roi-service-replay")
    main.db_service = None
    main.alarm_service = None
    main.camera_service = None
    main.sensor_service = None
    main.voice_service = None
    main.push_service = None
    main.config = None
    main.manager.active_connections.clear()


def test_external_roi_replay_report_download_returns_latest_report(tmp_path, monkeypatch):
    config_path, runtime_config = _seed_runtime_config(tmp_path)
    report_root = tmp_path / "logs" / "external-roi-service-replay"
    report_root.mkdir(parents=True, exist_ok=True)
    report_path = report_root / "external-roi-service-replay-report.json"
    report_path.write_text(json.dumps({"ok": True, "summary": {"total": 1}}), encoding="utf-8")
    monkeypatch.setenv("MONITOR_CONFIG_PATH", str(config_path))
    monkeypatch.setattr(main.SystemConfig, "load", classmethod(lambda cls, filepath: runtime_config))

    with TestClient(main.app) as client:
        response = client.get("/api/system/external-roi/replay-report/download")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    assert "attachment" in response.headers["content-disposition"]
    assert response.json()["ok"] is True
    main.db_service = None
    main.alarm_service = None
    main.camera_service = None
    main.sensor_service = None
    main.voice_service = None
    main.push_service = None
    main.config = None
    main.manager.active_connections.clear()
