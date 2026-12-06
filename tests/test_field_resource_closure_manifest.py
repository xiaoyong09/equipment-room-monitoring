import json
from pathlib import Path

from backend.models.config import SystemConfig
import scripts.field_resource_closure_manifest as closure


def test_field_resource_closure_marks_missing_evidence_external_required(tmp_path, monkeypatch):
    monkeypatch.delenv("MONITOR_POSTGRESQL_DATABASE_URL", raising=False)
    monkeypatch.delenv("MONITOR_GATEWAY_PROTOCOL_PLUGIN_DIR", raising=False)
    config_path = tmp_path / "config" / "system.json"

    result = closure.collect_field_resource_closure(project_root=tmp_path, config_path=config_path)

    assert result["ready"] is False
    assert result["summary"]["external_required"] == 5
    statuses = {item["id"]: item["status"] for item in result["items"]}
    assert statuses["postgresql_runtime_smoke"] == "external_required"
    postgresql_item = next(item for item in result["items"] if item["id"] == "postgresql_runtime_smoke")
    assert "run_postgresql_smoke_docker.py" in postgresql_item["alternative_command"]
    assert statuses["gateway_protocol_validation"] == "external_required"
    assert statuses["external_roi_replay"] == "external_required"
    assert statuses["field_configuration_audit"] == "external_required"
    assert statuses["field_enhanced_acceptance"] == "external_required"

    artifacts = closure.write_report(result, tmp_path / "out")
    assert Path(artifacts["json_report_path"]).exists()
    assert Path(artifacts["markdown_report_path"]).exists()


def test_field_resource_closure_reports_ready_when_all_evidence_passes(tmp_path, monkeypatch):
    monkeypatch.setenv("MONITOR_GATEWAY_PROTOCOL_PLUGIN_DIR", str(tmp_path / "plugins"))
    monkeypatch.setenv("MONITOR_POSTGRESQL_DATABASE_URL", "postgresql://monitor:secret@127.0.0.1:5432/monitor")
    config_path = tmp_path / "config" / "system.json"
    config_path.parent.mkdir(parents=True)
    SystemConfig(database_backend="postgresql", database_url="postgresql://monitor:secret@127.0.0.1:5432/monitor").save(str(config_path))

    smoke_path = tmp_path / "logs" / "postgresql-runtime-smoke" / "postgresql-runtime-smoke-report.json"
    smoke_path.parent.mkdir(parents=True)
    smoke_path.write_text(json.dumps({"ok": True, "checked": ["alarms"]}), encoding="utf-8")

    external_roi_path = tmp_path / "logs" / "external-roi-service-replay" / "external-roi-service-replay-report.json"
    external_roi_path.parent.mkdir(parents=True)
    external_roi_path.write_text(
        json.dumps(
            {
                "ok": True,
                "summary": {
                    "local_compare_quality_gate": {
                        "enabled": True,
                        "ready": True,
                        "coverage_rate": 1.0,
                        "agreement_rate": 1.0,
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    field_path = tmp_path / "logs" / "field-enhanced-acceptance" / "field-enhanced-acceptance-report.json"
    field_path.parent.mkdir(parents=True)
    field_path.write_text(
        json.dumps(
            {
                "ready": True,
                "field_ready": True,
                "external_required": False,
                "steps": [
                    {"id": "gateway_protocol_validation", "status": "pass"},
                ],
            }
        ),
        encoding="utf-8",
    )
    configuration_audit_path = tmp_path / "logs" / "field-configuration-audit" / "field-configuration-audit.json"
    configuration_audit_path.parent.mkdir(parents=True)
    configuration_audit_path.write_text(
        json.dumps({"ready": True, "summary": {"pass": 6, "external_required": 0, "total": 6}}),
        encoding="utf-8",
    )

    result = closure.collect_field_resource_closure(project_root=tmp_path, config_path=config_path)

    assert result["ready"] is True
    assert result["summary"]["pass"] == 5
    assert result["summary"]["fail"] == 0
    assert result["summary"]["external_required"] == 0
    markdown = closure.render_markdown_report(result)
    assert "Field Resource Closure Manifest" in markdown
    assert "PostgreSQL runtime CRUD smoke" in markdown
