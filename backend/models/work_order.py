"""Work-order model for alarm follow-up."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Optional


class WorkOrderStatus(str, Enum):
    OPEN = "open"
    IN_PROGRESS = "in_progress"
    RESOLVED = "resolved"
    CLOSED = "closed"


@dataclass
class WorkOrder:
    id: str
    alarm_id: str
    status: WorkOrderStatus = WorkOrderStatus.OPEN
    priority: str = "warning"
    title: str = ""
    description: str = ""
    assignee_id: str = ""
    assignee_name: str = ""
    assigned_by: str = "system"
    due_at: Optional[datetime] = None
    started_at: Optional[datetime] = None
    resolved_at: Optional[datetime] = None
    resolution_note: str = ""
    snapshot_path: str = ""
    created_at: datetime = field(default_factory=datetime.now)
    updated_at: datetime = field(default_factory=datetime.now)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "alarm_id": self.alarm_id,
            "status": self.status.value,
            "priority": self.priority,
            "title": self.title,
            "description": self.description,
            "assignee_id": self.assignee_id,
            "assignee_name": self.assignee_name,
            "assigned_by": self.assigned_by,
            "due_at": self.due_at.isoformat() if self.due_at else None,
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "resolved_at": self.resolved_at.isoformat() if self.resolved_at else None,
            "resolution_note": self.resolution_note,
            "snapshot_path": self.snapshot_path,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "WorkOrder":
        def parse_datetime(value):
            if not value:
                return None
            if isinstance(value, datetime):
                return value
            return datetime.fromisoformat(value)

        return cls(
            id=data["id"],
            alarm_id=data["alarm_id"],
            status=WorkOrderStatus(data.get("status", WorkOrderStatus.OPEN.value)),
            priority=str(data.get("priority", "warning") or "warning"),
            title=data.get("title", ""),
            description=data.get("description", ""),
            assignee_id=data.get("assignee_id", ""),
            assignee_name=data.get("assignee_name", ""),
            assigned_by=data.get("assigned_by", "system"),
            due_at=parse_datetime(data.get("due_at")),
            started_at=parse_datetime(data.get("started_at")),
            resolved_at=parse_datetime(data.get("resolved_at")),
            resolution_note=data.get("resolution_note", ""),
            snapshot_path=data.get("snapshot_path", ""),
            created_at=parse_datetime(data.get("created_at")) or datetime.now(),
            updated_at=parse_datetime(data.get("updated_at")) or datetime.now(),
        )
