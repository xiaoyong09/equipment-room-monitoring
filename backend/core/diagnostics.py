"""
Diagnostics bundle export helpers.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
import sqlite3
import zipfile

from ..models.config import SystemConfig


def _collect_db_summary(db) -> dict:
    with sqlite3.connect(db.db_path) as connection:
        cursor = connection.cursor()
        tables = {}
        for table_name in ("cameras", "sensors", "gateways", "alarms", "sensor_data_history"):
            cursor.execute(f"SELECT COUNT(*) FROM {table_name}")
            tables[table_name] = cursor.fetchone()[0]
        cursor.execute("SELECT alarm_type, status, COUNT(*) FROM alarms GROUP BY alarm_type, status")
        alarms = [
            {
                "alarm_type": row[0],
                "status": row[1],
                "count": row[2],
            }
            for row in cursor.fetchall()
        ]
    return {"tables": tables, "alarms": alarms}


def _redact_config(system_config: SystemConfig, redaction: str) -> dict:
    data = system_config.to_dict()
    level = str(redaction or "standard").lower()
    redacted_fields = []

    if level in {"standard", "strict"}:
        data["auth_password_hash"] = "***redacted***"
        data["session_secret"] = "***redacted***"
        data["push_webhook"] = "***redacted***" if data.get("push_webhook") else ""
        redacted_fields.extend(["auth_password_hash", "session_secret", "push_webhook"])

    if level == "strict":
        data["auth_username"] = "***redacted***"
        data["trusted_hosts"] = []
        data["cors_allowed_origins"] = []
        data["db_path"] = "***redacted***"
        data["model_path"] = "***redacted***"
        data["log_path"] = "***redacted***"
        data["backup_path"] = "***redacted***"
        redacted_fields.extend(["auth_username", "trusted_hosts", "cors_allowed_origins", "db_path", "model_path", "log_path", "backup_path"])

    return data, sorted(set(redacted_fields))


def _history_dir(output_root: Path) -> Path:
    output_root.mkdir(parents=True, exist_ok=True)
    return output_root


def _history_index_path(history_root: Path) -> Path:
    return history_root / "index.json"


def _cleanup_status_path(history_root: Path) -> Path:
    return history_root / "cleanup-status.json"


def _allocate_archive_path(history_root: Path, timestamp: str) -> Path:
    candidate = history_root / f"diagnostics-{timestamp}.zip"
    suffix = 1
    while candidate.exists():
        candidate = history_root / f"diagnostics-{timestamp}-{suffix}.zip"
        suffix += 1
    return candidate


def _load_history(history_root: Path) -> list[dict]:
    index_path = _history_index_path(history_root)
    if not index_path.exists():
        return []
    return json.loads(index_path.read_text(encoding="utf-8-sig"))


def _save_history(history_root: Path, items: list[dict]) -> None:
    _history_index_path(history_root).write_text(
        json.dumps(items, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _load_cleanup_status(history_root: Path) -> dict:
    status_path = _cleanup_status_path(history_root)
    if not status_path.exists():
        return {"ran_at": None, "deleted": 0, "remaining": 0}
    return json.loads(status_path.read_text(encoding="utf-8-sig"))


def _save_cleanup_status(history_root: Path, status: dict) -> None:
    _cleanup_status_path(history_root).write_text(
        json.dumps(status, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _prune_history(history_root: Path, items: list[dict], retention_count: int, retention_days: int) -> list[dict]:
    now = datetime.now(UTC)
    max_count = max(1, int(retention_count or 1))
    max_age = max(1, int(retention_days or 1))
    cutoff = now - timedelta(days=max_age)

    retained = []
    for item in items:
        created_at_raw = item.get("created_at")
        try:
            created_at = datetime.fromisoformat(created_at_raw) if created_at_raw else now
        except ValueError:
            created_at = now
        archive_path = Path(item.get("archive_path", ""))
        if created_at < cutoff or not archive_path.exists():
            if archive_path.exists():
                archive_path.unlink(missing_ok=True)
            continue
        retained.append(item)

    for item in retained[max_count:]:
        archive_path = Path(item.get("archive_path", ""))
        if archive_path.exists():
            archive_path.unlink(missing_ok=True)

    return retained[:max_count]


def build_diagnostics_bundle(
    *,
    system_config: SystemConfig,
    config_path: str,
    output_root,
    health_snapshot: dict,
    operations_snapshot: dict,
    db,
    redaction: str = "standard",
):
    history_root = _history_dir(Path(output_root).resolve())
    timestamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%SZ")
    archive_path = _allocate_archive_path(history_root, timestamp)
    manifest = {
        "created_at": datetime.now(UTC).isoformat(),
        "config_path": str(Path(config_path).resolve()),
        "db_path": str(Path(db.db_path).resolve()),
        "archive_name": archive_path.name,
        "redaction": redaction,
    }

    database_summary = _collect_db_summary(db)
    log_dir = Path(system_config.log_path).resolve()
    log_file = log_dir / "application.log"
    log_tail = ""
    if log_file.exists():
        log_tail = "\n".join(log_file.read_text(encoding="utf-8", errors="ignore").splitlines()[-200:])

    redacted_config, redacted_fields = _redact_config(system_config, redaction)

    with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        archive.writestr(
            "redaction-manifest.json",
            json.dumps(
                {
                    "redaction": redaction,
                    "redacted_fields": redacted_fields,
                    "generated_at": manifest["created_at"],
                },
                ensure_ascii=False,
                indent=2,
            ),
        )
        archive.writestr("config/system.json", json.dumps(redacted_config, ensure_ascii=False, indent=2))
        archive.writestr("health.json", json.dumps(health_snapshot, ensure_ascii=False, indent=2))
        archive.writestr("operations.json", json.dumps(operations_snapshot, ensure_ascii=False, indent=2))
        archive.writestr("database-summary.json", json.dumps(database_summary, ensure_ascii=False, indent=2))
        archive.writestr("logs/application.tail.log", log_tail)

    history = _load_history(history_root)
    history.insert(
        0,
        {
            "name": archive_path.name,
            "created_at": manifest["created_at"],
            "archive_path": str(archive_path),
            "redaction": redaction,
            "size_bytes": archive_path.stat().st_size,
        },
    )
    history = _prune_history(
        history_root,
        history,
        retention_count=getattr(system_config, "diagnostics_retention_count", 20),
        retention_days=getattr(system_config, "diagnostics_retention_days", 30),
    )
    _save_history(history_root, history)

    return {
        "archive_path": str(archive_path),
        "created_at": manifest["created_at"],
        "redaction": redaction,
        "redacted_fields": redacted_fields,
    }


def build_field_diagnostics_bundle(
    *,
    system_config: SystemConfig,
    config_path: str,
    output_root,
    health_snapshot: dict,
    operations_snapshot: dict,
    db,
):
    return build_diagnostics_bundle(
        system_config=system_config,
        config_path=config_path,
        output_root=output_root,
        health_snapshot=health_snapshot,
        operations_snapshot=operations_snapshot,
        db=db,
        redaction="strict",
    )


def list_diagnostics_history(output_root) -> list[dict]:
    return _load_history(_history_dir(Path(output_root).resolve()))


def query_diagnostics_history(
    output_root,
    *,
    redaction: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> dict:
    history = list_diagnostics_history(output_root)

    if redaction:
        history = [item for item in history if item.get("redaction") == redaction]

    def parse_iso(value: str | None):
        if not value:
            return None
        return datetime.fromisoformat(value)

    parsed_from = parse_iso(date_from)
    parsed_to = parse_iso(date_to)

    if parsed_from is not None:
        history = [
            item for item in history
            if item.get("created_at") and datetime.fromisoformat(item["created_at"]) >= parsed_from
        ]
    if parsed_to is not None:
        history = [
            item for item in history
            if item.get("created_at") and datetime.fromisoformat(item["created_at"]) <= parsed_to
        ]

    safe_page = max(1, int(page or 1))
    safe_page_size = max(1, min(200, int(page_size or 20)))
    offset = (safe_page - 1) * safe_page_size
    items = history[offset:offset + safe_page_size]
    return {
        "items": items,
        "total": len(history),
        "page": safe_page,
        "page_size": safe_page_size,
    }


def resolve_diagnostics_archive(output_root, archive_name: str) -> Path:
    history_root = _history_dir(Path(output_root).resolve())
    target = history_root / archive_name
    if not target.exists():
        raise FileNotFoundError(archive_name)
    return target


def delete_diagnostics_archive(output_root, archive_name: str) -> bool:
    history_root = _history_dir(Path(output_root).resolve())
    items = _load_history(history_root)
    remaining = []
    deleted = False
    for item in items:
        if item.get("name") == archive_name:
            archive_path = Path(item.get("archive_path", ""))
            if archive_path.exists():
                archive_path.unlink(missing_ok=True)
            deleted = True
            continue
        remaining.append(item)
    if deleted:
        _save_history(history_root, remaining)
    return deleted


def cleanup_diagnostics_history(output_root, system_config: SystemConfig) -> dict:
    history_root = _history_dir(Path(output_root).resolve())
    before = _load_history(history_root)
    after = _prune_history(
        history_root,
        before,
        retention_count=getattr(system_config, "diagnostics_retention_count", 20),
        retention_days=getattr(system_config, "diagnostics_retention_days", 30),
    )
    _save_history(history_root, after)
    status = {
        "ran_at": datetime.now(UTC).isoformat(),
        "deleted": max(0, len(before) - len(after)),
        "remaining": len(after),
    }
    _save_cleanup_status(history_root, status)
    return status


def get_cleanup_status(output_root) -> dict:
    return _load_cleanup_status(_history_dir(Path(output_root).resolve()))
