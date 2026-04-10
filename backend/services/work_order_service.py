"""Create and synchronize work orders for alarms."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Dict, List, Optional

from ..models.alarm import AlarmStatus
from ..models.work_order import WorkOrder, WorkOrderStatus


class WorkOrderService:
    def __init__(self, db, system_config=None):
        self.db = db
        self.system_config = system_config

    def configure(self, system_config=None) -> None:
        if system_config is not None:
            self.system_config = system_config

    @staticmethod
    def _priority_from_alarm(alarm) -> str:
        level = str(getattr(alarm.level, "value", alarm.level) or "warning")
        mapping = {
            "info": "info",
            "warning": "warning",
            "error": "high",
            "critical": "critical",
        }
        return mapping.get(level, "warning")

    def ensure_for_alarm(self, alarm, rule: Optional[Dict] = None, contacts: Optional[List[Dict]] = None) -> WorkOrder:
        existing = self.db.get_work_order_by_alarm(alarm.id)
        if existing:
            if not existing.snapshot_path and isinstance(getattr(alarm, "data", {}), dict):
                existing.snapshot_path = alarm.data.get("snapshot_path", "")
                self.db.save_work_order(existing)
            return existing

        contacts = contacts or []
        primary_contact = contacts[0] if contacts else {}
        due_minutes = int((rule or {}).get("due_minutes") or getattr(self.system_config, "alarm_ack_timeout_minutes", 30) or 30)
        due_at = (alarm.occurred_at or datetime.now()) + timedelta(minutes=max(1, due_minutes))
        work_order = WorkOrder(
            id=f"wo_{alarm.id}",
            alarm_id=alarm.id,
            status=WorkOrderStatus.OPEN,
            priority=str((rule or {}).get("priority") or self._priority_from_alarm(alarm)),
            title=alarm.title,
            description=alarm.description,
            assignee_id=str(primary_contact.get("id", "")),
            assignee_name=str(primary_contact.get("name", "")),
            assigned_by="system",
            due_at=due_at,
            snapshot_path=str((alarm.data or {}).get("snapshot_path", "")),
        )
        self.db.save_work_order(work_order)
        return work_order

    def sync_for_alarm(self, alarm) -> Optional[WorkOrder]:
        work_order = self.db.get_work_order_by_alarm(alarm.id)
        if not work_order:
            return None

        if alarm.status == AlarmStatus.HANDLING:
            work_order.status = WorkOrderStatus.IN_PROGRESS
            if not work_order.started_at:
                work_order.started_at = datetime.now()
        elif alarm.status == AlarmStatus.RESOLVED:
            work_order.status = WorkOrderStatus.RESOLVED
            work_order.resolved_at = alarm.resolved_at or datetime.now()
            work_order.resolution_note = alarm.handle_note
        elif alarm.status in {AlarmStatus.CLOSED, AlarmStatus.IGNORED}:
            work_order.status = WorkOrderStatus.CLOSED
            if not work_order.resolved_at:
                work_order.resolved_at = datetime.now()

        if isinstance(getattr(alarm, "data", {}), dict):
            work_order.snapshot_path = work_order.snapshot_path or alarm.data.get("snapshot_path", "")

        self.db.save_work_order(work_order)
        return work_order
