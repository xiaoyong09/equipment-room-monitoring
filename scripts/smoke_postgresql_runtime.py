"""Smoke-test the PostgreSQL runtime database adapter.

This script expects a PostgreSQL database URL that points to a disposable
database or schema. It creates the runtime tables if needed, performs a small
asset and model-release CRUD flow, and cleans up the rows it created.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.models.asset import AssetRecord, AssetRoom, AssetSite  # noqa: E402
from backend.models.alarm import Alarm, AlarmLevel, AlarmStatus, AlarmType  # noqa: E402
from backend.models.audit_event import AuditEvent  # noqa: E402
from backend.models.notification import NotificationEvent  # noqa: E402
from backend.models.ops_health import OpsHealthRefreshJobRecord  # noqa: E402
from backend.models.model_release import VisualModelReleaseRecord  # noqa: E402
from backend.models.work_order import WorkOrder, WorkOrderStatus  # noqa: E402
from backend.services.database import DatabaseService  # noqa: E402

POSTGRESQL_RUNTIME_SMOKE_REPORT_FILENAME = "postgresql-runtime-smoke-report.json"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Smoke-test PostgreSQL runtime storage.")
    parser.add_argument(
        "--database-url",
        default=os.environ.get("MONITOR_POSTGRESQL_DATABASE_URL", ""),
        help="PostgreSQL connection URL. Defaults to MONITOR_POSTGRESQL_DATABASE_URL.",
    )
    parser.add_argument(
        "--skip-if-missing",
        action="store_true",
        help="Exit successfully when no PostgreSQL URL is configured.",
    )
    parser.add_argument(
        "--output-dir",
        default=os.environ.get("MONITOR_POSTGRESQL_SMOKE_OUTPUT_DIR", ""),
        help="Optional directory for postgresql-runtime-smoke-report.json.",
    )
    return parser


def _cleanup_smoke_rows(
    db: DatabaseService,
    site_id: str,
    release_id: str,
    alarm_id: str,
    work_order_id: str,
    notification_id: str,
    audit_id: str,
    ops_job_id: str,
) -> None:
    with db._get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM notification_events WHERE id = ?", (notification_id,))
        cursor.execute("DELETE FROM work_orders WHERE id = ?", (work_order_id,))
        cursor.execute("DELETE FROM audit_events WHERE id = ?", (audit_id,))
        cursor.execute("DELETE FROM ops_health_refresh_jobs WHERE id = ?", (ops_job_id,))
        cursor.execute("DELETE FROM alarms WHERE id = ?", (alarm_id,))
    db.delete_asset_site(site_id)
    with db._get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM visual_model_release_records WHERE id = ?", (release_id,))


def run_smoke(database_url: str) -> dict:
    run_id = uuid.uuid4().hex[:12]
    site = AssetSite(id=f"pg-smoke-site-{run_id}", name=f"PostgreSQL Smoke Site {run_id}")
    room = AssetRoom(id=f"pg-smoke-room-{run_id}", site_id=site.id, name="A01", floor_name="1F")
    asset = AssetRecord(
        id=f"pg-smoke-asset-{run_id}",
        name="UPS Smoke Asset",
        asset_type="ups",
        site_id=site.id,
        room_id=room.id,
        device_ref_type="sensor",
        device_ref_id=f"pg-smoke-sensor-{run_id}",
        metadata={"smoke_run_id": run_id},
    )
    release = VisualModelReleaseRecord(
        id=f"pg-smoke-release-{run_id}",
        action="activate",
        model_name=f"pg-smoke-model-{run_id}",
        stage="pilot",
        operator="postgresql-smoke",
        quality_gate_summary="smoke",
    )
    alarm = Alarm(
        id=f"pg-smoke-alarm-{run_id}",
        alarm_type=AlarmType.OTHER,
        level=AlarmLevel.WARNING,
        title=f"PostgreSQL Smoke Alarm {run_id}",
        source_type="system",
        source_id=f"pg-smoke-source-{run_id}",
        source_name="PostgreSQL Smoke",
        room=room.id,
        status=AlarmStatus.HANDLING,
        data={"smoke_run_id": run_id},
        occurred_at=datetime.now(UTC),
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )
    work_order = WorkOrder(
        id=f"pg-smoke-work-order-{run_id}",
        alarm_id=alarm.id,
        status=WorkOrderStatus.OPEN,
        title=f"PostgreSQL Smoke Work Order {run_id}",
        description="Smoke work order",
        assignee_id="postgresql-smoke",
        assignee_name="PostgreSQL Smoke",
        assigned_by="postgresql-smoke",
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )
    notification = NotificationEvent(
        id=f"pg-smoke-notification-{run_id}",
        alarm_id=alarm.id,
        work_order_id=work_order.id,
        channel="webhook",
        recipient_id="postgresql-smoke",
        recipient_name="PostgreSQL Smoke",
        status="sent",
        attempt_count=1,
        retry_count=0,
        request_payload={"smoke_run_id": run_id},
        response_excerpt="ok",
        sent_at=datetime.now(UTC),
        last_attempt_at=datetime.now(UTC),
    )
    audit = AuditEvent(
        id=f"pg-smoke-audit-{run_id}",
        actor="postgresql-smoke",
        action="postgresql.smoke.check",
        resource_type="smoke",
        resource_id=run_id,
        outcome="success",
        detail={"smoke_run_id": run_id},
        created_at=datetime.now(UTC),
    )
    ops_job = OpsHealthRefreshJobRecord(
        id=f"pg-smoke-ops-job-{run_id}",
        profile="summary",
        status="succeeded",
        actor="postgresql-smoke",
        result={"ready": True, "smoke_run_id": run_id},
        created_at=datetime.now(UTC),
        started_at=datetime.now(UTC),
        finished_at=datetime.now(UTC),
    )

    db = DatabaseService(
        db_path=str(PROJECT_ROOT / "data" / "postgresql-smoke-placeholder.db"),
        database_backend="postgresql",
        database_url=database_url,
    )

    try:
        db.save_asset_site(site)
        db.save_asset_room(room)
        db.save_asset_record(asset)
        db.save_visual_model_release_record(release)
        db.save_alarm(alarm)
        db.save_work_order(work_order)
        db.save_notification_event(notification)
        db.save_audit_event(audit)
        db.save_ops_health_refresh_job(ops_job)

        restored_site = db.get_asset_site(site.id)
        restored_asset = db.get_asset_record(asset.id)
        release_rows = db.list_visual_model_release_records(model_name=release.model_name, limit=5)
        restored_alarm = db.get_alarm(alarm.id)
        restored_work_order = db.get_work_order_by_alarm(alarm.id)
        notification_rows = db.list_notification_events(alarm_id=alarm.id, work_order_id=work_order.id)
        audit_rows = db.list_audit_events(resource_type="smoke", resource_id=run_id)
        restored_ops_job = db.get_ops_health_refresh_job(ops_job.id)

        if not restored_site or restored_site.name != site.name:
            raise RuntimeError("PostgreSQL smoke site roundtrip failed.")
        if not restored_asset or restored_asset.metadata.get("smoke_run_id") != run_id:
            raise RuntimeError("PostgreSQL smoke asset roundtrip failed.")
        if not release_rows or release_rows[0].id != release.id:
            raise RuntimeError("PostgreSQL smoke release record roundtrip failed.")
        if not restored_alarm or restored_alarm.title != alarm.title or restored_alarm.status != AlarmStatus.HANDLING:
            raise RuntimeError("PostgreSQL smoke alarm roundtrip failed.")
        if not restored_work_order or restored_work_order.alarm_id != alarm.id:
            raise RuntimeError("PostgreSQL smoke work order roundtrip failed.")
        if not notification_rows or notification_rows[0].id != notification.id:
            raise RuntimeError("PostgreSQL smoke notification roundtrip failed.")
        if not audit_rows or audit_rows[0].id != audit.id:
            raise RuntimeError("PostgreSQL smoke audit roundtrip failed.")
        if not restored_ops_job or restored_ops_job.result.get("smoke_run_id") != run_id:
            raise RuntimeError("PostgreSQL smoke ops health refresh job roundtrip failed.")

        return {
            "ok": True,
            "backend": "postgresql",
            "run_id": run_id,
            "checked_at": datetime.now(UTC).isoformat(),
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
    finally:
        _cleanup_smoke_rows(db, site.id, release.id, alarm.id, work_order.id, notification.id, audit.id, ops_job.id)


def write_report(payload: dict, output_dir: str | Path) -> dict:
    target = Path(output_dir).resolve()
    target.mkdir(parents=True, exist_ok=True)
    report_path = target / POSTGRESQL_RUNTIME_SMOKE_REPORT_FILENAME
    report_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"json_report_path": str(report_path)}


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    database_url = str(args.database_url or "").strip()
    if not database_url:
        payload = {
            "ok": bool(args.skip_if_missing),
            "skipped": True,
            "reason": "PostgreSQL URL is not configured.",
            "checked_at": datetime.now(UTC).isoformat(),
        }
        if args.output_dir:
            payload["artifacts"] = write_report(payload, args.output_dir)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0 if args.skip_if_missing else 2

    try:
        payload = run_smoke(database_url)
    except Exception as exc:
        payload = {"ok": False, "error": str(exc), "checked_at": datetime.now(UTC).isoformat()}
        if args.output_dir:
            payload["artifacts"] = write_report(payload, args.output_dir)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 1

    if args.output_dir:
        payload["artifacts"] = write_report(payload, args.output_dir)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
