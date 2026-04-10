"""Coordinate snapshot capture, work-order creation, and targeted alarm delivery."""

from __future__ import annotations

from datetime import datetime
import uuid
from typing import Dict, List, Optional, Tuple

from ..models.notification import NotificationEvent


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
        if not self.snapshot_service or getattr(alarm, "source_type", "") != "camera":
            return

        data = dict(getattr(alarm, "data", {}) or {})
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

    def _record_notification(self, alarm, work_order, contact: Dict, result: Dict, payload: Dict) -> NotificationEvent:
        event = NotificationEvent(
            id=f"notify_{uuid.uuid4().hex}",
            alarm_id=alarm.id,
            work_order_id=work_order.id if work_order else "",
            channel="webhook",
            recipient_id=str(contact.get("id", "")),
            recipient_name=str(contact.get("name", "")),
            status="sent" if result.get("ok") else "failed",
            request_payload=payload,
            response_excerpt=str(result.get("response_excerpt", "")),
            error_message=str(result.get("error_message", "")),
            sent_at=datetime.now(),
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

            result = self.push_service.deliver_webhook(webhook_url, payload) if self.push_service else {
                "ok": False,
                "response_excerpt": "",
                "error_message": "push_service_unavailable",
            }
            events.append(self._record_notification(alarm, work_order, contact, result, payload))
        return events

    def handle_created_alarm(self, alarm):
        self._persist_snapshot(alarm)
        rule, contacts = self.resolve_dispatch(alarm)
        if isinstance(getattr(alarm, "data", {}), dict):
            alarm.data["dispatch_rule_id"] = str((rule or {}).get("id", ""))
            alarm.data["dispatch_contact_ids"] = [str(contact.get("id", "")) for contact in contacts]
            self.db.save_alarm(alarm)

        work_order = self.work_order_service.ensure_for_alarm(alarm, rule=rule, contacts=contacts) if self.work_order_service else None
        return self._dispatch_notifications(alarm, work_order, contacts)

    def sync_alarm_status(self, alarm):
        if self.work_order_service:
            return self.work_order_service.sync_for_alarm(alarm)
        return None
