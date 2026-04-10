"""
Webhook push notification service.
"""

from __future__ import annotations

import logging
from typing import Optional

import requests


logger = logging.getLogger(__name__)


class PushService:
    """Best-effort webhook push for alarm events."""

    def __init__(self, enabled: bool = False, webhook: str = "", timeout_seconds: float = 5.0):
        self.enabled = bool(enabled)
        self.webhook = str(webhook or "").strip()
        self.timeout_seconds = float(timeout_seconds)

    def configure(self, enabled: Optional[bool] = None, webhook: Optional[str] = None) -> None:
        if enabled is not None:
            self.enabled = bool(enabled)
        if webhook is not None:
            self.webhook = str(webhook or "").strip()

    def deliver_webhook(self, webhook_url: str, payload: dict) -> dict:
        try:
            response = requests.post(
                str(webhook_url or "").strip(),
                json=payload,
                timeout=self.timeout_seconds,
            )
            response.raise_for_status()
            excerpt = response.text[:200] if response.text else ""
            return {
                "ok": True,
                "status_code": response.status_code,
                "response_excerpt": excerpt,
                "error_message": "",
            }
        except requests.RequestException as exc:
            logger.exception("Failed to deliver push notification to %s", webhook_url)
            return {
                "ok": False,
                "status_code": None,
                "response_excerpt": "",
                "error_message": str(exc),
            }

    def send_alarm_event(self, event_type: str, alarm) -> bool:
        if not self.enabled or not self.webhook:
            return False

        payload = {
            "event_type": f"alarm_{event_type}",
            "alarm": alarm.to_dict(),
        }
        return bool(self.deliver_webhook(self.webhook, payload).get("ok"))
