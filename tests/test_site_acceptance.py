import json
from pathlib import Path

from fastapi.testclient import TestClient

import main
from backend.api.routers import health as health_router
from backend.core.security import hash_password
from backend.models.config import SystemConfig
from scripts.site_acceptance import render_markdown_report, run_site_acceptance, write_report


def _reset_main_state():
    main.db_service = None
    main.alarm_service = None
    main.camera_service = None
    main.sensor_service = None
    main.voice_service = None
    main.push_service = None
    main.config = None
    main.manager.active_connections.clear()


def test_run_site_acceptance_reports_success_for_core_authenticated_flow(tmp_path, monkeypatch):
    db_path = tmp_path / "monitor.db"
    model_path = tmp_path / "model.pt"
    model_path.write_bytes(b"model")

    config = SystemConfig(
        db_path=str(db_path),
        model_path=str(model_path),
        use_gpu=False,
        enable_voice=False,
        enable_push=False,
        auth_enabled=True,
        auth_username="admin",
        auth_password_hash=hash_password("Monitor@123456"),
        session_secret="site-acceptance-secret",
    )

    monkeypatch.setattr(main.SystemConfig, "load", classmethod(lambda cls, filepath: config))
    monkeypatch.setattr(
        main,
        "collect_delivery_readiness",
        lambda runtime_config, config_path: {
            "ready": True,
            "checked_at": "2026-05-06T00:00:00+00:00",
            "checks": {
                "model_exists": True,
                "frontend_build_current": True,
                "auth_enabled": True,
            },
            "issues": [],
        },
    )
    monkeypatch.setattr(
        health_router,
        "collect_delivery_readiness",
        lambda runtime_config, config_path: {
            "ready": True,
            "checked_at": "2026-05-06T00:00:00+00:00",
            "checks": {
                "model_exists": True,
                "frontend_build_current": True,
                "auth_enabled": True,
            },
            "issues": [],
        },
    )

    with TestClient(main.app) as client:
        report = run_site_acceptance(
            client=client,
            base_url="http://testserver",
            username="admin",
            password="Monitor@123456",
        )

    assert report["auth_enabled"] is True
    assert report["summary"]["fail"] == 0
    assert report["overall_status"] == "manual_pending"
    check_status = {item["id"]: item["status"] for item in report["checks"]}
    assert check_status["http.health"] == "pass"
    assert check_status["http.ready"] == "pass"
    assert check_status["http.root"] == "pass"
    assert check_status["http.docs"] == "pass"
    assert check_status["auth.login"] == "pass"
    assert check_status["api.cameras"] == "pass"
    assert check_status["api.sensors"] == "pass"
    assert check_status["api.gateways"] == "pass"
    assert check_status["api.audio_sources"] == "pass"
    assert check_status["api.alarms"] == "pass"
    assert any(item["id"] == "manual.voice_audible" for item in report["manual_items"])
    assert any(item["id"] == "manual.camera_commissioning" for item in report["manual_items"])
    assert any(item["id"] == "manual.audio_monitoring" for item in report["manual_items"])
    manual_gateway = next(item for item in report["manual_items"] if item["id"] == "manual.sensor_gateway")
    assert manual_gateway["evidence_fields"] == [
        "operator",
        "confirmed_at",
        "gateway_id",
        "sensor_id",
        "gateway_online",
        "data_ready",
        "poll_ok",
        "protocol_confirmed",
        "register_map_confirmed",
        "last_value_ok",
        "note",
    ]
    manual_camera = next(item for item in report["manual_items"] if item["id"] == "manual.camera_commissioning")
    assert manual_camera["evidence_fields"] == [
        "operator",
        "confirmed_at",
        "camera_id",
        "snapshot_ok",
        "analysis_running",
        "start_error_checked",
        "roi_runtime_ok",
        "note",
    ]
    manual_audio = next(item for item in report["manual_items"] if item["id"] == "manual.audio_monitoring")
    assert manual_audio["evidence_fields"] == [
        "operator",
        "confirmed_at",
        "audio_source_id",
        "linked_camera_id",
        "stream_probe_ok",
        "attempted_sources_checked",
        "preview_stream_matches_probe",
        "resolved_stream_source",
        "attempted_streams_screenshot",
        "baseline_ready",
        "monitoring_started",
        "audible_source_confirmed",
        "note",
    ]
    manual_voice = next(item for item in report["manual_items"] if item["id"] == "manual.voice_audible")
    assert manual_voice["evidence_fields"] == [
        "operator",
        "confirmed_at",
        "playback_target",
        "host_tts",
        "audible",
        "main_flow_unblocked",
        "note",
    ]

    _reset_main_state()


