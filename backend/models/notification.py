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
    attempt_count: int = 1
    retry_count: int = 0
    request_payload: dict = field(default_factory=dict)
    response_excerpt: str = ""
    error_message: str = ""
    last_attempt_at: datetime = field(default_factory=datetime.now)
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
            "attempt_count": self.attempt_count,
            "retry_count": self.retry_count,
            "request_payload": self.request_payload,
            "response_excerpt": self.response_excerpt,
            "error_message": self.error_message,
            "last_attempt_at": self.last_attempt_at.isoformat(),
            "sent_at": self.sent_at.isoformat(),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "NotificationEvent":
        sent_at = data.get("sent_at")
        last_attempt_at = data.get("last_attempt_at")
        if sent_at and not isinstance(sent_at, datetime):
            sent_at = datetime.fromisoformat(sent_at)
        if last_attempt_at and not isinstance(last_attempt_at, datetime):
            last_attempt_at = datetime.fromisoformat(last_attempt_at)
        return cls(
            id=data["id"],
            alarm_id=data["alarm_id"],
            work_order_id=data.get("work_order_id", ""),
            channel=data.get("channel", "webhook"),
            recipient_id=data.get("recipient_id", ""),
            recipient_name=data.get("recipient_name", ""),
            status=data.get("status", "pending"),
            attempt_count=int(data.get("attempt_count", 1) or 1),
            retry_count=int(data.get("retry_count", 0) or 0),
            request_payload=data.get("request_payload", {}) or {},
            response_excerpt=data.get("response_excerpt", ""),
            error_message=data.get("error_message", ""),
            last_attempt_at=last_attempt_at or sent_at or datetime.now(),
            sent_at=sent_at or datetime.now(),
        )
