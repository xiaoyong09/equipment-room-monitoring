"""Coordinate snapshot capture, work-order creation, and targeted alarm delivery."""

from __future__ import annotations

from datetime import datetime
import uuid
import time
from typing import Any, Dict, List, Optional, Tuple

from ..models.notification import NotificationEvent


DEFAULT_NOTIFICATION_RETRY_ATTEMPTS = 2
DEFAULT_NOTIFICATION_RETRY_BACKOFF_SECONDS = 0.0


class AlarmDeliveryService:
    def __init__(self, db, camera_service, push_service, snapshot_service, work_order_service, system_config=None):
        self.db = db
        self.camera_service = camera_service
        self.push_service = push_service
        self.snapshot_service = snapshot_service
        self.work_order_service = work_order_service
        self.system_config = system_config

    def configure(self, system_config=None) -> None:
        if system_config is not None:
            self.system_config = system_config
        if self.snapshot_service:
            self.snapshot_service.configure(getattr(self.system_config, "alarm_snapshot_dir", "./data/alarm_snapshots"))
        if self.work_order_service:
            self.work_order_service.configure(self.system_config)

    def _get_contacts(self) -> List[Dict]:
        return [dict(item) for item in (getattr(self.system_config, "alarm_contacts", []) or []) if dict(item).get("enabled", True)]

    def _get_rules(self) -> List[Dict]:
        return [dict(item) for item in (getattr(self.system_config, "alarm_dispatch_rules", []) or []) if dict(item).get("enabled", True)]

    def get_external_delivery_eligibility(self, alarm) -> Dict[str, Any]:
        """Return whether an alarm may disturb operators outside the monitoring UI."""

        alarm_type = str(getattr(getattr(alarm, "alarm_type", ""), "value", getattr(alarm, "alarm_type", "")) or "").strip().lower()
        required_types = {
            str(item or "").strip().lower()
            for item in (getattr(self.system_config, "alarm_delivery_confirmation_alarm_types", []) or [])
            if str(item or "").strip()
        }
        requires_confirmation = bool(
            getattr(self.system_config, "alarm_delivery_require_confirmation", True)
        ) and alarm_type in required_types
        if not requires_confirmation:
            return {
                "eligible": True,
                "requires_confirmation": False,
                "reason": "not_required",
            }

        payload = getattr(alarm, "data", {}) if isinstance(getattr(alarm, "data", {}), dict) else {}
        workflow = payload.get("workflow") if isinstance(payload.get("workflow"), dict) else {}
        review = workflow.get("review") if isinstance(workflow.get("review"), dict) else {}
        review_classification = str(review.get("classification") or "").strip().lower()
        if review_classification in {"true_positive", "confirmed"}:
            return {
                "eligible": True,
                "requires_confirmation": True,
                "reason": "manual_confirmation",
            }

        correlation = payload.get("correlation") if isinstance(payload.get("correlation"), dict) else {}
        if correlation.get("evidence_state") == "multi_source_confirmed":
            return {
                "eligible": True,
                "requires_confirmation": True,
                "reason": "multi_source_confirmed",
            }
        return {
            "eligible": False,
            "requires_confirmation": True,
            "reason": "awaiting_confirmation",
        }

    def _update_delivery_state(self, alarm, eligibility: Dict[str, Any]) -> Dict[str, Any]:
        data = dict(getattr(alarm, "data", {}) or {})
        delivery = data.get("delivery") if isinstance(data.get("delivery"), dict) else {}
        delivery.update(
            {
                "external_delivery_eligible": bool(eligibility.get("eligible")),
                "confirmation_required": bool(eligibility.get("requires_confirmation")),
                "external_delivery_reason": str(eligibility.get("reason") or ""),
                "last_evaluated_at": datetime.now().isoformat(),
            }
        )
        data["delivery"] = delivery
        alarm.data = data
        return delivery

    @staticmethod
    def _dispatch_attempted(alarm) -> bool:
        data = getattr(alarm, "data", {}) if isinstance(getattr(alarm, "data", {}), dict) else {}
        delivery = data.get("delivery") if isinstance(data.get("delivery"), dict) else {}
        return bool(delivery.get("targeted_dispatch_attempted_at"))

    @staticmethod
    def _rule_matches(rule: Dict, alarm) -> bool:
        alarm_type = str(getattr(alarm.alarm_type, "value", alarm.alarm_type) or "")
        if rule.get("alarm_type") and str(rule.get("alarm_type")) != alarm_type:
            return False
        if rule.get("room") and str(rule.get("room")) != str(getattr(alarm, "room", "") or ""):
            return False
        if rule.get("source_type") and str(rule.get("source_type")) != str(getattr(alarm, "source_type", "") or ""):
            return False
        return True

    @staticmethod
    def _rule_specificity(rule: Dict) -> int:
        return sum(1 for key in ("alarm_type", "room", "source_type") if str(rule.get(key, "")).strip())

    def resolve_dispatch(self, alarm) -> Tuple[Optional[Dict], List[Dict]]:
        matching = [rule for rule in self._get_rules() if self._rule_matches(rule, alarm)]
        if not matching:
            return None, []

        best_score = max(self._rule_specificity(rule) for rule in matching)
        winners = [rule for rule in matching if self._rule_specificity(rule) == best_score]
        contact_ids: List[str] = []
        for rule in winners:
            for contact_id in list(rule.get("contact_ids") or []):
                contact_id = str(contact_id)
                if contact_id and contact_id not in contact_ids:
                    contact_ids.append(contact_id)

        contacts_by_id = {str(item.get("id", "")): item for item in self._get_contacts()}
        contacts = [contacts_by_id[contact_id] for contact_id in contact_ids if contact_id in contacts_by_id]
        return winners[0], contacts

    def _persist_snapshot(self, alarm) -> None:
        if not self.snapshot_service:
            return

        data = dict(getattr(alarm, "data", {}) or {})
        has_snapshot_camera = (
            getattr(alarm, "source_type", "") == "camera"
            or bool(str(data.get("linked_camera_id") or data.get("camera_id") or "").strip())
        )
        if not has_snapshot_camera:
            return
        if data.get("snapshot_status") == "captured" and data.get("snapshot_path"):
            return

        result = self.snapshot_service.capture_for_alarm(alarm, self.camera_service)
        data["snapshot_status"] = result["status"]
        if result.get("snapshot_path"):
            data["snapshot_path"] = result["snapshot_path"]
            alarm.image_url = f"/api/alarms/{alarm.id}/image"
            data.pop("snapshot_error", None)
        elif result.get("error"):
            data["snapshot_error"] = result["error"]

        alarm.data = data
        self.db.save_alarm(alarm)

    def _build_delivery_payload(self, alarm, work_order, contact: Dict) -> Dict:
        return {
            "event_type": "alarm_dispatch",
            "alarm": alarm.to_dict(),
            "work_order": work_order.to_dict() if work_order else None,
            "recipient": {
                "id": str(contact.get("id", "")),
                "name": str(contact.get("name", "")),
                "role": str(contact.get("role", "")),
                "wechat_openid": str(contact.get("wechat_openid", "")),
            },
        }

    def _retry_attempts(self) -> int:
        value = getattr(self.system_config, "alarm_notification_retry_attempts", DEFAULT_NOTIFICATION_RETRY_ATTEMPTS)
        try:
            return max(1, int(value or DEFAULT_NOTIFICATION_RETRY_ATTEMPTS))
        except (TypeError, ValueError):
            return DEFAULT_NOTIFICATION_RETRY_ATTEMPTS

    def _retry_backoff_seconds(self) -> float:
        value = getattr(
            self.system_config,
            "alarm_notification_retry_backoff_seconds",
            DEFAULT_NOTIFICATION_RETRY_BACKOFF_SECONDS,
        )
        try:
            return max(0.0, float(value or DEFAULT_NOTIFICATION_RETRY_BACKOFF_SECONDS))
        except (TypeError, ValueError):
            return DEFAULT_NOTIFICATION_RETRY_BACKOFF_SECONDS

    def _deliver_webhook_with_retry(self, webhook_url: str, payload: Dict) -> Dict:
        attempts = self._retry_attempts()
        backoff_seconds = self._retry_backoff_seconds()
        result: Dict = {"ok": False, "response_excerpt": "", "error_message": "push_service_unavailable"}
        for attempt in range(1, attempts + 1):
            if not self.push_service:
                break
            result = self.push_service.deliver_webhook(webhook_url, payload)
            if result.get("ok"):
                break
            error_message = str(result.get("error_message", ""))
            if error_message in {"missing_webhook_url", "push_service_unavailable"}:
                break
            if attempt < attempts and backoff_seconds > 0:
                time.sleep(backoff_seconds)
        result["attempt_count"] = attempt
        result["retry_count"] = max(0, attempt - 1)
        return result

    def _record_notification(self, alarm, work_order, contact: Dict, result: Dict, payload: Dict) -> NotificationEvent:
        attempted_at = datetime.now()
        event = NotificationEvent(
            id=f"notify_{uuid.uuid4().hex}",
            alarm_id=alarm.id,
            work_order_id=work_order.id if work_order else "",
            channel="webhook",
            recipient_id=str(contact.get("id", "")),
            recipient_name=str(contact.get("name", "")),
            status="sent" if result.get("ok") else "failed",
            attempt_count=int(result.get("attempt_count", 1) or 1),
            retry_count=int(result.get("retry_count", 0) or 0),
            request_payload=payload,
            response_excerpt=str(result.get("response_excerpt", "")),
            error_message=str(result.get("error_message", "")),
            last_attempt_at=attempted_at,
            sent_at=attempted_at,
        )
        self.db.save_notification_event(event)
        return event

    def _dispatch_notifications(self, alarm, work_order, contacts: List[Dict]) -> List[NotificationEvent]:
        if not contacts:
            return []

        events: List[NotificationEvent] = []
        for contact in contacts:
            webhook_url = str(contact.get("webhook_url", "")).strip()
            payload = self._build_delivery_payload(alarm, work_order, contact)
            if not webhook_url:
                events.append(
                    self._record_notification(
                        alarm,
                        work_order,
                        contact,
                        {"ok": False, "response_excerpt": "", "error_message": "missing_webhook_url"},
                        payload,
                    )
                )
                continue

            result = self._deliver_webhook_with_retry(webhook_url, payload)
            events.append(self._record_notification(alarm, work_order, contact, result, payload))
        return events

    def retry_notification_event(self, event_id: str) -> Optional[NotificationEvent]:
        event = self.db.get_notification_event(event_id) if self.db else None
        if not event:
            return None

        contact_id = str(event.recipient_id or "").strip()
        contact = next((item for item in self._get_contacts() if str(item.get("id", "")) == contact_id), None)
        payload = dict(event.request_payload or {})
        attempted_at = datetime.now()

        if not contact:
            result = {
                "ok": False,
                "attempt_count": 1,
                "response_excerpt": "",
                "error_message": "recipient_contact_unavailable",
            }
        else:
            webhook_url = str(contact.get("webhook_url", "")).strip()
            if webhook_url:
                result = self._deliver_webhook_with_retry(webhook_url, payload)
            else:
                result = {
                    "ok": False,
                    "attempt_count": 1,
                    "response_excerpt": "",
                    "error_message": "missing_webhook_url",
                }

        total_attempts = int(event.attempt_count or 0) + int(result.get("attempt_count", 1) or 1)
        event.status = "sent" if result.get("ok") else "failed"
        event.attempt_count = max(1, total_attempts)
        event.retry_count = max(0, event.attempt_count - 1)
        event.response_excerpt = str(result.get("response_excerpt", ""))
        event.error_message = str(result.get("error_message", ""))
        event.last_attempt_at = attempted_at
        event.sent_at = attempted_at
        self.db.save_notification_event(event)
        return event

    def handle_created_alarm(self, alarm):
        self._persist_snapshot(alarm)
        return self._deliver_when_eligible(alarm)

    def handle_updated_alarm(self, alarm):
        if self.work_order_service:
            self.work_order_service.sync_for_alarm(alarm)
        return self._deliver_when_eligible(alarm)

    def _deliver_when_eligible(self, alarm) -> List[NotificationEvent]:
        eligibility = self.get_external_delivery_eligibility(alarm)
        delivery = self._update_delivery_state(alarm, eligibility)
        if not eligibility["eligible"]:
            self.db.save_alarm(alarm)
            return []

        if self._dispatch_attempted(alarm):
            self.db.save_alarm(alarm)
            return []

        rule, contacts = self.resolve_dispatch(alarm)
        alarm.data["dispatch_rule_id"] = str((rule or {}).get("id", ""))
        alarm.data["dispatch_contact_ids"] = [str(contact.get("id", "")) for contact in contacts]

        work_order = self.work_order_service.ensure_for_alarm(alarm, rule=rule, contacts=contacts) if self.work_order_service else None
        events = self._dispatch_notifications(alarm, work_order, contacts)
        delivery["targeted_dispatch_attempted_at"] = datetime.now().isoformat()
        delivery["notification_event_ids"] = [event.id for event in events]
        self.db.save_alarm(alarm)
        return events

    def prepare_global_push(self, alarm) -> bool:
        """Reserve the one global webhook delivery permitted for this alarm."""

        eligibility = self.get_external_delivery_eligibility(alarm)
        delivery = self._update_delivery_state(alarm, eligibility)
        if not eligibility["eligible"] or delivery.get("global_push_attempted_at"):
            self.db.save_alarm(alarm)
            return False
        delivery["global_push_attempted_at"] = datetime.now().isoformat()
        self.db.save_alarm(alarm)
        return True

    def sync_alarm_status(self, alarm):
        return self.handle_updated_alarm(alarm)
