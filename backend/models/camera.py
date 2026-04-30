"""Camera domain models."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional


DEFAULT_CAMERA_DETECT_TYPES = ["fire", "smoke", "water_leak", "intrusion"]
DEFAULT_ROOM_TYPE = "custom"
DEFAULT_RISK_PROFILE = "custom"

ROOM_TYPE_ALIASES = {
    "power_distribution": "power_distribution",
    "distribution_room": "power_distribution",
    "generator": "generator",
    "generator_room": "generator",
    "elevator": "elevator",
    "elevator_room": "elevator",
    "water_pump": "water_pump",
    "pump_room": "water_pump",
    "fire_pump": "fire_pump",
    "fire_pump_room": "fire_pump",
    "air_conditioning": "air_conditioning",
    "air_conditioning_room": "air_conditioning",
    "control_room": "control_room",
    "custom": DEFAULT_ROOM_TYPE,
}

RISK_PROFILE_ALIASES = {
    "fire_smoke_intrusion": "fire_smoke_intrusion",
    "water_intrusion": "water_intrusion",
    "mixed_risk": "mixed_risk",
    "custom": DEFAULT_RISK_PROFILE,
}

RISK_PROFILE_DETECT_TYPES = {
    "fire_smoke_intrusion": ["fire", "smoke", "intrusion"],
    "water_intrusion": ["water_leak", "intrusion"],
    "mixed_risk": ["fire", "smoke", "water_leak", "intrusion"],
}

ROOM_TYPE_DEFAULT_RISK_PROFILE = {
    "power_distribution": "fire_smoke_intrusion",
    "generator": "fire_smoke_intrusion",
    "elevator": "fire_smoke_intrusion",
    "water_pump": "water_intrusion",
    "fire_pump": "water_intrusion",
    "air_conditioning": "mixed_risk",
    "control_room": "fire_smoke_intrusion",
}

VISUAL_LABEL_ALIASES = {
    "fire": "fire",
    "smoke": "smoke",
    "water": "water_leak",
    "water_leak": "water_leak",
    "person": "intrusion",
    "intrusion": "intrusion",
}


def normalize_room_type(raw_room_type: str) -> str:
    room_type = str(raw_room_type or "").strip().lower()
    if not room_type:
        return DEFAULT_ROOM_TYPE
    return ROOM_TYPE_ALIASES.get(room_type, DEFAULT_ROOM_TYPE)


def normalize_risk_profile(raw_profile: str) -> str:
    risk_profile = str(raw_profile or "").strip().lower()
    if not risk_profile:
        return DEFAULT_RISK_PROFILE
    return RISK_PROFILE_ALIASES.get(risk_profile, DEFAULT_RISK_PROFILE)


def normalize_visual_label(raw_label: str) -> Optional[str]:
    label = str(raw_label or "").strip().lower()
    if not label:
        return None
    return VISUAL_LABEL_ALIASES.get(label)


def _canonicalize_detect_types(values: Optional[List[str]]) -> List[str]:
    normalized: List[str] = []
    for value in values or []:
        canonical = normalize_visual_label(value)
        if canonical and canonical not in normalized:
            normalized.append(canonical)
    return normalized


def recommended_detect_types_for_profile(risk_profile: str) -> List[str]:
    normalized_profile = normalize_risk_profile(risk_profile)
    return list(RISK_PROFILE_DETECT_TYPES.get(normalized_profile, []))


def default_risk_profile_for_room_type(room_type: str) -> str:
    normalized_room_type = normalize_room_type(room_type)
    return ROOM_TYPE_DEFAULT_RISK_PROFILE.get(normalized_room_type, DEFAULT_RISK_PROFILE)


def normalize_detect_types(values: Optional[List[str]]) -> List[str]:
    normalized = _canonicalize_detect_types(values)
    return normalized or list(DEFAULT_CAMERA_DETECT_TYPES)


def merge_camera_config_patch(current_config: "CameraConfig", patch: Dict[str, Any]) -> "CameraConfig":
    merged = dict(current_config.__dict__)
    merged.update(dict(patch or {}))
    if "detect_types" not in (patch or {}) and any(key in (patch or {}) for key in ("room_type", "risk_profile")):
        merged["detect_types"] = []
    return CameraConfig(**merged)


class CameraType(str, Enum):
    """Supported camera vendors."""

    HIKVISION = "hikvision"
    EZVIZ = "ezviz"
    DAHUA = "dahua"
    UNIVIEW = "uniview"
    OTHER = "other"


class CameraStatus(str, Enum):
    """Camera runtime status."""

    ONLINE = "online"
    OFFLINE = "offline"
    ANALYZING = "analyzing"
    ERROR = "error"


@dataclass
class CameraROI:
    """A generic ROI region."""

    id: str
    name: str
    type: str
    x: int
    y: int
    width: int
    height: int
    enabled: bool = True
    config: Dict[str, Any] = field(default_factory=dict)


@dataclass
class CameraIndicator:
    """Indicator ROI configuration."""

    id: str
    name: str
    x: int
    y: int
    width: int
    height: int
    enabled: bool = True
    hsv_lower: List[int] = field(default_factory=lambda: [0, 0, 0])
    hsv_upper: List[int] = field(default_factory=lambda: [179, 255, 255])
    brightness_min: float = 0.0
    blink_enabled: bool = False
    blink_min_hz: float = 0.0
    blink_max_hz: float = 0.0
    threshold_min: Optional[float] = None
    threshold_max: Optional[float] = None
    on_meaning: str = ""
    off_meaning: str = ""
    blink_meaning: str = ""
    normal_state: str = ""
    alarm_severity: str = ""


@dataclass
class CameraMeter:
    """Meter ROI configuration."""

    id: str
    name: str
    x: int
    y: int
    width: int
    height: int
    meter_type: str
    enabled: bool = True
    scale_min: float = 0.0
    scale_max: float = 100.0
    threshold_min: Optional[float] = None
    threshold_max: Optional[float] = None
    unit: str = ""
    center_x: Optional[float] = None
    center_y: Optional[float] = None
    angle_min: Optional[float] = None
    angle_max: Optional[float] = None
    normal_min: Optional[float] = None
    normal_max: Optional[float] = None
    warning_min: Optional[float] = None
    warning_max: Optional[float] = None
    needle_hsv_lower: List[int] = field(default_factory=list)
    needle_hsv_upper: List[int] = field(default_factory=list)
    display_precision: int = 0


@dataclass
class CameraSwitch:
    """Switch ROI configuration."""

    id: str
    name: str
    x: int
    y: int
    width: int
    height: int
    enabled: bool = True
    switch_type: str = "selector"
    detect_mode: str = "angle"
    center_x: Optional[float] = None
    center_y: Optional[float] = None
    angle_min: Optional[float] = None
    angle_max: Optional[float] = None
    states: List[Dict[str, Any]] = field(default_factory=list)
    normal_state: str = ""
    alarm_severity: str = ""
    label_hint: str = ""


@dataclass
class CameraConfig:
    """Camera analysis configuration."""

    analyze_interval: float = 5.0
    fast_interval: float = 1.0
    confidence_threshold: float = 0.6
    motion_threshold: float = 0.1
    use_sub_stream: bool = True
    use_roi: bool = True
    detect_types: List[str] = field(default_factory=list)
    room_type: str = DEFAULT_ROOM_TYPE
    risk_profile: str = ""
    scene_name: str = ""
    cabinet_name: str = ""
    primary_task: str = ""
    scene_notes: str = ""

    critical_mode: bool = False
    target_alarm_latency_seconds: float = 3.0
    fire_confirmation_frames: int = 2
    smoke_confirmation_frames: int = 2
    water_confirmation_frames: int = 2
    intrusion_confirmation_frames: int = 2
    indicator_confirmation_frames: int = 3
    meter_confirmation_frames: int = 3
    recovery_confirmation_frames: int = 2
    enable_roi_diagnostics: bool = False
    fire_min_area_ratio: float = 0.0
    smoke_min_area_ratio: float = 0.0
    roi_dark_threshold: float = 10.0
    roi_bright_threshold: float = 245.0
    roi_blur_threshold: float = 0.0

    def __post_init__(self):
        requested_detect_types = _canonicalize_detect_types(self.detect_types)
        profile_supplied = bool(str(self.risk_profile or "").strip())

        self.room_type = normalize_room_type(self.room_type)
        self.risk_profile = normalize_risk_profile(self.risk_profile)

        if not profile_supplied and self.room_type != DEFAULT_ROOM_TYPE:
            self.risk_profile = default_risk_profile_for_room_type(self.room_type)

        if requested_detect_types:
            self.detect_types = requested_detect_types
        else:
            self.detect_types = (
                recommended_detect_types_for_profile(self.risk_profile)
                or list(DEFAULT_CAMERA_DETECT_TYPES)
            )


@dataclass
class Camera:
    """Camera entity."""

    id: str
    name: str
    ip: str
    port: int = 554
    camera_type: CameraType = CameraType.HIKVISION
    username: str = "admin"
    password: str = ""

    rtsp_url: str = ""
    rtsp_main: str = ""
    rtsp_sub: str = ""

    location: str = ""
    room: str = ""
    floor: str = ""

    status: CameraStatus = CameraStatus.OFFLINE
    is_enabled: bool = True
    last_seen: Optional[datetime] = None

    config: CameraConfig = field(default_factory=CameraConfig)
    rois: List[CameraROI] = field(default_factory=list)
    indicators: List[CameraIndicator] = field(default_factory=list)
    meters: List[CameraMeter] = field(default_factory=list)
    switches: List[CameraSwitch] = field(default_factory=list)

    manufacturer: str = ""
    model: str = ""
    firmware: str = ""
    created_at: datetime = field(default_factory=datetime.now)
    updated_at: datetime = field(default_factory=datetime.now)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "ip": self.ip,
            "port": self.port,
            "camera_type": self.camera_type.value,
            "username": self.username,
            "rtsp_url": self.rtsp_url,
            "rtsp_main": self.rtsp_main,
            "rtsp_sub": self.rtsp_sub,
            "location": self.location,
            "room": self.room,
            "floor": self.floor,
            "status": self.status.value,
            "is_enabled": self.is_enabled,
            "last_seen": self.last_seen.isoformat() if self.last_seen else None,
            "config": {
                "analyze_interval": self.config.analyze_interval,
                "fast_interval": self.config.fast_interval,
                "confidence_threshold": self.config.confidence_threshold,
                "motion_threshold": self.config.motion_threshold,
                "use_sub_stream": self.config.use_sub_stream,
                "use_roi": self.config.use_roi,
                "detect_types": normalize_detect_types(self.config.detect_types),
                "room_type": self.config.room_type,
                "risk_profile": self.config.risk_profile,
                "scene_name": self.config.scene_name,
                "cabinet_name": self.config.cabinet_name,
                "primary_task": self.config.primary_task,
                "scene_notes": self.config.scene_notes,
                "critical_mode": self.config.critical_mode,
                "target_alarm_latency_seconds": self.config.target_alarm_latency_seconds,
                "fire_confirmation_frames": self.config.fire_confirmation_frames,
                "smoke_confirmation_frames": self.config.smoke_confirmation_frames,
                "water_confirmation_frames": self.config.water_confirmation_frames,
                "intrusion_confirmation_frames": self.config.intrusion_confirmation_frames,
                "indicator_confirmation_frames": self.config.indicator_confirmation_frames,
                "meter_confirmation_frames": self.config.meter_confirmation_frames,
                "recovery_confirmation_frames": self.config.recovery_confirmation_frames,
                "enable_roi_diagnostics": self.config.enable_roi_diagnostics,
                "fire_min_area_ratio": self.config.fire_min_area_ratio,
                "smoke_min_area_ratio": self.config.smoke_min_area_ratio,
                "roi_dark_threshold": self.config.roi_dark_threshold,
                "roi_bright_threshold": self.config.roi_bright_threshold,
                "roi_blur_threshold": self.config.roi_blur_threshold,
            },
            "rois": [
                {
                    "id": item.id,
                    "name": item.name,
                    "type": item.type,
                    "x": item.x,
                    "y": item.y,
                    "width": item.width,
                    "height": item.height,
                    "enabled": item.enabled,
                    "config": dict(item.config or {}),
                }
                for item in self.rois
            ],
            "indicators": [
                {
                    "id": item.id,
                    "name": item.name,
                    "x": item.x,
                    "y": item.y,
                    "width": item.width,
                    "height": item.height,
                    "enabled": item.enabled,
                    "hsv_lower": list(item.hsv_lower),
                    "hsv_upper": list(item.hsv_upper),
                    "brightness_min": item.brightness_min,
                    "blink_enabled": item.blink_enabled,
                    "blink_min_hz": item.blink_min_hz,
                    "blink_max_hz": item.blink_max_hz,
                    "threshold_min": item.threshold_min,
                    "threshold_max": item.threshold_max,
                    "on_meaning": item.on_meaning,
                    "off_meaning": item.off_meaning,
                    "blink_meaning": item.blink_meaning,
                    "normal_state": item.normal_state,
                    "alarm_severity": item.alarm_severity,
                }
                for item in self.indicators
            ],
            "meters": [
                {
                    "id": item.id,
                    "name": item.name,
                    "x": item.x,
                    "y": item.y,
                    "width": item.width,
                    "height": item.height,
                    "meter_type": item.meter_type,
                    "enabled": item.enabled,
                    "scale_min": item.scale_min,
                    "scale_max": item.scale_max,
                    "threshold_min": item.threshold_min,
                    "threshold_max": item.threshold_max,
                    "unit": item.unit,
                    "center_x": item.center_x,
                    "center_y": item.center_y,
                    "angle_min": item.angle_min,
                    "angle_max": item.angle_max,
                    "normal_min": item.normal_min,
                    "normal_max": item.normal_max,
                    "warning_min": item.warning_min,
                    "warning_max": item.warning_max,
                    "needle_hsv_lower": list(item.needle_hsv_lower),
                    "needle_hsv_upper": list(item.needle_hsv_upper),
                    "display_precision": item.display_precision,
                }
                for item in self.meters
            ],
            "switches": [
                {
                    "id": item.id,
                    "name": item.name,
                    "x": item.x,
                    "y": item.y,
                    "width": item.width,
                    "height": item.height,
                    "enabled": item.enabled,
                    "switch_type": item.switch_type,
                    "detect_mode": item.detect_mode,
                    "center_x": item.center_x,
                    "center_y": item.center_y,
                    "angle_min": item.angle_min,
                    "angle_max": item.angle_max,
                    "states": list(item.states),
                    "normal_state": item.normal_state,
                    "alarm_severity": item.alarm_severity,
                    "label_hint": item.label_hint,
                }
                for item in self.switches
            ],
            "manufacturer": self.manufacturer,
            "model": self.model,
            "firmware": self.firmware,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Camera":
        config_data = data.get("config") or {}
        config = CameraConfig(
            analyze_interval=config_data.get("analyze_interval", 5.0),
            fast_interval=config_data.get("fast_interval", 1.0),
            confidence_threshold=config_data.get("confidence_threshold", 0.6),
            motion_threshold=config_data.get("motion_threshold", 0.1),
            use_sub_stream=config_data.get("use_sub_stream", True),
            use_roi=config_data.get("use_roi", True),
            detect_types=config_data.get("detect_types", []),
            room_type=str(config_data.get("room_type", DEFAULT_ROOM_TYPE)),
            risk_profile=str(config_data.get("risk_profile", "")),
            scene_name=str(config_data.get("scene_name", "")),
            cabinet_name=str(config_data.get("cabinet_name", "")),
            primary_task=str(config_data.get("primary_task", "")),
            scene_notes=str(config_data.get("scene_notes", "")),
            critical_mode=bool(config_data.get("critical_mode", False)),
            target_alarm_latency_seconds=float(config_data.get("target_alarm_latency_seconds", 3.0)),
            fire_confirmation_frames=int(config_data.get("fire_confirmation_frames", 2)),
            smoke_confirmation_frames=int(config_data.get("smoke_confirmation_frames", 2)),
            water_confirmation_frames=int(config_data.get("water_confirmation_frames", 2)),
            intrusion_confirmation_frames=int(config_data.get("intrusion_confirmation_frames", 2)),
            indicator_confirmation_frames=int(config_data.get("indicator_confirmation_frames", 3)),
            meter_confirmation_frames=int(config_data.get("meter_confirmation_frames", 3)),
            recovery_confirmation_frames=int(config_data.get("recovery_confirmation_frames", 2)),
            enable_roi_diagnostics=bool(config_data.get("enable_roi_diagnostics", False)),
            fire_min_area_ratio=float(config_data.get("fire_min_area_ratio", 0.0)),
            smoke_min_area_ratio=float(config_data.get("smoke_min_area_ratio", 0.0)),
            roi_dark_threshold=float(config_data.get("roi_dark_threshold", 10.0)),
            roi_bright_threshold=float(config_data.get("roi_bright_threshold", 245.0)),
            roi_blur_threshold=float(config_data.get("roi_blur_threshold", 0.0)),
        )

        rois = [CameraROI(**item) for item in data.get("rois", [])]
        indicators = [CameraIndicator(**item) for item in data.get("indicators", [])]
        meters = [CameraMeter(**item) for item in data.get("meters", [])]
        switches = [CameraSwitch(**item) for item in data.get("switches", [])]

        last_seen = data.get("last_seen")
        created_at = data.get("created_at")
        updated_at = data.get("updated_at")

        return cls(
            id=data["id"],
            name=data["name"],
            ip=data.get("ip", ""),
            port=data.get("port", 554),
            camera_type=CameraType(data.get("camera_type", CameraType.HIKVISION.value)),
            username=data.get("username", "admin"),
            password=data.get("password", ""),
            rtsp_url=data.get("rtsp_url", ""),
            rtsp_main=data.get("rtsp_main", ""),
            rtsp_sub=data.get("rtsp_sub", ""),
            location=data.get("location", ""),
            room=data.get("room", ""),
            floor=data.get("floor", ""),
            status=CameraStatus(data.get("status", CameraStatus.OFFLINE.value)),
            is_enabled=bool(data.get("is_enabled", True)),
            last_seen=datetime.fromisoformat(last_seen) if last_seen else None,
            config=config,
            rois=rois,
            indicators=indicators,
            meters=meters,
            switches=switches,
            manufacturer=data.get("manufacturer", ""),
            model=data.get("model", ""),
            firmware=data.get("firmware", ""),
            created_at=datetime.fromisoformat(created_at) if created_at else datetime.now(),
            updated_at=datetime.fromisoformat(updated_at) if updated_at else datetime.now(),
        )

    def update_status(self, status: CameraStatus):
        self.status = status
        self.last_seen = datetime.now()
        self.updated_at = datetime.now()

    def get_stream_url(self, use_sub: bool = True) -> str:
        if use_sub and self.rtsp_sub:
            return self.rtsp_sub
        if self.rtsp_main:
            return self.rtsp_main
        return self.rtsp_url

    def add_roi(self, roi: CameraROI):
        self.rois = [item for item in self.rois if item.id != roi.id]
        self.rois.append(roi)
        self.updated_at = datetime.now()

    def remove_roi(self, roi_id: str):
        self.rois = [item for item in self.rois if item.id != roi_id]
        self.updated_at = datetime.now()
