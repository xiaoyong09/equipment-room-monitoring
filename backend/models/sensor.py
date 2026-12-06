"""
传感器模型
"""

from enum import Enum
from datetime import datetime
from dataclasses import dataclass, field
from typing import Optional, Dict, Any, List


class SensorType(str, Enum):
    """传感器类型"""
    TEMPERATURE = "temperature"       # 温度
    HUMIDITY = "humidity"           # 湿度
    WATER_LEAK = "water_leak"       # 水浸
    SMOKE = "smoke"                 # 烟感
    DOOR = "door"                   # 门磁
    INFRARED = "infrared"           # 红外
    VIBRATION = "vibration"         # 振动
    POWER = "power"                # 电力
    UPS = "ups"                    # UPS
    AC = "ac"                      # 空调
    OTHER = "other"


class SensorStatus(str, Enum):
    """传感器状态"""
    ONLINE = "online"
    OFFLINE = "offline"
    LOW_BATTERY = "low_battery"
    ERROR = "error"


@dataclass
class Sensor:
    """传感器实体"""
    id: str
    name: str
    sensor_type: SensorType
    device_serial: str  # 设备序列号
    
    # 位置
    location: str = ""
    room: str = ""
    
    # 配置
    unit: str = ""  # 单位
    min_value: float = 0
    max_value: float = 100
    
    # 告警阈值
    warning_low: Optional[float] = None
    warning_high: Optional[float] = None
    critical_low: Optional[float] = None
    critical_high: Optional[float] = None

    # Optional per-sensor reliability overrides. None inherits the system policy.
    confirmation_samples_override: Optional[int] = None
    recovery_samples_override: Optional[int] = None
    hysteresis_override: Optional[float] = None
    max_change_per_minute_override: Optional[float] = None
    physical_min_value: Optional[float] = None
    physical_max_value: Optional[float] = None
    calibration_scale: float = 1.0
    calibration_offset: float = 0.0
    calibration_version: str = ""
    calibrated_at: Optional[datetime] = None
    calibration_interval_days: int = 365
    register_mapping_quality: str = "not_applicable"
    
    # 状态
    status: SensorStatus = SensorStatus.OFFLINE
    current_value: Optional[float] = None
    last_value_time: Optional[datetime] = None
    
    # 元数据
    gateway_id: str = ""  # 所属网关
    battery_level: int = 100  # 电量百分比
    created_at: datetime = field(default_factory=datetime.now)
    updated_at: datetime = field(default_factory=datetime.now)
    
    def to_dict(self) -> dict:
        return {
            'id': self.id,
            'name': self.name,
            'sensor_type': self.sensor_type.value,
            'device_serial': self.device_serial,
            'location': self.location,
            'room': self.room,
            'unit': self.unit,
            'min_value': self.min_value,
            'max_value': self.max_value,
            'warning_low': self.warning_low,
            'warning_high': self.warning_high,
            'critical_low': self.critical_low,
            'critical_high': self.critical_high,
            'confirmation_samples_override': self.confirmation_samples_override,
            'recovery_samples_override': self.recovery_samples_override,
            'hysteresis_override': self.hysteresis_override,
            'max_change_per_minute_override': self.max_change_per_minute_override,
            'physical_min_value': self.physical_min_value,
            'physical_max_value': self.physical_max_value,
            'calibration_scale': self.calibration_scale,
            'calibration_offset': self.calibration_offset,
            'calibration_version': self.calibration_version,
            'calibrated_at': self.calibrated_at.isoformat() if self.calibrated_at else None,
            'calibration_interval_days': self.calibration_interval_days,
            'register_mapping_quality': self.register_mapping_quality,
            'status': self.status.value,
            'current_value': self.current_value,
            'last_value_time': self.last_value_time.isoformat() if self.last_value_time else None,
            'gateway_id': self.gateway_id,
            'battery_level': self.battery_level,
            'created_at': self.created_at.isoformat(),
            'updated_at': self.updated_at.isoformat()
        }
    
    @classmethod
    def from_dict(cls, data: dict) -> 'Sensor':
        return cls(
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
            battery_level=data.get('battery_level', 100),
        )
    
    def check_threshold(self, value: float) -> Optional[str]:
        """
        检查阈值
        
        Returns:
            None - 正常
            'warning' - 警告
            'critical' - 严重
        """
        trigger = self.get_threshold_trigger(value)
        if trigger:
            return trigger['severity']
        return None

    def get_threshold_trigger(self, value: float) -> Optional[Dict[str, Any]]:
        """返回触发阈值的详细信息"""
        # 严重阈值检查
        if self.critical_low is not None and value < self.critical_low:
            return {
                'severity': 'critical',
                'direction': 'low',
                'threshold_value': self.critical_low,
            }
        if self.critical_high is not None and value > self.critical_high:
            return {
                'severity': 'critical',
                'direction': 'high',
                'threshold_value': self.critical_high,
            }
        
        # 警告阈值检查
        if self.warning_low is not None and value < self.warning_low:
            return {
                'severity': 'warning',
                'direction': 'low',
                'threshold_value': self.warning_low,
            }
        if self.warning_high is not None and value > self.warning_high:
            return {
                'severity': 'warning',
                'direction': 'high',
                'threshold_value': self.warning_high,
            }
        
        return None
    
    def update_value(self, value: float, timestamp: Optional[datetime] = None):
        """更新传感器值"""
        self.current_value = value
        self.last_value_time = timestamp or datetime.now()
        self.updated_at = datetime.now()
        self.status = SensorStatus.ONLINE


