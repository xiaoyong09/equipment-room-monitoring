import io
import json
import time
import zipfile
from pathlib import Path

from backend.models.alarm import AlarmType, create_system_alarm
from backend.models.config import SystemConfig
from backend.models.model_registry import register_visual_model, set_active_visual_model
from backend.services.alarm_service import AlarmService
from backend.services.database import DatabaseService


def _write_ready_gate_evidence(root: Path, model_name: str) -> tuple[Path, Path, Path]:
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
                    "sample_count": 8,
                    "label_counts": {"fire": 4, "smoke": 4},
                },
                "mAP50": 0.82,
                "precision": 0.90,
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
                    "by_roi_type": {"indicator": {"pass_rate": 1.0}},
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


def test_collect_production_release_readiness_blocks_non_production_active_model(tmp_path, monkeypatch):
    import scripts.verify_production_release as release_check

    project_root = tmp_path / "project"
    registry_root = project_root / "assets" / "models" / "registry"
    model_path = project_root / "assets" / "models" / "pilot.pt"
    model_path.parent.mkdir(parents=True, exist_ok=True)
    model_path.write_bytes(b"model")
    (project_root / "frontend" / "dist" / "index.html").parent.mkdir(parents=True, exist_ok=True)
    (project_root / "frontend" / "dist" / "index.html").write_text("<html>ui</html>", encoding="utf-8")
    (project_root / "frontend" / "dist" / "build-manifest.json").write_text(
        json.dumps({"source_hash": "ok"}),
        encoding="utf-8",
    )
    (project_root / "main.py").write_text("print('app')", encoding="utf-8")
    (project_root / "backend").mkdir(parents=True, exist_ok=True)
    (project_root / "backend" / "__init__.py").write_text("", encoding="utf-8")
    (project_root / "scripts").mkdir(parents=True, exist_ok=True)
    (project_root / "scripts" / "preflight_check.py").write_text("print('ok')", encoding="utf-8")
    (project_root / "config").mkdir(parents=True, exist_ok=True)
    SystemConfig(
        db_path="./data/monitor.db",
        model_path=str(model_path),
        auth_enabled=True,
        auth_username="admin",
        auth_password_hash="hash",
        session_secret="secret",
    ).save(str(project_root / "config" / "system.json"))

    register_visual_model(
        registry_root=registry_root,
        model_name="pilot-model",
        model_path=model_path,
        labels=["fire", "smoke"],
        stage="pilot",
    )
    set_active_visual_model(registry_root=registry_root, model_name="pilot-model", stage="pilot")
    monkeypatch.setattr(
        release_check,
        "collect_delivery_readiness",
        lambda config, config_path: {"ready": True, "checks": {}, "issues": []},
    )

    result = release_check.collect_production_release_readiness(
        config_path=project_root / "config" / "system.json",
        registry_root=registry_root,
        require_p2_operations_readiness=True,
    )

    assert result["ready"] is False
    failed_checks = {issue["check"] for issue in result["issues"]}
    assert "active_stage_is_production" in failed_checks
    assert "production_activation_ready" in failed_checks
    assert "p2_operations_readiness_exists" in failed_checks
    assert result["checks"]["preflight_ready"] is True
    assert result["checks"]["production_activation_ready"] is False


def test_production_release_parser_supports_strict_alarm_evidence_gate():
    import scripts.verify_production_release as release_check

    args = release_check.build_parser().parse_args(
        [
            "--require-alarm-evidence",
            "--require-field-configuration-audit",
            "--require-p1-recognition-readiness",
            "--require-p2-operations-readiness",
            "--require-shadow-evidence",
            "--require-operations-acceptance",
        ]
    )

    assert args.require_alarm_evidence is True
    assert args.require_field_configuration_audit is True
    assert args.require_p1_recognition_readiness is True
    assert args.require_p2_operations_readiness is True
    assert args.require_shadow_evidence is True
    assert args.require_operations_acceptance is True


