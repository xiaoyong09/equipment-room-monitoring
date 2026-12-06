"""Audio source models for equipment-room sound anomaly monitoring."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Dict, Optional


class AudioSourceStatus(str, Enum):
    OFFLINE = "offline"
    ONLINE = "online"
    ERROR = "error"
    DISABLED = "disabled"
    BASELINING = "baselining"


def _parse_datetime(value: Any) -> Optional[datetime]:
    if not value:
        return None
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(str(value))


def _coerce_status(value: Any) -> AudioSourceStatus:
    raw_value = str(getattr(value, "value", value) or AudioSourceStatus.OFFLINE.value)
    try:
        return AudioSourceStatus(raw_value)
    except ValueError:
        return AudioSourceStatus.OFFLINE


@dataclass
class AudioSource:
    id: str
    name: str
    source_kind: str = "rtsp"
    stream_url: str = ""
    room: str = ""
    location: str = ""
    linked_camera_id: str = ""
    is_enabled: bool = True
    status: AudioSourceStatus = AudioSourceStatus.OFFLINE
    sample_rate: int = 16000
    channel_count: int = 1
    baseline_status: str = "none"
    baseline_profile: Dict[str, Any] = field(default_factory=dict)
    warning_threshold: Optional[float] = None
    critical_threshold: Optional[float] = None
    consecutive_seconds: float = 3.0
    smoothing_seconds: float = 3.0
    maintenance_suppressed_until: Optional[datetime] = None
    current_score: Optional[float] = None
    last_score_at: Optional[datetime] = None
    last_error: str = ""
    notes: str = ""
    created_at: datetime = field(default_factory=datetime.now)
    updated_at: datetime = field(default_factory=datetime.now)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "source_kind": self.source_kind,
            "stream_url": self.stream_url,
            "room": self.room,
            "location": self.location,
            "linked_camera_id": self.linked_camera_id,
            "is_enabled": self.is_enabled,
            "status": self.status.value,
            "sample_rate": self.sample_rate,
            "channel_count": self.channel_count,
            "baseline_status": self.baseline_status,
            "baseline_profile": dict(self.baseline_profile or {}),
            "warning_threshold": self.warning_threshold,
            "critical_threshold": self.critical_threshold,
            "consecutive_seconds": self.consecutive_seconds,
            "smoothing_seconds": self.smoothing_seconds,
            "maintenance_suppressed_until": self.maintenance_suppressed_until.isoformat() if self.maintenance_suppressed_until else None,
            "current_score": self.current_score,
            "last_score_at": self.last_score_at.isoformat() if self.last_score_at else None,
            "last_error": self.last_error,
            "notes": self.notes,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "AudioSource":
        return cls(
            id=str(data["id"]),
            name=str(data["name"]),
            source_kind=str(data.get("source_kind", "rtsp") or "rtsp"),
            stream_url=str(data.get("stream_url", "") or ""),
            room=str(data.get("room", "") or ""),
            location=str(data.get("location", "") or ""),
            linked_camera_id=str(data.get("linked_camera_id", "") or ""),
            is_enabled=bool(data.get("is_enabled", True)),
            status=_coerce_status(data.get("status", AudioSourceStatus.OFFLINE.value)),
            sample_rate=int(data.get("sample_rate", 16000) or 16000),
            channel_count=int(data.get("channel_count", 1) or 1),
            baseline_status=str(data.get("baseline_status", "none") or "none"),
            baseline_profile=dict(data.get("baseline_profile") or {}),
            warning_threshold=data.get("warning_threshold"),
            critical_threshold=data.get("critical_threshold"),
            consecutive_seconds=float(3.0 if data.get("consecutive_seconds") is None else data["consecutive_seconds"]),
            smoothing_seconds=float(3.0 if data.get("smoothing_seconds") is None else data["smoothing_seconds"]),
            maintenance_suppressed_until=_parse_datetime(data.get("maintenance_suppressed_until")),
            current_score=data.get("current_score"),
            last_score_at=_parse_datetime(data.get("last_score_at")),
            last_error=str(data.get("last_error", "") or ""),
            notes=str(data.get("notes", "") or ""),
            created_at=_parse_datetime(data.get("created_at")) or datetime.now(),
            updated_at=_parse_datetime(data.get("updated_at")) or datetime.now(),
        )
