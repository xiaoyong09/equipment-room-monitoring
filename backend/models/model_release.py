"""Visual model release audit records."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict
import uuid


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
class VisualModelReleaseRecord:
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    action: str = "activate"
    model_name: str = ""
    stage: str = ""
    previous_model_name: str = ""
    previous_stage: str = ""
    operator: str = "api"
    outcome: str = "success"
    quality_gate_summary: str = ""
    rollback_source_model: str = ""
    detail: Dict[str, Any] = field(default_factory=dict)
    created_at: datetime = field(default_factory=datetime.now)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "action": self.action,
            "model_name": self.model_name,
            "stage": self.stage,
            "previous_model_name": self.previous_model_name,
            "previous_stage": self.previous_stage,
            "operator": self.operator,
            "outcome": self.outcome,
            "quality_gate_summary": self.quality_gate_summary,
            "rollback_source_model": self.rollback_source_model,
            "detail": dict(self.detail or {}),
            "created_at": self.created_at.isoformat(),
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "VisualModelReleaseRecord":
        detail = data.get("detail")
        return cls(
            id=str(data.get("id") or uuid.uuid4()).strip(),
            action=str(data.get("action") or "activate").strip(),
            model_name=str(data.get("model_name") or "").strip(),
            stage=str(data.get("stage") or "").strip(),
            previous_model_name=str(data.get("previous_model_name") or "").strip(),
            previous_stage=str(data.get("previous_stage") or "").strip(),
            operator=str(data.get("operator") or "api").strip(),
            outcome=str(data.get("outcome") or "success").strip(),
            quality_gate_summary=str(data.get("quality_gate_summary") or "").strip(),
            rollback_source_model=str(data.get("rollback_source_model") or "").strip(),
            detail=dict(detail) if isinstance(detail, dict) else {},
            created_at=_parse_datetime(data.get("created_at")),
        )