@dataclass
class SensorData:
    """传感器数据记录"""
    sensor_id: str
    value: float
    timestamp: datetime = field(default_factory=datetime.now)
    quality: str = "good"  # good, uncertain, bad, stale, clock_skew, out_of_order
    # The accepted value remains `value`; these fields preserve ingest provenance.
    raw_value: Optional[float] = None
    converted_value: Optional[float] = None
    calibrated_value: Optional[float] = None
    calibration_version: str = ""
    source_quality: str = ""
    quality_reason: str = ""
    
    # 关联信息
    camera_id: Optional[str] = None  # 关联摄像头（用于联动抓拍）
    
    def to_dict(self) -> dict:
        return {
            'sensor_id': self.sensor_id,
            'value': self.value,
            'timestamp': self.timestamp.isoformat(),
            'quality': self.quality,
            'raw_value': self.raw_value,
            'converted_value': self.converted_value,
            'calibrated_value': self.calibrated_value,
            'calibration_version': self.calibration_version,
            'source_quality': self.source_quality,
            'quality_reason': self.quality_reason,
            'camera_id': self.camera_id
        }


@dataclass
class SensorGateway:
    """传感器网关"""
    id: str
    name: str
    device_type: str  # lora, nb-iot
    protocol_type: str = "http-json"
    protocol_config: Dict[str, Any] = field(default_factory=dict)
    ip: str = ""
    mac: str = ""
    status: str = "offline"
    room: str = ""
    last_seen: Optional[datetime] = None
    last_poll_at: Optional[datetime] = None
    last_poll_status: str = ""
    last_poll_message: str = ""
    consecutive_poll_failures: int = 0
    last_connection_test_at: Optional[datetime] = None
    last_connection_test_status: str = ""
    last_connection_test_message: str = ""
    created_at: datetime = field(default_factory=datetime.now)
    
    def to_dict(self) -> dict:
        return {
            'id': self.id,
            'name': self.name,
            'device_type': self.device_type,
            'protocol_type': self.protocol_type,
            'protocol_config': self.protocol_config,
            'ip': self.ip,
            'mac': self.mac,
            'status': self.status,
            'room': self.room,
            'last_seen': self.last_seen.isoformat() if self.last_seen else None,
            'last_poll_at': self.last_poll_at.isoformat() if self.last_poll_at else None,
            'last_poll_status': self.last_poll_status,
            'last_poll_message': self.last_poll_message,
            'consecutive_poll_failures': self.consecutive_poll_failures,
            'last_connection_test_at': self.last_connection_test_at.isoformat() if self.last_connection_test_at else None,
            'last_connection_test_status': self.last_connection_test_status,
            'last_connection_test_message': self.last_connection_test_message,
            'created_at': self.created_at.isoformat()
        }