def test_run_site_acceptance_voice_test_records_runtime_status(tmp_path, monkeypatch):
    db_path = tmp_path / "monitor.db"
    model_path = tmp_path / "model.pt"
    model_path.write_bytes(b"model")

    class VoiceStatusService:
        def start(self):
            return None

        def stop(self):
            return None

        def test(self):
            return None

        def get_status(self):
            return {
                "enabled": True,
                "engine_available": False,
                "queue_size": 1,
                "last_requested_at": "2026-05-23T08:00:00+00:00",
                "last_completed_at": "",
                "last_error": "TTS engine unavailable",
                "volume": 0.8,
            }

    config = SystemConfig(
        db_path=str(db_path),
        model_path=str(model_path),
        use_gpu=False,
        enable_voice=True,
        tts_enabled=True,
        enable_push=False,
        auth_enabled=False,
    )

    monkeypatch.setattr(main.SystemConfig, "load", classmethod(lambda cls, filepath: config))
    monkeypatch.setattr(main, "VoiceService", lambda enabled=True, volume=0.8: VoiceStatusService())
    monkeypatch.setattr(
        health_router,
        "collect_delivery_readiness",
        lambda runtime_config, config_path: {
            "ready": True,
            "checked_at": "2026-05-23T00:00:00+00:00",
            "checks": {"model_exists": True},
            "issues": [],
        },
    )

    with TestClient(main.app) as client:
        report = run_site_acceptance(
            client=client,
            base_url="http://testserver",
            run_voice_test=True,
        )

    voice_check = next(item for item in report["checks"] if item["id"] == "api.voice_test")
    assert voice_check["status"] == "warn"
    assert "engine_available" in voice_check["detail"]
    assert "TTS engine unavailable" in voice_check["detail"]

    _reset_main_state()


def test_run_site_acceptance_can_execute_field_e2e_flow(tmp_path, monkeypatch):
    db_path = tmp_path / "monitor.db"
    model_path = tmp_path / "model.pt"
    model_path.write_bytes(b"model")

    config = SystemConfig(
        db_path=str(db_path),
        model_path=str(model_path),
        use_gpu=False,
        enable_voice=False,
        enable_push=False,
        auth_enabled=True,
        auth_username="admin",
        auth_password_hash=hash_password("Monitor@123456"),
        session_secret="site-acceptance-secret",
    )

    monkeypatch.setattr(main.SystemConfig, "load", classmethod(lambda cls, filepath: config))
    monkeypatch.setattr(
        health_router,
        "collect_delivery_readiness",
        lambda runtime_config, config_path: {
            "ready": True,
            "checked_at": "2026-05-23T00:00:00+00:00",
            "checks": {"model_exists": True},
            "issues": [],
        },
    )

    with TestClient(main.app) as client:
        report = run_site_acceptance(
            client=client,
            base_url="http://testserver",
            username="admin",
            password="Monitor@123456",
            run_field_e2e=True,
        )

    check_status = {item["id"]: item["status"] for item in report["checks"]}
    for check_id in (
        "e2e.create_camera",
        "e2e.apply_template",
        "e2e.roi_preview",
        "e2e.trigger_alarm",
        "e2e.alarm_detail",
        "e2e.export_report",
    ):
        assert check_status[check_id] == "pass"

    assert report["field_e2e"]["camera_id"]
    assert report["field_e2e"]["alarm_id"]
    assert report["field_e2e"]["diagnostics_archive_path"]
    assert report["summary"]["fail"] == 0

    _reset_main_state()


