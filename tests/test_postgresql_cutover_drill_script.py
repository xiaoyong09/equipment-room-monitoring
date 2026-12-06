import importlib.util
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

from backend.services.sql_dialect import FIRST_WAVE_TABLE_COLUMNS


SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "drill_postgresql_cutover.py"


def _load_script_module():
    spec = importlib.util.spec_from_file_location("drill_postgresql_cutover", SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _args(tmp_path, **overrides):
    values = {
        "project_root": str(tmp_path),
        "sqlite_db": str(tmp_path / "data" / "monitor.db"),
        "config_path": str(tmp_path / "config" / "system.json"),
        "output_dir": str(tmp_path / "logs" / "postgresql-cutover-drill"),
        "work_dir": "",
        "database_url": "",
        "use_local_postgresql": False,
        "pg_bin": "",
        "pg_data_dir": "",
        "pg_port": 55438,
        "keep_pg_data": False,
        "tables": ["asset_sites"],
        "strict": True,
        "skip_backup": True,
        "dry_run_export_only": False,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def _create_sqlite_db(path: Path, table: str = "asset_sites") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    columns = list(FIRST_WAVE_TABLE_COLUMNS[table])
    column_defs = [f"{column} TEXT" for column in columns]
    column_defs[0] = f"{columns[0]} TEXT PRIMARY KEY"
    values = []
    for column in columns:
        if column == "id":
            values.append("site-a")
        elif column == "name":
            values.append("Site A")
        elif column.endswith("_at"):
            values.append("2026-07-13T00:00:00")
        else:
            values.append("")
    placeholders = ", ".join("?" for _ in columns)
    with sqlite3.connect(path) as connection:
        connection.execute(f"CREATE TABLE {table} ({', '.join(column_defs)})")
        connection.execute(
            f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({placeholders})",
            values,
        )
        connection.commit()


def test_cutover_drill_without_database_url_marks_external_required_and_writes_reports(tmp_path):
    module = _load_script_module()
    _create_sqlite_db(tmp_path / "data" / "monitor.db")

    payload = module.run_cutover_drill(_args(tmp_path))

    assert payload["ready"] is False
    assert payload["summary"]["external_required"] == 2
    statuses = {step["id"]: step["status"] for step in payload["steps"]}
    assert statuses["sqlite_export"] == "pass"
    assert statuses["postgresql_import"] == "external_required"
    assert statuses["postgresql_runtime_smoke"] == "external_required"
    assert Path(payload["artifacts"]["latest_json_report_path"]).exists()
    assert Path(payload["artifacts"]["latest_markdown_report_path"]).exists()


def test_cutover_drill_ready_when_backup_import_and_smoke_pass(tmp_path, monkeypatch):
    module = _load_script_module()
    _create_sqlite_db(tmp_path / "data" / "monitor.db")
    database_url = "postgresql://monitor:secret@db.example:5432/monitor"
    monkeypatch.setattr(
        module,
        "_backup_runtime",
        lambda project_root, config_path, backup_root: {
            "ready": True,
            "manifest_path": str(backup_root / "monitor-backup" / "manifest.json"),
        },
    )
    monkeypatch.setattr(
        module,
        "import_jsonl_to_postgresql",
        lambda input_dir, database_url, tables: {
            "backend": "postgresql",
            "tables": [{"table": "asset_sites", "rows": 1}],
        },
    )
    monkeypatch.setattr(
        module,
        "run_postgresql_smoke",
        lambda database_url: {"ok": True, "checked": ["asset_sites"]},
    )

    payload = module.run_cutover_drill(
        _args(tmp_path, skip_backup=False, database_url=database_url)
    )

    assert payload["ready"] is True
    assert payload["summary"]["fail"] == 0
    assert payload["summary"]["external_required"] == 0
    assert payload["database_url_redacted"] == "postgresql://monitor:***@db.example:5432/monitor"
    statuses = {step["id"]: step["status"] for step in payload["steps"]}
    assert statuses == {
        "runtime_backup": "pass",
        "sqlite_export": "pass",
        "postgresql_import": "pass",
        "postgresql_runtime_smoke": "pass",
    }


def test_cutover_drill_can_use_temporary_local_postgresql(tmp_path, monkeypatch):
    module = _load_script_module()
    _create_sqlite_db(tmp_path / "data" / "monitor.db")
    local_url = "postgresql://monitor@127.0.0.1:55450/monitor?connect_timeout=5"
    monkeypatch.setattr(
        module,
        "_backup_runtime",
        lambda project_root, config_path, backup_root: {"ready": True, "manifest_path": str(backup_root / "manifest.json")},
    )
    monkeypatch.setattr(
        module,
        "_start_local_postgresql",
        lambda **kwargs: {
            "ok": True,
            "database_url": local_url,
            "database_url_redacted": "postgresql://monitor:***@127.0.0.1:55450/monitor",
            "local_postgresql": {"pg_bin": "pg-bin", "data_dir": "pg-data"},
        },
    )
    monkeypatch.setattr(module, "_stop_local_postgresql", lambda payload: {"ok": True, "stdout": "server stopped", "stderr": ""})
    monkeypatch.setattr(
        module,
        "import_jsonl_to_postgresql",
        lambda input_dir, database_url, tables: {
            "backend": "postgresql",
            "database_url_configured": database_url == local_url,
            "tables": [{"table": "asset_sites", "rows": 1}],
        },
    )
    monkeypatch.setattr(module, "run_postgresql_smoke", lambda database_url: {"ok": database_url == local_url, "checked": ["asset_sites"]})

    payload = module.run_cutover_drill(
        _args(tmp_path, skip_backup=False, use_local_postgresql=True)
    )

    assert payload["ready"] is True
    assert payload["database_url_source"] == "local_postgresql"
    statuses = {step["id"]: step["status"] for step in payload["steps"]}
    assert statuses["local_postgresql_cluster"] == "pass"
    assert statuses["postgresql_import"] == "pass"
    assert statuses["postgresql_runtime_smoke"] == "pass"
    cluster_step = next(step for step in payload["steps"] if step["id"] == "local_postgresql_cluster")
    assert cluster_step["payload"]["local_postgresql"]["cleanup"]["ok"] is True


def test_cutover_drill_fails_when_import_fails(tmp_path, monkeypatch):
    module = _load_script_module()
    _create_sqlite_db(tmp_path / "data" / "monitor.db")
    monkeypatch.setattr(
        module,
        "_backup_runtime",
        lambda project_root, config_path, backup_root: {"ready": True, "manifest_path": "manifest.json"},
    )

    def fail_import(input_dir, database_url, tables):
        raise RuntimeError("import failed")

    monkeypatch.setattr(module, "import_jsonl_to_postgresql", fail_import)
    monkeypatch.setattr(module, "run_postgresql_smoke", lambda database_url: {"ok": True})

    payload = module.run_cutover_drill(
        _args(tmp_path, skip_backup=False, database_url="postgresql://monitor:secret@db:5432/monitor")
    )

    assert payload["ready"] is False
    assert payload["summary"]["fail"] == 1
    statuses = {step["id"]: step["status"] for step in payload["steps"]}
    assert statuses["postgresql_import"] == "fail"
    assert statuses["postgresql_runtime_smoke"] == "skipped"


def test_cutover_drill_cli_returns_2_when_external_required(tmp_path):
    _create_sqlite_db(tmp_path / "data" / "monitor.db")
    env = dict(os.environ)
    env.pop("MONITOR_POSTGRESQL_DATABASE_URL", None)

    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT_PATH),
            "--project-root",
            str(tmp_path),
            "--sqlite-db",
            str(tmp_path / "data" / "monitor.db"),
            "--output-dir",
            str(tmp_path / "logs" / "postgresql-cutover-drill"),
            "--skip-backup",
            "--table",
            "asset_sites",
            "--strict",
        ],
        cwd=SCRIPT_PATH.parents[1],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )

    assert result.returncode == 2
    payload = json.loads(result.stdout)
    assert payload["summary"]["external_required"] == 2
