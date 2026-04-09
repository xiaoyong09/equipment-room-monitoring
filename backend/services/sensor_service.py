"""
传感器服务
"""

import uuid
from typing import List, Optional, Dict
from datetime import datetime

from ..models.sensor import Sensor, SensorType, SensorData, SensorStatus
from ..models.alarm import create_sensor_alarm, AlarmType
from ..models.config import SystemConfig
from .database import DatabaseService
from .alarm_service import AlarmService


class SensorService:
    """传感器服务"""
    
    def __init__(
        self,
        db: DatabaseService,
        alarm_service: AlarmService,
        system_config: Optional[SystemConfig] = None,
    ):
        self.db = db
        self.alarm_service = alarm_service
        self.system_config = system_config or SystemConfig()
    
    def create_sensor(
        self,
        name: str,
        sensor_type: SensorType,
        device_serial: str = "",
        room: str = "",
        location: str = "",
        unit: str = "",
        warning_low: Optional[float] = None,
        warning_high: Optional[float] = None,
        critical_low: Optional[float] = None,
        critical_high: Optional[float] = None,
        gateway_id: str = ""
    ) -> Sensor:
        """创建传感器"""
        sensor = Sensor(
            id=str(uuid.uuid4()),
            name=name,
            sensor_type=sensor_type,
            device_serial=device_serial,
            room=room,
            location=location,
            unit=unit,
            warning_low=warning_low,
            warning_high=warning_high,
            critical_low=critical_low,
            critical_high=critical_high,
            gateway_id=gateway_id,
            status=SensorStatus.OFFLINE
        )
        
        self.db.save_sensor(sensor)
        return sensor
    
    def get_sensor(self, sensor_id: str) -> Optional[Sensor]:
        """获取传感器"""
        return self.db.get_sensor(sensor_id)
    
    def get_all_sensors(self, room: Optional[str] = None, gateway_id: Optional[str] = None) -> List[Sensor]:
        """获取所有传感器"""
        return self.db.get_all_sensors(room=room, gateway_id=gateway_id)
    
    def update_sensor(self, sensor: Sensor) -> bool:
        """更新传感器"""
        sensor.updated_at = datetime.now()
        return self.db.save_sensor(sensor)
    
    def delete_sensor(self, sensor_id: str) -> bool:
        """删除传感器"""
        # 先检查是否存在
        sensor = self.db.get_sensor(sensor_id)
        if not sensor:
            return False
        
        # 从数据库删除
        with self.db._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM sensors WHERE id = ?", (sensor_id,))
            return cursor.rowcount > 0
    
    def report_value(self, sensor_id: str, value: float, timestamp: Optional[datetime] = None) -> Optional[Dict]:
        """
        上报传感器数据
        
        Returns:
            如果触发报警，返回报警信息；否则返回None
        """
        sensor = self.db.get_sensor(sensor_id)
        if not sensor:
            return None
        
        # 更新传感器值
        sensor.update_value(value)
        self.db.save_sensor(sensor)
        
        # 记录历史数据
        with self.db._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO sensor_data_history (sensor_id, value, timestamp, quality)
                VALUES (?, ?, ?, ?)
            """, (sensor_id, value, (timestamp or datetime.now()).isoformat(), 'good'))
        
        # 检查阈值
        threshold_event = sensor.get_threshold_trigger(value)
        if threshold_event:
            alarm = create_sensor_alarm(
                sensor,
                SensorData(sensor_id=sensor_id, value=value),
                threshold_event
            )
            
            cooldown = max(0, int(getattr(self.system_config, 'alarm_cooldown', 300) or 0))
            if self.alarm_service.create_alarm(alarm, cooldown=cooldown):
                return alarm.to_dict()
        
        return None
    
    def get_latest_value(self, sensor_id: str) -> Optional[SensorData]:
        """获取传感器最新值"""
        with self.db._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT value, timestamp FROM sensor_data_history 
                WHERE sensor_id = ? ORDER BY timestamp DESC LIMIT 1
            """, (sensor_id,))
            row = cursor.fetchone()
            if row:
                return SensorData(
                    sensor_id=sensor_id,
                    value=row[0],
                    timestamp=datetime.fromisoformat(row[1])
                )
        return None
    
    def get_history(self, sensor_id: str, hours: int = 24, limit: int = 1000) -> List[SensorData]:
        """获取历史数据"""
        from datetime import timedelta
        start_time = datetime.now() - timedelta(hours=hours)
        
        with self.db._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT value, timestamp FROM sensor_data_history 
                WHERE sensor_id = ? AND timestamp >= ?
                ORDER BY timestamp DESC LIMIT ?
            """, (sensor_id, start_time.isoformat(), limit))
            
            return [
                SensorData(
                    sensor_id=sensor_id,
                    value=row[0],
                    timestamp=datetime.fromisoformat(row[1])
                )
                for row in cursor.fetchall()
            ]
    
    def get_sensor_stats(self, sensor_id: str, hours: int = 24) -> Dict:
        """获取传感器统计"""
        history = self.get_history(sensor_id, hours)
        if not history:
            return {'count': 0, 'min': None, 'max': None, 'avg': None}
        
        values = [h.value for h in history]
        return {
            'count': len(values),
            'min': min(values),
            'max': max(values),
            'avg': sum(values) / len(values),
            'latest': values[0]
        }

    def bulk_update_thresholds(self, sensor_ids: List[str], patch: Dict) -> Dict[str, int]:
        updated = 0
        for sensor_id in sensor_ids:
            sensor = self.db.get_sensor(sensor_id)
            if not sensor:
                continue
            for key, value in patch.items():
                if hasattr(sensor, key):
                    setattr(sensor, key, value)
            self.db.save_sensor(sensor)
            updated += 1
        return {"requested": len(sensor_ids), "updated": updated}

    def bulk_upsert(self, items: List[Dict]) -> Dict[str, int]:
        created = 0
        updated = 0
        for item in items or []:
            sensor_id = str(item.get("id", "")).strip()
            existing = self.db.get_sensor(sensor_id) if sensor_id else None
            if existing:
                for key, value in item.items():
                    if hasattr(existing, key):
                        setattr(existing, key, value)
                self.db.save_sensor(existing)
                updated += 1
                continue
            self.create_sensor(
                name=item.get("name", ""),
                sensor_type=SensorType(item.get("sensor_type", SensorType.OTHER.value)),
                device_serial=item.get("device_serial", ""),
                room=item.get("room", ""),
                location=item.get("location", ""),
                unit=item.get("unit", ""),
                warning_low=item.get("warning_low"),
                warning_high=item.get("warning_high"),
                critical_low=item.get("critical_low"),
                critical_high=item.get("critical_high"),
                gateway_id=item.get("gateway_id", ""),
            )
            created += 1
        return {"requested": len(items or []), "created": created, "updated": updated}
    
    def set_status_offline(self, sensor_id: str):
        """设置传感器离线"""
        sensor = self.db.get_sensor(sensor_id)
        if sensor:
            sensor.status = SensorStatus.OFFLINE
            self.db.save_sensor(sensor)