def test_run_site_acceptance_fails_cleanly_when_auth_required_but_password_missing(tmp_path, monkeypatch):
    db_path = tmp_path / "monitor.db"
    model_path = tmp_path / "model.pt"
    model_path.write_bytes(b"model")

    config = SystemConfig(
        db_path=str(db_path),
        model_path=str(model_path),
        use_gpu=False,
        enable_voice=False,
        enable_push=False,
        auth_enabled=True,
        auth_username="admin",
        auth_password_hash=hash_password("Monitor@123456"),
        session_secret="site-acceptance-secret",
    )

    monkeypatch.setattr(main.SystemConfig, "load", classmethod(lambda cls, filepath: config))

    with TestClient(main.app) as client:
        report = run_site_acceptance(
            client=client,
            base_url="http://testserver",
            username="admin",
            password="",
        )

    check_status = {item["id"]: item["status"] for item in report["checks"]}
    assert check_status["auth.login"] == "fail"
    assert report["summary"]["fail"] >= 1
    assert report["overall_status"] == "fail"

    _reset_main_state()


def test_write_report_persists_json_and_markdown(tmp_path):
    report = {
        "base_url": "http://127.0.0.1:8000",
        "overall_status": "manual_pending",
        "summary": {"pass": 3, "fail": 0, "warn": 0, "manual_pending": 2, "skip": 0},
        "checks": [
            {
                "id": "http.health",
                "category": "http",
                "status": "pass",
                "summary": "Health endpoint returned healthy.",
                "detail": "",
            }
        ],
        "manual_items": [
            {
                "id": "manual.camera_live",
                "status": "manual_pending",
                "summary": "Confirm real camera stream and AI result.",
                "detail": "",
                "evidence_fields": ["operator", "confirmed_at", "camera_id", "snapshot_ok", "ai_result_ok", "note"],
                "evidence": {},
            }
        ],
        "field_e2e": {},
    }

    output = write_report(report, tmp_path)
    markdown = Path(output["markdown_path"]).read_text(encoding="utf-8")
    persisted = json.loads(Path(output["json_path"]).read_text(encoding="utf-8"))

    assert Path(output["json_path"]).exists()
    assert Path(output["markdown_path"]).exists()
    assert "manual.camera_live" in markdown
    assert "operator, confirmed_at, camera_id, snapshot_ok, ai_result_ok, note" in markdown
    assert "待人工确认" in markdown
    assert persisted["overall_status"] == "manual_pending"


def test_render_markdown_report_includes_summary_sections():
    report = {
        "base_url": "http://127.0.0.1:8000",
        "overall_status": "pass",
        "summary": {"pass": 5, "fail": 0, "warn": 0, "manual_pending": 1, "skip": 0},
        "checks": [
            {
                "id": "http.health",
                "category": "http",
                "status": "pass",
                "summary": "Health endpoint returned healthy.",
                "detail": "",
            }
        ],
        "manual_items": [
            {
                "id": "manual.voice_audible",
                "status": "manual_pending",
                "summary": "Confirm speaker output is audible.",
                "detail": "",
            },
            {
                "id": "manual.camera_commissioning",
                "status": "manual_pending",
                "summary": "Confirm camera snapshot, runtime, and start diagnostics.",
                "detail": "",
                "evidence_fields": ["camera_id", "snapshot_ok", "analysis_running"],
                "evidence": {},
            },
            {
                "id": "manual.sensor_gateway",
                "status": "manual_pending",
                "summary": "Confirm gateway online and sensor data ready.",
                "detail": "",
                "evidence_fields": ["gateway_id", "data_ready", "protocol_confirmed"],
                "evidence": {},
            },
            {
                "id": "manual.audio_monitoring",
                "status": "manual_pending",
                "summary": "Confirm audio stream, baseline, and monitoring.",
                "detail": "",
                "evidence_fields": [
                    "audio_source_id",
                    "stream_probe_ok",
                    "attempted_sources_checked",
                    "preview_stream_matches_probe",
                    "resolved_stream_source",
                    "attempted_streams_screenshot",
                    "baseline_ready",
                ],
                "evidence": {},
            },
        ],
        "acceptance_targets": {
            "fire_smoke_water": ["precision", "recall", "false_alarm_rate_per_8h", "first_alarm_latency_seconds"],
            "indicator": ["state_classification_accuracy", "continuous_stability_runs"],
            "meter": ["mean_absolute_error", "full_scale_error_percent"],
            "switch": ["state_classification_accuracy", "confusion_matrix"],
        },
    }

    markdown = render_markdown_report(report)

    assert "# 现场验收报告" in markdown
    assert "http.health" in markdown
    assert "manual.voice_audible" in markdown
    assert "manual.camera_commissioning" in markdown
    assert "manual.sensor_gateway" in markdown
    assert "manual.audio_monitoring" in markdown
    assert "总体状态" in markdown
    assert "识别专项验收指标" in markdown
    assert "false_alarm_rate_per_8h" in markdown
    assert "confusion_matrix" in markdown


