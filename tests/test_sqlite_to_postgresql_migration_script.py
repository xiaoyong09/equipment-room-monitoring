import importlib.util
import json
import sqlite3
from pathlib import Path

from backend.services.sql_dialect import FIRST_WAVE_TABLE_COLUMNS, get_sql_dialect


SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "migrate_sqlite_to_postgresql.py"


def _load_script_module():
    spec = importlib.util.spec_from_file_location("migrate_sqlite_to_postgresql", SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _create_sqlite_table(connection, table_name, columns):
    column_defs = []
    for index, column in enumerate(columns):
        if index == 0:
            column_defs.append(f"{column} TEXT PRIMARY KEY")
        else:
            column_defs.append(f"{column} TEXT")
    connection.execute(f"CREATE TABLE {table_name} ({', '.join(column_defs)})")


def test_export_sqlite_to_jsonl_writes_table_files_and_manifest(tmp_path):
    module = _load_script_module()
    db_path = tmp_path / "monitor.db"
    output_dir = tmp_path / "migration"
    with sqlite3.connect(db_path) as connection:
        _create_sqlite_table(connection, "asset_sites", FIRST_WAVE_TABLE_COLUMNS["asset_sites"])
        connection.execute(
            """
            INSERT INTO asset_sites
            (id, name, code, location, description, created_at, updated_at)
            VALUES ('site-a', 'Site A', 'A', '1F', 'demo', '2026-01-01T00:00:00', '2026-01-01T00:00:00')
            """
        )
        connection.commit()

    manifest = module.export_sqlite_to_jsonl(
        sqlite_db=db_path,
        output_dir=output_dir,
        tables=["asset_sites", "asset_rooms"],
        skip_missing=True,
    )

    assert manifest["tables"] == [{"table": "asset_sites", "rows": 1, "file": "asset_sites.jsonl"}]
    assert manifest["skipped"] == [{"table": "asset_rooms", "reason": "missing"}]
    row = json.loads((output_dir / "asset_sites.jsonl").read_text(encoding="utf-8").strip())
    assert row["id"] == "site-a"
    assert row["name"] == "Site A"
    assert (output_dir / "manifest.json").exists()


def test_export_and_import_cover_alarm_workflow_tables(tmp_path, monkeypatch):
    module = _load_script_module()
    db_path = tmp_path / "monitor.db"
    output_dir = tmp_path / "migration"
    tables = ["alarms", "work_orders", "notification_events", "audit_events"]
    with sqlite3.connect(db_path) as connection:
        for table in tables:
            _create_sqlite_table(connection, table, FIRST_WAVE_TABLE_COLUMNS[table])

        connection.execute(
            """
            INSERT INTO alarms
            (id, alarm_type, level, title, description, source_type, source_id, source_name,
             location, room, status, handler, handle_time, handle_note, data, image_url, video_url,
             trigger_value, threshold_value, occurred_at, resolved_at, duration_seconds, created_at, updated_at)
            VALUES ('alarm-a', 'other', 'warning', 'Alarm A', 'demo', 'system', 'source-a', 'source-a',
                    'rack-1', 'A01', 'handling', 'operator-a', '2026-07-13T00:00:00', 'note',
                    '{"smoke_run_id":"run-1"}', '', '', '1.0', '2.0', '2026-07-13T00:00:00', NULL,
                    '0', '2026-07-13T00:00:00', '2026-07-13T00:00:00')
            """
        )
        connection.execute(
            """
            INSERT INTO work_orders
            (id, alarm_id, status, priority, title, description, assignee_id, assignee_name,
             assigned_by, due_at, started_at, resolved_at, resolution_note, snapshot_path, created_at, updated_at)
            VALUES ('wo-a', 'alarm-a', 'open', 'warning', 'Work Order A', 'demo', 'assignee-a', 'Assignee A',
                    'dispatcher', '2026-07-13T01:00:00', NULL, NULL, '', '', '2026-07-13T00:00:00', '2026-07-13T00:00:00')
            """
        )
        connection.execute(
            """
            INSERT INTO notification_events
            (id, alarm_id, work_order_id, channel, recipient_id, recipient_name, status, attempt_count, retry_count,
             request_payload, response_excerpt, error_message, last_attempt_at, sent_at)
            VALUES ('nt-a', 'alarm-a', 'wo-a', 'webhook', 'user-a', 'User A', 'sent', '1', '0',
                    '{"smoke_run_id":"run-1"}', 'ok', '', '2026-07-13T00:00:00', '2026-07-13T00:00:00')
            """
        )
        connection.execute(
            """
            INSERT INTO audit_events
            (id, actor, action, resource_type, resource_id, outcome, detail, created_at)
            VALUES ('au-a', 'operator-a', 'alarm.assign', 'alarm', 'alarm-a', 'success',
                    '{"assigned_to":"assignee-a"}', '2026-07-13T00:00:00')
            """
        )
        connection.commit()

    manifest = module.export_sqlite_to_jsonl(
        sqlite_db=db_path,
        output_dir=output_dir,
        tables=tables,
        skip_missing=False,
    )

    assert {item["table"] for item in manifest["tables"]} == set(tables)
    assert manifest["skipped"] == []
    for table in tables:
        assert (output_dir / f"{table}.jsonl").exists()

    executions = []

    class FakeConnection:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, traceback):
            return False

        def cursor(self):
            return self

        def execute(self, sql, params=None):
            executions.append((sql, params))

    class FakeDatabaseService:
        def __init__(self, *args, **kwargs):
            assert kwargs["database_backend"] == "postgresql"
            self.sql_dialect = get_sql_dialect("postgresql")

        def _get_connection(self):
            return FakeConnection()

    monkeypatch.setattr(module, "DatabaseService", FakeDatabaseService)

    result = module.import_jsonl_to_postgresql(
        input_dir=output_dir,
        database_url="postgresql://monitor:secret@db:5432/monitor",
        tables=tables,
    )

    assert {item["table"] for item in result["tables"]} == set(tables)
    assert len(executions) == len(tables)
    assert any("INSERT INTO alarms" in sql for sql, _ in executions)
    assert any("INSERT INTO work_orders" in sql for sql, _ in executions)
    assert any("INSERT INTO notification_events" in sql for sql, _ in executions)
    assert any("INSERT INTO audit_events" in sql for sql, _ in executions)


