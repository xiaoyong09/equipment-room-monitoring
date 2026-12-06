"""
传感器服务
"""

import math
import uuid
from collections import deque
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
        self._threshold_states: Dict[str, Dict] = {}
        self._value_histories: Dict[str, deque] = {}
        self._mad_rejections: Dict[str, deque] = {}
    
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
        confirmation_samples_override: Optional[int] = None,
        recovery_samples_override: Optional[int] = None,
        hysteresis_override: Optional[float] = None,
        max_change_per_minute_override: Optional[float] = None,
        physical_min_value: Optional[float] = None,
        physical_max_value: Optional[float] = None,
        calibration_scale: float = 1.0,
        calibration_offset: float = 0.0,
        calibration_version: str = "",
        calibrated_at: Optional[datetime] = None,
        calibration_interval_days: int = 365,
        register_mapping_quality: str = "not_applicable",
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
            confirmation_samples_override=confirmation_samples_override,
            recovery_samples_override=recovery_samples_override,
            hysteresis_override=hysteresis_override,
            max_change_per_minute_override=max_change_per_minute_override,
            physical_min_value=physical_min_value,
            physical_max_value=physical_max_value,
            calibration_scale=float(calibration_scale or 1.0),
            calibration_offset=float(calibration_offset or 0.0),
            calibration_version=str(calibration_version or "").strip(),
            calibrated_at=calibrated_at,
            calibration_interval_days=max(1, int(calibration_interval_days or 365)),
            register_mapping_quality=str(register_mapping_quality or "not_applicable").strip(),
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
    
    def report_value(
        self,
        sensor_id: str,
        value: float,
        timestamp: Optional[datetime] = None,
        quality: str = "good",
        raw_value: Optional[float] = None,
        quality_reason: str = "",
        converted_value: Optional[float] = None,
        calibrated_value: Optional[float] = None,
        calibration_version: str = "",
        source_quality: str = "",
    ) -> Optional[Dict]:
        """
        上报传感器数据
        
        Returns:
            如果触发报警，返回报警信息；否则返回None
        """
        sensor = self.db.get_sensor(sensor_id)
        if not sensor:
            return None

        value = float(value)
        if not math.isfinite(value):
            raise ValueError("sensor value must be finite")
        if raw_value is None:
            raw_value = value
        else:
            raw_value = float(raw_value)
            if not math.isfinite(raw_value):
                raise ValueError("sensor raw_value must be finite")
        if converted_value is None:
            converted_value = value
        else:
            converted_value = float(converted_value)
            if not math.isfinite(converted_value):
                raise ValueError("sensor converted_value must be finite")
        if calibrated_value is None:
            calibrated_value = converted_value * float(sensor.calibration_scale or 1.0) + float(sensor.calibration_offset or 0.0)
        else:
            calibrated_value = float(calibrated_value)
            if not math.isfinite(calibrated_value):
                raise ValueError("sensor calibrated_value must be finite")
        value = calibrated_value
        received_at = datetime.now()
        sample_time = self._normalize_sample_time(timestamp or received_at)
        normalized_quality = str(quality or "good").strip().lower()
        normalized_reason = str(quality_reason or "").strip()
        normalized_source_quality = str(source_quality or sensor.register_mapping_quality or "not_applicable").strip().lower()
        normalized_calibration_version = str(calibration_version or sensor.calibration_version or "").strip()
        if normalized_quality not in {"good", "uncertain", "bad"}:
            normalized_quality = "uncertain"
            normalized_reason = normalized_reason or "invalid_input_quality"
        if normalized_quality == "good" and normalized_source_quality in {"invalid", "failed", "mapping_error", "unverified"}:
            normalized_quality = "uncertain"
            normalized_reason = normalized_reason or "register_mapping_quality"
        if normalized_quality == "good" and not self._within_physical_range(sensor, value):
            normalized_quality = "uncertain"
            normalized_reason = "physical_range"

        if normalized_quality == "good":
            timestamp_quality = self._timestamp_quality(sensor, sample_time, received_at)
            if timestamp_quality:
                normalized_quality = timestamp_quality
                normalized_reason = timestamp_quality
            elif self._is_rate_outlier(sensor, value, sample_time):
                normalized_quality = "uncertain"
                normalized_reason = "rate_outlier"
            else:
                filtered_value, filter_reason = self._median_mad_filter(sensor, value, sample_time)
                if filter_reason:
                    normalized_quality = "uncertain"
                    normalized_reason = filter_reason
                else:
                    value = filtered_value
        
        # 更新传感器值
        if normalized_quality == "good":
            sensor.update_value(value, timestamp=sample_time)
            self.db.save_sensor(sensor)
        
        # 记录历史数据
        with self.db._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO sensor_data_history
                (sensor_id, value, timestamp, quality, raw_value, quality_reason,
                 converted_value, calibrated_value, calibration_version, source_quality)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                sensor_id,
                value,
                sample_time.isoformat(),
                normalized_quality,
                raw_value,
                normalized_reason,
                converted_value,
                calibrated_value,
                normalized_calibration_version,
                normalized_source_quality,
            ))

        if normalized_quality != "good":
            return None
        
        # 检查阈值
        threshold_event = self._confirmed_threshold_event(sensor, value)
        if threshold_event:
            alarm = create_sensor_alarm(
                sensor,
                SensorData(
                    sensor_id=sensor_id,
                    value=value,
                    timestamp=sample_time,
                    quality=normalized_quality,
                    raw_value=raw_value,
                    converted_value=converted_value,
                    calibrated_value=calibrated_value,
                    calibration_version=normalized_calibration_version,
                    source_quality=normalized_source_quality,
                    quality_reason=normalized_reason,
                ),
                threshold_event
            )
            
            cooldown = max(0, int(getattr(self.system_config, 'alarm_cooldown', 300) or 0))
            if self.alarm_service.create_alarm(alarm, cooldown=cooldown, dedupe_open=True):
                return alarm.to_dict()
        
        return None

    @staticmethod
    def _within_physical_range(sensor: Sensor, value: float) -> bool:
        minimum = getattr(sensor, "physical_min_value", None)
        maximum = getattr(sensor, "physical_max_value", None)
        return not ((minimum is not None and value < float(minimum)) or (maximum is not None and value > float(maximum)))

    @staticmethod
    def _normalize_sample_time(sample_time: datetime) -> datetime:
        if sample_time.tzinfo is None:
            return sample_time
        return sample_time.astimezone().replace(tzinfo=None)

    def _timestamp_quality(self, sensor: Sensor, sample_time: datetime, received_at: datetime) -> str:
        max_future = max(0, int(getattr(self.system_config, "sensor_max_future_skew_seconds", 60) or 0))
        max_past = max(0, int(getattr(self.system_config, "sensor_max_past_skew_seconds", 300) or 0))
        if max_future > 0 and (sample_time - received_at).total_seconds() > max_future:
            return "clock_skew"
        if max_past > 0 and (received_at - sample_time).total_seconds() > max_past:
            return "stale"
        if sensor.last_value_time and sample_time <= self._normalize_sample_time(sensor.last_value_time):
            return "out_of_order"
        return ""

    def _is_rate_outlier(self, sensor: Sensor, value: float, sample_time: datetime) -> bool:
        maximum_rate = self._reliability_float(
            sensor,
            "max_change_per_minute_override",
            "sensor_max_change_per_minute",
        )
        if maximum_rate <= 0 or sensor.current_value is None or sensor.last_value_time is None:
            return False
        elapsed_seconds = (sample_time - sensor.last_value_time).total_seconds()
        if elapsed_seconds <= 0:
            return False
        rate = abs(value - float(sensor.current_value)) * 60.0 / elapsed_seconds
        return rate > maximum_rate

    def _median_mad_filter(self, sensor: Sensor, value: float, sample_time: Optional[datetime] = None) -> tuple[float, str]:
        """Apply a bounded 3/5-point robust filter without discarding provenance."""
        try:
            window = int(getattr(sensor, "filter_window", 0) or getattr(self.system_config, "sensor_filter_window", 5) or 5)
        except (TypeError, ValueError):
            window = 5
        window = 3 if window <= 3 else 5
        history = self._value_histories.setdefault(sensor.id, deque(maxlen=window))
        last_value_time = self._normalize_sample_time(sensor.last_value_time) if sensor.last_value_time else None
        effective_sample_time = self._normalize_sample_time(sample_time or datetime.now())
        if last_value_time and (effective_sample_time - last_value_time).total_seconds() > 300:
            history.clear()
            self._mad_rejections.pop(sensor.id, None)
        values = list(history)
        if len(values) >= 2:
            median = float(sorted(values)[len(values) // 2]) if len(values) % 2 else float((sorted(values)[len(values)//2 - 1] + sorted(values)[len(values)//2]) / 2.0)
            deviations = sorted(abs(item - median) for item in values)
            mad = float(deviations[len(deviations) // 2]) if len(deviations) % 2 else float((deviations[len(deviations)//2 - 1] + deviations[len(deviations)//2]) / 2.0)
            multiplier = float(getattr(sensor, "mad_multiplier", 0.0) or getattr(self.system_config, "sensor_mad_multiplier", 3.5) or 3.5)
            minimum_delta = float(getattr(sensor, "mad_min_delta", 0.0) or getattr(self.system_config, "sensor_mad_min_delta", 0.0) or 0.0)
            allowed = max(minimum_delta, mad * max(0.0, multiplier) * 1.4826)
            if mad > 0.0 and abs(value - median) > allowed:
                rejected = self._mad_rejections.setdefault(sensor.id, deque(maxlen=3))
                rejected.append(float(value))
                if len(rejected) < 3 or max(rejected) - min(rejected) > max(minimum_delta, 0.1):
                    return value, "mad_outlier"
                # A stable run of rejected values is a baseline shift, not a transient spike.
                history.clear()
                self._mad_rejections.pop(sensor.id, None)
                history.append(float(value))
                return float(value), ""
        self._mad_rejections.pop(sensor.id, None)
        history.append(float(value))
        if len(history) >= 3:
            ordered = sorted(history)
            return float(ordered[len(ordered) // 2]), ""
        return float(value), ""

    def _confirmed_threshold_event(self, sensor: Sensor, value: float) -> Optional[Dict]:
        raw_event = sensor.get_threshold_trigger(value)
        state = self._threshold_states.setdefault(
            sensor.id,
            {"active": None, "candidate": None, "candidate_count": 0, "recovery_count": 0},
        )
        active = state.get("active")
        if raw_event is None and active and self._within_hysteresis(sensor, active, value):
            raw_event = dict(active)

        if raw_event is None:
            state["candidate"] = None
            state["candidate_count"] = 0
            if active:
                state["recovery_count"] = int(state.get("recovery_count", 0) or 0) + 1
                required = self._reliability_samples(sensor, "recovery_samples_override", "sensor_recovery_samples")
                if state["recovery_count"] >= required:
                    state["active"] = None
                    state["recovery_count"] = 0
            return None

        event_key = (raw_event.get("severity"), raw_event.get("direction"), raw_event.get("threshold_value"))
        candidate_key = state.get("candidate")
        state["candidate_count"] = int(state.get("candidate_count", 0) or 0) + 1 if candidate_key == event_key else 1
        state["candidate"] = event_key
        state["recovery_count"] = 0
        required = self._reliability_samples(sensor, "confirmation_samples_override", "sensor_confirmation_samples")
        if state["candidate_count"] < required:
            return None
        state["active"] = dict(raw_event)
        return raw_event

    def _within_hysteresis(self, sensor: Sensor, event: Dict, value: float) -> bool:
        hysteresis = self._reliability_float(sensor, "hysteresis_override", "sensor_hysteresis")
        if hysteresis <= 0:
            return False
        threshold = event.get("threshold_value")
        if threshold is None:
            return False
        if event.get("direction") == "high":
            return value > float(threshold) - hysteresis
        if event.get("direction") == "low":
            return value < float(threshold) + hysteresis
        return False

    def _reliability_samples(self, sensor: Sensor, override_field: str, config_field: str) -> int:
        value = self._reliability_value(sensor, override_field, config_field, 1)
        return max(1, int(value or 1))

    def _reliability_float(self, sensor: Sensor, override_field: str, config_field: str) -> float:
        value = self._reliability_value(sensor, override_field, config_field, 0.0)
        return max(0.0, float(value or 0.0))

    def _reliability_value(self, sensor: Sensor, override_field: str, config_field: str, default):
        override = getattr(sensor, override_field, None)
        return getattr(self.system_config, config_field, default) if override is None else override
    
    def get_latest_value(self, sensor_id: str) -> Optional[SensorData]:
        """获取传感器最新值"""
        with self.db._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT value, timestamp, quality, raw_value, quality_reason, converted_value, calibrated_value, calibration_version, source_quality FROM sensor_data_history 
                WHERE sensor_id = ? ORDER BY timestamp DESC LIMIT 1
            """, (sensor_id,))
            row = cursor.fetchone()
            if row:
                return SensorData(
                    sensor_id=sensor_id,
                    value=row[0],
                    timestamp=datetime.fromisoformat(row[1]),
                    quality=row[2] or "good",
                    raw_value=row[3],
                    quality_reason=row[4] or "",
                    converted_value=row[5],
                    calibrated_value=row[6],
                    calibration_version=row[7] or "",
                    source_quality=row[8] or "",
                )
        return None
    
    def get_history(self, sensor_id: str, hours: int = 24, limit: int = 1000) -> List[SensorData]:
        """获取历史数据"""
        from datetime import timedelta
        start_time = datetime.now() - timedelta(hours=hours)
        
        with self.db._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT value, timestamp, quality, raw_value, quality_reason, converted_value, calibrated_value, calibration_version, source_quality FROM sensor_data_history 
                WHERE sensor_id = ? AND timestamp >= ?
                ORDER BY timestamp DESC LIMIT ?
            """, (sensor_id, start_time.isoformat(), limit))
            
            return [
                SensorData(
                    sensor_id=sensor_id,
                    value=row[0],
                    timestamp=datetime.fromisoformat(row[1]),
                    quality=row[2] or "good",
                    raw_value=row[3],
                    quality_reason=row[4] or "",
                    converted_value=row[5],
                    calibrated_value=row[6],
                    calibration_version=row[7] or "",
                    source_quality=row[8] or "",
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
                    if key == "calibrated_at":
                        value = datetime.fromisoformat(str(value)) if value else None
                    elif key == "calibration_interval_days":
                        value = max(1, int(value or 365))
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
                confirmation_samples_override=item.get("confirmation_samples_override"),
                recovery_samples_override=item.get("recovery_samples_override"),
                hysteresis_override=item.get("hysteresis_override"),
                max_change_per_minute_override=item.get("max_change_per_minute_override"),
                physical_min_value=item.get("physical_min_value"),
                physical_max_value=item.get("physical_max_value"),
                calibration_scale=item.get("calibration_scale", 1.0),
                calibration_offset=item.get("calibration_offset", 0.0),
                calibration_version=item.get("calibration_version", ""),
                calibrated_at=(datetime.fromisoformat(str(item["calibrated_at"])) if item.get("calibrated_at") else None),
                calibration_interval_days=max(1, int(item.get("calibration_interval_days", 365) or 365)),
                register_mapping_quality=item.get("register_mapping_quality", "not_applicable"),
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