def test_collect_production_release_readiness_accepts_ready_production_model(tmp_path, monkeypatch):
    import scripts.verify_production_release as release_check

    project_root = tmp_path / "project"
    registry_root = project_root / "assets" / "models" / "registry"
    model_path = project_root / "assets" / "models" / "production.pt"
    model_path.parent.mkdir(parents=True, exist_ok=True)
    model_path.write_bytes(b"model")
    (project_root / "frontend" / "dist" / "index.html").parent.mkdir(parents=True, exist_ok=True)
    (project_root / "frontend" / "dist" / "index.html").write_text("<html>ui</html>", encoding="utf-8")
    (project_root / "frontend" / "dist" / "build-manifest.json").write_text(
        json.dumps({"source_hash": "ok"}),
        encoding="utf-8",
    )
    (project_root / "main.py").write_text("print('app')", encoding="utf-8")
    (project_root / "backend").mkdir(parents=True, exist_ok=True)
    (project_root / "backend" / "__init__.py").write_text("", encoding="utf-8")
    (project_root / "scripts").mkdir(parents=True, exist_ok=True)
    (project_root / "scripts" / "preflight_check.py").write_text("print('ok')", encoding="utf-8")
    (project_root / "config").mkdir(parents=True, exist_ok=True)
    config_path = project_root / "config" / "system.json"
    SystemConfig(
        db_path="./data/monitor.db",
        model_path=str(model_path),
        visual_model_name="production-model",
        visual_model_path=str(model_path),
        visual_model_stage="production",
        visual_model_labels=["fire", "smoke"],
        auth_enabled=True,
        auth_username="admin",
        auth_password_hash="hash",
        session_secret="secret",
    ).save(str(config_path))
    db = DatabaseService(str(project_root / "data" / "monitor.db"))
    alarm_service = AlarmService(db)
    alarm = create_system_alarm(
        AlarmType.OTHER,
        title="field reviewed alarm",
        description="field closure evidence",
        source_id="field-review",
        source_name="field",
    )
    db.save_alarm(alarm)
    assert alarm_service.mark_false_positive(alarm.id, reviewer="qa-user", reason="glare", note="not real") is True
    assert alarm_service.add_evidence(
        alarm.id,
        evidence_type="snapshot",
        label="field snapshot",
        uri="/api/alarms/%s/image" % alarm.id,
        captured_by="qa-user",
    )
    metrics_path, replay_path, coverage_path = _write_ready_gate_evidence(project_root, "production-model")
    external_roi_report_path = project_root / "logs" / "external-roi-service-replay" / "external-roi-service-replay-report.json"
    external_roi_report_path.parent.mkdir(parents=True, exist_ok=True)
    external_roi_report_path.write_text(
        json.dumps(
            {
                "ok": True,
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
                    "local_compare_quality_gate": {
                        "enabled": True,
                        "ready": True,
                        "min_coverage_rate": 1.0,
                        "min_agreement_rate": 1.0,
                        "coverage_rate": 1.0,
                        "agreement_rate": 1.0,
                        "unavailable": 0,
                        "disagreement": 0,
                    },
                },
                "local_compare_enabled": True,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    field_acceptance_report_path = project_root / "logs" / "field-enhanced-acceptance" / "field-enhanced-acceptance-report.json"
    field_acceptance_report_path.parent.mkdir(parents=True, exist_ok=True)
    field_acceptance_report_path.write_text(
        json.dumps(
            {
                "schema_version": "field-enhanced-acceptance.v1",
                "ready": True,
                "field_ready": True,
                "external_required": False,
                "summary": {"pass": 4, "warn": 0, "fail": 0, "external_required": 0},
                "steps": [
                    {"id": "postgresql_runtime_smoke", "status": "pass"},
                    {"id": "gateway_protocol_validation", "status": "pass"},
                    {"id": "external_roi_replay", "status": "pass"},
                    {"id": "production_release_evidence_pack", "status": "pass"},
                ],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    closure_manifest_path = project_root / "logs" / "field-resource-closure" / "field-resource-closure-manifest.json"
    closure_manifest_path.parent.mkdir(parents=True, exist_ok=True)
    closure_manifest_path.write_text(
        json.dumps(
            {
                "schema_version": "field-resource-closure.v1",
                "ready": True,
                "summary": {"pass": 4, "warn": 0, "fail": 0, "external_required": 0},
                "items": [
                    {"id": "postgresql_runtime_smoke", "status": "pass"},
                    {"id": "gateway_protocol_validation", "status": "pass"},
                    {"id": "external_roi_replay", "status": "pass"},
                    {"id": "field_enhanced_acceptance", "status": "pass"},
                ],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    p1_readiness_path = project_root / "logs" / "p1-recognition-readiness" / "p1-recognition-readiness.json"
    p1_readiness_path.parent.mkdir(parents=True, exist_ok=True)
    p1_readiness_path.write_text(
        json.dumps(
            {
                "schema_version": "p1-recognition-readiness.v1",
                "ready": True,
                "external_required": False,
                "summary": {
                    "pass": 5,
                    "external_required": 0,
                    "fail": 0,
                    "total": 5,
                    "software_ready": True,
                    "field_ready": True,
                    "release_ready": True,
                },
                "capabilities": [],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    p2_readiness_path = project_root / "logs" / "p2-operations-readiness" / "p2-operations-readiness.json"
    p2_readiness_path.parent.mkdir(parents=True, exist_ok=True)
    p2_readiness_path.write_text(
        json.dumps(
            {
                "schema_version": "p2-operations-readiness.v1",
                "ready": True,
                "external_required": False,
                "summary": {
                    "pass": 15,
                    "external_required": 0,
                    "fail": 0,
                    "total": 15,
                    "monthly_ready": True,
                    "operations_ready": True,
                    "shadow_ready": True,
                    "rollback_ready": True,
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    register_visual_model(
        registry_root=registry_root,
        model_name="production-model",
        model_path=model_path,
        labels=["fire", "smoke"],
        metrics_path=metrics_path,
        field_replay_report_path=replay_path,
        field_coverage_report_path=coverage_path,
        stage="production",
    )
    set_active_visual_model(registry_root=registry_root, model_name="production-model", stage="production")
    monkeypatch.setattr(
        release_check,
        "collect_delivery_readiness",
        lambda config, config_path: {"ready": True, "checks": {}, "issues": []},
    )

    result = release_check.collect_production_release_readiness(
        config_path=config_path,
        registry_root=registry_root,
        require_p2_operations_readiness=True,
    )

    assert result["ready"] is True
    assert result["issues"] == []
    assert result["checks"]["preflight_ready"] is True
    assert result["checks"]["production_activation_ready"] is True
    assert result["checks"]["external_roi_compare_report_exists"] is True
    assert result["checks"]["external_roi_compare_ok"] is True
    assert result["checks"]["external_roi_compare_local_enabled"] is True
    assert result["checks"]["external_roi_compare_local_quality_gate_enabled"] is True
    assert result["checks"]["external_roi_compare_local_quality_gate_ready"] is True
    assert result["checks"]["external_roi_compare_total"] == 3
    assert result["checks"]["field_enhanced_acceptance_report_exists"] is True
    assert result["checks"]["field_enhanced_acceptance_ready"] is True
    assert result["checks"]["field_enhanced_acceptance_field_ready"] is True
    assert result["checks"]["field_enhanced_acceptance_external_required"] is False
    assert result["summary"]["field_enhanced_acceptance_pass"] == 4
    assert result["checks"]["field_resource_closure_manifest_exists"] is True
    assert result["checks"]["field_resource_closure_ready"] is True
    assert result["summary"]["field_resource_closure_pass"] == 4
    assert result["checks"]["p1_recognition_readiness_exists"] is True
    assert result["checks"]["p1_recognition_ready"] is True
    assert result["summary"]["p1_recognition_ready"] is True
    assert result["checks"]["p2_operations_readiness_exists"] is True
    assert result["checks"]["p2_operations_ready"] is True
    assert result["summary"]["p2_operations_ready"] is True
    assert result["checks"]["alarm_closure_stats_available"] is True
    assert result["checks"]["alarm_reviewed_total"] == 1
    assert result["checks"]["alarm_review_coverage_rate"] == 1.0
    assert result["checks"]["alarm_false_positive_total"] == 1
    assert result["checks"]["alarm_evidence_total"] == 1
    assert result["summary"]["alarm_evidence_total"] == 1
    assert result["phase_delivery"]["schema_version"] == "phase-delivery-status.v1"
    phase_map = {phase["id"]: phase for phase in result["phase_delivery"]["phases"]}
    assert {"phase1_baseline", "phase2_roi_stability", "phase3_alarm_closure", "phase4_ops_security", "phase5_platformization"}.issubset(phase_map)
    assert phase_map["phase2_roi_stability"]["status"] == "pass"
    assert any(item["id"] == "external_roi_compare_report_exists" for item in phase_map["phase2_roi_stability"]["items"])
    markdown = release_check.render_markdown_report(result)
    assert "Production Release Readiness" in markdown
    assert "`READY`" in markdown
    assert "Phase Delivery" in markdown

    unreviewed_alarm = create_system_alarm(
        AlarmType.OTHER,
        title="unreviewed alarm",
        description="coverage gate",
        source_id="field-unreviewed",
        source_name="field",
    )
    db.save_alarm(unreviewed_alarm)
    review_blocked = release_check.collect_production_release_readiness(
        config_path=config_path,
        registry_root=registry_root,
        require_alarm_evidence=True,
    )
    assert review_blocked["ready"] is False
    assert any(item["check"] == "alarm_review_coverage_rate" for item in review_blocked["issues"])

    assert alarm_service.mark_false_positive(
        unreviewed_alarm.id,
        reviewer="qa-user",
        reason="test",
        note="reviewed without evidence",
    ) is True
    evidence_blocked = release_check.collect_production_release_readiness(
        config_path=config_path,
        registry_root=registry_root,
        require_alarm_evidence=True,
    )
    assert evidence_blocked["checks"]["alarm_review_coverage_rate"] == 1.0
    assert evidence_blocked["checks"]["alarm_review_evidence_coverage_rate"] == 0.5
    assert any(item["check"] == "alarm_review_evidence_coverage_rate" for item in evidence_blocked["issues"])


def test_collect_production_release_readiness_warns_when_postgresql_live_probe_is_not_requested(tmp_path, monkeypatch):
    import scripts.verify_production_release as release_check

    project_root = tmp_path / "project"
    registry_root = project_root / "assets" / "models" / "registry"
    model_path = project_root / "assets" / "models" / "production.pt"
    model_path.parent.mkdir(parents=True, exist_ok=True)
    model_path.write_bytes(b"model")
    (project_root / "frontend" / "dist" / "index.html").parent.mkdir(parents=True, exist_ok=True)
    (project_root / "frontend" / "dist" / "index.html").write_text("<html>ui</html>", encoding="utf-8")
    (project_root / "frontend" / "dist" / "build-manifest.json").write_text(json.dumps({"source_hash": "ok"}), encoding="utf-8")
    (project_root / "main.py").write_text("print('app')", encoding="utf-8")
    (project_root / "backend").mkdir(parents=True, exist_ok=True)
    (project_root / "backend" / "__init__.py").write_text("", encoding="utf-8")
    (project_root / "scripts").mkdir(parents=True, exist_ok=True)
    (project_root / "scripts" / "preflight_check.py").write_text("print('ok')", encoding="utf-8")
    (project_root / "config").mkdir(parents=True, exist_ok=True)
    config_path = project_root / "config" / "system.json"
    SystemConfig(
        db_path="./data/monitor.db",
        model_path=str(model_path),
        database_backend="postgresql",
        database_url="postgresql://monitor:secret@db:5432/monitor",
        visual_model_name="production-model",
        visual_model_path=str(model_path),
        visual_model_stage="production",
        visual_model_labels=["fire", "smoke"],
        auth_enabled=True,
        auth_username="admin",
        auth_password_hash="hash",
        session_secret="secret",
    ).save(str(config_path))
    metrics_path, replay_path, coverage_path = _write_ready_gate_evidence(project_root, "production-model")
    external_roi_report_path = project_root / "logs" / "external-roi-service-replay" / "external-roi-service-replay-report.json"
    external_roi_report_path.parent.mkdir(parents=True, exist_ok=True)
    external_roi_report_path.write_text(json.dumps({"ok": True, "summary": {"total": 3, "passed": 3}, "local_compare_enabled": True}), encoding="utf-8")
    postgresql_smoke_report_path = project_root / "logs" / "postgresql-runtime-smoke" / "postgresql-runtime-smoke-report.json"
    postgresql_smoke_report_path.parent.mkdir(parents=True, exist_ok=True)
    postgresql_smoke_report_path.write_text(
        json.dumps(
            {
                "ok": True,
                "backend": "postgresql",
                "checked": [
                    "asset_sites",
                    "asset_rooms",
                    "asset_records",
                    "visual_model_release_records",
                    "alarms",
                        "work_orders",
                        "notification_events",
                        "audit_events",
                        "ops_health_refresh_jobs",
                    ],
                }
            ),
        encoding="utf-8",
    )
    migration_manifest_path = project_root / "data" / "migration-postgresql" / "manifest.json"
    migration_manifest_path.parent.mkdir(parents=True, exist_ok=True)
    migration_manifest_path.write_text(
        json.dumps(
            {
                "generated_at": "2026-07-13T00:00:00+00:00",
                "source_db": "data/monitor.db",
                "tables": [
                    {"table": "asset_sites", "rows": 1, "file": "asset_sites.jsonl"},
                    {"table": "asset_rooms", "rows": 1, "file": "asset_rooms.jsonl"},
                    {"table": "asset_records", "rows": 1, "file": "asset_records.jsonl"},
                    {"table": "visual_model_release_records", "rows": 1, "file": "visual_model_release_records.jsonl"},
                    {"table": "alarms", "rows": 1, "file": "alarms.jsonl"},
                    {"table": "work_orders", "rows": 1, "file": "work_orders.jsonl"},
                    {"table": "notification_events", "rows": 1, "file": "notification_events.jsonl"},
                    {"table": "audit_events", "rows": 1, "file": "audit_events.jsonl"},
                    {"table": "ops_health_refresh_jobs", "rows": 1, "file": "ops_health_refresh_jobs.jsonl"},
                ],
                "skipped": [],
            }
        ),
        encoding="utf-8",
    )
    cutover_drill_path = project_root / "logs" / "postgresql-cutover-drill" / "postgresql-cutover-drill-latest.json"
    cutover_drill_path.parent.mkdir(parents=True, exist_ok=True)
    cutover_drill_path.write_text(
        json.dumps(
            {
                "schema_version": "postgresql-cutover-drill.v1",
                "ready": True,
                "summary": {"pass": 5, "fail": 0, "external_required": 0, "skipped": 0},
                "database_url_source": "local_postgresql",
            }
        ),
        encoding="utf-8",
    )

    register_visual_model(
        registry_root=registry_root,
        model_name="production-model",
        model_path=model_path,
        labels=["fire", "smoke"],
        metrics_path=metrics_path,
        field_replay_report_path=replay_path,
        field_coverage_report_path=coverage_path,
        stage="production",
    )
    set_active_visual_model(registry_root=registry_root, model_name="production-model", stage="production")
    monkeypatch.setattr(release_check, "collect_delivery_readiness", lambda config, config_path: {
        "ready": True,
        "checks": {
            "database_backend": "postgresql",
            "postgresql_live_check_requested": False,
            "postgresql_live_check_ok": None,
            "gateway_protocol_plugin_configured": True,
            "gateway_protocol_plugin_ok": True,
            "gateway_protocol_plugin_manifest_count": 1,
            "gateway_protocol_plugin_descriptor_count": 1,
        },
        "issues": [],
    })

    result = release_check.collect_production_release_readiness(
        config_path=config_path,
        registry_root=registry_root,
    )

    assert result["ready"] is True
    assert any(warning["check"] == "postgresql_live_check_requested" for warning in result["warnings"])
    assert result["checks"]["postgresql_runtime_smoke_report_exists"] is True
    assert result["checks"]["postgresql_runtime_smoke_ok"] is True
    assert result["checks"]["postgresql_runtime_smoke_report_path"] == str(postgresql_smoke_report_path)
    assert result["checks"]["postgresql_runtime_smoke_checked_count"] == 9
    assert result["checks"]["postgresql_runtime_smoke_missing_tables"] == []
    assert result["summary"]["postgresql_runtime_smoke_ok"] is True
    assert result["checks"]["postgresql_migration_manifest_exists"] is True
    assert result["checks"]["postgresql_migration_manifest_path"] == str(migration_manifest_path)
    assert result["checks"]["postgresql_migration_exported_table_count"] == 9
    assert result["checks"]["postgresql_migration_missing_tables"] == []
    assert result["summary"]["postgresql_migration_exported_table_count"] == 9
    assert result["checks"]["postgresql_cutover_drill_report_exists"] is True
    assert result["checks"]["postgresql_cutover_drill_report_path"] == str(cutover_drill_path)
    assert result["checks"]["postgresql_cutover_drill_ready"] is True
    assert result["summary"]["postgresql_cutover_drill_ready"] is True
    assert result["summary"]["postgresql_cutover_drill_database_url_source"] == "local_postgresql"
    assert result["checks"]["gateway_protocol_plugin_ok"] is True
    assert result["summary"]["gateway_protocol_plugin_manifest_count"] == 1
    assert result["summary"]["gateway_protocol_plugin_descriptor_count"] == 1


def test_collect_production_release_readiness_warns_when_external_roi_quality_gate_fails(tmp_path, monkeypatch):
    import scripts.verify_production_release as release_check

    project_root = tmp_path / "project"
    registry_root = project_root / "assets" / "models" / "registry"
    model_path = project_root / "assets" / "models" / "production.pt"
    model_path.parent.mkdir(parents=True, exist_ok=True)
    model_path.write_bytes(b"model")
    (project_root / "frontend" / "dist" / "index.html").parent.mkdir(parents=True, exist_ok=True)
    (project_root / "frontend" / "dist" / "index.html").write_text("<html>ui</html>", encoding="utf-8")
    (project_root / "frontend" / "dist" / "build-manifest.json").write_text(json.dumps({"source_hash": "ok"}), encoding="utf-8")
    (project_root / "main.py").write_text("print('app')", encoding="utf-8")
    (project_root / "backend").mkdir(parents=True, exist_ok=True)
    (project_root / "backend" / "__init__.py").write_text("", encoding="utf-8")
    (project_root / "scripts").mkdir(parents=True, exist_ok=True)
    (project_root / "scripts" / "preflight_check.py").write_text("print('ok')", encoding="utf-8")
    (project_root / "config").mkdir(parents=True, exist_ok=True)
    config_path = project_root / "config" / "system.json"
    SystemConfig(
        db_path="./data/monitor.db",
        model_path=str(model_path),
        visual_model_name="production-model",
        visual_model_path=str(model_path),
        visual_model_stage="production",
        visual_model_labels=["fire", "smoke"],
        auth_enabled=True,
        auth_username="admin",
        auth_password_hash="hash",
        session_secret="secret",
    ).save(str(config_path))
    metrics_path, replay_path, coverage_path = _write_ready_gate_evidence(project_root, "production-model")
    external_roi_report_path = project_root / "logs" / "external-roi-service-replay" / "external-roi-service-replay-report.json"
    external_roi_report_path.parent.mkdir(parents=True, exist_ok=True)
    external_roi_report_path.write_text(
        json.dumps(
            {
                "ok": True,
                "summary": {
                    "total": 3,
                    "passed": 3,
                    "failed": 0,
                    "service_errors": 0,
                    "local_compare_enabled": True,
                    "local_compare_total": 2,
                    "local_compare_passed": 1,
                    "local_compare_failed": 1,
                    "local_compare_unavailable": 1,
                    "local_compare_agreement": 1,
                    "local_compare_disagreement": 1,
                    "local_compare_coverage_rate": 0.6667,
                    "local_compare_agreement_rate": 0.5,
                    "local_compare_quality_gate": {
                        "enabled": True,
                        "ready": False,
                        "min_coverage_rate": 1.0,
                        "min_agreement_rate": 1.0,
                        "coverage_rate": 0.6667,
                        "agreement_rate": 0.5,
                        "unavailable": 1,
                        "disagreement": 1,
                    },
                },
                "local_compare_enabled": True,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    register_visual_model(
        registry_root=registry_root,
        model_name="production-model",
        model_path=model_path,
        labels=["fire", "smoke"],
        metrics_path=metrics_path,
        field_replay_report_path=replay_path,
        field_coverage_report_path=coverage_path,
        stage="production",
    )
    set_active_visual_model(registry_root=registry_root, model_name="production-model", stage="production")
    monkeypatch.setattr(
        release_check,
        "collect_delivery_readiness",
        lambda config, config_path: {
            "ready": True,
            "checks": {
                "database_backend": "postgresql",
                "postgresql_live_check_requested": False,
                "postgresql_live_check_ok": None,
                "gateway_protocol_plugin_configured": True,
                "gateway_protocol_plugin_ok": True,
                "gateway_protocol_plugin_manifest_count": 1,
                "gateway_protocol_plugin_descriptor_count": 1,
            },
            "issues": [],
        },
    )

    result = release_check.collect_production_release_readiness(
        config_path=config_path,
        registry_root=registry_root,
    )

    assert result["ready"] is True
    assert any(warning["check"] == "external_roi_compare_local_quality_gate_ready" for warning in result["warnings"])


def test_collect_production_release_readiness_warns_when_postgresql_migration_manifest_is_incomplete(tmp_path, monkeypatch):
    import scripts.verify_production_release as release_check

    project_root = tmp_path / "project"
    registry_root = project_root / "assets" / "models" / "registry"
    model_path = project_root / "assets" / "models" / "production.pt"
    model_path.parent.mkdir(parents=True, exist_ok=True)
    model_path.write_bytes(b"model")
    (project_root / "config").mkdir(parents=True, exist_ok=True)
    config_path = project_root / "config" / "system.json"
    SystemConfig(
        db_path="./data/monitor.db",
        model_path=str(model_path),
        database_backend="postgresql",
        database_url="postgresql://monitor:secret@db:5432/monitor",
        visual_model_name="production-model",
        visual_model_path=str(model_path),
        visual_model_stage="production",
        visual_model_labels=["fire", "smoke"],
        auth_enabled=True,
        auth_username="admin",
        auth_password_hash="hash",
        session_secret="secret",
    ).save(str(config_path))
    metrics_path, replay_path, coverage_path = _write_ready_gate_evidence(project_root, "production-model")
    (project_root / "logs" / "postgresql-runtime-smoke").mkdir(parents=True, exist_ok=True)
    (project_root / "logs" / "postgresql-runtime-smoke" / "postgresql-runtime-smoke-report.json").write_text(
        json.dumps(
            {
                "ok": True,
                "checked": sorted(release_check.POSTGRESQL_REQUIRED_CORE_TABLES),
            }
        ),
        encoding="utf-8",
    )
    migration_manifest_path = project_root / "data" / "migration-postgresql" / "manifest.json"
    migration_manifest_path.parent.mkdir(parents=True, exist_ok=True)
    migration_manifest_path.write_text(
        json.dumps({"tables": [{"table": "asset_sites", "rows": 1, "file": "asset_sites.jsonl"}], "skipped": []}),
        encoding="utf-8",
    )
    register_visual_model(
        registry_root=registry_root,
        model_name="production-model",
        model_path=model_path,
        labels=["fire", "smoke"],
        metrics_path=metrics_path,
        field_replay_report_path=replay_path,
        field_coverage_report_path=coverage_path,
        stage="production",
    )
    set_active_visual_model(registry_root=registry_root, model_name="production-model", stage="production")
    monkeypatch.setattr(
        release_check,
        "collect_delivery_readiness",
        lambda config, config_path: {
            "ready": True,
            "checks": {
                "database_backend": "postgresql",
                "postgresql_live_check_requested": True,
                "postgresql_live_check_ok": True,
                "gateway_protocol_plugin_configured": False,
                "gateway_protocol_plugin_ok": True,
                "gateway_protocol_plugin_manifest_count": 0,
                "gateway_protocol_plugin_descriptor_count": 0,
            },
            "issues": [],
        },
    )

    result = release_check.collect_production_release_readiness(
        config_path=config_path,
        registry_root=registry_root,
    )

    assert result["ready"] is True
    assert "alarms" in result["checks"]["postgresql_migration_missing_tables"]
    assert any(warning["check"] == "postgresql_migration_missing_tables" for warning in result["warnings"])


def test_phase_delivery_keeps_postgresql_smoke_skipped_external_required():
    import scripts.verify_production_release as release_check

    checks = {
        "preflight_ready": True,
        "metrics_path_exists": True,
        "field_replay_report_exists": True,
        "field_coverage_report_exists": True,
        "field_enhanced_acceptance_report_exists": True,
        "field_resource_closure_manifest_exists": True,
        "external_roi_compare_report_exists": True,
        "external_roi_compare_local_quality_gate_ready": True,
        "alarm_closure_stats_available": True,
        "alarm_reviewed_total": 1,
        "alarm_evidence_total": 1,
        "auth_enabled": True,
        "log_path_writable": True,
        "backup_path_writable": True,
        "runtime_backup_manifest_ok": True,
        "ffmpeg_available": True,
        "field_resource_closure_ready": False,
        "field_enhanced_acceptance_field_ready": True,
        "field_enhanced_acceptance_external_required": True,
        "database_backend_supported": True,
        "database_backend": "sqlite",
        "postgresql_runtime_smoke_report_exists": True,
        "postgresql_runtime_smoke_ok": False,
        "postgresql_runtime_smoke_report_path": "logs/postgresql-runtime-smoke/postgresql-runtime-smoke-report.json",
        "postgresql_migration_manifest_exists": True,
        "gateway_protocol_validation_ok": True,
        "rollback_candidate_available": True,
    }

    phase_delivery = release_check._build_phase_delivery_status(checks, [], [])
    phase_map = {phase["id"]: phase for phase in phase_delivery["phases"]}
    phase5_items = {item["id"]: item for item in phase_map["phase5_platformization"]["items"]}

    assert phase5_items["postgresql_runtime_smoke_ok"]["status"] == "external_required"
    assert phase_map["phase5_platformization"]["status"] == "external_required"


def test_production_release_readiness_endpoint_returns_payload(tmp_path, monkeypatch):
    import main
    from fastapi.testclient import TestClient
    from backend.models.config import SystemConfig

    def fake_collect(**kwargs):
        return {
            "ready": False,
            "checked_at": "2026-07-12T13:40:02+00:00",
            "summary": {
                "active_model": "fire-smoke-hf-v1",
                "active_stage": "pilot",
                "preflight_ready": True,
                "production_activation_ready": True,
                "rollback_candidate_available": True,
            },
            "checks": {
                "preflight_ready": True,
                "active_stage": "pilot",
                "active_stage_is_production": False,
                "production_activation_ready": True,
            },
            "issues": [
                {
                    "check": "active_stage_is_production",
                    "message": "Active visual model stage must be production for a formal release.",
                }
            ],
            "warnings": [],
        }

    monkeypatch.setattr(main, "collect_production_release_readiness", fake_collect)
    config_path = tmp_path / "system.json"
    config = SystemConfig(
        db_path=str(tmp_path / "monitor.db"),
        model_path=str(tmp_path / "model.pt"),
        log_path=str(tmp_path / "logs"),
        backup_path=str(tmp_path / "backups"),
        auth_enabled=False,
        enable_voice=False,
        enable_push=False,
    )
    config.save(str(config_path))
    monkeypatch.setenv("MONITOR_CONFIG_PATH", str(config_path))
    monkeypatch.setattr(main.SystemConfig, "load", classmethod(lambda cls, filepath: config))

    with TestClient(main.app) as client:
        response = client.get("/api/system/production-release/readiness")

    assert response.status_code == 200
    body = response.json()
    assert body["ready"] is False
    assert body["summary"]["active_stage"] == "pilot"
    assert body["issues"][0]["check"] == "active_stage_is_production"


def test_ops_health_summary_endpoint_returns_payload(tmp_path, monkeypatch):
    import main
    from fastapi.testclient import TestClient
    from backend.models.config import SystemConfig

    def fake_collect(project_root):
        return {
            "schema_version": "ops-health-summary.v1",
            "ready": True,
            "checked_at": "2026-07-13T06:59:42+00:00",
            "summary": {"pass": 6, "fail": 0, "missing": 0, "warn": 0},
            "components": [{"id": "release_regression", "status": "pass"}],
            "blocking": [],
            "project_root": str(project_root),
        }

    def fake_write(payload, output_dir):
        return {"latest_json_report_path": str(Path(output_dir) / "ops-health-summary-latest.json")}

    config = SystemConfig(
        db_path=str(tmp_path / "monitor.db"),
        model_path=str(tmp_path / "model.pt"),
        log_path=str(tmp_path / "logs"),
        backup_path=str(tmp_path / "backups"),
        auth_enabled=False,
        enable_voice=False,
        enable_push=False,
    )
    monkeypatch.setattr(main, "collect_ops_health", fake_collect)
    monkeypatch.setattr(main, "write_ops_health_summary_report", fake_write)
    monkeypatch.setattr(main, "get_runtime_config", lambda: config)

    with TestClient(main.app) as client:
        response = client.get("/api/system/ops-health/summary")

    assert response.status_code == 200
    body = response.json()
    assert body["ready"] is True
    assert body["summary"]["pass"] == 6
    assert body["components"][0]["id"] == "release_regression"
    assert body["artifacts"]["latest_json_report_path"].endswith("ops-health-summary-latest.json")


def test_ops_health_summary_refresh_endpoint_runs_light_profile(tmp_path, monkeypatch):
    import main
    from fastapi.testclient import TestClient
    from backend.models.config import SystemConfig

    calls = []

    def fake_collect_release(**kwargs):
        calls.append(("readiness", kwargs))
        return {"ready": True, "summary": {}, "checks": {}, "issues": [], "warnings": []}

    def fake_write_readiness(payload, output_dir):
        calls.append(("write_readiness", str(output_dir)))
        return {"json_report_path": str(Path(output_dir) / "production-release-readiness.json")}

    def fake_collect_ops(project_root):
        calls.append(("ops", str(project_root)))
        return {
            "schema_version": "ops-health-summary.v1",
            "ready": True,
            "checked_at": "2026-07-13T07:10:00+00:00",
            "summary": {"pass": 6, "fail": 0, "missing": 0, "warn": 0},
            "components": [],
            "blocking": [],
            "project_root": str(project_root),
        }

    def fake_write_ops(payload, output_dir):
        calls.append(("write_ops", str(output_dir)))
        return {"latest_json_report_path": str(Path(output_dir) / "ops-health-summary-latest.json")}

    config = SystemConfig(
        db_path=str(tmp_path / "monitor.db"),
        model_path=str(tmp_path / "model.pt"),
        log_path=str(tmp_path / "logs"),
        backup_path=str(tmp_path / "backups"),
        auth_enabled=False,
        enable_voice=False,
        enable_push=False,
    )
    monkeypatch.setattr(main, "collect_production_release_readiness", fake_collect_release)
    monkeypatch.setattr(main, "write_production_release_readiness_reports", fake_write_readiness)
    monkeypatch.setattr(main, "collect_ops_health", fake_collect_ops)
    monkeypatch.setattr(main, "write_ops_health_summary_report", fake_write_ops)
    monkeypatch.setattr(main, "record_operation_audit", lambda **kwargs: calls.append(("audit", kwargs)))
    monkeypatch.setattr(main, "get_runtime_config", lambda: config)

    with TestClient(main.app) as client:
        response = client.post("/api/system/ops-health/summary/refresh", json={"profile": "light"})

    assert response.status_code == 200
    body = response.json()
    assert body["ready"] is True
    assert body["refresh"]["profile"] == "light"
    assert any(call[0] == "readiness" for call in calls)
    assert any(call[0] == "write_readiness" for call in calls)
    assert any(call[0] == "write_ops" for call in calls)
    assert any(call[0] == "audit" for call in calls)


def test_ops_health_summary_refresh_rejects_unknown_profile(tmp_path, monkeypatch):
    import main
    from fastapi.testclient import TestClient
    from backend.models.config import SystemConfig

    config = SystemConfig(
        db_path=str(tmp_path / "monitor.db"),
        model_path=str(tmp_path / "model.pt"),
        auth_enabled=False,
        enable_voice=False,
        enable_push=False,
    )
    monkeypatch.setattr(main, "get_runtime_config", lambda: config)

    with TestClient(main.app) as client:
        response = client.post("/api/system/ops-health/summary/refresh", json={"profile": "full-regression"})

    assert response.status_code == 400


def test_ops_health_summary_refresh_job_runs_full_regression_profile(tmp_path, monkeypatch):
    import main
    from fastapi.testclient import TestClient
    from backend.models.config import SystemConfig

    calls = []

    def fake_run_profile(profile):
        calls.append(("run_profile", profile))
        return {
            "schema_version": "ops-health-summary.v1",
            "ready": True,
            "checked_at": "2026-07-13T07:30:00+00:00",
            "summary": {"pass": 6, "fail": 0, "missing": 0, "warn": 0},
            "components": [],
            "blocking": [],
            "refresh": {"profile": profile},
            "artifacts": {"latest_json_report_path": str(tmp_path / "ops-health-summary-latest.json")},
        }

    config = SystemConfig(
        db_path=str(tmp_path / "monitor.db"),
        model_path=str(tmp_path / "model.pt"),
        log_path=str(tmp_path / "logs"),
        backup_path=str(tmp_path / "backups"),
        auth_enabled=False,
        enable_voice=False,
        enable_push=False,
    )
    main.OPS_HEALTH_REFRESH_JOBS.clear()
    monkeypatch.setattr(main, "_run_ops_health_refresh_profile", fake_run_profile)
    monkeypatch.setattr(main, "record_operation_audit", lambda **kwargs: calls.append(("audit", kwargs)))
    monkeypatch.setattr(main, "get_runtime_config", lambda: config)

    with TestClient(main.app) as client:
        response = client.post("/api/system/ops-health/summary/refresh-jobs", json={"profile": "full-regression"})
        assert response.status_code == 202
        job_id = response.json()["job"]["id"]

        job = response.json()["job"]
        for _ in range(50):
            poll = client.get(f"/api/system/ops-health/summary/refresh-jobs/{job_id}")
            assert poll.status_code == 200
            job = poll.json()["job"]
            if job["status"] in {"succeeded", "failed"}:
                break
            time.sleep(0.02)

        listing = client.get("/api/system/ops-health/summary/refresh-jobs")

    assert job["status"] == "succeeded"
    assert job["profile"] == "full-regression"
    assert job["result"]["ready"] is True
    assert job["result"]["refresh"]["profile"] == "full-regression"
    assert listing.status_code == 200
    assert listing.json()["total"] >= 1
    assert ("run_profile", "full-regression") in calls
    assert any(call[0] == "audit" and call[1]["detail"]["status"] == "succeeded" for call in calls)
    main.OPS_HEALTH_REFRESH_JOBS.clear()


def test_ops_health_summary_refresh_job_rejects_unknown_profile(tmp_path, monkeypatch):
    import main
    from fastapi.testclient import TestClient
    from backend.models.config import SystemConfig

    config = SystemConfig(
        db_path=str(tmp_path / "monitor.db"),
        model_path=str(tmp_path / "model.pt"),
        auth_enabled=False,
        enable_voice=False,
        enable_push=False,
    )
    monkeypatch.setattr(main, "get_runtime_config", lambda: config)

    with TestClient(main.app) as client:
        response = client.post("/api/system/ops-health/summary/refresh-jobs", json={"profile": "unknown"})

    assert response.status_code == 400


def test_ops_health_summary_refresh_job_rejects_concurrent_full_regression(tmp_path, monkeypatch):
    import main
    from fastapi.testclient import TestClient
    from backend.models.config import SystemConfig
    from backend.models.ops_health import OpsHealthRefreshJobRecord

    config_path = tmp_path / "system.json"
    config = SystemConfig(
        db_path=str(tmp_path / "monitor.db"),
        model_path=str(tmp_path / "model.pt"),
        log_path=str(tmp_path / "logs"),
        backup_path=str(tmp_path / "backups"),
        auth_enabled=False,
        enable_voice=False,
        enable_push=False,
    )
    config.save(str(config_path))
    monkeypatch.setenv("MONITOR_CONFIG_PATH", str(config_path))
    monkeypatch.setattr(main.SystemConfig, "load", classmethod(lambda cls, filepath: config))
    main.OPS_HEALTH_REFRESH_JOBS.clear()

    with TestClient(main.app) as client:
        main.db_service.save_ops_health_refresh_job(
            OpsHealthRefreshJobRecord(
                id="ops-active-full-regression",
                profile="full-regression",
                status="running",
                actor="admin",
            )
        )
        response = client.post("/api/system/ops-health/summary/refresh-jobs", json={"profile": "full-regression"})

    assert response.status_code == 409
    assert "already running" in response.json()["detail"]
    main.OPS_HEALTH_REFRESH_JOBS.clear()


def test_ops_health_summary_refresh_job_cancel_endpoint_marks_job_cancelled(tmp_path, monkeypatch):
    import main
    from fastapi.testclient import TestClient
    from backend.models.config import SystemConfig
    from backend.models.ops_health import OpsHealthRefreshJobRecord

    calls = []
    config_path = tmp_path / "system.json"
    config = SystemConfig(
        db_path=str(tmp_path / "monitor.db"),
        model_path=str(tmp_path / "model.pt"),
        log_path=str(tmp_path / "logs"),
        backup_path=str(tmp_path / "backups"),
        auth_enabled=False,
        enable_voice=False,
        enable_push=False,
    )
    config.save(str(config_path))
    monkeypatch.setenv("MONITOR_CONFIG_PATH", str(config_path))
    monkeypatch.setattr(main.SystemConfig, "load", classmethod(lambda cls, filepath: config))
    monkeypatch.setattr(main, "record_operation_audit", lambda **kwargs: calls.append(kwargs))
    main.OPS_HEALTH_REFRESH_JOBS.clear()

    with TestClient(main.app) as client:
        main.db_service.save_ops_health_refresh_job(
            OpsHealthRefreshJobRecord(
                id="ops-cancel-queued",
                profile="summary",
                status="queued",
                actor="admin",
            )
        )
        response = client.post(
            "/api/system/ops-health/summary/refresh-jobs/ops-cancel-queued/cancel",
            json={"reason": "maintenance window closed"},
        )
        restored = main.db_service.get_ops_health_refresh_job("ops-cancel-queued")

    assert response.status_code == 200
    body = response.json()["job"]
    assert body["status"] == "cancelled"
    assert body["error"]["cancel_requested"] is True
    assert restored.status == "cancelled"
    assert restored.error["message"] == "maintenance window closed"
    assert any(call["action"] == "system.ops_health.refresh_job.cancel_request" for call in calls)
    main.OPS_HEALTH_REFRESH_JOBS.clear()


def test_ops_health_summary_refresh_job_cancel_endpoint_returns_404(tmp_path, monkeypatch):
    import main
    from fastapi.testclient import TestClient
    from backend.models.config import SystemConfig

    config = SystemConfig(
        db_path=str(tmp_path / "monitor.db"),
        model_path=str(tmp_path / "model.pt"),
        auth_enabled=False,
        enable_voice=False,
        enable_push=False,
    )
    monkeypatch.setattr(main, "get_runtime_config", lambda: config)
    main.OPS_HEALTH_REFRESH_JOBS.clear()

    with TestClient(main.app) as client:
        response = client.post("/api/system/ops-health/summary/refresh-jobs/missing/cancel", json={})

    assert response.status_code == 404


def test_build_ops_health_refresh_job_archive_includes_logs_and_artifacts(tmp_path):
    from backend.core.ops_health_archives import build_ops_health_refresh_job_archive

    artifact_path = tmp_path / "ops-health-summary-latest.json"
    artifact_path.write_text('{"ready": true}', encoding="utf-8")
    job = {
        "id": "ops-job-1",
        "profile": "full-regression",
        "status": "succeeded",
        "actor": "admin",
        "created_at": "2026-07-13T08:00:00Z",
        "started_at": "2026-07-13T08:00:01Z",
        "finished_at": "2026-07-13T08:05:00Z",
        "result": {
            "ready": True,
            "refresh": {
                "profile": "full-regression",
                "release_regression": {
                    "returncode": 0,
                    "stdout_tail": "103 passed",
                    "stderr_tail": "",
                },
            },
            "artifacts": {"latest_json_report_path": str(artifact_path)},
        },
        "error": {},
    }

    result = build_ops_health_refresh_job_archive(job, tmp_path / "archives")

    archive_path = Path(result["archive_path"])
    assert archive_path.exists()
    with zipfile.ZipFile(archive_path) as archive:
        names = set(archive.namelist())
        assert "manifest.json" in names
        assert "job.json" in names
        assert "result.json" in names
        assert "error.json" in names
        assert "artifacts.json" in names
        assert "logs/release-regression.stdout.tail.log" in names
        assert archive.read("logs/release-regression.stdout.tail.log").decode("utf-8") == "103 passed"
        assert any(name.startswith("evidence/") and name.endswith(".json") for name in names)


def test_ops_health_refresh_job_archive_download_endpoint_returns_zip(tmp_path, monkeypatch):
    import main
    from fastapi.testclient import TestClient
    from backend.models.config import SystemConfig
    from backend.models.ops_health import OpsHealthRefreshJobRecord

    artifact_path = tmp_path / "ops-health-summary-latest.json"
    artifact_path.write_text('{"ready": true}', encoding="utf-8")
    config_path = tmp_path / "system.json"
    config = SystemConfig(
        db_path=str(tmp_path / "monitor.db"),
        model_path=str(tmp_path / "model.pt"),
        log_path=str(tmp_path / "logs"),
        backup_path=str(tmp_path / "backups"),
        auth_enabled=False,
        enable_voice=False,
        enable_push=False,
    )
    config.save(str(config_path))
    monkeypatch.setenv("MONITOR_CONFIG_PATH", str(config_path))
    monkeypatch.setattr(main.SystemConfig, "load", classmethod(lambda cls, filepath: config))
    main.OPS_HEALTH_REFRESH_JOBS.clear()

    with TestClient(main.app) as client:
        main.db_service.save_ops_health_refresh_job(
            OpsHealthRefreshJobRecord(
                id="ops-archive-job",
                profile="full-regression",
                status="succeeded",
                actor="admin",
                result={
                    "ready": True,
                    "refresh": {
                        "profile": "full-regression",
                        "release_regression": {"returncode": 0, "stdout_tail": "103 passed", "stderr_tail": ""},
                    },
                    "artifacts": {"latest_json_report_path": str(artifact_path)},
                },
            )
        )
        response = client.get("/api/system/ops-health/summary/refresh-jobs/ops-archive-job/archive/download")
        missing = client.get("/api/system/ops-health/summary/refresh-jobs/missing/archive/download")

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        assert "job.json" in archive.namelist()
        assert "artifacts.json" in archive.namelist()
        assert archive.read("logs/release-regression.stdout.tail.log").decode("utf-8") == "103 passed"
    assert missing.status_code == 404
    main.OPS_HEALTH_REFRESH_JOBS.clear()


def test_background_task_center_lists_logs_and_archive(tmp_path, monkeypatch):
    import main
    from fastapi.testclient import TestClient
    from backend.models.config import SystemConfig
    from backend.models.ops_health import OpsHealthRefreshJobRecord

    config = SystemConfig(
        db_path=str(tmp_path / "monitor.db"),
        model_path=str(tmp_path / "model.pt"),
        log_path=str(tmp_path / "logs"),
        backup_path=str(tmp_path / "backups"),
        auth_enabled=False,
        enable_voice=False,
        enable_push=False,
    )
    config_path = tmp_path / "system.json"
    config.save(str(config_path))
    monkeypatch.setenv("MONITOR_CONFIG_PATH", str(config_path))
    monkeypatch.setattr(main.SystemConfig, "load", classmethod(lambda cls, filepath: config))
    main.OPS_HEALTH_REFRESH_JOBS.clear()

    with TestClient(main.app) as client:
        main.db_service.save_ops_health_refresh_job(
            OpsHealthRefreshJobRecord(
                id="ops-task-center",
                profile="full-regression",
                status="failed",
                actor="admin",
                error={"message": "regression failed"},
                result={
                    "refresh": {
                        "release_regression": {
                            "stdout_tail": "101 passed",
                            "stderr_tail": "one failure",
                        }
                    }
                },
            )
        )
        listing = client.get("/api/system/tasks", params={"task_type": "ops_health_refresh"})
        summary = client.get("/api/system/tasks/summary")
        task_types = client.get("/api/system/tasks/types")
        detail = client.get("/api/system/tasks/ops-task-center")
        logs = client.get("/api/system/tasks/ops-task-center/logs")
        archive = client.get("/api/system/tasks/ops-task-center/archive/download")
        storage_health = client.get("/api/system/tasks/storage-health")
        workers = client.get("/api/system/tasks/workers")

    assert listing.status_code == 200
    assert listing.json()["items"][0]["task_type"] == "ops_health_refresh"
    assert summary.status_code == 200
    assert summary.json()["total"] >= 1
    assert summary.json()["counts"]["failed"] >= 1
    assert task_types.status_code == 200
    assert any(item["task_type"] == "release_regression" for item in task_types.json()["items"])
    assert detail.json()["task"]["id"] == "ops-task-center"
    assert logs.json()["logs"]["stdout_tail"] == "101 passed"
    assert archive.status_code == 200
    assert archive.headers["content-type"] == "application/zip"
    assert storage_health.status_code == 200
    assert storage_health.json()["ready"] is True
    assert storage_health.json()["can_repair"] is True
    assert workers.status_code == 200
    assert "counts" in workers.json()
    main.OPS_HEALTH_REFRESH_JOBS.clear()


def test_background_task_center_starts_release_regression(tmp_path, monkeypatch):
    import main
    from fastapi.testclient import TestClient
    from backend.models.config import SystemConfig

    config = SystemConfig(
        db_path=str(tmp_path / "monitor.db"),
        model_path=str(tmp_path / "model.pt"),
        log_path=str(tmp_path / "logs"),
        backup_path=str(tmp_path / "backups"),
        auth_enabled=False,
        enable_voice=False,
        enable_push=False,
    )
    main.OPS_HEALTH_REFRESH_JOBS.clear()


def test_background_task_worker_mode_only_enqueues_task(tmp_path, monkeypatch):
    import main
    from fastapi.testclient import TestClient
    from backend.models.config import SystemConfig

    config = SystemConfig(
        db_path=str(tmp_path / "monitor.db"),
        model_path=str(tmp_path / "model.pt"),
        log_path=str(tmp_path / "logs"),
        backup_path=str(tmp_path / "backups"),
        auth_enabled=False,
        enable_voice=False,
        enable_push=False,
    )
    main.OPS_HEALTH_REFRESH_JOBS.clear()
    monkeypatch.setattr(main, "get_runtime_config", lambda: config)
    monkeypatch.setenv("MONITOR_BACKGROUND_WORKER_MODE", "1")

    with TestClient(main.app) as client:
        response = client.post("/api/system/tasks", json={"task_type": "diagnostics_export"})
        assert response.status_code == 202
        task_id = response.json()["task"]["id"]
        task = client.get(f"/api/system/tasks/{task_id}").json()["task"]

    assert task["id"] == task_id
    assert task["status"] == "queued"
    main.OPS_HEALTH_REFRESH_JOBS.clear()
    monkeypatch.setattr(
        main,
        "_run_release_regression_for_ops_health",
        lambda: {"returncode": 0, "stdout_tail": "106 passed", "stderr_tail": ""},
    )
    monkeypatch.setattr(main, "get_runtime_config", lambda: config)

    with TestClient(main.app) as client:
        response = client.post(
            "/api/system/tasks",
            json={"task_type": "release_regression", "idempotency_key": "release-regression-test-key"},
        )
        assert response.status_code == 202
        task_id = response.json()["task"]["id"]
        assert response.json()["task"]["task_type"] == "release_regression"
        task = response.json()["task"]
        for _ in range(50):
            poll = client.get(f"/api/system/tasks/{task_id}")
            assert poll.status_code == 200
            task = poll.json()["task"]
            if task["status"] in {"succeeded", "failed"}:
                break
            time.sleep(0.02)

    assert task["status"] == "succeeded"
    assert task["result"]["release_regression"]["stdout_tail"] == "106 passed"
    with TestClient(main.app) as client:
        reused = client.post(
            "/api/system/tasks",
            json={"task_type": "release_regression", "idempotency_key": "release-regression-test-key"},
        )
    assert reused.status_code == 202
    assert reused.json()["task"]["id"] == task_id
    main.OPS_HEALTH_REFRESH_JOBS.clear()


def test_background_task_center_starts_postgresql_cutover_drill(tmp_path, monkeypatch):
    import main
    from fastapi.testclient import TestClient
    from backend.models.config import SystemConfig

    config = SystemConfig(
        db_path=str(tmp_path / "monitor.db"),
        model_path=str(tmp_path / "model.pt"),
        log_path=str(tmp_path / "logs"),
        backup_path=str(tmp_path / "backups"),
        auth_enabled=False,
        enable_voice=False,
        enable_push=False,
    )
    main.OPS_HEALTH_REFRESH_JOBS.clear()
    monkeypatch.setattr(
        main,
        "_run_postgresql_cutover_drill_for_task",
        lambda: {"ready": True, "summary": {"pass": 4, "fail": 0}},
    )
    monkeypatch.setattr(main, "get_runtime_config", lambda: config)

    with TestClient(main.app) as client:
        response = client.post("/api/system/tasks", json={"task_type": "postgresql_cutover_drill"})
        assert response.status_code == 202
        task_id = response.json()["task"]["id"]
        assert response.json()["task"]["task_type"] == "postgresql_cutover_drill"
        task = response.json()["task"]
        for _ in range(50):
            poll = client.get(f"/api/system/tasks/{task_id}")
            task = poll.json()["task"]
            if task["status"] in {"succeeded", "failed"}:
                break
            time.sleep(0.02)

    assert task["status"] == "succeeded"
    assert task["result"]["postgresql_cutover_drill"]["ready"] is True
    main.OPS_HEALTH_REFRESH_JOBS.clear()


def test_background_task_center_starts_external_roi_replay(tmp_path, monkeypatch):
    import main
    from fastapi.testclient import TestClient
    from backend.models.config import SystemConfig

    config = SystemConfig(
        db_path=str(tmp_path / "monitor.db"),
        model_path=str(tmp_path / "model.pt"),
        log_path=str(tmp_path / "logs"),
        backup_path=str(tmp_path / "backups"),
        auth_enabled=False,
        enable_voice=False,
        enable_push=False,
    )
    main.OPS_HEALTH_REFRESH_JOBS.clear()
    monkeypatch.setattr(
        main,
        "_run_external_roi_replay_for_task",
        lambda: {"ok": True, "summary": {"total": 4, "passed": 4}},
    )
    monkeypatch.setattr(main, "get_runtime_config", lambda: config)

    with TestClient(main.app) as client:
        response = client.post("/api/system/tasks", json={"task_type": "external_roi_replay"})
        assert response.status_code == 202
        task_id = response.json()["task"]["id"]
        assert response.json()["task"]["task_type"] == "external_roi_replay"
        task = response.json()["task"]
        for _ in range(50):
            poll = client.get(f"/api/system/tasks/{task_id}")
            task = poll.json()["task"]
            if task["status"] in {"succeeded", "failed"}:
                break
            time.sleep(0.02)

    assert task["status"] == "succeeded"
    assert task["result"]["external_roi_replay"]["summary"]["passed"] == 4
    main.OPS_HEALTH_REFRESH_JOBS.clear()


def test_background_task_center_starts_diagnostics_export(tmp_path, monkeypatch):
    import main
    from fastapi.testclient import TestClient
    from backend.models.config import SystemConfig

    config = SystemConfig(
        db_path=str(tmp_path / "monitor.db"),
        model_path=str(tmp_path / "model.pt"),
        log_path=str(tmp_path / "logs"),
        backup_path=str(tmp_path / "backups"),
        auth_enabled=False,
        enable_voice=False,
        enable_push=False,
    )
    main.OPS_HEALTH_REFRESH_JOBS.clear()
    monkeypatch.setattr(
        main,
        "_run_diagnostics_export_for_task",
        lambda: {"archive_path": str(tmp_path / "diagnostics.zip"), "redaction": "standard"},
    )
    monkeypatch.setattr(main, "get_runtime_config", lambda: config)

    with TestClient(main.app) as client:
        response = client.post("/api/system/tasks", json={"task_type": "diagnostics_export"})
        assert response.status_code == 202
        task_id = response.json()["task"]["id"]
        assert response.json()["task"]["task_type"] == "diagnostics_export"
        task = response.json()["task"]
        for _ in range(50):
            poll = client.get(f"/api/system/tasks/{task_id}")
            task = poll.json()["task"]
            if task["status"] in {"succeeded", "failed"}:
                break
            time.sleep(0.02)

    assert task["status"] == "succeeded"
    assert task["result"]["diagnostics_export"]["redaction"] == "standard"
    main.OPS_HEALTH_REFRESH_JOBS.clear()


def test_write_evidence_pack_includes_release_readiness_and_runtime_artifacts(tmp_path):
    from scripts.verify_production_release import write_evidence_pack

    metrics_path = tmp_path / "metrics.json"
    replay_path = tmp_path / "replay.json"
    coverage_path = tmp_path / "coverage.json"
    smoke_path = tmp_path / "postgresql-runtime-smoke-report.json"
    migration_path = tmp_path / "manifest.json"
    field_acceptance_path = tmp_path / "field-enhanced-acceptance-report.json"
    closure_manifest_path = tmp_path / "field-resource-closure-manifest.json"
    configuration_audit_path = tmp_path / "field-configuration-audit.json"
    closure_submission_validation_path = tmp_path / "field-closure-submission-validation-latest.json"
    p1_readiness_path = tmp_path / "p1-recognition-readiness.json"
    p1_tasks_path = tmp_path / "p1-field-closure-tasks.json"
    p2_readiness_path = tmp_path / "p2-operations-readiness.json"
    metrics_path.write_text("{}", encoding="utf-8")
    replay_path.write_text("{}", encoding="utf-8")
    coverage_path.write_text("{}", encoding="utf-8")
    smoke_path.write_text(json.dumps({"ok": True, "checked": ["alarms"]}), encoding="utf-8")
    migration_path.write_text(json.dumps({"tables": [{"table": "alarms"}]}), encoding="utf-8")
    cutover_path = tmp_path / "postgresql-cutover-drill-latest.json"
    cutover_path.write_text(json.dumps({"ready": True, "summary": {"pass": 5}}), encoding="utf-8")
    field_acceptance_path.write_text(json.dumps({"ready": True, "field_ready": True}), encoding="utf-8")
    closure_manifest_path.write_text(json.dumps({"ready": True, "summary": {"pass": 4}}), encoding="utf-8")
    configuration_audit_path.write_text(json.dumps({"ready": True, "summary": {"pass": 6}}), encoding="utf-8")
    closure_submission_validation_path.write_text(json.dumps({"ready": True, "summary": {"ready_actions": 6, "blocked_actions": 0}}), encoding="utf-8")
    p1_readiness_path.write_text(json.dumps({"ready": True, "summary": {"pass": 5}}), encoding="utf-8")
    p1_tasks_path.write_text(json.dumps({"tasks": [{"id": "p1-a", "status": "open"}]}), encoding="utf-8")
    p2_readiness_path.write_text(json.dumps({"ready": True, "summary": {"pass": 15}}), encoding="utf-8")

    result = {
        "ready": True,
        "checks": {
            "metrics_path": str(metrics_path),
            "field_replay_report_path": str(replay_path),
            "field_coverage_report_path": str(coverage_path),
            "external_roi_compare_report_path": "",
            "field_enhanced_acceptance_report_path": str(field_acceptance_path),
            "field_resource_closure_manifest_path": str(closure_manifest_path),
            "field_configuration_audit_path": str(configuration_audit_path),
            "field_closure_submission_validation_path": str(closure_submission_validation_path),
            "p1_recognition_readiness_path": str(p1_readiness_path),
            "p1_field_closure_tasks_path": str(p1_tasks_path),
            "p2_operations_readiness_path": str(p2_readiness_path),
            "gateway_protocol_validation_configured": True,
            "gateway_protocol_validation_ok": True,
            "gateway_protocol_validation_manifest_count": 1,
            "postgresql_runtime_smoke_report_path": str(smoke_path),
            "postgresql_migration_manifest_path": str(migration_path),
            "postgresql_cutover_drill_report_path": str(cutover_path),
        },
        "preflight": {"ready": True},
        "external_roi_compare": {"ok": True},
        "field_enhanced_acceptance": {"ready": True, "field_ready": True},
        "field_resource_closure": {"ready": True, "summary": {"pass": 4}},
        "field_configuration_audit": {"ready": True, "summary": {"pass": 6}},
        "field_closure_submission_validation": {"ready": True, "summary": {"ready_actions": 6, "blocked_actions": 0}},
        "p1_recognition_readiness": {"ready": True, "summary": {"pass": 5}},
        "p1_field_closure_tasks": {"tasks": [{"id": "p1-a", "status": "open"}]},
        "p2_operations_readiness": {"ready": True, "summary": {"pass": 15}},
        "gateway_protocol_validation": {"configured": True, "ok": True, "manifest_count": 1},
        "phase_delivery": {
            "schema_version": "phase-delivery-status.v1",
            "checked_at": "2026-07-13T00:00:00+00:00",
            "summary": {"phase_count": 5, "pass": 5, "warn": 0, "fail": 0, "external_required": 0},
            "phases": [
                {"id": "phase1_baseline", "status": "pass", "items": []},
            ],
        },
        "postgresql_runtime_smoke": {"ok": True, "checked": ["alarms"]},
        "postgresql_migration": {"tables": [{"table": "alarms"}]},
        "postgresql_cutover_drill": {"ready": True, "summary": {"pass": 5}},
        "alarm_closure": {"available": True},
    }

    pack = write_evidence_pack(result, tmp_path / "pack")
    archive_path = Path(pack["archive_path"])
    assert archive_path.exists()

    with zipfile.ZipFile(archive_path, "r") as bundle:
        names = set(bundle.namelist())
        assert "production-release-readiness.json" in names
        assert "production-release-readiness.md" in names
        assert "preflight.json" in names
        assert "postgresql-runtime-smoke.json" in names
        assert "postgresql-migration.json" in names
        assert "postgresql-cutover-drill.json" in names
        assert "alarm-closure.json" in names
        assert "field-enhanced-acceptance.json" in names
        assert "field-resource-closure-manifest.json" in names
        assert "field-configuration-audit.json" in names
        assert "field-closure-submission-validation.json" in names
        assert "p1-recognition-readiness.json" in names
        assert "p1-field-closure-tasks.json" in names
        assert "p2-operations-readiness.json" in names
        assert "gateway-protocol-validation.json" in names
        assert "phase-delivery-status.json" in names
        assert "phase-delivery-status.md" in names
        assert any(name.startswith("evidence/metrics_path/") for name in names)
        assert any(name.startswith("evidence/field_enhanced_acceptance_report_path/") for name in names)
        assert any(name.startswith("evidence/field_resource_closure_manifest_path/") for name in names)
        assert any(name.startswith("evidence/field_configuration_audit_path/") for name in names)
        assert any(name.startswith("evidence/field_closure_submission_validation_path/") for name in names)
        assert any(name.startswith("evidence/p1_recognition_readiness_path/") for name in names)
        assert any(name.startswith("evidence/p1_field_closure_tasks_path/") for name in names)
        assert any(name.startswith("evidence/p2_operations_readiness_path/") for name in names)
        assert any(name.startswith("evidence/postgresql_runtime_smoke_report_path/") for name in names)
        assert any(name.startswith("evidence/postgresql_cutover_drill_report_path/") for name in names)
