import importlib.util
import json
from pathlib import Path


SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "summarize_ops_health.py"


def _load_script_module():
    spec = importlib.util.spec_from_file_location("summarize_ops_health", SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def _seed_ready_reports(project_root: Path) -> None:
    _write_json(
        project_root / "logs" / "release-regression" / "release-regression-latest.json",
        {
            "ready": True,
            "checked_at": "2026-07-13T00:00:00+00:00",
            "summary": {"pass": 5, "fail": 0, "skipped": 0},
            "steps": [{"id": "pytest", "status": "pass"}],
        },
    )
    _write_json(
        project_root / "logs" / "production-release-readiness" / "production-release-readiness-20260713-000000Z.json",
        {
            "ready": True,
            "checked_at": "2026-07-13T00:00:01+00:00",
            "issues": [],
            "warnings": [],
            "summary": {
                "phase_delivery_pass": 5,
                "phase_delivery_external_required": 0,
                "postgresql_cutover_drill_ready": True,
            },
        },
    )
    _write_json(
        project_root / "logs" / "field-resource-closure" / "field-resource-closure-manifest.json",
        {"ready": True, "summary": {"pass": 4, "warn": 0, "fail": 0, "external_required": 0}},
    )
    _write_json(
        project_root / "logs" / "field-enhanced-acceptance" / "field-enhanced-acceptance-report.json",
        {
            "ready": True,
            "field_ready": True,
            "external_required": False,
            "summary": {"pass": 4, "warn": 0, "fail": 0, "external_required": 0},
        },
    )
    _write_json(
        project_root / "logs" / "postgresql-cutover-drill" / "postgresql-cutover-drill-latest.json",
        {
            "ready": True,
            "checked_at": "2026-07-13T00:00:02+00:00",
            "database_url_source": "local_postgresql",
            "summary": {"pass": 5, "fail": 0, "external_required": 0, "skipped": 0},
        },
    )
    _write_json(
        project_root / "logs" / "postgresql-runtime-smoke" / "postgresql-runtime-smoke-report.json",
        {
            "ok": True,
            "checked_at": "2026-07-13T00:00:03+00:00",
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
        },
    )


def test_collect_ops_health_reports_ready_when_all_evidence_passes(tmp_path):
    module = _load_script_module()
    _seed_ready_reports(tmp_path)

    payload = module.collect_ops_health(tmp_path)

    assert payload["ready"] is True
    assert payload["summary"]["pass"] == 6
    assert payload["summary"]["fail"] == 0
    assert payload["summary"]["missing"] == 0
    components = {item["id"]: item for item in payload["components"]}
    assert components["postgresql_cutover_drill"]["metrics"]["database_url_source"] == "local_postgresql"
    assert components["production_release_readiness"]["metrics"]["postgresql_cutover_drill_ready"] is True
    assert payload["blocking"] == []


def test_collect_ops_health_blocks_when_required_report_is_missing(tmp_path):
    module = _load_script_module()
    _seed_ready_reports(tmp_path)
    (tmp_path / "logs" / "postgresql-cutover-drill" / "postgresql-cutover-drill-latest.json").unlink()

    payload = module.collect_ops_health(tmp_path)

    assert payload["ready"] is False
    assert payload["summary"]["missing"] == 1
    blocking_ids = {item["id"] for item in payload["blocking"]}
    assert "postgresql_cutover_drill" in blocking_ids


def test_write_report_persists_latest_json_and_markdown(tmp_path):
    module = _load_script_module()
    _seed_ready_reports(tmp_path)
    payload = module.collect_ops_health(tmp_path)

    artifacts = module.write_report(payload, tmp_path / "out")

    assert Path(artifacts["json_report_path"]).exists()
    assert Path(artifacts["markdown_report_path"]).exists()
    assert Path(artifacts["latest_json_report_path"]).exists()
    assert Path(artifacts["latest_markdown_report_path"]).exists()
    latest = json.loads(Path(artifacts["latest_json_report_path"]).read_text(encoding="utf-8"))
    assert latest["ready"] is True
