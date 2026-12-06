"""
数据库服务
基于SQLite
"""

import sqlite3
import json
import os
import re
import uuid
from dataclasses import fields
from typing import List, Optional, Dict, Any
from datetime import datetime, timedelta, timezone
from contextlib import contextmanager
from collections.abc import Mapping

from ..core.cabinet_templates import normalize_cabinet_identity, matches_cabinet_template
from ..core.meter_geometry import validate_meter_perspective
from ..core.digital_meter_fields import validate_digital_meter_fields

from ..models.camera import Camera, CameraStatus, CameraType
from ..models.sensor import Sensor, SensorStatus, SensorType, SensorData, SensorGateway
from ..models.audio import AudioSource, AudioSourceStatus
from ..models.alarm import Alarm, AlarmStatus, AlarmType, AlarmLevel
from ..models.asset import AssetRecord, AssetRoom, AssetSite
from ..models.audit_event import AuditEvent
from ..models.model_release import VisualModelReleaseRecord
from ..models.notification import NotificationEvent
from ..models.ops_health import OpsHealthRefreshJobRecord
from ..models.work_order import WorkOrder
from .repositories import AlarmRepository, AudioSourceRepository, CameraRepository, SensorRepository
from .sql_dialect import FIRST_WAVE_TABLE_COLUMNS, get_sql_dialect, normalize_sql_backend


SUPPORTED_DATABASE_BACKENDS = {"sqlite", "postgresql"}


class _RowProxy(Mapping):
    def __init__(self, columns, values):
        self._columns = list(columns)
        self._values = tuple(values)
        self._index = {str(column): idx for idx, column in enumerate(self._columns)}

    def __getitem__(self, key):
        if isinstance(key, int):
            return self._values[key]
        return self._values[self._index[key]]

    def __iter__(self):
        return iter(self._columns)

    def __len__(self):
        return len(self._columns)


class _PgCursorProxy:
    def __init__(self, cursor):
        self._cursor = cursor

    @staticmethod
    def _translate_insert_or_replace(sql: str, params):
        match = re.match(
            r"^\s*INSERT\s+OR\s+REPLACE\s+INTO\s+([A-Za-z0-9_]+)\s*\((.*?)\)\s*VALUES\s*\((.*?)\)\s*$",
            sql,
            flags=re.IGNORECASE | re.DOTALL,
        )
        if not match:
            return sql.replace("?", "%s"), params

        table = match.group(1)
        columns = [column.strip() for column in match.group(2).split(",") if column.strip()]
        if not columns:
            return sql.replace("?", "%s"), params
        conflict_columns = ["id"]
        insert_columns = ", ".join(columns)
        placeholders = ", ".join(["%s"] * len(columns))
        update_columns = [column for column in columns if column not in conflict_columns]
        if update_columns:
            update_clause = ", ".join(f"{column} = EXCLUDED.{column}" for column in update_columns)
            translated = (
                f"INSERT INTO {table} ({insert_columns}) VALUES ({placeholders}) "
                f"ON CONFLICT ({', '.join(conflict_columns)}) DO UPDATE SET {update_clause}"
            )
        else:
            translated = f"INSERT INTO {table} ({insert_columns}) VALUES ({placeholders}) ON CONFLICT DO NOTHING"
        return translated, params

    def execute(self, sql, params=None):
        translated_sql = sql
        translated_params = params
        if translated_params is not None and not isinstance(translated_params, tuple):
            translated_params = tuple(translated_params)
        if re.match(r"^\s*INSERT\s+OR\s+REPLACE\s+INTO\s+", str(sql), flags=re.IGNORECASE):
            translated_sql, translated_params = self._translate_insert_or_replace(str(sql), translated_params)
        elif "?" in str(sql):
            translated_sql = str(sql).replace("?", "%s")
        return self._cursor.execute(translated_sql, translated_params)

    def executemany(self, sql, seq_of_params):
        translated_sql = str(sql).replace("?", "%s") if "?" in str(sql) else sql
        translated_params = [tuple(params) if not isinstance(params, tuple) else params for params in seq_of_params]
        return self._cursor.executemany(translated_sql, translated_params)

    def fetchone(self):
        row = self._cursor.fetchone()
        if row is None:
            return None
        description = self._cursor.description or []
        columns = [column.name for column in description]
        if isinstance(row, Mapping):
            return _RowProxy(columns or list(row.keys()), [row[key] for key in (columns or list(row.keys()))])
        return _RowProxy(columns, row)

    def fetchall(self):
        rows = self._cursor.fetchall()
        description = self._cursor.description or []
        columns = [column.name for column in description]
        converted = []
        for row in rows:
            if isinstance(row, Mapping):
                converted.append(_RowProxy(columns or list(row.keys()), [row[key] for key in (columns or list(row.keys()))]))
            else:
                converted.append(_RowProxy(columns, row))
        return converted

    def __getattr__(self, name):
        return getattr(self._cursor, name)


class _PgConnectionProxy:
    def __init__(self, connection):
        self._connection = connection

    def cursor(self):
        return _PgCursorProxy(self._connection.cursor())

    def commit(self):
        return self._connection.commit()

    def rollback(self):
        return self._connection.rollback()

    def close(self):
        return self._connection.close()

    def __getattr__(self, name):
        return getattr(self._connection, name)


def normalize_database_backend(value: str) -> str:
    return normalize_sql_backend(value)


class DatabaseConnectionFactory:
    def __init__(self, *, backend: str = "sqlite", db_path: str = "./data/monitor.db", database_url: str = ""):
        self.backend = normalize_database_backend(backend)
        self.db_path = db_path
        self.database_url = str(database_url or "").strip()
        if self.backend not in SUPPORTED_DATABASE_BACKENDS:
            raise ValueError(f"Unsupported database backend: {backend}")

    def connect(self):
        if self.backend == "sqlite":
            conn = sqlite3.connect(self.db_path)
            conn.row_factory = sqlite3.Row
            return conn
        if not self.database_url:
            raise ValueError("database_url is required when database_backend is postgresql")
        try:
            import psycopg
            from psycopg.rows import dict_row
        except ImportError as exc:
            raise RuntimeError("PostgreSQL backend requires the optional 'psycopg' package.") from exc
        return psycopg.connect(self.database_url, row_factory=dict_row)

    def readiness(self) -> Dict[str, Any]:
        return {
            "database_backend": self.backend,
            "database_url_configured": bool(self.database_url),
            "sqlite_path": self.db_path if self.backend == "sqlite" else "",
            "postgresql_driver_available": self._postgresql_driver_available() if self.backend == "postgresql" else None,
        }

    @staticmethod
    def _postgresql_driver_available() -> bool:
        try:
            import psycopg  # noqa: F401
        except ImportError:
            return False
        return True


