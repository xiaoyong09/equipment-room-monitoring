"""Operation audit event model."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict


@dataclass
class AuditEvent:
    id: str
    actor: str = ""
    action: str = ""
    resource_type: str = ""
    resource_id: str = ""
    outcome: str = "success"
    detail: Dict[str, Any] = field(default_factory=dict)
    created_at: datetime = field(default_factory=datetime.now)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "actor": self.actor,
            "action": self.action,
            "resource_type": self.resource_type,
            "resource_id": self.resource_id,
            "outcome": self.outcome,
            "detail": self.detail,
            "created_at": self.created_at.isoformat(),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "AuditEvent":
        created_at = data.get("created_at")
        if created_at and not isinstance(created_at, datetime):
            created_at = datetime.fromisoformat(created_at)
        return cls(
            id=data["id"],
            actor=str(data.get("actor", "") or ""),
            action=str(data.get("action", "") or ""),
            resource_type=str(data.get("resource_type", "") or ""),
            resource_id=str(data.get("resource_id", "") or ""),
            outcome=str(data.get("outcome", "success") or "success"),
            detail=dict(data.get("detail", {}) or {}),
            created_at=created_at or datetime.now(),
        )