def test_import_jsonl_to_postgresql_uses_dialect_upserts(tmp_path, monkeypatch):
    module = _load_script_module()
    input_dir = tmp_path / "migration"
    input_dir.mkdir()
    (input_dir / "asset_sites.jsonl").write_text(
        json.dumps(
            {
                "id": "site-a",
                "name": "Site A",
                "code": "A",
                "location": "1F",
                "description": "demo",
                "created_at": "2026-01-01T00:00:00",
                "updated_at": "2026-01-01T00:00:00",
            }
        ) + "\n",
        encoding="utf-8",
    )
    executions = []

    class FakeConnection:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, traceback):
            return False

        def cursor(self):
            return self

        def execute(self, sql, params=None):
            executions.append((sql, params))

    class FakeDatabaseService:
        def __init__(self, *args, **kwargs):
            assert kwargs["database_backend"] == "postgresql"
            self.sql_dialect = get_sql_dialect("postgresql")

        def _get_connection(self):
            return FakeConnection()

    monkeypatch.setattr(module, "DatabaseService", FakeDatabaseService)

    result = module.import_jsonl_to_postgresql(
        input_dir=input_dir,
        database_url="postgresql://monitor:secret@db:5432/monitor",
        tables=["asset_sites"],
    )

    assert result["backend"] == "postgresql"
    assert result["tables"] == [{"table": "asset_sites", "rows": 1}]
    assert executions[0][0].startswith("INSERT INTO asset_sites")
    assert "ON CONFLICT (id) DO UPDATE SET" in executions[0][0]
    assert executions[0][1][0] == "site-a"