class DatabaseService:
    """数据库服务"""
    
    def __init__(self, db_path: str = "./data/monitor.db", *, database_backend: str = "sqlite", database_url: str = ""):
        self.database_backend = normalize_database_backend(database_backend)
        self.db_path = db_path
        self.database_url = str(database_url or "").strip()
        self.connection_factory = DatabaseConnectionFactory(
            backend=self.database_backend,
            db_path=self.db_path,
            database_url=self.database_url,
        )
        self.sql_dialect = get_sql_dialect(self.database_backend)
        self._ensure_dir()
        self._init_db()
        self.cameras = CameraRepository(self)
        self.sensors = SensorRepository(self)
        self.audio_sources = AudioSourceRepository(self)
        self.alarms = AlarmRepository(self)

    @classmethod
    def from_config(cls, system_config):
        return cls(
            db_path=getattr(system_config, "db_path", "./data/monitor.db"),
            database_backend=getattr(system_config, "database_backend", "sqlite"),
            database_url=getattr(system_config, "database_url", ""),
        )
    
    def _ensure_dir(self):
        """确保目录存在"""
        os.makedirs(os.path.dirname(self.db_path) or ".", exist_ok=True)

    def build_first_wave_migration_sql(self, backend: Optional[str] = None) -> Dict[str, Any]:
        dialect = get_sql_dialect(backend or self.database_backend)
        return {
            "backend": dialect.backend,
            "tables": {
                table: {
                    "columns": list(columns),
                    "upsert_sql": dialect.upsert(table, columns).sql,
                    "limit_offset_clause": dialect.limit_offset_clause(),
                }
                for table, columns in FIRST_WAVE_TABLE_COLUMNS.items()
            },
        }
    
    @contextmanager
    def _get_connection(self):
        """获取数据库连接"""
        conn = self.connection_factory.connect()
        try:
            yield _PgConnectionProxy(conn) if self.database_backend == "postgresql" else conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
    
    def _init_db(self):
        """初始化数据库"""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            
            # 摄像头表
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS cameras (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    ip TEXT DEFAULT '',
                    port INTEGER DEFAULT 554,
                    camera_type TEXT DEFAULT 'hikvision',
                    username TEXT DEFAULT 'admin',
                    password TEXT DEFAULT '',
                    rtsp_url TEXT DEFAULT '',
                    rtsp_main TEXT DEFAULT '',
                    rtsp_sub TEXT DEFAULT '',
                    location TEXT DEFAULT '',
                    room TEXT DEFAULT '',
                    floor TEXT DEFAULT '',
                    status TEXT DEFAULT 'offline',
                    is_enabled INTEGER DEFAULT 1,
                    manufacturer TEXT DEFAULT '',
                    model TEXT DEFAULT '',
                    config TEXT DEFAULT '{}',
                    rois TEXT DEFAULT '[]',
                    indicators TEXT DEFAULT '[]',
                    meters TEXT DEFAULT '[]',
                    switches TEXT DEFAULT '[]',
                    created_at TEXT,
                    updated_at TEXT
                )
            """)
            if self.database_backend == "sqlite":
                self._ensure_camera_table_columns(cursor)
            
            # 传感器表
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS sensors (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    sensor_type TEXT NOT NULL,
                    device_serial TEXT DEFAULT '',
                    location TEXT DEFAULT '',
                    room TEXT DEFAULT '',
                    unit TEXT DEFAULT '',
                    min_value REAL DEFAULT 0,
                    max_value REAL DEFAULT 100,
                    warning_low REAL,
                    warning_high REAL,
                    critical_low REAL,
                    critical_high REAL,
                    confirmation_samples_override INTEGER,
                    recovery_samples_override INTEGER,
                    hysteresis_override REAL,
                    max_change_per_minute_override REAL,
                    physical_min_value REAL,
                    physical_max_value REAL,
                    calibration_scale REAL DEFAULT 1.0,
                    calibration_offset REAL DEFAULT 0.0,
                    calibration_version TEXT DEFAULT '',
                    calibrated_at TEXT,
                    calibration_interval_days INTEGER DEFAULT 365,
                    register_mapping_quality TEXT DEFAULT 'not_applicable',
                    status TEXT DEFAULT 'offline',
                    current_value REAL,
                    last_value_time TEXT,
                    gateway_id TEXT DEFAULT '',
                    battery_level INTEGER DEFAULT 100,
                    created_at TEXT,
                    updated_at TEXT
                )
            """)
            
            # 传感器网关表
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS gateways (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    device_type TEXT DEFAULT 'lora',
                    protocol_type TEXT DEFAULT 'http-json',
                    protocol_config TEXT DEFAULT '{}',
                    ip TEXT DEFAULT '',
                    mac TEXT DEFAULT '',
                    status TEXT DEFAULT 'offline',
                    room TEXT DEFAULT '',
                    last_seen TEXT,
                    last_poll_at TEXT,
                    last_poll_status TEXT DEFAULT '',
                    last_poll_message TEXT DEFAULT '',
                    consecutive_poll_failures INTEGER DEFAULT 0,
                    last_connection_test_at TEXT,
                    last_connection_test_status TEXT DEFAULT '',
                    last_connection_test_message TEXT DEFAULT '',
                    created_at TEXT
                )
            """)

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS audio_sources (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    source_kind TEXT DEFAULT 'rtsp',
                    stream_url TEXT DEFAULT '',
                    room TEXT DEFAULT '',
                    location TEXT DEFAULT '',
                    linked_camera_id TEXT DEFAULT '',
                    is_enabled INTEGER DEFAULT 1,
                    status TEXT DEFAULT 'offline',
                    sample_rate INTEGER DEFAULT 16000,
                    channel_count INTEGER DEFAULT 1,
                    baseline_status TEXT DEFAULT 'none',
                    baseline_profile TEXT DEFAULT '{}',
                    warning_threshold REAL,
                    critical_threshold REAL,
                    consecutive_seconds REAL DEFAULT 3,
                    smoothing_seconds REAL DEFAULT 3,
                    maintenance_suppressed_until TEXT,
                    current_score REAL,
                    last_score_at TEXT,
                    last_error TEXT DEFAULT '',
                    notes TEXT DEFAULT '',
                    created_at TEXT,
                    updated_at TEXT
                )
            """)
            
            # 报警表
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS alarms (
                    id TEXT PRIMARY KEY,
                    alarm_type TEXT NOT NULL,
                    level TEXT NOT NULL,
                    title TEXT NOT NULL,
                    description TEXT DEFAULT '',
                    source_type TEXT DEFAULT '',
                    source_id TEXT DEFAULT '',
                    source_name TEXT DEFAULT '',
                    location TEXT DEFAULT '',
                    room TEXT DEFAULT '',
                    status TEXT DEFAULT 'pending',
                    handler TEXT DEFAULT '',
                    handle_time TEXT,
                    handle_note TEXT DEFAULT '',
                    data TEXT DEFAULT '{}',
                    image_url TEXT DEFAULT '',
                    video_url TEXT DEFAULT '',
                    trigger_value REAL,
                    threshold_value REAL,
                    occurred_at TEXT,
                    resolved_at TEXT,
                    duration_seconds INTEGER DEFAULT 0,
                    created_at TEXT,
                    updated_at TEXT
                )
            """)

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS work_orders (
                    id TEXT PRIMARY KEY,
                    alarm_id TEXT NOT NULL UNIQUE,
                    status TEXT NOT NULL,
                    priority TEXT DEFAULT 'warning',
                    title TEXT NOT NULL,
                    description TEXT DEFAULT '',
                    assignee_id TEXT DEFAULT '',
                    assignee_name TEXT DEFAULT '',
                    assigned_by TEXT DEFAULT 'system',
                    due_at TEXT,
                    started_at TEXT,
                    resolved_at TEXT,
                    resolution_note TEXT DEFAULT '',
                    snapshot_path TEXT DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
            """)

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS notification_events (
                    id TEXT PRIMARY KEY,
                    alarm_id TEXT NOT NULL,
                    work_order_id TEXT DEFAULT '',
                    channel TEXT DEFAULT 'webhook',
                    recipient_id TEXT DEFAULT '',
                    recipient_name TEXT DEFAULT '',
                    status TEXT DEFAULT 'pending',
                    attempt_count INTEGER DEFAULT 1,
                    retry_count INTEGER DEFAULT 0,
                    request_payload TEXT DEFAULT '{}',
                    response_excerpt TEXT DEFAULT '',
                    error_message TEXT DEFAULT '',
                    last_attempt_at TEXT NOT NULL,
                    sent_at TEXT NOT NULL
                )
            """)

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS audit_events (
                    id TEXT PRIMARY KEY,
                    actor TEXT DEFAULT '',
                    action TEXT NOT NULL,
                    resource_type TEXT DEFAULT '',
                    resource_id TEXT DEFAULT '',
                    outcome TEXT DEFAULT 'success',
                    detail TEXT DEFAULT '{}',
                    created_at TEXT NOT NULL
                )
            """)
            
            # 传感器数据历史表
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS asset_sites (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    code TEXT DEFAULT '',
                    location TEXT DEFAULT '',
                    description TEXT DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
            """)

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS asset_rooms (
                    id TEXT PRIMARY KEY,
                    site_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    floor_name TEXT DEFAULT '',
                    room_type TEXT DEFAULT '',
                    location TEXT DEFAULT '',
                    description TEXT DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
            """)

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS asset_records (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    asset_type TEXT DEFAULT 'equipment',
                    site_id TEXT DEFAULT '',
                    room_id TEXT DEFAULT '',
                    device_ref_type TEXT DEFAULT '',
                    device_ref_id TEXT DEFAULT '',
                    status TEXT DEFAULT 'active',
                    metadata TEXT DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
            """)

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS visual_model_release_records (
                    id TEXT PRIMARY KEY,
                    action TEXT NOT NULL,
                    model_name TEXT NOT NULL,
                    stage TEXT DEFAULT '',
                    previous_model_name TEXT DEFAULT '',
                    previous_stage TEXT DEFAULT '',
                    operator TEXT DEFAULT 'api',
                    outcome TEXT DEFAULT 'success',
                    quality_gate_summary TEXT DEFAULT '',
                    rollback_source_model TEXT DEFAULT '',
                    detail TEXT DEFAULT '{}',
                    created_at TEXT NOT NULL
                )
            """)

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS ops_health_refresh_jobs (
                    id TEXT PRIMARY KEY,
                    profile TEXT NOT NULL,
                    task_type TEXT DEFAULT 'ops_health_refresh',
                    status TEXT NOT NULL,
                    actor TEXT DEFAULT 'api',
                    parameters TEXT DEFAULT '{}',
                    progress REAL DEFAULT 0,
                    retry_count INTEGER DEFAULT 0,
                    execution_node TEXT DEFAULT '',
                    timeout_seconds INTEGER DEFAULT 0,
                    idempotency_key TEXT DEFAULT '',
                    lease_id TEXT DEFAULT '',
                    lease_expires_at TEXT DEFAULT '',
                    last_heartbeat_at TEXT DEFAULT '',
                    result TEXT DEFAULT '{}',
                    error TEXT DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    started_at TEXT DEFAULT '',
                    finished_at TEXT DEFAULT ''
                )
            """)

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS background_tasks (
                    id TEXT PRIMARY KEY,
                    profile TEXT NOT NULL,
                    task_type TEXT DEFAULT 'ops_health_refresh',
                    status TEXT NOT NULL,
                    actor TEXT DEFAULT 'api',
                    parameters TEXT DEFAULT '{}',
                    progress REAL DEFAULT 0,
                    retry_count INTEGER DEFAULT 0,
                    execution_node TEXT DEFAULT '',
                    timeout_seconds INTEGER DEFAULT 0,
                    idempotency_key TEXT DEFAULT '',
                    lease_id TEXT DEFAULT '',
                    lease_expires_at TEXT DEFAULT '',
                    last_heartbeat_at TEXT DEFAULT '',
                    result TEXT DEFAULT '{}',
                    error TEXT DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    started_at TEXT DEFAULT '',
                    finished_at TEXT DEFAULT ''
                )
            """)

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS background_worker_nodes (
                    node_id TEXT PRIMARY KEY,
                    status TEXT DEFAULT 'offline',
                    host TEXT DEFAULT '',
                    process_id INTEGER DEFAULT 0,
                    version TEXT DEFAULT '',
                    metadata TEXT DEFAULT '{}',
                    started_at TEXT DEFAULT '',
                    last_heartbeat_at TEXT DEFAULT '',
                    last_task_at TEXT DEFAULT '',
                    stopped_at TEXT DEFAULT ''
                )
            """)

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS sensor_data_history (
                    id BIGSERIAL PRIMARY KEY,
                    sensor_id TEXT NOT NULL,
                    value REAL NOT NULL,
                    timestamp TEXT NOT NULL,
                    quality TEXT DEFAULT 'good',
                    raw_value REAL,
                    quality_reason TEXT DEFAULT '',
                    converted_value REAL,
                    calibrated_value REAL,
                    calibration_version TEXT DEFAULT '',
                    source_quality TEXT DEFAULT '',
                    FOREIGN KEY (sensor_id) REFERENCES sensors(id)
                )
            """ if self.database_backend == "postgresql" else """
                CREATE TABLE IF NOT EXISTS sensor_data_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    sensor_id TEXT NOT NULL,
                    value REAL NOT NULL,
                    timestamp TEXT NOT NULL,
                    quality TEXT DEFAULT 'good',
                    raw_value REAL,
                    quality_reason TEXT DEFAULT '',
                    converted_value REAL,
                    calibrated_value REAL,
                    calibration_version TEXT DEFAULT '',
                    source_quality TEXT DEFAULT '',
                    FOREIGN KEY (sensor_id) REFERENCES sensors(id)
                )
            """)

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS gateway_poll_events (
                    id BIGSERIAL PRIMARY KEY,
                    gateway_id TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    status TEXT NOT NULL,
                    message TEXT DEFAULT '',
                    payload TEXT DEFAULT '{}',
                    created_at TEXT NOT NULL
                )
            """ if self.database_backend == "postgresql" else """
                CREATE TABLE IF NOT EXISTS gateway_poll_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    gateway_id TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    status TEXT NOT NULL,
                    message TEXT DEFAULT '',
                    payload TEXT DEFAULT '{}',
                    created_at TEXT NOT NULL
                )
            """)
            
            # 创建索引
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_cameras_room ON cameras(room)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_sensors_room ON sensors(room)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_sensors_gateway ON sensors(gateway_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_audio_sources_room ON audio_sources(room)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_audio_sources_camera ON audio_sources(linked_camera_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_visual_model_release_created ON visual_model_release_records(created_at)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_visual_model_release_model ON visual_model_release_records(model_name, stage)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_ops_health_refresh_jobs_created ON ops_health_refresh_jobs(created_at)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_ops_health_refresh_jobs_status ON ops_health_refresh_jobs(profile, status)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_background_tasks_created ON background_tasks(created_at)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_background_tasks_status ON background_tasks(profile, status)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_background_worker_nodes_heartbeat ON background_worker_nodes(last_heartbeat_at, status)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_alarms_status ON alarms(status)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_alarms_source ON alarms(source_id)")
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_alarms_open_source "
                "ON alarms(source_type, source_id, alarm_type, status, occurred_at)"
            )
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_alarms_occurred ON alarms(occurred_at)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_work_orders_alarm ON work_orders(alarm_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_notification_events_alarm ON notification_events(alarm_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_notification_events_work_order ON notification_events(work_order_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_audit_events_created ON audit_events(created_at)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_audit_events_resource ON audit_events(resource_type, resource_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_asset_rooms_site ON asset_rooms(site_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_asset_records_site_room ON asset_records(site_id, room_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_asset_records_ref ON asset_records(device_ref_type, device_ref_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_sensor_data ON sensor_data_history(sensor_id, timestamp)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_gateway_poll_events_gateway ON gateway_poll_events(gateway_id, created_at)")
            if self.database_backend == "sqlite":
                self._ensure_notification_event_table_columns(cursor)
            self._ensure_ops_health_refresh_job_table_columns(cursor)
            self._ensure_background_task_table_columns(cursor)
            self._backfill_background_tasks(cursor)
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_background_tasks_lease ON background_tasks(status, lease_expires_at)")
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS annotation_projects (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    description TEXT DEFAULT '',
                    labels TEXT DEFAULT '[]',
                    status TEXT DEFAULT 'active',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
            """)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS annotation_items (
                    id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    camera_id TEXT DEFAULT '',
                    alarm_id TEXT DEFAULT '',
                    source_type TEXT DEFAULT 'manual',
                    filename TEXT DEFAULT '',
                    image_path TEXT NOT NULL,
                    status TEXT DEFAULT 'queued',
                    reviewer TEXT DEFAULT '',
                    review_note TEXT DEFAULT '',
                    image_width INTEGER,
                    image_height INTEGER,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (project_id) REFERENCES annotation_projects(id)
                )
            """)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS annotation_boxes (
                    id TEXT PRIMARY KEY,
                    item_id TEXT NOT NULL,
                    label TEXT NOT NULL,
                    x REAL NOT NULL,
                    y REAL NOT NULL,
                    width REAL NOT NULL,
                    height REAL NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (item_id) REFERENCES annotation_items(id)
                )
            """)
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_annotation_items_project_status ON annotation_items(project_id, status, created_at)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_annotation_boxes_item ON annotation_boxes(item_id)")
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS cabinet_roi_templates (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    template_category TEXT DEFAULT '',
                    payload TEXT DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
            """)
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_cabinet_roi_templates_category ON cabinet_roi_templates(template_category, updated_at)")
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS roi_point_observations (
                    id TEXT PRIMARY KEY,
                    camera_id TEXT NOT NULL,
                    roi_kind TEXT NOT NULL,
                    roi_id TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
            """)
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_roi_point_observations_point ON roi_point_observations(camera_id, roi_kind, roi_id, created_at)")
            self._ensure_sensor_data_history_columns(cursor)
            self._ensure_sensor_table_columns(cursor)
            if self.database_backend == "sqlite":
                self._ensure_gateway_table_columns(cursor)
                self._ensure_audio_source_table_columns(cursor)

    def _ensure_camera_table_columns(self, cursor: sqlite3.Cursor) -> None:
        cursor.execute("PRAGMA table_info(cameras)")
        existing_columns = {row[1] for row in cursor.fetchall()}
        required_columns = {
            "indicators": "TEXT DEFAULT '[]'",
            "meters": "TEXT DEFAULT '[]'",
            "switches": "TEXT DEFAULT '[]'",
        }

        for column_name, column_definition in required_columns.items():
            if column_name in existing_columns:
                continue
            cursor.execute(f"ALTER TABLE cameras ADD COLUMN {column_name} {column_definition}")

    def _ensure_sensor_table_columns(self, cursor) -> None:
        required_columns = {
            "last_value_time": "TEXT",
            "confirmation_samples_override": "INTEGER",
            "recovery_samples_override": "INTEGER",
            "hysteresis_override": "REAL",
            "max_change_per_minute_override": "REAL",
            "physical_min_value": "REAL",
            "physical_max_value": "REAL",
            "calibration_scale": "REAL DEFAULT 1.0",
            "calibration_offset": "REAL DEFAULT 0.0",
            "calibration_version": "TEXT DEFAULT ''",
            "calibrated_at": "TEXT",
            "calibration_interval_days": "INTEGER DEFAULT 365",
            "register_mapping_quality": "TEXT DEFAULT 'not_applicable'",
        }

        if self.database_backend != "sqlite":
            for column_name, column_definition in required_columns.items():
                cursor.execute(
                    f"ALTER TABLE sensors ADD COLUMN IF NOT EXISTS {column_name} {column_definition}"
                )
            return

        cursor.execute("PRAGMA table_info(sensors)")
        existing_columns = {row[1] for row in cursor.fetchall()}
        for column_name, column_definition in required_columns.items():
            if column_name not in existing_columns:
                cursor.execute(f"ALTER TABLE sensors ADD COLUMN {column_name} {column_definition}")

    def _ensure_sensor_data_history_columns(self, cursor) -> None:
        required_columns = {
            "raw_value": "REAL",
            "quality_reason": "TEXT DEFAULT ''",
            "converted_value": "REAL",
            "calibrated_value": "REAL",
            "calibration_version": "TEXT DEFAULT ''",
            "source_quality": "TEXT DEFAULT ''",
        }
        if self.database_backend != "sqlite":
            for column_name, column_definition in required_columns.items():
                cursor.execute(
                    f"ALTER TABLE sensor_data_history ADD COLUMN IF NOT EXISTS {column_name} {column_definition}"
                )
            return

        cursor.execute("PRAGMA table_info(sensor_data_history)")
        existing_columns = {row[1] for row in cursor.fetchall()}
        for column_name, column_definition in required_columns.items():
            if column_name not in existing_columns:
                cursor.execute(f"ALTER TABLE sensor_data_history ADD COLUMN {column_name} {column_definition}")

    def _ensure_gateway_table_columns(self, cursor: sqlite3.Cursor) -> None:
        cursor.execute("PRAGMA table_info(gateways)")
        existing_columns = {row[1] for row in cursor.fetchall()}
        required_columns = {
            "last_seen": "TEXT",
            "protocol_type": "TEXT DEFAULT 'http-json'",
            "protocol_config": "TEXT DEFAULT '{}'",
            "last_poll_at": "TEXT",
            "last_poll_status": "TEXT DEFAULT ''",
            "last_poll_message": "TEXT DEFAULT ''",
            "consecutive_poll_failures": "INTEGER DEFAULT 0",
            "last_connection_test_at": "TEXT",
            "last_connection_test_status": "TEXT DEFAULT ''",
            "last_connection_test_message": "TEXT DEFAULT ''",
        }

        for column_name, column_definition in required_columns.items():
            if column_name in existing_columns:
                continue
            cursor.execute(f"ALTER TABLE gateways ADD COLUMN {column_name} {column_definition}")

    def _ensure_audio_source_table_columns(self, cursor: sqlite3.Cursor) -> None:
        cursor.execute("PRAGMA table_info(audio_sources)")
        existing_columns = {row[1] for row in cursor.fetchall()}
        if "maintenance_suppressed_until" not in existing_columns:
            cursor.execute("ALTER TABLE audio_sources ADD COLUMN maintenance_suppressed_until TEXT")

    def _ensure_notification_event_table_columns(self, cursor: sqlite3.Cursor) -> None:
        cursor.execute("PRAGMA table_info(notification_events)")
        existing_columns = {row[1] for row in cursor.fetchall()}
        required_columns = {
            "attempt_count": "INTEGER DEFAULT 1",
            "retry_count": "INTEGER DEFAULT 0",
            "last_attempt_at": "TEXT",
        }

        for column_name, column_definition in required_columns.items():
            if column_name in existing_columns:
                continue
            cursor.execute(f"ALTER TABLE notification_events ADD COLUMN {column_name} {column_definition}")

    def _ensure_ops_health_refresh_job_table_columns(self, cursor) -> None:
        required_columns = {
            "task_type": "TEXT DEFAULT 'ops_health_refresh'",
            "parameters": "TEXT DEFAULT '{}'",
            "progress": "REAL DEFAULT 0",
            "retry_count": "INTEGER DEFAULT 0",
            "execution_node": "TEXT DEFAULT ''",
            "timeout_seconds": "INTEGER DEFAULT 0",
            "idempotency_key": "TEXT DEFAULT ''",
            "lease_id": "TEXT DEFAULT ''",
            "lease_expires_at": "TEXT DEFAULT ''",
            "last_heartbeat_at": "TEXT DEFAULT ''",
        }
        if self.database_backend == "sqlite":
            cursor.execute("PRAGMA table_info(ops_health_refresh_jobs)")
            existing_columns = {row[1] for row in cursor.fetchall()}
            for column_name, column_definition in required_columns.items():
                if column_name not in existing_columns:
                    cursor.execute(f"ALTER TABLE ops_health_refresh_jobs ADD COLUMN {column_name} {column_definition}")
            self._backfill_ops_health_refresh_job_task_types(cursor)
            return
        for column_name, column_definition in required_columns.items():
            cursor.execute(
                f"ALTER TABLE ops_health_refresh_jobs ADD COLUMN IF NOT EXISTS {column_name} {column_definition}"
            )
        self._backfill_ops_health_refresh_job_task_types(cursor)

    def _ensure_background_task_table_columns(self, cursor) -> None:
        required_columns = {
            "task_type": "TEXT DEFAULT 'ops_health_refresh'",
            "parameters": "TEXT DEFAULT '{}'",
            "progress": "REAL DEFAULT 0",
            "retry_count": "INTEGER DEFAULT 0",
            "execution_node": "TEXT DEFAULT ''",
            "timeout_seconds": "INTEGER DEFAULT 0",
            "idempotency_key": "TEXT DEFAULT ''",
            "lease_id": "TEXT DEFAULT ''",
            "lease_expires_at": "TEXT DEFAULT ''",
            "last_heartbeat_at": "TEXT DEFAULT ''",
        }
        if self.database_backend == "sqlite":
            cursor.execute("PRAGMA table_info(background_tasks)")
            existing_columns = {row[1] for row in cursor.fetchall()}
            for column_name, column_definition in required_columns.items():
                if column_name not in existing_columns:
                    cursor.execute(f"ALTER TABLE background_tasks ADD COLUMN {column_name} {column_definition}")
            return
        for column_name, column_definition in required_columns.items():
            cursor.execute(
                f"ALTER TABLE background_tasks ADD COLUMN IF NOT EXISTS {column_name} {column_definition}"
            )

    def _backfill_ops_health_refresh_job_task_types(self, cursor) -> None:
        cursor.execute(
            """
            UPDATE ops_health_refresh_jobs
            SET task_type = CASE profile
                WHEN 'release-regression' THEN 'release_regression'
                WHEN 'postgresql-cutover-drill' THEN 'postgresql_cutover_drill'
                WHEN 'external-roi-replay' THEN 'external_roi_replay'
                WHEN 'diagnostics-export' THEN 'diagnostics_export'
                ELSE task_type
            END
            WHERE task_type = 'ops_health_refresh'
              AND profile IN ('release-regression', 'postgresql-cutover-drill', 'external-roi-replay', 'diagnostics-export')
            """
        )

    def _backfill_background_tasks(self, cursor) -> None:
        columns = "id, profile, task_type, status, actor, parameters, progress, retry_count, execution_node, timeout_seconds, idempotency_key, lease_id, lease_expires_at, last_heartbeat_at, result, error, created_at, started_at, finished_at"
        cursor.execute(
            f"""
            INSERT INTO background_tasks ({columns})
            SELECT {columns}
            FROM ops_health_refresh_jobs legacy
            WHERE NOT EXISTS (
                SELECT 1 FROM background_tasks current WHERE current.id = legacy.id
            )
            """
        )

    # ==================== 网关操作 ====================

    def _normalize_cabinet_roi_template_payload(self, template: Dict[str, Any]) -> Dict[str, Any]:
        if not isinstance(template, dict):
            raise ValueError("template payload must be an object")
        template_id = str(template.get("id") or template.get("template_key") or "").strip()
        if not template_id:
            raise ValueError("template id is required")
        template_name = str(template.get("name") or template_id).strip()
        if not template_name:
            raise ValueError("template name is required")

        payload = json.loads(json.dumps(template, ensure_ascii=False))
        payload["id"] = template_id
        payload["template_key"] = str(payload.get("template_key") or template_id).strip() or template_id
        payload["type"] = payload.get("type") or "custom_cabinet_roi_template"
        payload["name"] = template_name
        payload["template_category"] = str(payload.get("template_category") or "").strip()
        payload["cabinet_identity"] = normalize_cabinet_identity(payload.get("cabinet_identity"))
        for field_name in ("indicators", "meters", "switches", "water_leak_rois"):
            if not isinstance(payload.get(field_name), list):
                payload[field_name] = []
        for meter in payload["meters"]:
            if isinstance(meter, dict):
                geometry = dict(meter)
                for dimension in ("width", "height"):
                    if not geometry.get(dimension):
                        geometry[dimension] = float((meter.get("box_ratio") or {}).get(dimension) or 0) * float((payload.get("source_image") or {}).get(dimension) or 0)
                validate_meter_perspective(geometry)
                validate_digital_meter_fields(meter)
        return payload

    def _row_to_cabinet_roi_template(self, row: sqlite3.Row) -> Dict[str, Any]:
        data = dict(row)
        try:
            payload = json.loads(data.get("payload") or "{}")
        except json.JSONDecodeError:
            payload = {}
        payload["id"] = data["id"]
        payload["template_key"] = str(payload.get("template_key") or data["id"])
        payload["name"] = data["name"]
        payload["template_category"] = data.get("template_category", "")
        payload["created_at"] = payload.get("created_at") or data.get("created_at")
        payload["updated_at"] = data.get("updated_at")
        payload["cabinet_identity"] = normalize_cabinet_identity(payload.get("cabinet_identity"))
        for field_name in ("indicators", "meters", "switches", "water_leak_rois"):
            if not isinstance(payload.get(field_name), list):
                payload[field_name] = []
        return payload

    def save_cabinet_roi_template(self, template: Dict[str, Any]) -> Dict[str, Any]:
        payload = self._normalize_cabinet_roi_template_payload(template)
        now = datetime.now().isoformat()
        existing = self.get_cabinet_roi_template(payload["id"])
        created_at = str(payload.get("created_at") or (existing.get("created_at") if existing else "") or now)
        payload["created_at"] = created_at
        payload["updated_at"] = now

        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT OR REPLACE INTO cabinet_roi_templates
                (id, name, template_category, payload, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    payload["id"],
                    payload["name"],
                    payload["template_category"],
                    json.dumps(payload, ensure_ascii=False),
                    created_at,
                    now,
                ),
            )
        return payload

    def get_cabinet_roi_template(self, template_id: str) -> Optional[Dict[str, Any]]:
        normalized_id = str(template_id or "").strip()
        if not normalized_id:
            return None
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM cabinet_roi_templates WHERE id = ?", (normalized_id,))
            row = cursor.fetchone()
            if row:
                return self._row_to_cabinet_roi_template(row)
        return None

    def get_cabinet_roi_templates(self, template_category: Optional[str] = None, **identity_filters) -> List[Dict[str, Any]]:
        filters = []
        params: List[Any] = []
        if template_category:
            filters.append("template_category = ?")
            params.append(str(template_category).strip())
        where_clause = f"WHERE {' AND '.join(filters)}" if filters else ""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                f"""
                SELECT *
                FROM cabinet_roi_templates
                {where_clause}
                ORDER BY updated_at DESC, name ASC
                """,
                tuple(params),
            )
            templates = [self._row_to_cabinet_roi_template(row) for row in cursor.fetchall()]
            return [item for item in templates if matches_cabinet_template(item, **identity_filters)]

    def delete_cabinet_roi_template(self, template_id: str) -> bool:
        normalized_id = str(template_id or "").strip()
        if not normalized_id:
            return False
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM cabinet_roi_templates WHERE id = ?", (normalized_id,))
            return cursor.rowcount > 0

    def update_cabinet_roi_template_metadata(self, template_id: str, patch: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        template = self.get_cabinet_roi_template(template_id)
        if not template:
            return None

        if "name" in patch:
            name = str(patch.get("name") or "").strip()
            if not name:
                raise ValueError("template name is required")
            template["name"] = name
        if "template_category" in patch:
            template["template_category"] = str(patch.get("template_category") or "").strip()
        if "cabinet_identity" in patch:
            identity = patch["cabinet_identity"]
            if not isinstance(identity, dict):
                raise ValueError("cabinet_identity must be an object")
            template["cabinet_identity"] = normalize_cabinet_identity({**template.get("cabinet_identity", {}), **identity})
        return self.save_cabinet_roi_template(template)

    def save_roi_point_observation(self, observation: Dict[str, Any]) -> Dict[str, Any]:
        with self._get_connection() as conn:
            conn.cursor().execute(
                """INSERT OR REPLACE INTO roi_point_observations
                   (id, camera_id, roi_kind, roi_id, payload, created_at) VALUES (?, ?, ?, ?, ?, ?)""",
                (observation["id"], observation["camera_id"], observation["roi_kind"], observation["roi_id"],
                 json.dumps(observation, ensure_ascii=False, allow_nan=False), observation["created_at"]),
            )
        return observation

    def get_roi_point_observations(self, camera_id: str, roi_kind: str, roi_id: str) -> List[Dict[str, Any]]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """SELECT payload FROM roi_point_observations WHERE camera_id = ? AND roi_kind = ? AND roi_id = ?
                   ORDER BY created_at DESC, id DESC""", (camera_id, roi_kind, roi_id),
            )
            return [json.loads(row["payload"]) for row in cursor.fetchall()]

    def get_camera_point_observations(self, camera_id: str) -> List[Dict[str, Any]]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT payload FROM roi_point_observations WHERE camera_id = ? ORDER BY created_at DESC, id DESC",
                (camera_id,),
            )
            return [json.loads(row["payload"]) for row in cursor.fetchall()]

    def save_asset_site(self, site: AssetSite) -> bool:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT OR REPLACE INTO asset_sites
                (id, name, code, location, description, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    site.id,
                    site.name,
                    site.code,
                    site.location,
                    site.description,
                    site.created_at.isoformat(),
                    datetime.now().isoformat(),
                ),
            )
            return True

    def _save_background_task_cursor(self, cursor, record: OpsHealthRefreshJobRecord) -> None:
        cursor.execute(
            """
            INSERT OR REPLACE INTO background_tasks
            (id, profile, task_type, status, actor, parameters, progress, retry_count, execution_node, timeout_seconds, idempotency_key, lease_id, lease_expires_at, last_heartbeat_at, result, error, created_at, started_at, finished_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record.id,
                record.profile,
                record.task_type,
                record.status,
                record.actor,
                json.dumps(record.parameters or {}, ensure_ascii=False),
                float(record.progress or 0),
                int(record.retry_count or 0),
                record.execution_node,
                int(record.timeout_seconds or 0),
                record.idempotency_key,
                record.lease_id,
                record.lease_expires_at.isoformat() if record.lease_expires_at else "",
                record.last_heartbeat_at.isoformat() if record.last_heartbeat_at else "",
                json.dumps(record.result or {}, ensure_ascii=False),
                json.dumps(record.error or {}, ensure_ascii=False),
                record.created_at.isoformat(),
                record.started_at.isoformat() if record.started_at else "",
                record.finished_at.isoformat() if record.finished_at else "",
            ),
        )

    def save_background_task(self, record: OpsHealthRefreshJobRecord) -> bool:
        with self._get_connection() as conn:
            self._save_background_task_cursor(conn.cursor(), record)
            return True

    def get_background_task(self, task_id: str) -> Optional[OpsHealthRefreshJobRecord]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM background_tasks WHERE id = ?", (task_id,))
            row = cursor.fetchone()
            if row:
                return self._row_to_ops_health_refresh_job(row)
        return None

    def list_background_tasks(
        self,
        *,
        profile: str = "",
        statuses: Optional[List[str]] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> List[OpsHealthRefreshJobRecord]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            sql = "SELECT * FROM background_tasks WHERE 1=1"
            params = []
            if profile:
                sql += " AND profile = ?"
                params.append(profile)
            normalized_statuses = [str(status).strip() for status in (statuses or []) if str(status).strip()]
            if normalized_statuses:
                placeholders = ", ".join(["?"] * len(normalized_statuses))
                sql += f" AND status IN ({placeholders})"
                params.extend(normalized_statuses)
            sql += " ORDER BY created_at DESC LIMIT ? OFFSET ?"
            params.extend([max(1, min(int(limit or 50), 200)), max(0, int(offset or 0))])
            cursor.execute(sql, params)
            return [self._row_to_ops_health_refresh_job(row) for row in cursor.fetchall()]

    def count_background_tasks(self, *, profile: str = "", statuses: Optional[List[str]] = None) -> int:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            sql = "SELECT COUNT(*) AS total FROM background_tasks WHERE 1=1"
            params = []
            if profile:
                sql += " AND profile = ?"
                params.append(profile)
            normalized_statuses = [str(status).strip() for status in (statuses or []) if str(status).strip()]
            if normalized_statuses:
                placeholders = ", ".join(["?"] * len(normalized_statuses))
                sql += f" AND status IN ({placeholders})"
                params.extend(normalized_statuses)
            cursor.execute(sql, params)
            row = cursor.fetchone()
            if not row:
                return 0
            return int(row["total"] if isinstance(row, Mapping) else row[0])

    def find_background_task_by_idempotency_key(self, idempotency_key: str) -> Optional[OpsHealthRefreshJobRecord]:
        normalized_key = str(idempotency_key or "").strip()
        if not normalized_key:
            return None
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM background_tasks WHERE idempotency_key = ? ORDER BY created_at DESC LIMIT 1",
                (normalized_key,),
            )
            row = cursor.fetchone()
            return self._row_to_ops_health_refresh_job(row) if row else None

    def save_background_worker_node(
        self,
        node_id: str,
        *,
        status: str = "online",
        host: str = "",
        process_id: int = 0,
        version: str = "",
        metadata: Optional[Dict[str, Any]] = None,
        started_at: str = "",
        last_task_at: str = "",
        stopped_at: str = "",
    ) -> Dict[str, Any]:
        normalized_id = str(node_id or "").strip()
        if not normalized_id:
            raise ValueError("worker node id is required")
        now = datetime.now(timezone.utc).isoformat()
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT OR REPLACE INTO background_worker_nodes
                (node_id, status, host, process_id, version, metadata, started_at, last_heartbeat_at, last_task_at, stopped_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    normalized_id,
                    str(status or "offline").strip() or "offline",
                    str(host or "").strip(),
                    int(process_id or 0),
                    str(version or "").strip(),
                    json.dumps(metadata or {}, ensure_ascii=False),
                    str(started_at or now),
                    now,
                    str(last_task_at or ""),
                    str(stopped_at or ""),
                ),
            )
            return self._worker_node_row_to_dict(cursor, normalized_id)

    def heartbeat_background_worker_node(self, node_id: str, *, last_task_at: str = "") -> Optional[Dict[str, Any]]:
        normalized_id = str(node_id or "").strip()
        if not normalized_id:
            return None
        with self._get_connection() as conn:
            cursor = conn.cursor()
            now = datetime.now(timezone.utc).isoformat()
            cursor.execute(
                """
                UPDATE background_worker_nodes
                SET status = 'online', last_heartbeat_at = ?, last_task_at = CASE WHEN ? = '' THEN last_task_at ELSE ? END, stopped_at = ''
                WHERE node_id = ?
                """,
                (now, str(last_task_at or ""), str(last_task_at or ""), normalized_id),
            )
            if cursor.rowcount != 1:
                return None
            return self._worker_node_row_to_dict(cursor, normalized_id)

    def stop_background_worker_node(self, node_id: str) -> Optional[Dict[str, Any]]:
        normalized_id = str(node_id or "").strip()
        with self._get_connection() as conn:
            cursor = conn.cursor()
            stopped_at = datetime.now(timezone.utc).isoformat()
            cursor.execute(
                "UPDATE background_worker_nodes SET status = 'offline', stopped_at = ? WHERE node_id = ?",
                (stopped_at, normalized_id),
            )
            if cursor.rowcount != 1:
                return None
            return self._worker_node_row_to_dict(cursor, normalized_id)

    def list_background_worker_nodes(self, *, stale_after_seconds: int = 30) -> List[Dict[str, Any]]:
        cutoff = datetime.now(timezone.utc) - timedelta(seconds=max(5, int(stale_after_seconds or 30)))
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM background_worker_nodes ORDER BY last_heartbeat_at DESC, node_id ASC")
            rows = []
            for row in cursor.fetchall():
                item = dict(row)
                try:
                    item["metadata"] = json.loads(item.get("metadata", "{}") or "{}")
                except json.JSONDecodeError:
                    item["metadata"] = {}
                heartbeat = item.get("last_heartbeat_at")
                try:
                    heartbeat_at = datetime.fromisoformat(str(heartbeat).replace("Z", "+00:00")) if heartbeat else None
                except ValueError:
                    heartbeat_at = None
                if item.get("status") == "online" and (not heartbeat_at or heartbeat_at < cutoff):
                    item["status"] = "stale"
                rows.append(item)
            return rows

    def _worker_node_row_to_dict(self, cursor, node_id: str) -> Dict[str, Any]:
        cursor.execute("SELECT * FROM background_worker_nodes WHERE node_id = ?", (node_id,))
        row = cursor.fetchone()
        if not row:
            return {"node_id": node_id}
        item = dict(row)
        try:
            item["metadata"] = json.loads(item.get("metadata", "{}") or "{}")
        except json.JSONDecodeError:
            item["metadata"] = {}
        return item

    def _save_ops_health_refresh_job_cursor(self, cursor, record: OpsHealthRefreshJobRecord) -> None:
        cursor.execute(
            """
            INSERT OR REPLACE INTO ops_health_refresh_jobs
            (id, profile, task_type, status, actor, parameters, progress, retry_count, execution_node, timeout_seconds, idempotency_key, lease_id, lease_expires_at, last_heartbeat_at, result, error, created_at, started_at, finished_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record.id,
                record.profile,
                record.task_type,
                record.status,
                record.actor,
                json.dumps(record.parameters or {}, ensure_ascii=False),
                float(record.progress or 0),
                int(record.retry_count or 0),
                record.execution_node,
                int(record.timeout_seconds or 0),
                record.idempotency_key,
                record.lease_id,
                record.lease_expires_at.isoformat() if record.lease_expires_at else "",
                record.last_heartbeat_at.isoformat() if record.last_heartbeat_at else "",
                json.dumps(record.result or {}, ensure_ascii=False),
                json.dumps(record.error or {}, ensure_ascii=False),
                record.created_at.isoformat(),
                record.started_at.isoformat() if record.started_at else "",
                record.finished_at.isoformat() if record.finished_at else "",
            ),
        )

    def claim_background_task(
        self,
        task_id: str,
        *,
        execution_node: str,
        lease_seconds: int = 1800,
    ) -> Optional[OpsHealthRefreshJobRecord]:
        node = str(execution_node or "").strip() or "local"
        now = datetime.now(timezone.utc)
        expires_at = now + timedelta(seconds=max(5, int(lease_seconds or 1800)))
        lease_id = f"lease_{uuid.uuid4().hex}"
        now_text = now.isoformat()
        expires_text = expires_at.isoformat()
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                UPDATE background_tasks
                SET status = 'running',
                    execution_node = ?,
                    lease_id = ?,
                    lease_expires_at = ?,
                    last_heartbeat_at = ?,
                    started_at = CASE WHEN started_at IS NULL OR started_at = '' THEN ? ELSE started_at END,
                    error = '{}'
                WHERE id = ?
                  AND status NOT IN ('succeeded', 'failed', 'cancelled')
                  AND (
                    lease_id = ''
                    OR lease_expires_at = ''
                    OR lease_expires_at <= ?
                    OR execution_node = ?
                  )
                """,
                (node, lease_id, expires_text, now_text, now_text, task_id, now_text, node),
            )
            if cursor.rowcount != 1:
                return None
            cursor.execute("SELECT * FROM background_tasks WHERE id = ?", (task_id,))
            row = cursor.fetchone()
            if not row:
                return None
            record = self._row_to_ops_health_refresh_job(row)
            self._save_ops_health_refresh_job_cursor(cursor, record)
            self._save_background_task_cursor(cursor, record)
            return record

    def heartbeat_background_task(
        self,
        task_id: str,
        *,
        execution_node: str,
        lease_id: str,
        lease_seconds: int = 1800,
    ) -> Optional[OpsHealthRefreshJobRecord]:
        now = datetime.now(timezone.utc)
        expires_at = now + timedelta(seconds=max(5, int(lease_seconds or 1800)))
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM background_tasks WHERE id = ?", (task_id,))
            row = cursor.fetchone()
            if not row:
                return None
            record = self._row_to_ops_health_refresh_job(row)
            if (
                record.execution_node != str(execution_node or "").strip()
                or record.lease_id != str(lease_id or "").strip()
                or (record.lease_expires_at and record.lease_expires_at <= now)
            ):
                return None
            record.lease_expires_at = expires_at
            record.last_heartbeat_at = now
            self._save_ops_health_refresh_job_cursor(cursor, record)
            self._save_background_task_cursor(cursor, record)
            return record

    def reclaim_expired_background_tasks(self, limit: int = 200) -> int:
        now = datetime.now(timezone.utc)
        reclaimed = 0
        for record in self.list_background_tasks(statuses=["running", "cancelling"], limit=max(1, min(int(limit or 200), 1000))):
            if not record.lease_expires_at or record.lease_expires_at > now:
                continue
            record.status = "queued"
            record.retry_count = int(record.retry_count or 0) + 1
            record.execution_node = ""
            record.lease_id = ""
            record.lease_expires_at = None
            record.last_heartbeat_at = now
            record.error = {"message": "Task lease expired and was returned to the queue.", "lease_reclaimed": True}
            self.save_ops_health_refresh_job(record)
            reclaimed += 1
        return reclaimed

    def inspect_background_task_mirror(self, limit: int = 200) -> Dict[str, Any]:
        """Compare the legacy task table and the generic task table without exposing payloads."""

        scan_limit = max(1, min(int(limit or 200), 1000))
        legacy_records = self.list_ops_health_refresh_jobs(limit=scan_limit)
        generic_records = self.list_background_tasks(limit=scan_limit)
        legacy_by_id = {record.id: record for record in legacy_records}
        generic_by_id = {record.id: record for record in generic_records}
        missing_in_generic = sorted(set(legacy_by_id) - set(generic_by_id))
        missing_in_legacy = sorted(set(generic_by_id) - set(legacy_by_id))
        mismatched = []
        for task_id in sorted(set(legacy_by_id) & set(generic_by_id)):
            legacy_payload = legacy_by_id[task_id].to_dict()
            generic_payload = generic_by_id[task_id].to_dict()
            fields = sorted(key for key in legacy_payload if legacy_payload.get(key) != generic_payload.get(key))
            if fields:
                mismatched.append({"id": task_id, "fields": fields})

        legacy_total = self.count_ops_health_refresh_jobs()
        generic_total = self.count_background_tasks()
        return {
            "ready": not missing_in_generic and not missing_in_legacy and not mismatched,
            "mode": "dual-write",
            "legacy_table": "ops_health_refresh_jobs",
            "generic_table": "background_tasks",
            "legacy_total": legacy_total,
            "generic_total": generic_total,
            "scanned": max(len(legacy_by_id), len(generic_by_id)),
            "scan_limit": scan_limit,
            "truncated": legacy_total > scan_limit or generic_total > scan_limit,
            "missing_in_generic": missing_in_generic,
            "missing_in_legacy": missing_in_legacy,
            "mismatched": mismatched,
            "difference_count": len(missing_in_generic) + len(missing_in_legacy) + len(mismatched),
        }

    def repair_background_task_mirror(self, limit: int = 200) -> Dict[str, Any]:
        """Repair generic rows from the legacy mirror while the cutover remains in dual-write mode."""

        before = self.inspect_background_task_mirror(limit=limit)
        legacy_records = {
            record.id: record
            for record in self.list_ops_health_refresh_jobs(limit=max(1, min(int(limit or 200), 1000)))
        }
        repair_ids = list(before["missing_in_generic"])
        repair_ids.extend(item["id"] for item in before["mismatched"])
        repaired = []
        for task_id in dict.fromkeys(repair_ids):
            record = legacy_records.get(task_id)
            if not record:
                continue
            self.save_background_task(record)
            repaired.append(task_id)
        after = self.inspect_background_task_mirror(limit=limit)
        return {
            "ready": bool(after["ready"]),
            "repaired": repaired,
            "repair_count": len(repaired),
            "before": before,
            "after": after,
        }

    def get_asset_site(self, site_id: str) -> Optional[AssetSite]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM asset_sites WHERE id = ?", (site_id,))
            row = cursor.fetchone()
            return self._row_to_asset_site(row) if row else None

    def list_asset_sites(self) -> List[AssetSite]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM asset_sites ORDER BY name ASC")
            return [self._row_to_asset_site(row) for row in cursor.fetchall()]

    def delete_asset_site(self, site_id: str) -> bool:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM asset_records WHERE site_id = ?", (site_id,))
            cursor.execute("DELETE FROM asset_rooms WHERE site_id = ?", (site_id,))
            cursor.execute("DELETE FROM asset_sites WHERE id = ?", (site_id,))
            return cursor.rowcount > 0

    def save_asset_room(self, room: AssetRoom) -> bool:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT OR REPLACE INTO asset_rooms
                (id, site_id, name, floor_name, room_type, location, description, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    room.id,
                    room.site_id,
                    room.name,
                    room.floor_name,
                    room.room_type,
                    room.location,
                    room.description,
                    room.created_at.isoformat(),
                    datetime.now().isoformat(),
                ),
            )
            return True

    def get_asset_room(self, room_id: str) -> Optional[AssetRoom]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM asset_rooms WHERE id = ?", (room_id,))
            row = cursor.fetchone()
            return self._row_to_asset_room(row) if row else None

    def list_asset_rooms(self, site_id: str = "") -> List[AssetRoom]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            if site_id:
                cursor.execute("SELECT * FROM asset_rooms WHERE site_id = ? ORDER BY floor_name ASC, name ASC", (site_id,))
            else:
                cursor.execute("SELECT * FROM asset_rooms ORDER BY site_id ASC, floor_name ASC, name ASC")
            return [self._row_to_asset_room(row) for row in cursor.fetchall()]

    def delete_asset_room(self, room_id: str) -> bool:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM asset_records WHERE room_id = ?", (room_id,))
            cursor.execute("DELETE FROM asset_rooms WHERE id = ?", (room_id,))
            return cursor.rowcount > 0

    def save_asset_record(self, asset: AssetRecord) -> bool:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT OR REPLACE INTO asset_records
                (id, name, asset_type, site_id, room_id, device_ref_type, device_ref_id, status, metadata, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    asset.id,
                    asset.name,
                    asset.asset_type,
                    asset.site_id,
                    asset.room_id,
                    asset.device_ref_type,
                    asset.device_ref_id,
                    asset.status,
                    json.dumps(asset.metadata or {}, ensure_ascii=False),
                    asset.created_at.isoformat(),
                    datetime.now().isoformat(),
                ),
            )
            return True

    def get_asset_record(self, asset_id: str) -> Optional[AssetRecord]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM asset_records WHERE id = ?", (asset_id,))
            row = cursor.fetchone()
            return self._row_to_asset_record(row) if row else None

    def list_asset_records(self, site_id: str = "", room_id: str = "") -> List[AssetRecord]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            sql = "SELECT * FROM asset_records WHERE 1=1"
            params = []
            if site_id:
                sql += " AND site_id = ?"
                params.append(site_id)
            if room_id:
                sql += " AND room_id = ?"
                params.append(room_id)
            sql += " ORDER BY name ASC"
            cursor.execute(sql, params)
            return [self._row_to_asset_record(row) for row in cursor.fetchall()]

    def delete_asset_record(self, asset_id: str) -> bool:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM asset_records WHERE id = ?", (asset_id,))
            return cursor.rowcount > 0

    def _row_to_asset_site(self, row) -> AssetSite:
        return AssetSite.from_dict(dict(row))

    def _row_to_asset_room(self, row) -> AssetRoom:
        return AssetRoom.from_dict(dict(row))

    def _row_to_asset_record(self, row) -> AssetRecord:
        data = dict(row)
        try:
            data["metadata"] = json.loads(data.get("metadata", "{}") or "{}")
        except json.JSONDecodeError:
            data["metadata"] = {}
        return AssetRecord.from_dict(data)

    def save_visual_model_release_record(self, record: VisualModelReleaseRecord) -> bool:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT OR REPLACE INTO visual_model_release_records
                (id, action, model_name, stage, previous_model_name, previous_stage, operator,
                 outcome, quality_gate_summary, rollback_source_model, detail, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.id,
                    record.action,
                    record.model_name,
                    record.stage,
                    record.previous_model_name,
                    record.previous_stage,
                    record.operator,
                    record.outcome,
                    record.quality_gate_summary,
                    record.rollback_source_model,
                    json.dumps(record.detail or {}, ensure_ascii=False),
                    record.created_at.isoformat(),
                ),
            )
            return True

    def list_visual_model_release_records(
        self,
        *,
        model_name: str = "",
        stage: str = "",
        limit: int = 50,
    ) -> List[VisualModelReleaseRecord]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            sql = "SELECT * FROM visual_model_release_records WHERE 1=1"
            params = []
            if model_name:
                sql += " AND model_name = ?"
                params.append(model_name)
            if stage:
                sql += " AND stage = ?"
                params.append(stage)
            sql += " ORDER BY created_at DESC LIMIT ?"
            params.append(max(1, min(int(limit or 50), 200)))
            cursor.execute(sql, params)
            return [self._row_to_visual_model_release_record(row) for row in cursor.fetchall()]

    def _row_to_visual_model_release_record(self, row) -> VisualModelReleaseRecord:
        data = dict(row)
        try:
            data["detail"] = json.loads(data.get("detail", "{}") or "{}")
        except json.JSONDecodeError:
            data["detail"] = {}
        return VisualModelReleaseRecord.from_dict(data)

    def save_ops_health_refresh_job(self, record: OpsHealthRefreshJobRecord) -> bool:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT OR REPLACE INTO ops_health_refresh_jobs
                (id, profile, task_type, status, actor, parameters, progress, retry_count, execution_node, timeout_seconds, idempotency_key, lease_id, lease_expires_at, last_heartbeat_at, result, error, created_at, started_at, finished_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.id,
                    record.profile,
                    record.task_type,
                    record.status,
                    record.actor,
                    json.dumps(record.parameters or {}, ensure_ascii=False),
                    float(record.progress or 0),
                    int(record.retry_count or 0),
                    record.execution_node,
                    int(record.timeout_seconds or 0),
                    record.idempotency_key,
                    record.lease_id,
                    record.lease_expires_at.isoformat() if record.lease_expires_at else "",
                    record.last_heartbeat_at.isoformat() if record.last_heartbeat_at else "",
                    json.dumps(record.result or {}, ensure_ascii=False),
                    json.dumps(record.error or {}, ensure_ascii=False),
                    record.created_at.isoformat(),
                    record.started_at.isoformat() if record.started_at else "",
                    record.finished_at.isoformat() if record.finished_at else "",
                ),
            )
            self._save_background_task_cursor(cursor, record)
            return True

    def get_ops_health_refresh_job(self, job_id: str) -> Optional[OpsHealthRefreshJobRecord]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM ops_health_refresh_jobs WHERE id = ?", (job_id,))
            row = cursor.fetchone()
            if row:
                return self._row_to_ops_health_refresh_job(row)
        return None

    def list_ops_health_refresh_jobs(
        self,
        *,
        profile: str = "",
        statuses: Optional[List[str]] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> List[OpsHealthRefreshJobRecord]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            sql = "SELECT * FROM ops_health_refresh_jobs WHERE 1=1"
            params = []
            if profile:
                sql += " AND profile = ?"
                params.append(profile)
            normalized_statuses = [str(status).strip() for status in (statuses or []) if str(status).strip()]
            if normalized_statuses:
                placeholders = ", ".join(["?"] * len(normalized_statuses))
                sql += f" AND status IN ({placeholders})"
                params.extend(normalized_statuses)
            sql += " ORDER BY created_at DESC LIMIT ? OFFSET ?"
            params.extend([max(1, min(int(limit or 50), 200)), max(0, int(offset or 0))])
            cursor.execute(sql, params)
            return [self._row_to_ops_health_refresh_job(row) for row in cursor.fetchall()]

    def count_ops_health_refresh_jobs(
        self,
        *,
        profile: str = "",
        statuses: Optional[List[str]] = None,
    ) -> int:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            sql = "SELECT COUNT(*) AS total FROM ops_health_refresh_jobs WHERE 1=1"
            params = []
            if profile:
                sql += " AND profile = ?"
                params.append(profile)
            normalized_statuses = [str(status).strip() for status in (statuses or []) if str(status).strip()]
            if normalized_statuses:
                placeholders = ", ".join(["?"] * len(normalized_statuses))
                sql += f" AND status IN ({placeholders})"
                params.extend(normalized_statuses)
            cursor.execute(sql, params)
            row = cursor.fetchone()
            if not row:
                return 0
            try:
                return int(row["total"] or 0)
            except Exception:
                return int(row[0] or 0)

    def mark_interrupted_ops_health_refresh_jobs(self, message: str = "Job interrupted by service restart.") -> int:
        active_jobs = self.list_ops_health_refresh_jobs(statuses=["queued", "running", "cancelling"], limit=200)
        now = datetime.now()
        count = 0
        for job in active_jobs:
            if job.lease_id and job.lease_expires_at and job.lease_expires_at > datetime.now(timezone.utc):
                continue
            if job.status == "queued" and job.error.get("lease_reclaimed"):
                continue
            job.status = "failed"
            job.error = {"message": message}
            job.finished_at = now
            self.save_ops_health_refresh_job(job)
            count += 1
        return count

    def _row_to_ops_health_refresh_job(self, row) -> OpsHealthRefreshJobRecord:
        data = dict(row)
        try:
            data["parameters"] = json.loads(data.get("parameters", "{}") or "{}")
        except json.JSONDecodeError:
            data["parameters"] = {}
        try:
            data["result"] = json.loads(data.get("result", "{}") or "{}")
        except json.JSONDecodeError:
            data["result"] = {}
        try:
            data["error"] = json.loads(data.get("error", "{}") or "{}")
        except json.JSONDecodeError:
            data["error"] = {}
        return OpsHealthRefreshJobRecord.from_dict(data)

    def save_gateway(self, gateway: SensorGateway) -> bool:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT OR REPLACE INTO gateways
                (id, name, device_type, protocol_type, protocol_config, ip, mac, status, room, last_seen,
                 last_poll_at, last_poll_status, last_poll_message, consecutive_poll_failures,
                 last_connection_test_at, last_connection_test_status, last_connection_test_message, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    gateway.id,
                    gateway.name,
                    gateway.device_type,
                    gateway.protocol_type,
                    json.dumps(gateway.protocol_config, ensure_ascii=False),
                    gateway.ip,
                    gateway.mac,
                    gateway.status,
                    gateway.room,
                    gateway.last_seen.isoformat() if gateway.last_seen else None,
                    gateway.last_poll_at.isoformat() if gateway.last_poll_at else None,
                    gateway.last_poll_status,
                    gateway.last_poll_message,
                    gateway.consecutive_poll_failures,
                    gateway.last_connection_test_at.isoformat() if gateway.last_connection_test_at else None,
                    gateway.last_connection_test_status,
                    gateway.last_connection_test_message,
                    gateway.created_at.isoformat(),
                ),
            )
            return True

    def get_gateway(self, gateway_id: str) -> Optional[SensorGateway]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM gateways WHERE id = ?", (gateway_id,))
            row = cursor.fetchone()
            if row:
                return self._row_to_gateway(row)
        return None

    def get_gateway_by_name(self, name: str) -> Optional[SensorGateway]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM gateways WHERE name = ?", (name,))
            row = cursor.fetchone()
            if row:
                return self._row_to_gateway(row)
        return None

    def get_all_gateways(self) -> List[SensorGateway]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM gateways ORDER BY name")
            return [self._row_to_gateway(row) for row in cursor.fetchall()]

    def delete_gateway(self, gateway_id: str) -> bool:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM gateways WHERE id = ?", (gateway_id,))
            return cursor.rowcount > 0

    def get_sensor_by_device_serial(self, device_serial: str) -> Optional[Sensor]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM sensors WHERE device_serial = ?", (device_serial,))
            row = cursor.fetchone()
            if row:
                return self._row_to_sensor(row)
        return None

    def save_gateway_poll_event(self, gateway_id: str, event_type: str, status: str, message: str = "", payload: Optional[Dict[str, Any]] = None) -> bool:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO gateway_poll_events (gateway_id, event_type, status, message, payload, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    gateway_id,
                    event_type,
                    status,
                    message,
                    json.dumps(payload or {}, ensure_ascii=False),
                    datetime.now().isoformat(),
                ),
            )
            return True

    def get_gateway_poll_events(
        self,
        gateway_id: str,
        page: int = 1,
        page_size: int = 20,
        event_type: Optional[str] = None,
        status: Optional[str] = None,
        time_from: Optional[str] = None,
        time_to: Optional[str] = None,
    ) -> Dict[str, Any]:
        filters = ["gateway_id = ?"]
        params: List[Any] = [gateway_id]

        if event_type:
            filters.append("event_type = ?")
            params.append(event_type)
        if status:
            filters.append("status = ?")
            params.append(status)
        if time_from:
            filters.append("created_at >= ?")
            params.append(time_from)
        if time_to:
            filters.append("created_at <= ?")
            params.append(time_to)

        where_clause = " AND ".join(filters)
        safe_page = max(1, int(page or 1))
        safe_page_size = max(1, min(200, int(page_size or 20)))
        offset = (safe_page - 1) * safe_page_size

        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                f"""
                SELECT COUNT(*)
                FROM gateway_poll_events
                WHERE {where_clause}
                """,
                tuple(params),
            )
            total = int(cursor.fetchone()[0])
            cursor.execute(
                f"""
                SELECT gateway_id, event_type, status, message, payload, created_at
                FROM gateway_poll_events
                WHERE {where_clause}
                ORDER BY created_at DESC
                LIMIT ? OFFSET ?
                """,
                tuple(params + [safe_page_size, offset]),
            )
            items = [
                {
                    "gateway_id": row["gateway_id"],
                    "event_type": row["event_type"],
                    "status": row["status"],
                    "message": row["message"],
                    "payload": json.loads(row["payload"] or "{}"),
                    "created_at": row["created_at"],
                }
                for row in cursor.fetchall()
            ]
            return {
                "items": items,
                "total": total,
                "page": safe_page,
                "page_size": safe_page_size,
            }

    def get_gateway_poll_event_summary(self, gateway_id: str) -> Dict[str, int]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT
                    COUNT(*) AS total,
                    SUM(CASE WHEN status = 'success' THEN 1 ELSE 0 END) AS success_count,
                    SUM(CASE WHEN status = 'error' THEN 1 ELSE 0 END) AS error_count
                FROM gateway_poll_events
                WHERE gateway_id = ?
                """,
                (gateway_id,),
            )
            row = cursor.fetchone()
            return {
                "total": int(row["total"] or 0),
                "success": int(row["success_count"] or 0),
                "error": int(row["error_count"] or 0),
            }
    
    # ==================== 摄像头操作 ====================

    @staticmethod
    def _serialize_runtime_item(item):
        if isinstance(item, dict):
            return dict(item)
        return dict(getattr(item, "__dict__", {}))
    
    def save_camera(self, camera: Camera) -> bool:
        """保存摄像头"""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT OR REPLACE INTO cameras 
                (id, name, ip, port, camera_type, username, password, rtsp_url, rtsp_main, rtsp_sub,
                 location, room, floor, status, is_enabled, manufacturer, model, config, rois, indicators, meters, switches,
                 created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                camera.id, camera.name, camera.ip, camera.port, camera.camera_type.value,
                camera.username, camera.password, camera.rtsp_url, camera.rtsp_main, camera.rtsp_sub,
                camera.location, camera.room, camera.floor, camera.status.value, 1 if camera.is_enabled else 0,
                camera.manufacturer, camera.model,
                json.dumps(camera.config.__dict__, default=str),
                json.dumps([self._serialize_runtime_item(r) for r in camera.rois], default=str),
                json.dumps([self._serialize_runtime_item(i) for i in camera.indicators], default=str),
                json.dumps([self._serialize_runtime_item(m) for m in camera.meters], default=str),
                json.dumps([self._serialize_runtime_item(s) for s in camera.switches], default=str),
                camera.created_at.isoformat(), datetime.now().isoformat()
            ))
            return True
    
    def get_camera(self, camera_id: str) -> Optional[Camera]:
        """获取摄像头"""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM cameras WHERE id = ?", (camera_id,))
            row = cursor.fetchone()
            if row:
                return self._row_to_camera(row)
        return None
    
    def get_all_cameras(self, room: Optional[str] = None, enabled_only: bool = True) -> List[Camera]:
        """获取所有摄像头"""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            sql = "SELECT * FROM cameras WHERE 1=1"
            params = []
            
            if room:
                sql += " AND room = ?"
                params.append(room)
            if enabled_only:
                sql += " AND is_enabled = 1"
            
            sql += " ORDER BY name"
            cursor.execute(sql, params)
            return [self._row_to_camera(row) for row in cursor.fetchall()]
    
    def update_camera_status(self, camera_id: str, status: CameraStatus) -> bool:
        """更新摄像头状态"""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE cameras SET status = ?, updated_at = ? WHERE id = ?",
                (status.value, datetime.now().isoformat(), camera_id)
            )
            return cursor.rowcount > 0
    
    def delete_camera(self, camera_id: str) -> bool:
        """删除摄像头"""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM cameras WHERE id = ?", (camera_id,))
            return cursor.rowcount > 0
    
    def _row_to_camera(self, row: sqlite3.Row) -> Camera:
        """行转Camera对象"""
        data = dict(row)
        config_data = json.loads(data.get('config', '{}'))
        rois_data = json.loads(data.get('rois', '[]'))
        indicators_data = json.loads(data.get('indicators', '[]'))
        meters_data = json.loads(data.get('meters', '[]'))
        switches_data = json.loads(data.get('switches', '[]'))
        
        from ..models.camera import build_camera_config, CameraConfig, CameraROI, CameraIndicator, CameraMeter, CameraSwitch
        if config_data:
            config_fields = {field.name for field in fields(CameraConfig)}
            config = build_camera_config({key: value for key, value in config_data.items() if key in config_fields})
        else:
            config = CameraConfig()
        rois = [CameraROI(**r) for r in rois_data]
        indicators = [CameraIndicator(**i) for i in indicators_data]
        meters = [CameraMeter(**m) for m in meters_data]
        switches = [CameraSwitch(**s) for s in switches_data]
        
        return Camera(
            id=data['id'],
            name=data['name'],
            ip=data.get('ip', ''),
            port=data.get('port', 554),
            camera_type=CameraType(data.get('camera_type', 'hikvision')),
            username=data.get('username', 'admin'),
            password=data.get('password', ''),
            rtsp_url=data.get('rtsp_url', ''),
            rtsp_main=data.get('rtsp_main', ''),
            rtsp_sub=data.get('rtsp_sub', ''),
            location=data.get('location', ''),
            room=data.get('room', ''),
            floor=data.get('floor', ''),
            status=CameraStatus(data.get('status', 'offline')),
            is_enabled=bool(data.get('is_enabled', 1)),
            manufacturer=data.get('manufacturer', ''),
            model=data.get('model', ''),
            config=config,
            rois=rois,
            indicators=indicators,
            meters=meters,
            switches=switches,
            created_at=datetime.fromisoformat(data['created_at']) if data.get('created_at') else datetime.now(),
            updated_at=datetime.fromisoformat(data['updated_at']) if data.get('updated_at') else datetime.now(),
        )
    
    # ==================== Audio source operations ====================

    def save_audio_source(self, source: AudioSource) -> bool:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT OR REPLACE INTO audio_sources
                (id, name, source_kind, stream_url, room, location, linked_camera_id,
                 is_enabled, status, sample_rate, channel_count, baseline_status,
                 baseline_profile, warning_threshold, critical_threshold,
                 consecutive_seconds, smoothing_seconds, maintenance_suppressed_until, current_score, last_score_at,
                 last_error, notes, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    source.id,
                    source.name,
                    source.source_kind,
                    source.stream_url,
                    source.room,
                    source.location,
                    source.linked_camera_id,
                    1 if source.is_enabled else 0,
                    source.status.value,
                    source.sample_rate,
                    source.channel_count,
                    source.baseline_status,
                    json.dumps(source.baseline_profile or {}, ensure_ascii=False),
                    source.warning_threshold,
                    source.critical_threshold,
                    source.consecutive_seconds,
                    source.smoothing_seconds,
                    source.maintenance_suppressed_until.isoformat() if source.maintenance_suppressed_until else None,
                    source.current_score,
                    source.last_score_at.isoformat() if source.last_score_at else None,
                    source.last_error,
                    source.notes,
                    source.created_at.isoformat(),
                    datetime.now().isoformat(),
                ),
            )
            return True

    def get_audio_source(self, source_id: str) -> Optional[AudioSource]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM audio_sources WHERE id = ?", (source_id,))
            row = cursor.fetchone()
            if row:
                return self._row_to_audio_source(row)
        return None

    def get_all_audio_sources(
        self,
        room: Optional[str] = None,
        enabled_only: bool = False,
    ) -> List[AudioSource]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            sql = "SELECT * FROM audio_sources WHERE 1=1"
            params: List[Any] = []
            if room:
                sql += " AND room = ?"
                params.append(room)
            if enabled_only:
                sql += " AND is_enabled = 1"
            sql += " ORDER BY name"
            cursor.execute(sql, params)
            return [self._row_to_audio_source(row) for row in cursor.fetchall()]

    def delete_audio_source(self, source_id: str) -> bool:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM audio_sources WHERE id = ?", (source_id,))
            return cursor.rowcount > 0

    def _row_to_audio_source(self, row: sqlite3.Row) -> AudioSource:
        data = dict(row)
        data["is_enabled"] = bool(data.get("is_enabled", 1))
        try:
            data["baseline_profile"] = json.loads(data.get("baseline_profile", "{}") or "{}")
        except json.JSONDecodeError:
            data["baseline_profile"] = {}
        return AudioSource.from_dict(data)

    # ==================== 传感器操作 ====================
    
    def save_sensor(self, sensor: Sensor) -> bool:
        """保存传感器"""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT OR REPLACE INTO sensors 
                (id, name, sensor_type, device_serial, location, room, unit, min_value, max_value,
                 warning_low, warning_high, critical_low, critical_high,
                 confirmation_samples_override, recovery_samples_override, hysteresis_override, max_change_per_minute_override,
                 physical_min_value, physical_max_value, calibration_scale, calibration_offset,
                 calibration_version, calibrated_at, calibration_interval_days, register_mapping_quality,
                 status, current_value, last_value_time,
                 gateway_id, battery_level, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                sensor.id, sensor.name, sensor.sensor_type.value, sensor.device_serial,
                sensor.location, sensor.room, sensor.unit, sensor.min_value, sensor.max_value,
                sensor.warning_low, sensor.warning_high, sensor.critical_low, sensor.critical_high,
                sensor.confirmation_samples_override, sensor.recovery_samples_override,
                sensor.hysteresis_override, sensor.max_change_per_minute_override,
                sensor.physical_min_value, sensor.physical_max_value,
                sensor.calibration_scale, sensor.calibration_offset,
                sensor.calibration_version,
                sensor.calibrated_at.isoformat() if sensor.calibrated_at else None,
                sensor.calibration_interval_days,
                sensor.register_mapping_quality,
                sensor.status.value, sensor.current_value,
                sensor.last_value_time.isoformat() if sensor.last_value_time else None,
                sensor.gateway_id, sensor.battery_level,
                sensor.created_at.isoformat(), datetime.now().isoformat()
            ))
            return True
    
    def get_sensor(self, sensor_id: str) -> Optional[Sensor]:
        """获取传感器"""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM sensors WHERE id = ?", (sensor_id,))
            row = cursor.fetchone()
            if row:
                return self._row_to_sensor(row)
        return None
    
    def get_all_sensors(self, room: Optional[str] = None, gateway_id: Optional[str] = None) -> List[Sensor]:
        """获取所有传感器"""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            sql = "SELECT * FROM sensors WHERE 1=1"
            params = []
            
            if room:
                sql += " AND room = ?"
                params.append(room)
            if gateway_id:
                sql += " AND gateway_id = ?"
                params.append(gateway_id)
            
            cursor.execute(sql, params)
            return [self._row_to_sensor(row) for row in cursor.fetchall()]
    
    def update_sensor_value(self, sensor_id: str, value: float, status: SensorStatus = SensorStatus.ONLINE) -> bool:
        """更新传感器值"""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """UPDATE sensors SET current_value = ?, status = ?, updated_at = ? WHERE id = ?""",
                (value, status.value, datetime.now().isoformat(), sensor_id)
            )
            return cursor.rowcount > 0
    
    def _row_to_sensor(self, row: sqlite3.Row) -> Sensor:
        """行转Sensor对象"""
        data = dict(row)
        return Sensor(
            id=data['id'],
            name=data['name'],
            sensor_type=SensorType(data.get('sensor_type', 'other')),
            device_serial=data.get('device_serial', ''),
            location=data.get('location', ''),
            room=data.get('room', ''),
            unit=data.get('unit', ''),
            min_value=data.get('min_value', 0),
            max_value=data.get('max_value', 100),
            warning_low=data.get('warning_low'),
            warning_high=data.get('warning_high'),
            critical_low=data.get('critical_low'),
            critical_high=data.get('critical_high'),
            confirmation_samples_override=data.get('confirmation_samples_override'),
            recovery_samples_override=data.get('recovery_samples_override'),
            hysteresis_override=data.get('hysteresis_override'),
            max_change_per_minute_override=data.get('max_change_per_minute_override'),
            physical_min_value=data.get('physical_min_value'),
            physical_max_value=data.get('physical_max_value'),
            calibration_scale=float(data.get('calibration_scale', 1.0) or 1.0),
            calibration_offset=float(data.get('calibration_offset', 0.0) or 0.0),
            calibration_version=data.get('calibration_version', ''),
            calibrated_at=datetime.fromisoformat(data['calibrated_at']) if data.get('calibrated_at') else None,
            calibration_interval_days=max(1, int(data.get('calibration_interval_days', 365) or 365)),
            register_mapping_quality=data.get('register_mapping_quality', 'not_applicable'),
            status=SensorStatus(data.get('status', 'offline')),
            current_value=data.get('current_value'),
            last_value_time=datetime.fromisoformat(data['last_value_time']) if data.get('last_value_time') else None,
            gateway_id=data.get('gateway_id', ''),
            battery_level=data.get('battery_level', 100)
        )

    def _row_to_gateway(self, row: sqlite3.Row) -> SensorGateway:
        data = dict(row)
        return SensorGateway(
            id=data["id"],
            name=data["name"],
            device_type=data.get("device_type", "lora"),
            protocol_type=data.get("protocol_type", "http-json"),
            protocol_config=json.loads(data.get("protocol_config", "{}") or "{}"),
            ip=data.get("ip", ""),
            mac=data.get("mac", ""),
            status=data.get("status", "offline"),
            room=data.get("room", ""),
            last_seen=datetime.fromisoformat(data["last_seen"]) if data.get("last_seen") else None,
            last_poll_at=datetime.fromisoformat(data["last_poll_at"]) if data.get("last_poll_at") else None,
            last_poll_status=data.get("last_poll_status", ""),
            last_poll_message=data.get("last_poll_message", ""),
            consecutive_poll_failures=int(data.get("consecutive_poll_failures", 0) or 0),
            last_connection_test_at=datetime.fromisoformat(data["last_connection_test_at"]) if data.get("last_connection_test_at") else None,
            last_connection_test_status=data.get("last_connection_test_status", ""),
            last_connection_test_message=data.get("last_connection_test_message", ""),
            created_at=datetime.fromisoformat(data["created_at"]) if data.get("created_at") else datetime.now(),
        )
    
    # ==================== 报警操作 ====================
    
    def save_alarm(self, alarm: Alarm) -> bool:
        """保存报警"""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT OR REPLACE INTO alarms 
                (id, alarm_type, level, title, description, source_type, source_id, source_name,
                 location, room, status, handler, handle_time, handle_note, data, image_url, video_url,
                 trigger_value, threshold_value, occurred_at, resolved_at, duration_seconds, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                alarm.id, alarm.alarm_type.value, alarm.level.value, alarm.title, alarm.description,
                alarm.source_type, alarm.source_id, alarm.source_name, alarm.location, alarm.room,
                alarm.status.value, alarm.handler, 
                alarm.handle_time.isoformat() if alarm.handle_time else None,
                alarm.handle_note, json.dumps(alarm.data),
                alarm.image_url, alarm.video_url, alarm.trigger_value, alarm.threshold_value,
                alarm.occurred_at.isoformat(),
                alarm.resolved_at.isoformat() if alarm.resolved_at else None,
                alarm.duration_seconds, alarm.created_at.isoformat(), datetime.now().isoformat()
            ))
            return True
    
    def get_alarm(self, alarm_id: str) -> Optional[Alarm]:
        """获取报警"""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM alarms WHERE id = ?", (alarm_id,))
            row = cursor.fetchone()
            if row:
                return self._row_to_alarm(row)
        return None
    
    def get_alarms(self, status: Optional[AlarmStatus] = None, limit: int = 100, 
                   offset: int = 0, room: Optional[str] = None, source_type: Optional[str] = None) -> List[Alarm]:
        """获取报警列表"""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            sql = "SELECT * FROM alarms WHERE 1=1"
            params = []
            
            if status:
                sql += " AND status = ?"
                params.append(status.value)
            if room:
                sql += " AND room = ?"
                params.append(room)
            if source_type:
                sql += " AND source_type = ?"
                params.append(source_type)
            
            sql += " ORDER BY occurred_at DESC LIMIT ? OFFSET ?"
            params.extend([limit, offset])
            
            cursor.execute(sql, params)
            return [self._row_to_alarm(row) for row in cursor.fetchall()]

    def get_open_alarms_for_source(
        self,
        *,
        source_type: str,
        source_id: str,
        alarm_type: AlarmType,
    ) -> List[Alarm]:
        """Return all pending/handling alarms for one source and alarm type."""
        normalized_alarm_type = (
            alarm_type.value if isinstance(alarm_type, AlarmType) else str(alarm_type or "")
        )
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT * FROM alarms
                WHERE source_type = ? AND source_id = ? AND alarm_type = ?
                  AND status IN (?, ?)
                ORDER BY occurred_at DESC
                """,
                (
                    str(source_type or ""),
                    str(source_id or ""),
                    normalized_alarm_type,
                    AlarmStatus.PENDING.value,
                    AlarmStatus.HANDLING.value,
                ),
            )
            return [self._row_to_alarm(row) for row in cursor.fetchall()]
    
    def get_pending_alarms(self) -> List[Alarm]:
        """获取待处理报警"""
        return self.get_alarms(status=AlarmStatus.PENDING)

    def count_alarms(self, status: Optional[AlarmStatus] = None, room: Optional[str] = None,
                     source_type: Optional[str] = None) -> int:
        """统计报警数量"""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            sql = "SELECT COUNT(*) FROM alarms WHERE 1=1"
            params = []

            if status:
                sql += " AND status = ?"
                params.append(status.value)
            if room:
                sql += " AND room = ?"
                params.append(room)
            if source_type:
                sql += " AND source_type = ?"
                params.append(source_type)

            cursor.execute(sql, params)
            return cursor.fetchone()[0]
    
    def update_alarm_status(self, alarm_id: str, status: AlarmStatus, **kwargs) -> bool:
        """更新报警状态"""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            sql = "UPDATE alarms SET status = ?, updated_at = ?"
            params = [status.value, datetime.now().isoformat()]
            
            if 'handler' in kwargs:
                sql += ", handler = ?"
                params.append(kwargs['handler'])
            if 'handle_note' in kwargs:
                sql += ", handle_note = ?"
                params.append(kwargs['handle_note'])
            if 'resolved_at' in kwargs and kwargs['resolved_at']:
                sql += ", resolved_at = ?"
                params.append(kwargs['resolved_at'].isoformat())
            if 'duration_seconds' in kwargs:
                sql += ", duration_seconds = ?"
                params.append(kwargs['duration_seconds'])
            
            sql += " WHERE id = ?"
            params.append(alarm_id)
            
            cursor.execute(sql, params)
            return cursor.rowcount > 0
    
    def get_alarm_stats(self, days: int = 30) -> Dict[str, Any]:
        """获取报警统计"""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            from datetime import timedelta
            start_date = (datetime.now() - timedelta(days=days)).isoformat()
            
            # 总数
            cursor.execute("SELECT COUNT(*) FROM alarms WHERE occurred_at >= ?", (start_date,))
            total = cursor.fetchone()[0]
            
            # 待处理
            cursor.execute(
                "SELECT COUNT(*) FROM alarms WHERE status = 'pending' AND occurred_at >= ?",
                (start_date,),
            )
            pending = cursor.fetchone()[0]
            
            # 按类型统计
            cursor.execute("""
                SELECT alarm_type, COUNT(*) as count FROM alarms 
                WHERE occurred_at >= ? GROUP BY alarm_type
            """, (start_date,))
            by_type = {row[0]: row[1] for row in cursor.fetchall()}
            
            # 按状态统计
            cursor.execute(
                "SELECT status, COUNT(*) as count FROM alarms WHERE occurred_at >= ? GROUP BY status",
                (start_date,),
            )
            by_status = {row[0]: row[1] for row in cursor.fetchall()}
            
            return {
                'total': total,
                'pending': pending,
                'by_type': by_type,
                'by_status': by_status,
                'period_days': days
            }
    
    def _row_to_alarm(self, row: sqlite3.Row) -> Alarm:
        """行转Alarm对象"""
        data = dict(row)
        data['data'] = json.loads(data.get('data', '{}'))
        
        for dt_field in ['handle_time', 'occurred_at', 'resolved_at', 'created_at', 'updated_at']:
            if data.get(dt_field) and isinstance(data[dt_field], str):
                try:
                    data[dt_field] = datetime.fromisoformat(data[dt_field])
                except:
                    pass
        
        return Alarm.from_dict(data)

    def save_work_order(self, work_order: WorkOrder) -> bool:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT OR REPLACE INTO work_orders
                (id, alarm_id, status, priority, title, description, assignee_id, assignee_name,
                 assigned_by, due_at, started_at, resolved_at, resolution_note, snapshot_path,
                 created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    work_order.id,
                    work_order.alarm_id,
                    work_order.status.value,
                    work_order.priority,
                    work_order.title,
                    work_order.description,
                    work_order.assignee_id,
                    work_order.assignee_name,
                    work_order.assigned_by,
                    work_order.due_at.isoformat() if work_order.due_at else None,
                    work_order.started_at.isoformat() if work_order.started_at else None,
                    work_order.resolved_at.isoformat() if work_order.resolved_at else None,
                    work_order.resolution_note,
                    work_order.snapshot_path,
                    work_order.created_at.isoformat(),
                    datetime.now().isoformat(),
                ),
            )
            return True

    def get_work_order_by_alarm(self, alarm_id: str) -> Optional[WorkOrder]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM work_orders WHERE alarm_id = ?", (alarm_id,))
            row = cursor.fetchone()
            if row:
                return self._row_to_work_order(row)
        return None

    def save_notification_event(self, event: NotificationEvent) -> bool:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT OR REPLACE INTO notification_events
                (id, alarm_id, work_order_id, channel, recipient_id, recipient_name, status,
                 attempt_count, retry_count, request_payload, response_excerpt, error_message,
                 last_attempt_at, sent_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event.id,
                    event.alarm_id,
                    event.work_order_id,
                    event.channel,
                    event.recipient_id,
                    event.recipient_name,
                    event.status,
                    int(event.attempt_count or 1),
                    int(event.retry_count or 0),
                    json.dumps(event.request_payload or {}),
                    event.response_excerpt,
                    event.error_message,
                    event.last_attempt_at.isoformat(),
                    event.sent_at.isoformat(),
                ),
            )
            return True

    def list_notification_events(self, alarm_id: str = "", work_order_id: str = "") -> List[NotificationEvent]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            sql = "SELECT * FROM notification_events WHERE 1=1"
            params = []
            if alarm_id:
                sql += " AND alarm_id = ?"
                params.append(alarm_id)
            if work_order_id:
                sql += " AND work_order_id = ?"
                params.append(work_order_id)
            sql += " ORDER BY sent_at ASC"
            cursor.execute(sql, params)
            return [self._row_to_notification_event(row) for row in cursor.fetchall()]

    def get_notification_event(self, event_id: str) -> Optional[NotificationEvent]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM notification_events WHERE id = ?", (event_id,))
            row = cursor.fetchone()
            if row:
                return self._row_to_notification_event(row)
        return None

    def save_audit_event(self, event: AuditEvent) -> bool:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT OR REPLACE INTO audit_events
                (id, actor, action, resource_type, resource_id, outcome, detail, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event.id,
                    event.actor,
                    event.action,
                    event.resource_type,
                    event.resource_id,
                    event.outcome,
                    json.dumps(event.detail or {}, ensure_ascii=False),
                    event.created_at.isoformat(),
                ),
            )
            return True

    def list_audit_events(
        self,
        *,
        actor: str = "",
        action: str = "",
        outcome: str = "",
        resource_type: str = "",
        resource_id: str = "",
        date_from: str = "",
        date_to: str = "",
        limit: int = 100,
        offset: int = 0,
    ) -> List[AuditEvent]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            sql = "SELECT * FROM audit_events WHERE 1=1"
            clauses, params = self._build_audit_event_filter_params(
                actor=actor,
                action=action,
                outcome=outcome,
                resource_type=resource_type,
                resource_id=resource_id,
                date_from=date_from,
                date_to=date_to,
            )
            sql += clauses
            sql += " ORDER BY created_at DESC LIMIT ? OFFSET ?"
            params.extend([max(1, int(limit or 100)), max(0, int(offset or 0))])
            cursor.execute(sql, params)
            return [self._row_to_audit_event(row) for row in cursor.fetchall()]

    def count_audit_events(
        self,
        *,
        actor: str = "",
        action: str = "",
        outcome: str = "",
        resource_type: str = "",
        resource_id: str = "",
        date_from: str = "",
        date_to: str = "",
    ) -> int:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            sql = "SELECT COUNT(*) AS total FROM audit_events WHERE 1=1"
            clauses, params = self._build_audit_event_filter_params(
                actor=actor,
                action=action,
                outcome=outcome,
                resource_type=resource_type,
                resource_id=resource_id,
                date_from=date_from,
                date_to=date_to,
            )
            sql += clauses
            cursor.execute(sql, params)
            row = cursor.fetchone()
            if not row:
                return 0
            try:
                return int(row["total"] or 0)
            except Exception:
                return int(row[0] or 0)

    def _build_audit_event_filter_params(
        self,
        *,
        actor: str = "",
        action: str = "",
        outcome: str = "",
        resource_type: str = "",
        resource_id: str = "",
        date_from: str = "",
        date_to: str = "",
    ) -> tuple[str, list]:
        clauses = ""
        params = []
        if actor:
            clauses += " AND actor = ?"
            params.append(actor)
        if action:
            clauses += " AND action = ?"
            params.append(action)
        if outcome:
            clauses += " AND outcome = ?"
            params.append(outcome)
        if resource_type:
            clauses += " AND resource_type = ?"
            params.append(resource_type)
        if resource_id:
            clauses += " AND resource_id = ?"
            params.append(resource_id)
        if date_from:
            clauses += " AND created_at >= ?"
            params.append(date_from)
        if date_to:
            clauses += " AND created_at <= ?"
            params.append(date_to)
        return clauses, params

    def _row_to_work_order(self, row: sqlite3.Row) -> WorkOrder:
        data = dict(row)
        return WorkOrder.from_dict(data)

    def _row_to_notification_event(self, row: sqlite3.Row) -> NotificationEvent:
        data = dict(row)
        data["request_payload"] = json.loads(data.get("request_payload", "{}") or "{}")
        return NotificationEvent.from_dict(data)

    def _row_to_audit_event(self, row: sqlite3.Row) -> AuditEvent:
        data = dict(row)
        data["detail"] = json.loads(data.get("detail", "{}") or "{}")
        return AuditEvent.from_dict(data)
