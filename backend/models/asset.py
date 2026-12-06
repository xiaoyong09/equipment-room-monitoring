"""Asset hierarchy master data models."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict


def _parse_datetime(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value
    if isinstance(value, str) and value:
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            pass
    return datetime.now()


@dataclass
class AssetSite:
    id: str
    name: str
    code: str = ""
    location: str = ""
    description: str = ""
    created_at: datetime = field(default_factory=datetime.now)
    updated_at: datetime = field(default_factory=datetime.now)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "code": self.code,
            "location": self.location,
            "description": self.description,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "AssetSite":
        return cls(
            id=str(data.get("id") or "").strip(),
            name=str(data.get("name") or "").strip(),
            code=str(data.get("code") or "").strip(),
            location=str(data.get("location") or "").strip(),
            description=str(data.get("description") or "").strip(),
            created_at=_parse_datetime(data.get("created_at")),
            updated_at=_parse_datetime(data.get("updated_at")),
        )


@dataclass
class AssetRoom:
    id: str
    site_id: str
    name: str
    floor_name: str = ""
    room_type: str = ""
    location: str = ""
    description: str = ""
    created_at: datetime = field(default_factory=datetime.now)
    updated_at: datetime = field(default_factory=datetime.now)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "site_id": self.site_id,
            "name": self.name,
            "room_name": self.name,
            "floor_name": self.floor_name,
            "room_type": self.room_type,
            "location": self.location,
            "description": self.description,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "AssetRoom":
        return cls(
            id=str(data.get("id") or "").strip(),
            site_id=str(data.get("site_id") or "").strip(),
            name=str(data.get("name") or data.get("room_name") or "").strip(),
            floor_name=str(data.get("floor_name") or "").strip(),
            room_type=str(data.get("room_type") or "").strip(),
            location=str(data.get("location") or "").strip(),
            description=str(data.get("description") or "").strip(),
            created_at=_parse_datetime(data.get("created_at")),
            updated_at=_parse_datetime(data.get("updated_at")),
        )


@dataclass
class AssetRecord:
    id: str
    name: str
    asset_type: str
    site_id: str = ""
    room_id: str = ""
    device_ref_type: str = ""
    device_ref_id: str = ""
    status: str = "active"
    metadata: Dict[str, Any] = field(default_factory=dict)
    created_at: datetime = field(default_factory=datetime.now)
    updated_at: datetime = field(default_factory=datetime.now)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "asset_type": self.asset_type,
            "site_id": self.site_id,
            "room_id": self.room_id,
            "device_ref_type": self.device_ref_type,
            "device_ref_id": self.device_ref_id,
            "status": self.status,
            "metadata": dict(self.metadata or {}),
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "AssetRecord":
        metadata = data.get("metadata")
        return cls(
            id=str(data.get("id") or "").strip(),
            name=str(data.get("name") or "").strip(),
            asset_type=str(data.get("asset_type") or "equipment").strip(),
            site_id=str(data.get("site_id") or "").strip(),
            room_id=str(data.get("room_id") or "").strip(),
            device_ref_type=str(data.get("device_ref_type") or "").strip(),
            device_ref_id=str(data.get("device_ref_id") or "").strip(),
            status=str(data.get("status") or "active").strip(),
            metadata=dict(metadata) if isinstance(metadata, dict) else {},
            created_at=_parse_datetime(data.get("created_at")),
            updated_at=_parse_datetime(data.get("updated_at")),
        )
