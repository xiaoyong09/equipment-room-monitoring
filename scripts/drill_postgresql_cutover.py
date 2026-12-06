"""Run an auditable SQLite-to-PostgreSQL cutover drill.

The drill combines the existing backup, JSONL migration, import, and
PostgreSQL runtime smoke checks into one report so operators can repeat the
same sequence before a formal site cutover.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.core.backup import create_runtime_backup  # noqa: E402
from backend.models.config import SystemConfig  # noqa: E402
from scripts.migrate_sqlite_to_postgresql import (  # noqa: E402
    export_sqlite_to_jsonl,
    import_jsonl_to_postgresql,
)
from scripts.smoke_postgresql_runtime import run_smoke as run_postgresql_smoke  # noqa: E402
from scripts import run_postgresql_smoke_local as local_pg  # noqa: E402


REPORT_FILENAME = "postgresql-cutover-drill-latest.json"


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _utc_timestamp() -> str:
    return datetime.now(UTC).strftime("%Y%m%d-%H%M%SZ")


def _resolve_path(project_root: Path, value: str | Path) -> Path:
    candidate = Path(value)
    if candidate.is_absolute():
        return candidate.resolve()
    return (project_root / candidate).resolve()


def _redact_database_url(database_url: str) -> str:
    value = str(database_url or "").strip()
    if not value:
        return ""
    try:
        parts = urlsplit(value)
    except ValueError:
        return "<invalid-url>"
    if not parts.netloc:
        return value
    host = parts.hostname or ""
    port = f":{parts.port}" if parts.port else ""
    user = parts.username or ""
    userinfo = f"{user}:***@" if user else ""
    return urlunsplit((parts.scheme, f"{userinfo}{host}{port}", parts.path, "", ""))


def _step(step_id: str, label: str, status: str, detail: str = "", payload: dict | None = None) -> dict:
    return {
        "id": step_id,
        "label": label,
        "status": status,
        "detail": detail,
        "payload": payload or {},
        "checked_at": _utc_now(),
    }


def _summarize_steps(steps: list[dict]) -> dict:
    summary = {"pass": 0, "fail": 0, "external_required": 0, "skipped": 0}
    for step in steps:
        status = str(step.get("status") or "")
        summary[status] = summary.get(status, 0) + 1
    return summary


def _backup_runtime(project_root: Path, config_path: Path, backup_root: Path) -> dict:
    config = SystemConfig.load(str(config_path))
    return create_runtime_backup(
        system_config=config,
        config_path=str(config_path),
        backup_root=backup_root,
        include_model=False,
        include_frontend=False,
    )


def _start_local_postgresql(
    *,
    pg_bin: str = "",
    data_dir: str = "",
    output_dir: Path,
    port: int = local_pg.DEFAULT_PORT,
    keep_data: bool = False,
) -> dict:
    resolved_pg_bin = Path(pg_bin).resolve() if pg_bin else local_pg._find_pg_bin()
    if not resolved_pg_bin:
        return {"ok": False, "skipped": True, "reason": "Local PostgreSQL binaries are not available.", "checked_at": _utc_now()}
    if not (resolved_pg_bin / "initdb.exe").exists() or not (resolved_pg_bin / "pg_ctl.exe").exists():
        return {"ok": False, "skipped": True, "reason": "Local PostgreSQL initdb/pg_ctl are not available.", "checked_at": _utc_now()}

    run_id = uuid.uuid4().hex[:10]
    target_output = Path(output_dir).resolve()
    target_output.mkdir(parents=True, exist_ok=True)
    target_data = Path(data_dir).resolve() if data_dir else target_output / f"pgdata-cutover-{run_id}"
    target_log = target_output / f"postgres-cutover-{run_id}.log"
    control_log = target_output / f"postgres-cutover-{run_id}.ctl.log"
    selected_port = local_pg._find_free_port(int(port))
    user = "monitor"
    database = "monitor"
    database_url = f"postgresql://{user}@127.0.0.1:{selected_port}/{database}?connect_timeout=5"
    pg_ctl = resolved_pg_bin / "pg_ctl.exe"

    try:
        if target_data.exists():
            shutil.rmtree(target_data)
        local_pg._check(
            local_pg._run(
                [str(resolved_pg_bin / "initdb.exe"), "-D", str(target_data), "-U", user, "--auth=trust", "--encoding=UTF8"],
                timeout=90,
            ),
            "initdb",
        )
        local_pg._check(
            local_pg._run_to_log(
                [
                    str(pg_ctl),
                    "-D",
                    str(target_data),
                    "-o",
                    f"-p {selected_port} -h 127.0.0.1",
                    "-l",
                    str(target_log),
                    "start",
                ],
                control_log,
                timeout=60,
            ),
            "pg_ctl start",
        )
        local_pg._wait_for_tcp("127.0.0.1", selected_port, 90)
        local_pg._create_database(resolved_pg_bin, selected_port, user, database)
    except Exception as exc:
        if target_data.exists():
            local_pg._run([str(pg_ctl), "-D", str(target_data), "stop", "-m", "fast"], timeout=60)
            if not keep_data:
                shutil.rmtree(target_data, ignore_errors=True)
        return {
            "ok": False,
            "skipped": True,
            "reason": "Local PostgreSQL runtime is not available.",
            "error": str(exc),
            "checked_at": _utc_now(),
            "local_postgresql": {
                "pg_bin": str(resolved_pg_bin),
                "data_dir": str(target_data),
                "log_path": str(target_log),
                "control_log_path": str(control_log),
                "host": "127.0.0.1",
                "port": selected_port,
                "database": database,
                "user": user,
                "kept": bool(keep_data),
            },
        }

    return {
        "ok": True,
        "checked_at": _utc_now(),
        "database_url": database_url,
        "database_url_redacted": _redact_database_url(database_url),
        "local_postgresql": {
            "pg_bin": str(resolved_pg_bin),
            "data_dir": str(target_data),
            "log_path": str(target_log),
            "control_log_path": str(control_log),
            "host": "127.0.0.1",
            "port": selected_port,
            "database": database,
            "user": user,
            "kept": bool(keep_data),
        },
    }


def _stop_local_postgresql(cluster_payload: dict) -> dict:
    info = dict(cluster_payload.get("local_postgresql") or {})
    data_dir = Path(str(info.get("data_dir") or ""))
    pg_bin = Path(str(info.get("pg_bin") or ""))
    keep_data = bool(info.get("kept"))
    if not data_dir or not pg_bin:
        return {"ok": False, "reason": "Local PostgreSQL cluster metadata is missing."}
    result = local_pg._run([str(pg_bin / "pg_ctl.exe"), "-D", str(data_dir), "stop", "-m", "fast"], timeout=60)
    cleanup = {
        "ok": result.returncode == 0,
        "stdout": (result.stdout or "").strip(),
        "stderr": (result.stderr or "").strip(),
    }
    if not keep_data and data_dir.exists():
        shutil.rmtree(data_dir, ignore_errors=True)
    return cleanup


def run_cutover_drill(args: argparse.Namespace) -> dict:
    project_root = Path(args.project_root).resolve()
    output_dir = _resolve_path(project_root, args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    timestamp = _utc_timestamp()
    run_dir = _resolve_path(project_root, args.work_dir) if args.work_dir else output_dir / f"run-{timestamp}"
    run_dir.mkdir(parents=True, exist_ok=True)

    sqlite_db = _resolve_path(project_root, args.sqlite_db)
    config_path = _resolve_path(project_root, args.config_path)
    migration_dir = run_dir / "migration-jsonl"
    backup_root = run_dir / "runtime-backups"
    database_url = str(args.database_url or "").strip()
    tables = list(args.tables or [])
    steps: list[dict] = []
    local_cluster_payload: dict = {}

    if args.skip_backup:
        steps.append(_step("runtime_backup", "Runtime backup", "skipped", "Skipped by --skip-backup."))
    else:
        try:
            backup_payload = _backup_runtime(project_root, config_path, backup_root)
            status = "pass" if backup_payload.get("ready") else "fail"
            detail = "" if status == "pass" else "Runtime backup reported issues."
            steps.append(_step("runtime_backup", "Runtime backup", status, detail, backup_payload))
        except Exception as exc:
            steps.append(_step("runtime_backup", "Runtime backup", "fail", str(exc)))

    if not any(step["status"] == "fail" for step in steps):
        try:
            export_payload = export_sqlite_to_jsonl(
                sqlite_db=sqlite_db,
                output_dir=migration_dir,
                tables=tables,
                skip_missing=not bool(args.strict),
            )
            steps.append(_step("sqlite_export", "SQLite JSONL export", "pass", payload=export_payload))
        except Exception as exc:
            steps.append(_step("sqlite_export", "SQLite JSONL export", "fail", str(exc)))
    else:
        steps.append(_step("sqlite_export", "SQLite JSONL export", "skipped", "Skipped because backup failed."))

    if not database_url and bool(args.use_local_postgresql) and not any(step["status"] == "fail" for step in steps):
        local_cluster_payload = _start_local_postgresql(
            pg_bin=str(args.pg_bin or ""),
            data_dir=str(args.pg_data_dir or ""),
            output_dir=run_dir / "local-postgresql",
            port=int(args.pg_port),
            keep_data=bool(args.keep_pg_data),
        )
        if local_cluster_payload.get("ok"):
            database_url = str(local_cluster_payload.get("database_url") or "")
            steps.append(_step("local_postgresql_cluster", "Local PostgreSQL cluster", "pass", payload=local_cluster_payload))
        else:
            status = "external_required" if local_cluster_payload.get("skipped") else "fail"
            steps.append(
                _step(
                    "local_postgresql_cluster",
                    "Local PostgreSQL cluster",
                    status,
                    str(local_cluster_payload.get("reason") or local_cluster_payload.get("error") or ""),
                    local_cluster_payload,
                )
            )

    can_import = not any(step["status"] == "fail" for step in steps)
    if not database_url:
        steps.append(
            _step(
                "postgresql_import",
                "PostgreSQL JSONL import",
                "external_required",
                "PostgreSQL URL is not configured. Provide --database-url or MONITOR_POSTGRESQL_DATABASE_URL.",
            )
        )
    elif args.dry_run_export_only:
        steps.append(
            _step(
                "postgresql_import",
                "PostgreSQL JSONL import",
                "external_required",
                "Skipped by --dry-run-export-only. Full cutover readiness requires a PostgreSQL import.",
            )
        )
    elif can_import:
        try:
            import_payload = import_jsonl_to_postgresql(
                input_dir=migration_dir,
                database_url=database_url,
                tables=tables,
            )
            steps.append(_step("postgresql_import", "PostgreSQL JSONL import", "pass", payload=import_payload))
        except Exception as exc:
            steps.append(_step("postgresql_import", "PostgreSQL JSONL import", "fail", str(exc)))
    else:
        steps.append(_step("postgresql_import", "PostgreSQL JSONL import", "skipped", "Skipped because export failed."))

    can_smoke = not any(step["status"] == "fail" for step in steps)
    if not database_url:
        steps.append(
            _step(
                "postgresql_runtime_smoke",
                "PostgreSQL runtime CRUD smoke",
                "external_required",
                "PostgreSQL URL is not configured. Provide --database-url or MONITOR_POSTGRESQL_DATABASE_URL.",
            )
        )
    elif args.dry_run_export_only:
        steps.append(
            _step(
                "postgresql_runtime_smoke",
                "PostgreSQL runtime CRUD smoke",
                "external_required",
                "Skipped by --dry-run-export-only. Full cutover readiness requires a PostgreSQL runtime smoke.",
            )
        )
    elif can_smoke:
        try:
            smoke_payload = run_postgresql_smoke(database_url)
            steps.append(
                _step(
                    "postgresql_runtime_smoke",
                    "PostgreSQL runtime CRUD smoke",
                    "pass" if smoke_payload.get("ok") else "fail",
                    payload=smoke_payload,
                )
            )
        except Exception as exc:
            steps.append(_step("postgresql_runtime_smoke", "PostgreSQL runtime CRUD smoke", "fail", str(exc)))
    else:
        steps.append(_step("postgresql_runtime_smoke", "PostgreSQL runtime CRUD smoke", "skipped", "Skipped because import failed."))

    if local_cluster_payload.get("ok"):
        cleanup_payload = _stop_local_postgresql(local_cluster_payload)
        local_cluster_payload.setdefault("local_postgresql", {})
        local_cluster_payload["local_postgresql"]["cleanup"] = cleanup_payload
        for step in steps:
            if step.get("id") == "local_postgresql_cluster":
                step["payload"] = local_cluster_payload
                break

    summary = _summarize_steps(steps)
    statuses = {str(step.get("id") or ""): str(step.get("status") or "") for step in steps}
    required_steps = ("runtime_backup", "sqlite_export", "postgresql_import", "postgresql_runtime_smoke")
    payload = {
        "schema_version": "postgresql-cutover-drill.v1",
        "checked_at": _utc_now(),
        "ready": all(statuses.get(step_id) == "pass" for step_id in required_steps),
        "summary": summary,
        "project_root": str(project_root),
        "run_dir": str(run_dir),
        "sqlite_db": str(sqlite_db),
        "config_path": str(config_path),
        "migration_dir": str(migration_dir),
        "database_url_configured": bool(database_url),
        "database_url_source": "local_postgresql" if local_cluster_payload.get("ok") else "configured" if database_url else "",
        "database_url_redacted": _redact_database_url(database_url),
        "tables": tables,
        "rollback": {
            "instruction": "If cutover validation fails, keep database_backend=sqlite and restore the runtime backup recorded by the runtime_backup step.",
            "backup_manifest_path": str((steps[0].get("payload") or {}).get("manifest_path") or ""),
        },
        "steps": steps,
    }
    artifacts = write_report(payload, output_dir)
    payload["artifacts"] = artifacts
    Path(artifacts["json_report_path"]).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    Path(artifacts["latest_json_report_path"]).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload


def render_markdown_report(payload: dict) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), dict) else {}
    lines = [
        "# PostgreSQL Cutover Drill",
        "",
        f"- Ready: `{payload.get('ready')}`",
        f"- Checked at: `{payload.get('checked_at', '')}`",
        f"- SQLite DB: `{payload.get('sqlite_db', '')}`",
        f"- Migration dir: `{payload.get('migration_dir', '')}`",
        f"- Database URL configured: `{payload.get('database_url_configured')}`",
        f"- Summary: pass `{summary.get('pass', 0)}`, fail `{summary.get('fail', 0)}`, external_required `{summary.get('external_required', 0)}`, skipped `{summary.get('skipped', 0)}`",
        "",
        "## Steps",
        "",
    ]
    for step in list(payload.get("steps") or []):
        lines.append(f"- `{step.get('status', '')}` {step.get('label', '')}: {step.get('detail') or '-'}")
    lines.extend(
        [
            "",
            "## Rollback",
            "",
            f"- Backup manifest: `{(payload.get('rollback') or {}).get('backup_manifest_path', '')}`",
            "- Keep `database_backend=sqlite` until the drill is ready.",
            "",
        ]
    )
    return "\n".join(lines)


def write_report(payload: dict, output_dir: str | Path) -> dict:
    target = Path(output_dir).resolve()
    target.mkdir(parents=True, exist_ok=True)
    stem = f"postgresql-cutover-drill-{_utc_timestamp()}"
    json_path = target / f"{stem}.json"
    markdown_path = target / f"{stem}.md"
    latest_json_path = target / REPORT_FILENAME
    latest_markdown_path = target / "postgresql-cutover-drill-latest.md"
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    markdown_path.write_text(render_markdown_report(payload), encoding="utf-8")
    latest_json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    latest_markdown_path.write_text(render_markdown_report(payload), encoding="utf-8")
    return {
        "json_report_path": str(json_path),
        "markdown_report_path": str(markdown_path),
        "latest_json_report_path": str(latest_json_path),
        "latest_markdown_report_path": str(latest_markdown_path),
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run a SQLite-to-PostgreSQL cutover drill.")
    parser.add_argument("--project-root", default=str(PROJECT_ROOT))
    parser.add_argument("--sqlite-db", default="data/monitor.db")
    parser.add_argument("--config-path", default=os.environ.get("MONITOR_CONFIG_PATH", "config/system.json"))
    parser.add_argument("--output-dir", default="logs/postgresql-cutover-drill")
    parser.add_argument("--work-dir", default="")
    parser.add_argument("--database-url", default=os.environ.get("MONITOR_POSTGRESQL_DATABASE_URL", ""))
    parser.add_argument("--use-local-postgresql", action="store_true", help="Create a temporary local PostgreSQL cluster when --database-url is absent.")
    parser.add_argument("--pg-bin", default="", help="Directory containing initdb.exe, pg_ctl.exe, and psql.exe for --use-local-postgresql.")
    parser.add_argument("--pg-data-dir", default="", help="Optional local PostgreSQL data directory for --use-local-postgresql.")
    parser.add_argument("--pg-port", type=int, default=local_pg.DEFAULT_PORT)
    parser.add_argument("--keep-pg-data", action="store_true")
    parser.add_argument("--table", action="append", dest="tables", default=[])
    parser.add_argument("--strict", action="store_true", help="Fail when selected SQLite tables are missing.")
    parser.add_argument("--skip-backup", action="store_true")
    parser.add_argument("--dry-run-export-only", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args(argv)
    payload = run_cutover_drill(args)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    if payload.get("ready"):
        return 0
    if int((payload.get("summary") or {}).get("fail") or 0) == 0:
        return 2
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
