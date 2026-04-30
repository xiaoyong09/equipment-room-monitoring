"""
数据库服务
基于SQLite
"""

import sqlite3
import json
import os
from dataclasses import fields
from typing import List, Optional, Dict, Any
from datetime import datetime
from contextlib import contextmanager

from ..models.camera import Camera, CameraStatus, CameraType
from ..models.sensor import Sensor, SensorStatus, SensorType, SensorData, SensorGateway
from ..models.alarm import Alarm, AlarmStatus, AlarmType, AlarmLevel
from ..models.notification import NotificationEvent
from ..models.work_order import WorkOrder


class DatabaseService:
    """数据库服务"""
    
    def __init__(self, db_path: str = "./data/monitor.db"):
        self.db_path = db_path
        self._ensure_dir()
        self._init_db()
    
    def _ensure_dir(self):
        """确保目录存在"""
        os.makedirs(os.path.dirname(self.db_path) or ".", exist_ok=True)
    
    @contextmanager
    def _get_connection(self):
        """获取数据库连接"""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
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
                    request_payload TEXT DEFAULT '{}',
                    response_excerpt TEXT DEFAULT '',
                    error_message TEXT DEFAULT '',
                    sent_at TEXT NOT NULL
                )
            """)
            
            # 传感器数据历史表
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS sensor_data_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    sensor_id TEXT NOT NULL,
                    value REAL NOT NULL,
                    timestamp TEXT NOT NULL,
                    quality TEXT DEFAULT 'good',
                    FOREIGN KEY (sensor_id) REFERENCES sensors(id)
                )
            """)

            cursor.execute("""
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
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_alarms_status ON alarms(status)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_alarms_source ON alarms(source_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_alarms_occurred ON alarms(occurred_at)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_work_orders_alarm ON work_orders(alarm_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_notification_events_alarm ON notification_events(alarm_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_notification_events_work_order ON notification_events(work_order_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_sensor_data ON sensor_data_history(sensor_id, timestamp)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_gateway_poll_events_gateway ON gateway_poll_events(gateway_id, created_at)")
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
            self._ensure_sensor_table_columns(cursor)
            self._ensure_gateway_table_columns(cursor)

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

    def _ensure_sensor_table_columns(self, cursor: sqlite3.Cursor) -> None:
        cursor.execute("PRAGMA table_info(sensors)")
        existing_columns = {row[1] for row in cursor.fetchall()}
        required_columns = {
            "last_value_time": "TEXT",
        }

        for column_name, column_definition in required_columns.items():
            if column_name in existing_columns:
                continue
            cursor.execute(f"ALTER TABLE sensors ADD COLUMN {column_name} {column_definition}")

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

    # ==================== 网关操作 ====================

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
                camera.location, camera.room, camera.floor, camera.status.value, camera.is_enabled,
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
        
        from ..models.camera import CameraConfig, CameraROI, CameraIndicator, CameraMeter, CameraSwitch
        if config_data:
            config_fields = {field.name for field in fields(CameraConfig)}
            config = CameraConfig(**{key: value for key, value in config_data.items() if key in config_fields})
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
    
    # ==================== 传感器操作 ====================
    
    def save_sensor(self, sensor: Sensor) -> bool:
        """保存传感器"""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT OR REPLACE INTO sensors 
                (id, name, sensor_type, device_serial, location, room, unit, min_value, max_value,
                 warning_low, warning_high, critical_low, critical_high, status, current_value, last_value_time,
                 gateway_id, battery_level, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                sensor.id, sensor.name, sensor.sensor_type.value, sensor.device_serial,
                sensor.location, sensor.room, sensor.unit, sensor.min_value, sensor.max_value,
                sensor.warning_low, sensor.warning_high, sensor.critical_low, sensor.critical_high,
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
            cursor.execute("SELECT COUNT(*) FROM alarms WHERE status = 'pending'")
            pending = cursor.fetchone()[0]
            
            # 按类型统计
            cursor.execute("""
                SELECT alarm_type, COUNT(*) as count FROM alarms 
                WHERE occurred_at >= ? GROUP BY alarm_type
            """, (start_date,))
            by_type = {row[0]: row[1] for row in cursor.fetchall()}
            
            # 按状态统计
            cursor.execute("SELECT status, COUNT(*) as count FROM alarms GROUP BY status")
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
                 request_payload, response_excerpt, error_message, sent_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event.id,
                    event.alarm_id,
                    event.work_order_id,
                    event.channel,
                    event.recipient_id,
                    event.recipient_name,
                    event.status,
                    json.dumps(event.request_payload or {}),
                    event.response_excerpt,
                    event.error_message,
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

    def _row_to_work_order(self, row: sqlite3.Row) -> WorkOrder:
        data = dict(row)
        return WorkOrder.from_dict(data)

    def _row_to_notification_event(self, row: sqlite3.Row) -> NotificationEvent:
        data = dict(row)
        data["request_payload"] = json.loads(data.get("request_payload", "{}") or "{}")
        return NotificationEvent.from_dict(data)
