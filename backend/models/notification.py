"""Notification event model for alarm dispatch history."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class NotificationEvent:
    id: str
    alarm_id: str
    work_order_id: str = ""
    channel: str = "webhook"
    recipient_id: str = ""
    recipient_name: str = ""
    status: str = "pending"
    request_payload: dict = field(default_factory=dict)
    response_excerpt: str = ""
    error_message: str = ""
    sent_at: datetime = field(default_factory=datetime.now)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "alarm_id": self.alarm_id,
            "work_order_id": self.work_order_id,
            "channel": self.channel,
            "recipient_id": self.recipient_id,
            "recipient_name": self.recipient_name,
            "status": self.status,
            "request_payload": self.request_payload,
            "response_excerpt": self.response_excerpt,
            "error_message": self.error_message,
            "sent_at": self.sent_at.isoformat(),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "NotificationEvent":
        sent_at = data.get("sent_at")
        if sent_at and not isinstance(sent_at, datetime):
            sent_at = datetime.fromisoformat(sent_at)
        return cls(
            id=data["id"],
            alarm_id=data["alarm_id"],
            work_order_id=data.get("work_order_id", ""),
            channel=data.get("channel", "webhook"),
            recipient_id=data.get("recipient_id", ""),
            recipient_name=data.get("recipient_name", ""),
            status=data.get("status", "pending"),
            request_payload=data.get("request_payload", {}) or {},
            response_excerpt=data.get("response_excerpt", ""),
            error_message=data.get("error_message", ""),
            sent_at=sent_at or datetime.now(),
        )
