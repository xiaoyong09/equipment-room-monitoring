"""Alarm models and helper constructors."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional


class AlarmType(str, Enum):
    """Supported alarm types."""

    FIRE = "fire"
    SMOKE = "smoke"
    WATER_LEAK = "water_leak"
    INTRUSION = "intrusion"
    ABNORMAL = "abnormal"

    TEMP_HIGH = "temp_high"
    TEMP_LOW = "temp_low"
    HUMIDITY_HIGH = "humidity_high"
    HUMIDITY_LOW = "humidity_low"
    WATER_LEAK_SENSOR = "water_leak_sensor"
    SMOKE_SENSOR = "smoke_sensor"

    CAMERA_OFFLINE = "camera_offline"
    SENSOR_OFFLINE = "sensor_offline"
    GATEWAY_OFFLINE = "gateway_offline"
    DISK_LOW = "disk_low"
    SERVICE_ANOMALY = "service_anomaly"
    SOUND_ANOMALY = "sound_anomaly"

    OTHER = "other"


class AlarmLevel(str, Enum):
    """Alarm severity level."""

    INFO = "info"
    WARNING = "warning"
    ERROR = "error"
    CRITICAL = "critical"


class AlarmStatus(str, Enum):
    """Alarm workflow state."""

    PENDING = "pending"
    HANDLING = "handling"
    RESOLVED = "resolved"
    CLOSED = "closed"
    IGNORED = "ignored"


@dataclass
class Alarm:
    """Alarm record."""

    id: str
    alarm_type: AlarmType
    level: AlarmLevel
    title: str
    description: str = ""

    source_type: str = ""
    source_id: str = ""
    source_name: str = ""

    location: str = ""
    room: str = ""

    status: AlarmStatus = AlarmStatus.PENDING

    handler: str = ""
    handle_time: Optional[datetime] = None
    handle_note: str = ""

    data: Dict[str, Any] = field(default_factory=dict)
    image_url: str = ""
    video_url: str = ""

    trigger_value: Optional[float] = None
    threshold_value: Optional[float] = None

    occurred_at: datetime = field(default_factory=datetime.now)
    resolved_at: Optional[datetime] = None
    duration_seconds: int = 0

    created_at: datetime = field(default_factory=datetime.now)
    updated_at: datetime = field(default_factory=datetime.now)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "alarm_type": self.alarm_type.value,
            "level": self.level.value,
            "title": self.title,
            "description": self.description,
            "source_type": self.source_type,
            "source_id": self.source_id,
            "source_name": self.source_name,
            "location": self.location,
            "room": self.room,
            "status": self.status.value,
            "handler": self.handler,
            "handle_time": self.handle_time.isoformat() if self.handle_time else None,
            "handle_note": self.handle_note,
            "data": self.data,
            "image_url": self.image_url,
            "video_url": self.video_url,
            "trigger_value": self.trigger_value,
            "threshold_value": self.threshold_value,
            "occurred_at": self.occurred_at.isoformat(),
            "resolved_at": self.resolved_at.isoformat() if self.resolved_at else None,
            "duration_seconds": self.duration_seconds,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Alarm":
        def parse_datetime(value: Optional[str]) -> Optional[datetime]:
            if not value:
                return None
            if isinstance(value, datetime):
                return value
            return datetime.fromisoformat(value)

        return cls(
            id=data["id"],
            alarm_type=AlarmType(data.get("alarm_type", AlarmType.OTHER.value)),
            level=AlarmLevel(data.get("level", AlarmLevel.WARNING.value)),
            title=data["title"],
            description=data.get("description", ""),
            source_type=data.get("source_type", ""),
            source_id=data.get("source_id", ""),
            source_name=data.get("source_name", ""),
            location=data.get("location", ""),
            room=data.get("room", ""),
            status=AlarmStatus(data.get("status", AlarmStatus.PENDING.value)),
            handler=data.get("handler", ""),
            handle_time=parse_datetime(data.get("handle_time")),
            handle_note=data.get("handle_note", ""),
            data=data.get("data", {}),
            image_url=data.get("image_url", ""),
            video_url=data.get("video_url", ""),
            trigger_value=data.get("trigger_value"),
            threshold_value=data.get("threshold_value"),
            occurred_at=parse_datetime(data.get("occurred_at")) or datetime.now(),
            resolved_at=parse_datetime(data.get("resolved_at")),
            duration_seconds=data.get("duration_seconds", 0),
            created_at=parse_datetime(data.get("created_at")) or datetime.now(),
            updated_at=parse_datetime(data.get("updated_at")) or datetime.now(),
        )

    def start_handle(self, handler: str = ""):
        self.status = AlarmStatus.HANDLING
        self.handler = handler
        self.handle_time = datetime.now()
        self.updated_at = datetime.now()

    def resolve(self, note: str = ""):
        self.status = AlarmStatus.RESOLVED
        self.resolved_at = datetime.now()
        if note:
            self.handle_note = note
        self.duration_seconds = int((self.resolved_at - self.occurred_at).total_seconds())
        self.updated_at = datetime.now()

    def close(self):
        self.status = AlarmStatus.CLOSED
        self.updated_at = datetime.now()

    def ignore(self):
        self.status = AlarmStatus.IGNORED
        self.updated_at = datetime.now()

    def get_display_type(self) -> str:
        type_map = {
            AlarmType.FIRE.value: "火情报警",
            AlarmType.SMOKE.value: "烟雾报警",
            AlarmType.WATER_LEAK.value: "漏水报警",
            AlarmType.WATER_LEAK_SENSOR.value: "漏水报警",
            AlarmType.INTRUSION.value: "入侵报警",
            AlarmType.ABNORMAL.value: "环境异常",
            AlarmType.TEMP_HIGH.value: "温度过高",
            AlarmType.TEMP_LOW.value: "温度过低",
            AlarmType.HUMIDITY_HIGH.value: "湿度过高",
            AlarmType.HUMIDITY_LOW.value: "湿度过低",
            AlarmType.SMOKE_SENSOR.value: "烟感报警",
            AlarmType.CAMERA_OFFLINE.value: "摄像头离线",
            AlarmType.SENSOR_OFFLINE.value: "传感器离线",
            AlarmType.GATEWAY_OFFLINE.value: "网关离线",
            AlarmType.DISK_LOW.value: "磁盘空间不足",
            AlarmType.SERVICE_ANOMALY.value: "服务异常",
            AlarmType.SOUND_ANOMALY.value: "声音异常报警",
            AlarmType.OTHER.value: "其他报警",
        }
        return type_map.get(self.alarm_type.value, self.alarm_type.value)

    def get_level_text(self) -> str:
        level_map = {
            AlarmLevel.INFO.value: "提示",
            AlarmLevel.WARNING.value: "警告",
            AlarmLevel.ERROR.value: "错误",
            AlarmLevel.CRITICAL.value: "严重",
        }
        return level_map.get(self.level.value, self.level.value)


def create_ai_alarm(
    camera_id: str,
    camera_name: str,
    alarm_type: AlarmType,
    detections: List[Dict],
    image_url: str = "",
    roi_payload: Optional[Dict[str, Any]] = None,
) -> Alarm:
    """Create an AI alarm from detections and optional ROI payload."""

    level_map = {
        AlarmType.FIRE.value: AlarmLevel.CRITICAL,
        AlarmType.SMOKE.value: AlarmLevel.CRITICAL,
        AlarmType.WATER_LEAK.value: AlarmLevel.ERROR,
        AlarmType.INTRUSION.value: AlarmLevel.WARNING,
        AlarmType.ABNORMAL.value: AlarmLevel.WARNING,
    }

    type_map = {
        AlarmType.FIRE.value: "火情报警",
        AlarmType.SMOKE.value: "烟雾报警",
        AlarmType.WATER_LEAK.value: "漏水报警",
        AlarmType.INTRUSION.value: "入侵报警",
        AlarmType.ABNORMAL.value: "环境异常",
    }

    alarm_type_str = alarm_type.value if isinstance(alarm_type, AlarmType) else str(alarm_type)
    resolved_alarm_type = AlarmType(alarm_type_str) if alarm_type_str in {item.value for item in AlarmType} else AlarmType.OTHER
    type_text = type_map.get(alarm_type_str, alarm_type_str)
    occurred_at = datetime.now()

    data: Dict[str, Any] = {"detections": detections}
    first_confidence = detections[0].get("confidence", "N/A") if detections else "N/A"
    description = f"检测到{type_text}，置信度: {first_confidence}"
    trigger_value = None
    threshold_value = None
    level = level_map.get(alarm_type_str, AlarmLevel.WARNING)

    if roi_payload:
        data["roi"] = roi_payload
        threshold = roi_payload.get("threshold") or {}
        minimum = threshold.get("min")
        maximum = threshold.get("max")
        current_value = roi_payload.get("current_value")
        severity = roi_payload.get("severity", "warning")
        if roi_payload.get("alarm_category") == "recognition_unavailable":
            type_text = "识别不可用提示"
        description = _build_roi_alarm_description(roi_payload)
        trigger_value = current_value
        threshold_value = maximum if maximum is not None else minimum
        severity_level_map = {
            "normal": AlarmLevel.INFO,
            "info": AlarmLevel.INFO,
            "warning": AlarmLevel.WARNING,
            "error": AlarmLevel.ERROR,
            "critical": AlarmLevel.CRITICAL,
        }
        level = severity_level_map.get(str(severity), level)

    roi_id = ""
    if roi_payload and roi_payload.get("roi_id"):
        roi_id = str(roi_payload["roi_id"]).strip()
    if not roi_id and detections:
        roi_id = str(detections[0].get("roi_id", "")).strip()

    alarm_id = f"ai_{camera_id}"
    if roi_id:
        alarm_id += f"_{roi_id}"
    if roi_payload and roi_payload.get("alarm_category") == "recognition_unavailable":
        alarm_id += "_recognition_unavailable"
    alarm_id += f"_{int(occurred_at.timestamp() * 1000)}"

    return Alarm(
        id=alarm_id,
        alarm_type=resolved_alarm_type,
        level=level,
        title=f"{camera_name} - {type_text}",
        description=description,
        source_type="camera",
        source_id=camera_id,
        source_name=camera_name,
        data=data,
        image_url=image_url,
        trigger_value=trigger_value,
        threshold_value=threshold_value,
        occurred_at=occurred_at,
    )


def _build_roi_alarm_description(roi_payload: Dict[str, Any]) -> str:
    cabinet_name = str(roi_payload.get("cabinet_name") or "").strip()
    scene_name = str(roi_payload.get("scene_name") or "").strip()
    camera_name = str(roi_payload.get("camera_name") or "").strip()
    roi_name = str(roi_payload.get("roi_name") or roi_payload.get("roi_id") or "ROI").strip()
    roi_type = str(roi_payload.get("roi_type") or "").strip()
    quality_status = str(roi_payload.get("quality_status") or "").strip()
    context_name = cabinet_name or scene_name or camera_name
    subject = " ".join(part for part in (context_name, roi_name) if part).strip() or roi_name

    if roi_payload.get("alarm_category") == "recognition_unavailable":
        reason = str(roi_payload.get("rule_message") or roi_payload.get("diagnostic_message") or "请检查画面、机位或标定配置").strip()
        return f"{subject} 识别不可用，需人工检查：{reason}"

    if quality_status and quality_status != "normal":
        return f"{subject} 图像质量异常：{quality_status}"

    current_text = str(
        roi_payload.get("display_value")
        or roi_payload.get("state_label")
        or roi_payload.get("state")
        or roi_payload.get("current_value")
        or "-"
    ).strip()
    expected_text = str(roi_payload.get("normal_state_label") or roi_payload.get("normal_state") or "").strip()
    threshold = roi_payload.get("threshold") or {}
    minimum = threshold.get("min")
    maximum = threshold.get("max")

    if roi_type == "meter":
        if minimum is not None or maximum is not None:
            return f"{subject} 当前值 {current_text}，超出阈值范围 [{minimum}, {maximum}]"
        return f"{subject} 当前值 {current_text}"

    if roi_type in {"indicator", "switch", "water_leak"}:
        if expected_text and current_text and current_text != expected_text:
            return f"{subject} 状态为{current_text}，偏离正常状态{expected_text}"
        return f"{subject} 状态为{current_text}"

    if minimum is not None or maximum is not None:
        return f"{subject} 当前值 {current_text}，超出阈值范围 [{minimum}, {maximum}]"
    return f"{subject} 当前状态 {current_text}"


def create_sensor_alarm(sensor, sensor_data, threshold_event: Dict[str, Any]) -> Alarm:
    """Create a sensor alarm from a threshold event."""

    type_map = {
        "temperature": "温度报警",
        "humidity": "湿度报警",
        "water_leak": "漏水报警",
        "smoke": "烟感报警",
    }

    level_map = {
        "warning": AlarmLevel.WARNING,
        "critical": AlarmLevel.CRITICAL,
        "info": AlarmLevel.INFO,
        "error": AlarmLevel.ERROR,
    }

    sensor_type = sensor.sensor_type.value if hasattr(sensor.sensor_type, "value") else str(sensor.sensor_type)
    type_text = type_map.get(sensor_type, "传感器报警")
    severity = threshold_event.get("severity", "warning")
    direction = threshold_event.get("direction", "high")
    threshold_value = threshold_event.get("threshold_value")

    alarm_type_map = {
        "temperature": {
            "high": AlarmType.TEMP_HIGH,
            "low": AlarmType.TEMP_LOW,
        },
        "humidity": {
            "high": AlarmType.HUMIDITY_HIGH,
            "low": AlarmType.HUMIDITY_LOW,
        },
        "water_leak": {
            "high": AlarmType.WATER_LEAK_SENSOR,
            "low": AlarmType.WATER_LEAK_SENSOR,
        },
        "smoke": {
            "high": AlarmType.SMOKE_SENSOR,
            "low": AlarmType.SMOKE_SENSOR,
        },
    }
    alarm_type = alarm_type_map.get(sensor_type, {}).get(direction, AlarmType.OTHER)

    return Alarm(
        id=f"sensor_{sensor.id}_{int(datetime.now().timestamp() * 1000)}",
        alarm_type=alarm_type,
        level=level_map.get(severity, AlarmLevel.WARNING),
        title=f"{sensor.name} - {type_text}",
        description=f"传感器 {sensor.name} 当前值 {sensor_data.value}{sensor.unit}",
        source_type="sensor",
        source_id=sensor.id,
        source_name=sensor.name,
        location=sensor.location,
        room=sensor.room,
        data={
            "severity": severity,
            "direction": direction,
            "sensor_type": sensor_type,
            "sample_quality": getattr(sensor_data, "quality", "good"),
            "raw_value": getattr(sensor_data, "raw_value", None),
            "quality_reason": getattr(sensor_data, "quality_reason", ""),
        },
        trigger_value=sensor_data.value,
        threshold_value=threshold_value,
    )


def create_sound_anomaly_alarm(
    audio_source,
    *,
    anomaly_score: float,
    warning_threshold: Optional[float] = None,
    critical_threshold: Optional[float] = None,
    severity: str = "warning",
    features: Optional[Dict[str, Any]] = None,
    occurred_at: Optional[datetime] = None,
) -> Alarm:
    level_map = {
        "normal": AlarmLevel.INFO,
        "info": AlarmLevel.INFO,
        "warning": AlarmLevel.WARNING,
        "error": AlarmLevel.ERROR,
        "critical": AlarmLevel.CRITICAL,
    }
    event_time = occurred_at or datetime.now()
    source_name = str(getattr(audio_source, "name", "") or getattr(audio_source, "id", "") or "audio")
    threshold_value = critical_threshold if severity == "critical" and critical_threshold is not None else warning_threshold
    return Alarm(
        id=f"audio_{getattr(audio_source, 'id', 'unknown')}_{int(event_time.timestamp() * 1000)}",
        alarm_type=AlarmType.SOUND_ANOMALY,
        level=level_map.get(str(severity or "warning"), AlarmLevel.WARNING),
        title=f"{source_name} - 声音异常报警",
        description=f"{source_name} 异常分数 {float(anomaly_score):.2f} 超过声纹基线阈值",
        source_type="audio",
        source_id=str(getattr(audio_source, "id", "")),
        source_name=source_name,
        location=str(getattr(audio_source, "location", "") or ""),
        room=str(getattr(audio_source, "room", "") or ""),
        data={
            "audio_source_id": str(getattr(audio_source, "id", "")),
            "audio_source_name": source_name,
            "anomaly_score": float(anomaly_score),
            "warning_threshold": warning_threshold,
            "critical_threshold": critical_threshold,
            "severity": severity,
            "linked_camera_id": str(getattr(audio_source, "linked_camera_id", "") or ""),
            "features": dict(features or {}),
        },
        trigger_value=float(anomaly_score),
        threshold_value=threshold_value,
        occurred_at=event_time,
    )


def create_system_alarm(
    alarm_type: AlarmType,
    title: str,
    description: str,
    *,
    source_id: str,
    source_name: str,
    room: str = "",
    location: str = "",
    level: AlarmLevel = AlarmLevel.ERROR,
    data: Optional[Dict[str, Any]] = None,
) -> Alarm:
    occurred_at = datetime.now()
    return Alarm(
        id=f"system_{source_id}_{alarm_type.value}_{int(occurred_at.timestamp() * 1000)}",
        alarm_type=alarm_type,
        level=level,
        title=title,
        description=description,
        source_type="system",
        source_id=source_id,
        source_name=source_name,
        room=room,
        location=location,
        data=data or {},
        occurred_at=occurred_at,
    )
