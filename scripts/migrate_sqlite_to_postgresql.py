"""Export SQLite runtime data and import it into PostgreSQL.

The migration format is one JSONL file per table plus a manifest. This keeps
the migration auditable and easy to retry in offline delivery environments.
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Iterable


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.services.database import DatabaseService  # noqa: E402
from backend.services.sql_dialect import FIRST_WAVE_TABLE_COLUMNS  # noqa: E402


DEFAULT_TABLES = tuple(FIRST_WAVE_TABLE_COLUMNS.keys())


def _normalize_tables(values: Iterable[str] | None) -> list[str]:
    requested = [str(value).strip() for value in (values or []) if str(value).strip()]
    if not requested:
        return list(DEFAULT_TABLES)
    unknown = [table for table in requested if table not in FIRST_WAVE_TABLE_COLUMNS]
    if unknown:
        raise ValueError(f"Unsupported migration tables: {', '.join(unknown)}")
    return requested


def _table_exists(connection: sqlite3.Connection, table: str) -> bool:
    row = connection.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table,),
    ).fetchone()
    return row is not None


def export_sqlite_to_jsonl(
    *,
    sqlite_db: str | Path,
    output_dir: str | Path,
    tables: Iterable[str] | None = None,
    skip_missing: bool = True,
) -> dict:
    source = Path(sqlite_db)
    if not source.exists():
        raise FileNotFoundError(f"SQLite database not found: {source}")

    target = Path(output_dir)
    target.mkdir(parents=True, exist_ok=True)
    selected_tables = _normalize_tables(tables)

    exported = []
    skipped = []
    with sqlite3.connect(source) as connection:
        connection.row_factory = sqlite3.Row
        for table in selected_tables:
            if not _table_exists(connection, table):
                if skip_missing:
                    skipped.append({"table": table, "reason": "missing"})
                    continue
                raise ValueError(f"SQLite table is missing: {table}")

            columns = FIRST_WAVE_TABLE_COLUMNS[table]
            column_sql = ", ".join(columns)
            rows = connection.execute(f"SELECT {column_sql} FROM {table}").fetchall()
            output_file = target / f"{table}.jsonl"
            with output_file.open("w", encoding="utf-8") as handle:
                for row in rows:
                    payload = {column: row[column] for column in columns}
                    handle.write(json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n")
            exported.append({"table": table, "rows": len(rows), "file": output_file.name})

    manifest = {
        "generated_at": datetime.now(UTC).isoformat(),
        "source_db": str(source),
        "tables": exported,
        "skipped": skipped,
    }
    (target / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def import_jsonl_to_postgresql(
    *,
    input_dir: str | Path,
    database_url: str,
    tables: Iterable[str] | None = None,
) -> dict:
    source = Path(input_dir)
    if not source.exists():
        raise FileNotFoundError(f"Migration input directory not found: {source}")
    if not str(database_url or "").strip():
        raise ValueError("database_url is required for PostgreSQL import")

    selected_tables = _normalize_tables(tables)
    db = DatabaseService(
        db_path=str(PROJECT_ROOT / "data" / "postgresql-migration-placeholder.db"),
        database_backend="postgresql",
        database_url=database_url,
    )

    imported = []
    skipped = []
    with db._get_connection() as connection:
        cursor = connection.cursor()
        for table in selected_tables:
            input_file = source / f"{table}.jsonl"
            if not input_file.exists():
                skipped.append({"table": table, "reason": "missing_jsonl"})
                continue

            columns = FIRST_WAVE_TABLE_COLUMNS[table]
            statement = db.sql_dialect.upsert(table, columns)
            count = 0
            with input_file.open("r", encoding="utf-8") as handle:
                for line in handle:
                    line = line.strip()
                    if not line:
                        continue
                    row = json.loads(line)
                    cursor.execute(statement.sql, tuple(row.get(column) for column in columns))
                    count += 1
            imported.append({"table": table, "rows": count})

    return {
        "imported_at": datetime.now(UTC).isoformat(),
        "backend": "postgresql",
        "database_url_configured": True,
        "tables": imported,
        "skipped": skipped,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Migrate runtime data from SQLite to PostgreSQL.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    export_parser = subparsers.add_parser("export", help="Export SQLite data to JSONL files.")
    export_parser.add_argument("--sqlite-db", required=True)
    export_parser.add_argument("--output-dir", required=True)
    export_parser.add_argument("--table", action="append", dest="tables")
    export_parser.add_argument("--strict", action="store_true", help="Fail when a selected table is missing.")

    import_parser = subparsers.add_parser("import", help="Import JSONL files into PostgreSQL.")
    import_parser.add_argument("--input-dir", required=True)
    import_parser.add_argument("--database-url", default=os.environ.get("MONITOR_POSTGRESQL_DATABASE_URL", ""))
    import_parser.add_argument("--table", action="append", dest="tables")

    migrate_parser = subparsers.add_parser("migrate", help="Export from SQLite then import into PostgreSQL.")
    migrate_parser.add_argument("--sqlite-db", required=True)
    migrate_parser.add_argument("--work-dir", required=True)
    migrate_parser.add_argument("--database-url", default=os.environ.get("MONITOR_POSTGRESQL_DATABASE_URL", ""))
    migrate_parser.add_argument("--table", action="append", dest="tables")
    migrate_parser.add_argument("--strict", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "export":
            payload = export_sqlite_to_jsonl(
                sqlite_db=args.sqlite_db,
                output_dir=args.output_dir,
                tables=args.tables,
                skip_missing=not args.strict,
            )
        elif args.command == "import":
            payload = import_jsonl_to_postgresql(
                input_dir=args.input_dir,
                database_url=args.database_url,
                tables=args.tables,
            )
        else:
            export_payload = export_sqlite_to_jsonl(
                sqlite_db=args.sqlite_db,
                output_dir=args.work_dir,
                tables=args.tables,
                skip_missing=not args.strict,
            )
            import_payload = import_jsonl_to_postgresql(
                input_dir=args.work_dir,
                database_url=args.database_url,
                tables=args.tables,
            )
            payload = {"export": export_payload, "import": import_payload}
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        return 1

    print(json.dumps({"ok": True, **payload}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
