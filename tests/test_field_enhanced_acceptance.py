from types import SimpleNamespace
from pathlib import Path

import scripts.field_enhanced_acceptance as drill


def _args(tmp_path, **overrides):
    values = {
        "config": str(tmp_path / "missing-system.json"),
        "registry_root": str(tmp_path / "registry"),
        "output_dir": str(tmp_path / "field-drill"),
        "allow_pilot": False,
        "postgresql_url": "",
        "gateway_plugin_dir": "",
        "external_roi_service_url": "",
        "external_roi_manifest": str(tmp_path / "external-roi-manifest.json"),
        "external_roi_timeout": 3.0,
        "external_roi_port": 0,
        "external_roi_per_sample": False,
        "start_external_roi_service": False,
        "visionos_service_dir": "",
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def test_field_enhanced_acceptance_marks_missing_field_resources_external_required(tmp_path, monkeypatch):
    monkeypatch.delenv("MONITOR_POSTGRESQL_DATABASE_URL", raising=False)
    monkeypatch.delenv("MONITOR_GATEWAY_PROTOCOL_PLUGIN_DIR", raising=False)
    monkeypatch.delenv("ROI_RECOGNITION_SERVICE_URL", raising=False)
    monkeypatch.setattr(
        drill,
        "collect_production_release_readiness",
        lambda **kwargs: {"ready": True, "summary": {}, "issues": [], "warnings": []},
    )
    monkeypatch.setattr(
        drill,
        "write_evidence_pack",
        lambda payload, output_dir: {"archive_path": str(Path(output_dir) / "evidence.zip")},
    )

    result = drill.run_field_enhanced_acceptance(_args(tmp_path))

    assert result["field_ready"] is True
    assert result["ready"] is False
    assert result["external_required"] is True
    assert result["summary"]["external_required"] == 3
    statuses = {step["id"]: step["status"] for step in result["steps"]}
    assert statuses["postgresql_runtime_smoke"] == "external_required"
    assert statuses["gateway_protocol_validation"] == "external_required"
    assert statuses["external_roi_replay"] == "external_required"
    assert statuses["production_release_evidence_pack"] == "pass"
    assert Path(result["artifacts"]["json_report_path"]).exists()
    assert Path(result["artifacts"]["markdown_report_path"]).exists()


def test_field_enhanced_acceptance_reports_ready_when_all_field_checks_pass(tmp_path, monkeypatch):
    plugin_dir = tmp_path / "gateway-plugin"
    plugin_dir.mkdir()
    manifest = tmp_path / "external-roi-manifest.json"
    manifest.write_text('{"schema_version": 1, "samples": []}', encoding="utf-8")

    monkeypatch.setattr(drill, "run_postgresql_smoke", lambda database_url: {"ok": True, "checked": ["alarms"]})
    monkeypatch.setattr(
        drill,
        "validate_gateway_protocol_plugin_package",
        lambda package_dir: {"ok": True, "plugin_dir": str(package_dir), "manifest_count": 1},
    )
    monkeypatch.setattr(
        drill,
        "run_external_roi_replay",
        lambda replay_args: {"ok": True, "summary": {"total": 1, "passed": 1}},
    )
    monkeypatch.setattr(
        drill,
        "write_external_roi_report",
        lambda payload, output_dir: {"json": str(Path(output_dir) / "external-roi-service-replay-report.json")},
    )
    monkeypatch.setattr(
        drill,
        "collect_production_release_readiness",
        lambda **kwargs: {"ready": True, "summary": {}, "issues": [], "warnings": []},
    )
    monkeypatch.setattr(
        drill,
        "write_evidence_pack",
        lambda payload, output_dir: {"archive_path": str(Path(output_dir) / "evidence.zip")},
    )

    result = drill.run_field_enhanced_acceptance(
        _args(
            tmp_path,
            postgresql_url="postgresql://monitor:secret@127.0.0.1:5432/monitor",
            gateway_plugin_dir=str(plugin_dir),
            external_roi_service_url="http://127.0.0.1:18080",
        )
    )

    assert result["ready"] is True
    assert result["field_ready"] is True
    assert result["external_required"] is False
    assert result["summary"]["pass"] == 4


def test_field_enhanced_acceptance_can_reuse_existing_external_evidence(tmp_path, monkeypatch):
    pg_report_dir = tmp_path / "logs" / "postgresql-runtime-smoke"
    pg_report_dir.mkdir(parents=True)
    pg_report = pg_report_dir / "postgresql-runtime-smoke-report.json"
    pg_report.write_text('{"ok": true, "checked": ["alarms"]}', encoding="utf-8")
    roi_report_dir = tmp_path / "logs" / "external-roi"
    roi_report_dir.mkdir(parents=True)
    roi_report = roi_report_dir / "external-roi-service-replay-report.json"
    roi_report.write_text(
        '{"ok": true, "summary": {"local_compare_quality_gate": {"ready": true}}}',
        encoding="utf-8",
    )
    plugin_dir = tmp_path / "gateway-plugin"
    plugin_dir.mkdir()

    monkeypatch.setattr(drill, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(
        drill,
        "validate_gateway_protocol_plugin_package",
        lambda package_dir: {"ok": True, "plugin_dir": str(package_dir), "manifest_count": 1},
    )
    monkeypatch.setattr(
        drill,
        "collect_production_release_readiness",
        lambda **kwargs: {"ready": True, "summary": {}, "issues": [], "warnings": []},
    )
    monkeypatch.setattr(
        drill,
        "write_evidence_pack",
        lambda payload, output_dir: {"archive_path": str(Path(output_dir) / "evidence.zip")},
    )

    result = drill.run_field_enhanced_acceptance(
        _args(
            tmp_path,
            gateway_plugin_dir=str(plugin_dir),
            reuse_postgresql_smoke_report=True,
            reuse_external_roi_report=True,
        )
    )

    assert result["ready"] is True
    statuses = {step["id"]: step["status"] for step in result["steps"]}
    assert statuses["postgresql_runtime_smoke"] == "pass"
    assert statuses["external_roi_replay"] == "pass"