def test_visual_acceptance_checklist_uses_task_specific_metrics():
    content = (
        Path(__file__).resolve().parents[1]
        / "docs"
        / "visual-recognition-acceptance-checklist.md"
    ).read_text(encoding="utf-8")

    assert "Fire / Smoke / Water" in content
    assert "Indicator State" in content
    assert "Meter Reading" in content
    assert "Switch Position" in content
    assert "precision" in content
    assert "mean absolute error" in content
    assert "confusion matrix" in content


def test_site_acceptance_report_format_mentions_split_acceptance_metrics():
    content = (
        Path(__file__).resolve().parents[1]
        / "docs"
        / "site-acceptance-report-format.md"
    ).read_text(encoding="utf-8")

    assert "识别任务专项指标" in content
    assert "火灾/烟雾/积水" in content
    assert "指示灯状态" in content
    assert "仪表读数" in content
    assert "开关档位" in content
    assert "ROI 回放" in content


def test_run_site_acceptance_includes_visual_model_evidence_when_configured(tmp_path, monkeypatch):
    db_path = tmp_path / "monitor.db"
    model_path = tmp_path / "models" / "fire-smoke-v2.pt"
    metrics_path = tmp_path / "models" / "metrics" / "fire-smoke-v2.json"
    export_root = tmp_path / "data" / "annotation-exports" / "fire-smoke-export"
    config_path = tmp_path / "config" / "system.json"
    model_path.parent.mkdir(parents=True)
    metrics_path.parent.mkdir(parents=True)
    export_root.mkdir(parents=True)
    config_path.parent.mkdir(parents=True)
    model_path.write_bytes(b"model")
    metrics_path.write_text(json.dumps({"mAP50": 0.81}), encoding="utf-8")
    (export_root / "data.yaml").write_text("names: ['fire','smoke']\n", encoding="utf-8")

    config = SystemConfig(
        db_path=str(db_path),
        model_path=str(model_path),
        visual_model_name="fire-smoke-v2",
        visual_model_path=str(model_path),
        visual_model_labels=["fire", "smoke"],
        visual_model_metrics_path=str(metrics_path),
        use_gpu=False,
        enable_voice=False,
        enable_push=False,
        auth_enabled=True,
        auth_username="admin",
        auth_password_hash=hash_password("Monitor@123456"),
        session_secret="site-acceptance-secret",
    )
    config.save(str(config_path))

    monkeypatch.setattr(main.SystemConfig, "load", classmethod(lambda cls, filepath: config))
    monkeypatch.setenv("MONITOR_CONFIG_PATH", str(config_path))

    with TestClient(main.app) as client:
        report = run_site_acceptance(
            client=client,
            base_url="http://testserver",
            username="admin",
            password="Monitor@123456",
        )

    assert report["visual_recognition"]["model_name"] == "fire-smoke-v2"
    assert report["visual_recognition"]["metrics_path"] == str(metrics_path)
    assert report["visual_recognition"]["dataset_export_path"] == str(export_root)

    check_status = {item["id"]: item["status"] for item in report["checks"]}
    assert check_status["visual.model_metadata"] == "pass"

    _reset_main_state()


