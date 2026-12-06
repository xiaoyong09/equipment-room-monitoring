"""Operations health refresh job records."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, Optional
import uuid


def _parse_datetime(value: Any) -> Optional[datetime]:
    if isinstance(value, datetime):
        return value
    if isinstance(value, str) and value:
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    return None


@dataclass
class OpsHealthRefreshJobRecord:
    id: str = field(default_factory=lambda: f"ops_refresh_{uuid.uuid4().hex}")
    profile: str = "full-regression"
    task_type: str = "ops_health_refresh"
    status: str = "queued"
    actor: str = "api"
    parameters: Dict[str, Any] = field(default_factory=dict)
    progress: float = 0.0
    retry_count: int = 0
    execution_node: str = ""
    timeout_seconds: int = 0
    idempotency_key: str = ""
    lease_id: str = ""
    lease_expires_at: Optional[datetime] = None
    last_heartbeat_at: Optional[datetime] = None

    def __post_init__(self) -> None:
        if self.task_type != "ops_health_refresh":
            return
        self.task_type = {
            "release-regression": "release_regression",
            "postgresql-cutover-drill": "postgresql_cutover_drill",
            "external-roi-replay": "external_roi_replay",
            "diagnostics-export": "diagnostics_export",
        }.get(self.profile, self.task_type)
    result: Dict[str, Any] = field(default_factory=dict)
    error: Dict[str, Any] = field(default_factory=dict)
    created_at: datetime = field(default_factory=datetime.now)
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "profile": self.profile,
            "task_type": self.task_type,
            "status": self.status,
            "actor": self.actor,
            "parameters": dict(self.parameters or {}),
            "progress": float(self.progress or 0),
            "retry_count": int(self.retry_count or 0),
            "execution_node": self.execution_node,
            "timeout_seconds": int(self.timeout_seconds or 0),
            "idempotency_key": self.idempotency_key,
            "lease_id": self.lease_id,
            "lease_expires_at": self.lease_expires_at.isoformat() if self.lease_expires_at else None,
            "last_heartbeat_at": self.last_heartbeat_at.isoformat() if self.last_heartbeat_at else None,
            "result": dict(self.result or {}),
            "error": dict(self.error or {}),
            "created_at": self.created_at.isoformat(),
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "finished_at": self.finished_at.isoformat() if self.finished_at else None,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "OpsHealthRefreshJobRecord":
        profile = str(data.get("profile") or "full-regression").strip()
        task_type = str(data.get("task_type") or "").strip()
        if not task_type:
            task_type = {
                "release-regression": "release_regression",
                "postgresql-cutover-drill": "postgresql_cutover_drill",
                "external-roi-replay": "external_roi_replay",
                "diagnostics-export": "diagnostics_export",
            }.get(profile, "ops_health_refresh")
        result = data.get("result")
        error = data.get("error")
        parameters = data.get("parameters")
        return cls(
            id=str(data.get("id") or f"ops_refresh_{uuid.uuid4().hex}").strip(),
            profile=profile,
            task_type=task_type,
            status=str(data.get("status") or "queued").strip(),
            actor=str(data.get("actor") or "api").strip(),
            parameters=dict(parameters) if isinstance(parameters, dict) else {},
            progress=float(data.get("progress") or 0),
            retry_count=int(data.get("retry_count") or 0),
            execution_node=str(data.get("execution_node") or "").strip(),
            timeout_seconds=int(data.get("timeout_seconds") or 0),
            idempotency_key=str(data.get("idempotency_key") or "").strip(),
            lease_id=str(data.get("lease_id") or "").strip(),
            lease_expires_at=_parse_datetime(data.get("lease_expires_at")),
            last_heartbeat_at=_parse_datetime(data.get("last_heartbeat_at")),
            result=dict(result) if isinstance(result, dict) else {},
            error=dict(error) if isinstance(error, dict) else {},
            created_at=_parse_datetime(data.get("created_at")) or datetime.now(),
            started_at=_parse_datetime(data.get("started_at")),
            finished_at=_parse_datetime(data.get("finished_at")),
        )
