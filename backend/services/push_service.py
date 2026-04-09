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

    def send_alarm_event(self, event_type: str, alarm) -> bool:
        if not self.enabled or not self.webhook:
            return False

        payload = {
            "event_type": f"alarm_{event_type}",
            "alarm": alarm.to_dict(),
        }

        try:
            response = requests.post(
                self.webhook,
                json=payload,
                timeout=self.timeout_seconds,
            )
            response.raise_for_status()
            return True
        except requests.RequestException:
            logger.exception("Failed to deliver push notification to %s", self.webhook)
            return False