def test_run_site_acceptance_includes_roi_replay_evidence_when_report_exists(tmp_path, monkeypatch):
    db_path = tmp_path / "monitor.db"
    model_path = tmp_path / "models" / "fire-smoke-v2.pt"
    config_path = tmp_path / "config" / "system.json"
    replay_root = tmp_path / "logs" / "roi-sample-replay"
    replay_root.mkdir(parents=True)
    model_path.parent.mkdir(parents=True)
    config_path.parent.mkdir(parents=True)
    model_path.write_bytes(b"model")

    replay_report = {
        "ok": True,
        "checked_at": "2026-05-01T00:00:00+00:00",
        "meter_error_report": {
            "mean_absolute_error": 1.25,
            "max_full_scale_error_percent": 1.5,
        },
        "state_accuracy_report": {
            "indicator": {"state_classification_accuracy": 1.0},
            "switch": {"state_classification_accuracy": 0.95, "confusion_matrix": {"auto": {"auto": 3}}},
            "water_leak": {"state_classification_accuracy": 1.0},
        },
        "coverage_summary": {
            "indicator": {
                "present_tags": ["fixed_camera", "state_transition"],
                "missing_recommended_tags": ["glare", "occlusion"],
            }
        },
    }
    (replay_root / "roi-sample-replay-report.json").write_text(
        json.dumps(replay_report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    config = SystemConfig(
        db_path=str(db_path),
        model_path=str(model_path),
        use_gpu=False,
        enable_voice=False,
        enable_push=False,
        auth_enabled=True,
        auth_username="admin",
        auth_password_hash=hash_password("Monitor@123456"),
        session_secret="site-acceptance-secret",
    )
    config.save(str(config_path))

    monkeypatch.setattr(main.SystemConfig, "load", classmethod(lambda cls, filepath: config))
    monkeypatch.setenv("MONITOR_CONFIG_PATH", str(config_path))

    with TestClient(main.app) as client:
        report = run_site_acceptance(
            client=client,
            base_url="http://testserver",
            username="admin",
            password="Monitor@123456",
        )

    roi_replay = report["visual_recognition"]["roi_replay"]
    assert roi_replay["report_path"].endswith("roi-sample-replay-report.json")
    assert roi_replay["checked_at"] == "2026-05-01T00:00:00+00:00"
    assert roi_replay["meter_mean_absolute_error"] == 1.25
    assert roi_replay["switch_state_classification_accuracy"] == 0.95
    assert roi_replay["coverage_gaps"]["indicator"] == ["glare", "occlusion"]
    check_status = {item["id"]: item["status"] for item in report["checks"]}
    assert check_status["visual.roi_replay"] == "pass"

    _reset_main_state()


def test_run_site_acceptance_warns_when_roi_replay_metrics_regress(tmp_path, monkeypatch):
    db_path = tmp_path / "monitor.db"
    model_path = tmp_path / "models" / "fire-smoke-v2.pt"
    config_path = tmp_path / "config" / "system.json"
    replay_root = tmp_path / "logs" / "roi-sample-replay"
    replay_root.mkdir(parents=True)
    model_path.parent.mkdir(parents=True)
    config_path.parent.mkdir(parents=True)
    model_path.write_bytes(b"model")

    replay_report = {
        "ok": True,
        "checked_at": "2026-05-01T00:00:00+00:00",
        "meter_error_report": {
            "mean_absolute_error": 4.5,
            "max_full_scale_error_percent": 6.2,
        },
        "state_accuracy_report": {
            "indicator": {"state_classification_accuracy": 0.8},
            "switch": {"state_classification_accuracy": 0.7, "confusion_matrix": {"auto": {"manual": 1}}},
            "water_leak": {"state_classification_accuracy": 0.75},
        },
        "coverage_summary": {},
    }
    (replay_root / "roi-sample-replay-report.json").write_text(
        json.dumps(replay_report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    config = SystemConfig(
        db_path=str(db_path),
        model_path=str(model_path),
        use_gpu=False,
        enable_voice=False,
        enable_push=False,
        auth_enabled=True,
        auth_username="admin",
        auth_password_hash=hash_password("Monitor@123456"),
        session_secret="site-acceptance-secret",
    )
    config.save(str(config_path))

    monkeypatch.setattr(main.SystemConfig, "load", classmethod(lambda cls, filepath: config))
    monkeypatch.setenv("MONITOR_CONFIG_PATH", str(config_path))

    with TestClient(main.app) as client:
        report = run_site_acceptance(
            client=client,
            base_url="http://testserver",
            username="admin",
            password="Monitor@123456",
        )

    check_status = {item["id"]: item["status"] for item in report["checks"]}
    assert check_status["visual.roi_replay"] == "warn"

    roi_replay_check = next(item for item in report["checks"] if item["id"] == "visual.roi_replay")
    assert "meter_mean_absolute_error" in roi_replay_check["detail"]
    assert "indicator_state_classification_accuracy" in roi_replay_check["detail"]

    _reset_main_state()


def test_render_markdown_report_includes_visual_recognition_section():
    report = {
        "base_url": "http://127.0.0.1:8000",
        "overall_status": "manual_pending",
        "summary": {"pass": 5, "fail": 0, "warn": 0, "manual_pending": 1, "skip": 0},
        "checks": [],
        "manual_items": [],
        "visual_recognition": {
            "model_name": "fire-smoke-v2",
            "metrics_path": "C:/metrics/fire-smoke-v2.json",
            "dataset_export_path": "C:/data/annotation-exports/fire-smoke-export",
            "roi_replay": {
                "report_path": "C:/logs/roi-sample-replay/roi-sample-replay-report.json",
                "checked_at": "2026-05-01T00:00:00+00:00",
                "meter_mean_absolute_error": 1.25,
                "meter_max_full_scale_error_percent": 1.5,
                "indicator_state_classification_accuracy": 1.0,
                "switch_state_classification_accuracy": 0.95,
                "water_leak_state_classification_accuracy": 1.0,
                "switch_confusion_matrix": {"auto": {"auto": 3}},
                "coverage_gaps": {"indicator": ["glare", "occlusion"]},
            },
        },
    }

    markdown = render_markdown_report(report)

    assert "## 视觉识别" in markdown
    assert "fire-smoke-v2" in markdown
    assert "annotation-exports" in markdown
    assert "ROI 回放证据" in markdown
    assert "meter_mean_absolute_error" in markdown
    assert "switch_state_classification_accuracy" in markdown
    assert "coverage_gaps" in markdown


def test_run_site_acceptance_handles_unreachable_service_with_fail_report():
    class FailingClient:
        def get(self, path):
            raise RuntimeError(f"cannot reach {path}")

        def post(self, path, json=None):
            raise RuntimeError(f"cannot reach {path}")

    report = run_site_acceptance(
        client=FailingClient(),
        base_url="http://127.0.0.1:8000",
        username="admin",
        password="password",
    )

    assert report["overall_status"] == "fail"
    assert report["summary"]["fail"] >= 4


def test_run_site_acceptance_handles_gateway_and_audio_api_checks_when_service_reachable(tmp_path, monkeypatch):
    db_path = tmp_path / "monitor.db"
    model_path = tmp_path / "model.pt"
    model_path.write_bytes(b"model")

    config = SystemConfig(
        db_path=str(db_path),
        model_path=str(model_path),
        use_gpu=False,
        enable_voice=False,
        enable_push=False,
        auth_enabled=False,
    )

    monkeypatch.setattr(main.SystemConfig, "load", classmethod(lambda cls, filepath: config))

    with TestClient(main.app) as client:
        report = run_site_acceptance(
            client=client,
            base_url="http://testserver",
        )

    check_status = {item["id"]: item["status"] for item in report["checks"]}
    assert check_status["api.gateways"] == "pass"
    assert check_status["api.audio_sources"] == "pass"

    _reset_main_state()
