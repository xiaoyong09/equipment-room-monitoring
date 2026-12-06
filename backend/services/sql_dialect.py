"""SQL dialect helpers for the database platformization workstream."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, List, Sequence


PLATFORM_TABLE_COLUMNS = {
    "cameras": [
        "id",
        "name",
        "ip",
        "port",
        "camera_type",
        "username",
        "password",
        "rtsp_url",
        "rtsp_main",
        "rtsp_sub",
        "location",
        "room",
        "floor",
        "status",
        "is_enabled",
        "manufacturer",
        "model",
        "config",
        "rois",
        "indicators",
        "meters",
        "switches",
        "created_at",
        "updated_at",
    ],
    "sensors": [
        "id",
        "name",
        "sensor_type",
        "device_serial",
        "location",
        "room",
        "unit",
        "min_value",
        "max_value",
        "warning_low",
        "warning_high",
        "critical_low",
        "critical_high",
        "status",
        "current_value",
        "last_value_time",
        "gateway_id",
        "battery_level",
        "created_at",
        "updated_at",
    ],
    "gateways": [
        "id",
        "name",
        "device_type",
        "protocol_type",
        "protocol_config",
        "ip",
        "mac",
        "status",
        "room",
        "last_seen",
        "last_poll_at",
        "last_poll_status",
        "last_poll_message",
        "consecutive_poll_failures",
        "last_connection_test_at",
        "last_connection_test_status",
        "last_connection_test_message",
        "created_at",
    ],
    "audio_sources": [
        "id",
        "name",
        "source_kind",
        "stream_url",
        "room",
        "location",
        "linked_camera_id",
        "is_enabled",
        "status",
        "sample_rate",
        "channel_count",
        "baseline_status",
        "baseline_profile",
        "warning_threshold",
        "critical_threshold",
        "consecutive_seconds",
        "smoothing_seconds",
        "current_score",
        "last_score_at",
        "last_error",
        "notes",
        "created_at",
        "updated_at",
    ],
    "alarms": [
        "id",
        "alarm_type",
        "level",
        "title",
        "description",
        "source_type",
        "source_id",
        "source_name",
        "location",
        "room",
        "status",
        "handler",
        "handle_time",
        "handle_note",
        "data",
        "image_url",
        "video_url",
        "trigger_value",
        "threshold_value",
        "occurred_at",
        "resolved_at",
        "duration_seconds",
        "created_at",
        "updated_at",
    ],
    "work_orders": [
        "id",
        "alarm_id",
        "status",
        "priority",
        "title",
        "description",
        "assignee_id",
        "assignee_name",
        "assigned_by",
        "due_at",
        "started_at",
        "resolved_at",
        "resolution_note",
        "snapshot_path",
        "created_at",
        "updated_at",
    ],
    "notification_events": [
        "id",
        "alarm_id",
        "work_order_id",
        "channel",
        "recipient_id",
        "recipient_name",
        "status",
        "attempt_count",
        "retry_count",
        "request_payload",
        "response_excerpt",
        "error_message",
        "last_attempt_at",
        "sent_at",
    ],
    "audit_events": [
        "id",
        "actor",
        "action",
        "resource_type",
        "resource_id",
        "outcome",
        "detail",
        "created_at",
    ],
    "asset_sites": [
        "id",
        "name",
        "code",
        "location",
        "description",
        "created_at",
        "updated_at",
    ],
    "asset_rooms": [
        "id",
        "site_id",
        "name",
        "floor_name",
        "room_type",
        "location",
        "description",
        "created_at",
        "updated_at",
    ],
    "asset_records": [
        "id",
        "name",
        "asset_type",
        "site_id",
        "room_id",
        "device_ref_type",
        "device_ref_id",
        "status",
        "metadata",
        "created_at",
        "updated_at",
    ],
    "visual_model_release_records": [
        "id",
        "action",
        "model_name",
        "stage",
        "previous_model_name",
        "previous_stage",
        "operator",
        "outcome",
        "quality_gate_summary",
        "rollback_source_model",
        "detail",
        "created_at",
    ],
    "ops_health_refresh_jobs": [
        "id",
        "profile",
        "task_type",
        "status",
        "actor",
        "parameters",
        "progress",
        "retry_count",
        "execution_node",
        "timeout_seconds",
        "idempotency_key",
        "lease_id",
        "lease_expires_at",
        "last_heartbeat_at",
        "result",
        "error",
        "created_at",
        "started_at",
        "finished_at",
    ],
    "background_tasks": [
        "id",
        "profile",
        "task_type",
        "status",
        "actor",
        "parameters",
        "progress",
        "retry_count",
        "execution_node",
        "timeout_seconds",
        "idempotency_key",
        "lease_id",
        "lease_expires_at",
        "last_heartbeat_at",
        "result",
        "error",
        "created_at",
        "started_at",
        "finished_at",
    ],
    "cabinet_roi_templates": ["id", "name", "template_category", "payload", "created_at", "updated_at"],
    "roi_point_observations": ["id", "camera_id", "roi_kind", "roi_id", "payload", "created_at"],
    "background_worker_nodes": [
        "node_id",
        "status",
        "host",
        "process_id",
        "version",
        "metadata",
        "started_at",
        "last_heartbeat_at",
        "last_task_at",
        "stopped_at",
    ],
}


FIRST_WAVE_TABLE_COLUMNS = PLATFORM_TABLE_COLUMNS


def normalize_sql_backend(value: str) -> str:
    normalized = str(value or "sqlite").strip().lower()
    if normalized in {"postgres", "postgresql", "psql"}:
        return "postgresql"
    return normalized or "sqlite"


@dataclass(frozen=True)
class UpsertStatement:
    sql: str
    columns: List[str]


class SqlDialect:
    def __init__(self, backend: str = "sqlite"):
        self.backend = normalize_sql_backend(backend)
        if self.backend not in {"sqlite", "postgresql"}:
            raise ValueError(f"Unsupported SQL backend: {backend}")

    def placeholder(self, index: int) -> str:
        if self.backend == "postgresql":
            return "%s"
        return "?"

    def placeholders(self, count: int) -> str:
        return ", ".join(self.placeholder(index) for index in range(count))

    def limit_offset_clause(self) -> str:
        if self.backend == "postgresql":
            return "LIMIT %s OFFSET %s"
        return "LIMIT ? OFFSET ?"

    def upsert(self, table: str, columns: Sequence[str], conflict_columns: Iterable[str] = ("id",)) -> UpsertStatement:
        if not columns:
            raise ValueError("columns are required")
        normalized_columns = [str(column).strip() for column in columns if str(column).strip()]
        conflict = [str(column).strip() for column in conflict_columns if str(column).strip()]
        if not normalized_columns:
            raise ValueError("columns are required")
        if not conflict:
            raise ValueError("conflict columns are required")

        column_list = ", ".join(normalized_columns)
        placeholder_list = self.placeholders(len(normalized_columns))

        if self.backend == "sqlite":
            return UpsertStatement(
                sql=f"INSERT OR REPLACE INTO {table} ({column_list}) VALUES ({placeholder_list})",
                columns=normalized_columns,
            )

        update_columns = [column for column in normalized_columns if column not in set(conflict)]
        update_list = ", ".join(f"{column} = EXCLUDED.{column}" for column in update_columns)
        conflict_list = ", ".join(conflict)
        return UpsertStatement(
            sql=(
                f"INSERT INTO {table} ({column_list}) VALUES ({placeholder_list}) "
                f"ON CONFLICT ({conflict_list}) DO UPDATE SET {update_list}"
            ),
            columns=normalized_columns,
        )


def get_sql_dialect(backend: str = "sqlite") -> SqlDialect:
    return SqlDialect(backend)
