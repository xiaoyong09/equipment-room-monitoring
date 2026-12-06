"""
报警服务
"""

import logging
import queue
import threading
import time
import uuid
from typing import Any, List, Optional, Callable, Dict
from datetime import datetime, timedelta

from ..models.alarm import Alarm, AlarmLevel, AlarmStatus, AlarmType
from ..models.audit_event import AuditEvent
from ..models.config import SystemConfig
from .database import DatabaseService

logger = logging.getLogger(__name__)


class AlarmService:
    """报警服务"""

    CORRELATION_SOURCE_TYPES = {"camera", "sensor", "audio"}
    
    def __init__(self, db: DatabaseService, system_config: Optional[SystemConfig] = None):
        self.db = db
        self.system_config = system_config or SystemConfig()
        self._queue = queue.Queue()
        self._processing = False
        self._process_thread: Optional[threading.Thread] = None
        self._active_alarms: Dict[str, Alarm] = {}
        self._active_alarm_keys: Dict[str, str] = {}
        self._subscribers: Dict[str, List[Callable]] = {}
        self._alarm_state_lock = threading.RLock()
        self._cooldown_cache: Dict[str, float] = {}  # 报警冷却缓存
        self._correlation_lock = threading.RLock()
        self._recent_correlation_alarms: List[Alarm] = []
    
    def start(self):
        """启动报警服务"""
        if not self._processing:
            self._processing = True
            self._process_thread = threading.Thread(target=self._process_loop, daemon=True)
            self._process_thread.start()
    
    def stop(self):
        """停止报警服务"""
        self._processing = False
        if self._process_thread:
            self._process_thread.join(timeout=2)
    
    def subscribe(self, event_type: str, callback: Callable):
        """订阅报警事件"""
        if event_type not in self._subscribers:
            self._subscribers[event_type] = []
        self._subscribers[event_type].append(callback)
    
    def _notify(self, alarm: Alarm, event_type: str):
        """通知订阅者"""
        for callback in self._subscribers.get(event_type, []):
            try:
                callback(alarm)
            except Exception as e:
                logger.exception("Notify error: %s", e)

    def _record_audit_event(self, *, actor: str, action: str, alarm: Alarm, detail: Optional[Dict] = None) -> None:
        try:
            self.db.save_audit_event(
                AuditEvent(
                    id=f"audit_{uuid.uuid4().hex}",
                    actor=actor,
                    action=action,
                    resource_type="alarm",
                    resource_id=alarm.id,
                    outcome="success",
                    detail={
                        "alarm_type": getattr(alarm.alarm_type, "value", alarm.alarm_type),
                        "status": getattr(alarm.status, "value", alarm.status),
                        **dict(detail or {}),
                    },
                    created_at=datetime.now(),
                )
            )
        except Exception:
            logger.exception("Failed to record audit event for alarm %s", getattr(alarm, "id", ""))
    
    def _process_loop(self):
        """报警处理循环"""
        while self._processing:
            try:
                alarm = self._queue.get(timeout=1)
                self._handle_alarm(alarm)
            except queue.Empty:
                continue
    
    def _handle_alarm(self, alarm: Alarm):
        """处理报警"""
        # 保存到数据库
        self.db.save_alarm(alarm)
        self._remember_active_alarm(alarm)
        
        # 通知订阅者
        self._notify(alarm, 'created')
    
    @staticmethod
    def _get_alarm_roi_id(alarm: Alarm) -> str:
        if isinstance(alarm.data, dict):
            roi_payload = alarm.data.get("roi")
            if isinstance(roi_payload, dict):
                return str(roi_payload.get("roi_id", "")).strip()
        return ""

    @classmethod
    def _build_alarm_cache_key(cls, alarm: Alarm) -> str:
        roi_id = cls._get_alarm_roi_id(alarm)
        key = f"{alarm.source_type}:{alarm.source_id}:{alarm.alarm_type.value}:{roi_id}"
        roi = alarm.data.get("roi") if isinstance(alarm.data, dict) else None
        if isinstance(roi, dict) and roi.get("alarm_category") == "recognition_unavailable":
            key += ":recognition_unavailable"
        return key

    def _remember_active_alarm(self, alarm: Alarm) -> None:
        with self._alarm_state_lock:
            self._active_alarms[alarm.id] = alarm
            self._active_alarm_keys[self._build_alarm_cache_key(alarm)] = alarm.id

    def _forget_active_alarm(self, alarm: Optional[Alarm], *, clear_cooldown: bool = False) -> None:
        if not alarm:
            return
        with self._alarm_state_lock:
            self._active_alarms.pop(alarm.id, None)
            cache_key = self._build_alarm_cache_key(alarm)
            if self._active_alarm_keys.get(cache_key) == alarm.id:
                self._active_alarm_keys.pop(cache_key, None)
            if clear_cooldown:
                self._cooldown_cache.pop(cache_key, None)

    def _find_open_alarm_by_key(
        self,
        cache_key: str,
        *,
        source_type: str = "",
        source_id: str = "",
        alarm_type: str = "",
    ) -> Optional[Alarm]:
        alarm_id = self._active_alarm_keys.get(cache_key)
        if alarm_id:
            candidate = self._active_alarms.get(alarm_id) or self.db.get_alarm(alarm_id)
            if candidate and candidate.status in {AlarmStatus.PENDING, AlarmStatus.HANDLING}:
                self._remember_active_alarm(candidate)
                return candidate

        candidates = self.db.get_open_alarms_for_source(
            source_type=source_type,
            source_id=source_id,
            alarm_type=alarm_type,
        )
        for candidate in candidates:
            if self._build_alarm_cache_key(candidate) != cache_key:
                continue
            self._remember_active_alarm(candidate)
            return candidate
        return None

    def get_open_alarm_for(self, alarm: Alarm) -> Optional[Alarm]:
        """Return the currently open alarm that would be deduplicated by the incoming alarm."""

        return self._find_open_alarm_by_key(
            self._build_alarm_cache_key(alarm),
            source_type=alarm.source_type,
            source_id=alarm.source_id,
            alarm_type=alarm.alarm_type.value,
        )

    def _refresh_open_alarm(self, existing: Alarm, incoming: Alarm) -> None:
        was_persisted = self.db.get_alarm(existing.id) is not None
        existing_data = dict(existing.data or {}) if isinstance(existing.data, dict) else {}
        existing_correlation = existing_data.get("correlation")
        existing_workflow = existing_data.get("workflow")
        existing_delivery = existing_data.get("delivery")
        existing_deduplication = existing_data.get("deduplication")
        observation_count = max(1, int(existing_data.get("observation_count", 1) or 1)) + 1
        existing.level = incoming.level
        existing.title = incoming.title
        existing.description = incoming.description
        existing.source_name = incoming.source_name
        existing.location = incoming.location
        existing.room = incoming.room
        existing.data = dict(incoming.data or {})
        if isinstance(existing_correlation, dict) and existing_correlation.get("evidence_state") == "multi_source_confirmed":
            existing.data["correlation"] = existing_correlation
        if isinstance(existing_workflow, dict):
            existing.data["workflow"] = existing_workflow
        if isinstance(existing_delivery, dict):
            existing.data["delivery"] = existing_delivery
        existing.data["deduplication"] = {
            "reason": "open_alarm_merged",
            "open_alarm_merge_count": max(
                0,
                int((existing_deduplication or {}).get("open_alarm_merge_count", 0) or 0),
            ) + 1,
            "last_merged_at": datetime.now().isoformat(),
            "last_merged_alarm_id": str(incoming.id),
        }
        existing.data["observation_count"] = observation_count
        existing.data["last_observed_at"] = datetime.now().isoformat()
        existing.data["last_observation_occurred_at"] = incoming.occurred_at.isoformat()
        existing.image_url = incoming.image_url
        existing.video_url = incoming.video_url
        existing.trigger_value = incoming.trigger_value
        existing.threshold_value = incoming.threshold_value
        existing.updated_at = datetime.now()
        self._remember_active_alarm(existing)
        if was_persisted:
            self.db.save_alarm(existing)
            self._notify(existing, 'updated')

    @staticmethod
    def _alarm_level_rank(level: AlarmLevel) -> int:
        ranks = {
            AlarmLevel.INFO: 0,
            AlarmLevel.WARNING: 1,
            AlarmLevel.ERROR: 2,
            AlarmLevel.CRITICAL: 3,
        }
        return ranks.get(level, 0)

    @staticmethod
    def _correlation_evidence_quality(alarm: Alarm) -> tuple[bool, str]:
        data = dict(alarm.data or {}) if isinstance(alarm.data, dict) else {}
        roi = data.get("roi") if isinstance(data.get("roi"), dict) else {}
        if roi.get("alarm_category") == "recognition_unavailable":
            return False, "recognition_unavailable"
        roi_quality = str(roi.get("quality_status") or "").strip().lower()
        if roi_quality in {"quality_bad", "unknown", "unavailable", "stale", "communication_lost"}:
            return False, roi_quality
        detections = list(data.get("detections") or [])
        for detection in detections:
            if not isinstance(detection, dict):
                continue
            frame_quality = str(detection.get("frame_quality_status") or "").strip().lower()
            if frame_quality in {"quality_bad", "unknown", "unavailable"}:
                return False, frame_quality
        signal_status = str(data.get("signal_status") or "").strip().lower()
        if signal_status in {"no_signal", "low_energy", "clipped", "baseline_missing", "no_audio_stream", "timeout"}:
            return False, signal_status
        return True, ""

    @classmethod
    def _correlation_evidence(cls, alarm: Alarm) -> Dict[str, str]:
        occurred_at = alarm.occurred_at if isinstance(alarm.occurred_at, datetime) else datetime.now()
        eligible, quality_reason = cls._correlation_evidence_quality(alarm)
        return {
            "alarm_id": str(alarm.id),
            "source_type": str(alarm.source_type),
            "source_id": str(alarm.source_id),
            "source_name": str(alarm.source_name),
            "occurred_at": occurred_at.isoformat(),
            "eligible": eligible,
            "quality_reason": quality_reason,
        }

    @staticmethod
    def _correlation_evidence_confidence(alarm: Alarm) -> float:
        """Conservative candidate confidence used before multi-source escalation."""
        data = dict(alarm.data or {}) if isinstance(alarm.data, dict) else {}
        values = []
        for detection in list(data.get("detections") or []):
            if isinstance(detection, dict) and detection.get("confidence") is not None:
                try:
                    values.append(float(detection["confidence"]))
                except (TypeError, ValueError):
                    pass
        roi = data.get("roi") if isinstance(data.get("roi"), dict) else {}
        if roi.get("confidence") is not None:
            try:
                values.append(float(roi["confidence"]))
            except (TypeError, ValueError):
                pass
        return max(0.0, min(1.0, max(values) if values else 1.0))

    @staticmethod
    def _get_alarm_correlation_category(alarm: Alarm) -> str:
        """Return a conservative risk category used to avoid unrelated correlations."""
        alarm_type = str(getattr(alarm.alarm_type, "value", alarm.alarm_type) or "").strip().lower()
        categories = {
            AlarmType.FIRE.value: "fire_smoke",
            AlarmType.SMOKE.value: "fire_smoke",
            AlarmType.SMOKE_SENSOR.value: "fire_smoke",
            AlarmType.WATER_LEAK.value: "water_leak",
            AlarmType.WATER_LEAK_SENSOR.value: "water_leak",
            AlarmType.TEMP_HIGH.value: "environment",
            AlarmType.TEMP_LOW.value: "environment",
            AlarmType.HUMIDITY_HIGH.value: "environment",
            AlarmType.HUMIDITY_LOW.value: "environment",
            AlarmType.SOUND_ANOMALY.value: "mechanical_sound",
            AlarmType.INTRUSION.value: "access_security",
            AlarmType.CAMERA_OFFLINE.value: "availability",
            AlarmType.SENSOR_OFFLINE.value: "availability",
            AlarmType.GATEWAY_OFFLINE.value: "availability",
            AlarmType.SERVICE_ANOMALY.value: "availability",
        }
        if alarm_type in categories:
            return categories[alarm_type]

        roi_payload = alarm.data.get("roi") if isinstance(alarm.data, dict) else {}
        roi_type = str((roi_payload or {}).get("roi_type") or "").strip().lower()
        roi_categories = {
            "water_leak": "water_leak",
            "indicator": "equipment_state",
            "switch": "equipment_state",
            "meter": "meter_reading",
        }
        return roi_categories.get(roi_type, "")

    @staticmethod
    def _correlation_categories_compatible(first: str, second: str) -> bool:
        if first == second:
            return True
        pair = {str(first or ""), str(second or "")}
        return "mechanical_sound" in pair and bool(
            pair & {"environment", "equipment_state", "meter_reading"}
        )

    def _apply_alarm_correlation(self, alarm: Alarm) -> None:
        """Attach same-room cross-source evidence and raise confirmed event severity."""
        config = self.system_config or SystemConfig()
        if not bool(getattr(config, "alarm_correlation_enabled", True)):
            return

        room = str(alarm.room or "").strip()
        source_type = str(alarm.source_type or "").strip().lower()
        if not room or source_type not in self.CORRELATION_SOURCE_TYPES:
            return

        window_seconds = max(1, int(getattr(config, "alarm_correlation_window_seconds", 120) or 120))
        min_sources = max(2, int(getattr(config, "alarm_correlation_min_sources", 2) or 2))
        require_category_match = bool(getattr(config, "alarm_correlation_require_category_match", True))
        category = self._get_alarm_correlation_category(alarm)
        if require_category_match and not category:
            return
        occurred_at = alarm.occurred_at if isinstance(alarm.occurred_at, datetime) else datetime.now()
        cutoff = occurred_at - timedelta(seconds=window_seconds)

        with self._correlation_lock:
            self._recent_correlation_alarms = [
                item
                for item in self._recent_correlation_alarms
                if isinstance(item.occurred_at, datetime)
                and item.occurred_at >= cutoff
                and item.status in {AlarmStatus.PENDING, AlarmStatus.HANDLING}
            ]
            matching = [
                item
                for item in self._recent_correlation_alarms
                if str(item.room or "").strip() == room
                and str(item.source_type or "").strip().lower() in self.CORRELATION_SOURCE_TYPES
                and (
                    not require_category_match
                    or self._correlation_categories_compatible(
                        self._get_alarm_correlation_category(item),
                        category,
                    )
                )
                and abs((occurred_at - item.occurred_at).total_seconds()) <= window_seconds
                and item.status in {AlarmStatus.PENDING, AlarmStatus.HANDLING}
                and self._correlation_evidence_quality(item)[0]
            ]

            current_eligible, current_quality_reason = self._correlation_evidence_quality(alarm)
            # A rejected incoming event must retain its diagnostic correlation result,
            # but must not overwrite valid pending evidence from another source.
            eligible_evidence = [*matching, *([alarm] if current_eligible else [])]
            source_types = sorted(
                {str(item.source_type or "").strip().lower() for item in eligible_evidence}
            )
            fusion_confidences = [self._correlation_evidence_confidence(item) for item in eligible_evidence]
            fusion_score = sum(fusion_confidences) / len(fusion_confidences) if fusion_confidences else 0.0
            fusion_ready = fusion_score >= 0.55
            confirmed = current_eligible and len(source_types) >= min_sources and fusion_ready
            related = [*matching, alarm] if confirmed else [alarm]
            correlation = {
                "scope": {"room": room},
                "window_seconds": window_seconds,
                "required_source_count": min_sources,
                "category": category,
                "category_match_required": require_category_match,
                "source_types": source_types,
                "pre_alert_fusion": {
                    "candidate_count": len(eligible_evidence),
                    "source_diversity": len(source_types),
                    "score": round(fusion_score, 4),
                    "minimum_score": 0.55,
                    "ready": fusion_ready,
                },
                "evidence_state": (
                    "multi_source_confirmed"
                    if confirmed
                    else (
                        "quality_rejected"
                        if not current_eligible
                        else ("fusion_pending" if len(source_types) >= min_sources else "single_source_pending")
                    )
                ),
                "evidence": [self._correlation_evidence(item) for item in [*matching, alarm]],
                "quality_rejected": not current_eligible,
                "quality_rejection_reason": current_quality_reason,
            }

            for item in related:
                item.data = dict(item.data or {})
                item.data["correlation"] = correlation
                if confirmed and self._alarm_level_rank(item.level) < self._alarm_level_rank(AlarmLevel.ERROR):
                    item.level = AlarmLevel.ERROR
                item.updated_at = datetime.now()

            if confirmed:
                for item in matching:
                    self.db.save_alarm(item)
                    self._remember_active_alarm(item)
                    self._notify(item, "updated")

            self._recent_correlation_alarms.append(alarm)

    def create_alarm(self, alarm: Alarm, cooldown: int = 60, *, dedupe_open: bool = False) -> bool:
        """
        创建报警（带冷却时间）
        
        Args:
            alarm: 报警对象
            cooldown: 冷却时间（秒），同一来源的同类报警在冷却期内不会重复创建
        
        Returns:
            是否成功创建（未在冷却期内）
        """
        # 检查冷却时间
        roi_id = ""
        # 妫€鏌ュ喎鍗存椂闂?
        cache_key = self._build_alarm_cache_key(alarm)
        current_time = time.time()
        if dedupe_open:
            with self._alarm_state_lock:
                existing = self._find_open_alarm_by_key(
                    cache_key,
                    source_type=alarm.source_type,
                    source_id=alarm.source_id,
                    alarm_type=alarm.alarm_type.value,
                )
                if existing:
                    self._refresh_open_alarm(existing, alarm)
                    return False
                if cache_key in self._cooldown_cache:
                    last_time = self._cooldown_cache[cache_key]
                    if current_time - last_time < cooldown:
                        return False
                self._remember_active_alarm(alarm)
                self._cooldown_cache[cache_key] = current_time
        
        if not dedupe_open and cache_key in self._cooldown_cache:
            last_time = self._cooldown_cache[cache_key]
            if current_time - last_time < cooldown:
                return False  # 还在冷却期内
        
        # 创建报警
        self._apply_alarm_correlation(alarm)
        self._queue.put(alarm)
        if not dedupe_open:
            self._cooldown_cache[cache_key] = current_time
        
        return True
    
    def resolve_alarm(self, alarm_id: str, handler: str = "", note: str = "") -> bool:
        """解决报警"""
        alarm = self._active_alarms.get(alarm_id)
        if not alarm:
            alarm = self.db.get_alarm(alarm_id)
        
        if not alarm:
            return False
        
        alarm.resolve(note)
        if handler:
            alarm.handler = handler
        
        self.db.save_alarm(alarm)
        self._forget_active_alarm(alarm, clear_cooldown=True)
        self._record_audit_event(actor=handler, action="alarm.resolve", alarm=alarm, detail={"note": note})
        self._notify(alarm, 'resolved')
        
        return True

    def assign_alarm(self, alarm_id: str, assignee: str, assigned_by: str = "", due_minutes: int = 30) -> bool:
        alarm = self.db.get_alarm(alarm_id)
        if not alarm:
            return False

        workflow = self._get_workflow(alarm)
        workflow["assigned_to"] = assignee
        workflow["assigned_by"] = assigned_by
        workflow["assigned_at"] = datetime.now().isoformat()
        due_base = alarm.occurred_at if isinstance(alarm.occurred_at, datetime) else datetime.now()
        workflow["due_at"] = (due_base + timedelta(minutes=max(1, int(due_minutes or 1)))).isoformat()
        alarm.data["workflow"] = workflow
        if assignee:
            alarm.handler = assignee
        self.db.save_alarm(alarm)
        self._record_audit_event(
            actor=assigned_by,
            action="alarm.assign",
            alarm=alarm,
            detail={"assigned_to": assignee, "due_minutes": due_minutes},
        )
        self._notify(alarm, 'updated')
        return True

    def apply_note_template(self, alarm_id: str, template_key: str, note: str) -> bool:
        alarm = self.db.get_alarm(alarm_id)
        if not alarm:
            return False

        workflow = self._get_workflow(alarm)
        workflow["note_template_key"] = template_key
        workflow["last_note_at"] = datetime.now().isoformat()
        alarm.data["workflow"] = workflow
        alarm.handle_note = note
        self.db.save_alarm(alarm)
        self._record_audit_event(
            actor=str(workflow.get("assigned_to") or alarm.handler or ""),
            action="alarm.apply_note_template",
            alarm=alarm,
            detail={"template_key": template_key},
        )
        self._notify(alarm, 'updated')
        return True

    def add_evidence(
        self,
        alarm_id: str,
        evidence_type: str = "",
        label: str = "",
        uri: str = "",
        note: str = "",
        captured_by: str = "",
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Optional[Dict[str, Any]]:
        alarm = self.db.get_alarm(alarm_id)
        if not alarm:
            return None

        workflow = self._get_workflow(alarm)
        evidence_items = workflow.get("evidence")
        if not isinstance(evidence_items, list):
            evidence_items = []

        normalized_type = str(evidence_type or "").strip() or "note"
        captured_at = datetime.now().isoformat()
        evidence = {
            "id": f"evidence_{uuid.uuid4().hex}",
            "type": normalized_type,
            "label": str(label or normalized_type).strip(),
            "uri": str(uri or "").strip(),
            "note": str(note or "").strip(),
            "captured_by": str(captured_by or "").strip(),
            "captured_at": captured_at,
            "metadata": dict(metadata or {}) if isinstance(metadata, dict) else {},
        }
        evidence_items.append(evidence)
        workflow["evidence"] = evidence_items
        workflow["evidence_count"] = len(evidence_items)
        workflow["last_evidence_at"] = captured_at
        alarm.data["workflow"] = workflow
        alarm.updated_at = datetime.now()
        self.db.save_alarm(alarm)
        self._record_audit_event(
            actor=evidence["captured_by"],
            action="alarm.add_evidence",
            alarm=alarm,
            detail={
                "evidence_id": evidence["id"],
                "evidence_type": evidence["type"],
                "label": evidence["label"],
                "uri": evidence["uri"],
            },
        )
        self._notify(alarm, 'updated')
        return evidence

    def review_alarm(
        self,
        alarm_id: str,
        reviewer: str = "",
        reason: str = "",
        note: str = "",
        classification: str = "false_positive",
    ) -> bool:
        alarm = self.db.get_alarm(alarm_id)
        if not alarm:
            return False

        normalized_classification = str(classification or "").strip().lower()
        if normalized_classification not in {"false_positive", "true_positive", "inconclusive"}:
            raise ValueError("Unsupported alarm review classification.")

        workflow = self._get_workflow(alarm)
        reviewed_at = datetime.now().isoformat()
        workflow["review"] = {
            "classification": normalized_classification,
            "reviewer": reviewer,
            "reason": reason,
            "note": note,
            "reviewed_at": reviewed_at,
        }
        workflow["false_positive"] = normalized_classification == "false_positive"
        workflow["reviewed_at"] = reviewed_at
        alarm.data["workflow"] = workflow
        if note:
            alarm.handle_note = note
        if reviewer:
            alarm.handler = reviewer
        if normalized_classification == "false_positive" and alarm.status in {AlarmStatus.PENDING, AlarmStatus.HANDLING}:
            alarm.resolve(note or "Marked as false positive")
            if reviewer:
                alarm.handler = reviewer
        else:
            alarm.updated_at = datetime.now()
        self.db.save_alarm(alarm)
        if normalized_classification == "false_positive":
            self._forget_active_alarm(alarm, clear_cooldown=True)
        else:
            self._remember_active_alarm(alarm)
        self._record_audit_event(
            actor=reviewer,
            action="alarm.mark_false_positive" if normalized_classification == "false_positive" else "alarm.review",
            alarm=alarm,
            detail={"classification": normalized_classification, "reason": reason, "note": note},
        )
        self._notify(alarm, "resolved" if normalized_classification == "false_positive" else "updated")
        return True

    def mark_false_positive(self, alarm_id: str, reviewer: str = "", reason: str = "", note: str = "") -> bool:
        return self.review_alarm(
            alarm_id,
            reviewer=reviewer,
            reason=reason,
            note=note,
            classification="false_positive",
        )
    
    def start_handle(self, alarm_id: str, handler: str = "") -> bool:
        """开始处理"""
        alarm = self.db.get_alarm(alarm_id)
        if not alarm:
            return False
        
        alarm.start_handle(handler)
        workflow = self._get_workflow(alarm)
        workflow["acknowledged_by"] = handler
        workflow["acknowledged_at"] = datetime.now().isoformat()
        alarm.data["workflow"] = workflow
        self.db.save_alarm(alarm)
        self._record_audit_event(actor=handler, action="alarm.acknowledge", alarm=alarm)
        self._notify(alarm, 'updated')
        
        return True
    
    def close_alarm(self, alarm_id: str) -> bool:
        """关闭报警"""
        alarm = self.db.get_alarm(alarm_id)
        if not alarm:
            return False
        
        alarm.close()
        self.db.save_alarm(alarm)
        self._forget_active_alarm(alarm, clear_cooldown=True)
        self._record_audit_event(actor=alarm.handler, action="alarm.close", alarm=alarm)
        self._notify(alarm, 'closed')
        
        return True
    
    def ignore_alarm(self, alarm_id: str) -> bool:
        """忽略报警"""
        alarm = self.db.get_alarm(alarm_id)
        if not alarm:
            return False
        
        alarm.ignore()
        self.db.save_alarm(alarm)
        self._forget_active_alarm(alarm, clear_cooldown=True)
        self._record_audit_event(actor=alarm.handler, action="alarm.ignore", alarm=alarm)
        
        return True
    
    def get_active_alarms(self) -> List[Alarm]:
        """获取活跃报警"""
        return list(self._active_alarms.values())
    
    def get_pending_alarms(self) -> List[Alarm]:
        """获取待处理报警"""
        return self.db.get_pending_alarms()
    
    def get_alarm(self, alarm_id: str) -> Optional[Alarm]:
        """获取报警"""
        return self.db.get_alarm(alarm_id)
    
    def get_alarms(self, status: Optional[AlarmStatus] = None, limit: int = 100,
                   offset: int = 0, room: Optional[str] = None,
                   source_type: Optional[str] = None) -> List[Alarm]:
        """获取报警列表"""
        return self.db.get_alarms(
            status=status,
            limit=limit,
            offset=offset,
            room=room,
            source_type=source_type,
        )
    
    def get_alarm_count(self, status: Optional[AlarmStatus] = None, room: Optional[str] = None,
                        source_type: Optional[str] = None) -> int:
        """获取报警总数"""
        return self.db.count_alarms(status=status, room=room, source_type=source_type)

    @staticmethod
    def _get_workflow(alarm: Alarm) -> Dict:
        workflow = alarm.data.get("workflow")
        if isinstance(workflow, dict):
            return dict(workflow)
        return {}

    @staticmethod
    def _serialize_alarm_with_workflow(alarm: Alarm) -> Dict:
        payload = alarm.to_dict()
        workflow = alarm.data.get("workflow") if isinstance(alarm.data, dict) else {}
        workflow = dict(workflow or {})
        due_at = workflow.get("due_at")
        if due_at:
            try:
                workflow["is_overdue"] = datetime.fromisoformat(due_at) < datetime.now()
            except ValueError:
                workflow["is_overdue"] = False
        else:
            workflow["is_overdue"] = False
        payload["workflow"] = workflow
        return payload

    def get_alarms_with_workflow(
        self,
        status: Optional[AlarmStatus] = None,
        limit: int = 100,
        offset: int = 0,
        room: Optional[str] = None,
        source_type: Optional[str] = None,
    ) -> List[Dict]:
        alarms = self.get_alarms(status=status, limit=limit, offset=offset, room=room, source_type=source_type)
        return [self._serialize_alarm_with_workflow(alarm) for alarm in alarms]

    def get_review_queue(self, *, days: int = 30, limit: int = 100) -> Dict[str, Any]:
        """Return alarms that still require a manual review classification.

        This is intentionally read-only: it reports review debt and the exact
        queue, but never auto-labels old alarms to satisfy the 95% field gate.
        """
        period_days = max(1, int(days or 30))
        item_limit = max(0, int(limit or 100))
        cutoff = datetime.now() - timedelta(days=period_days)
        severity_rank = {
            AlarmLevel.CRITICAL.value: 0,
            AlarmLevel.ERROR.value: 1,
            AlarmLevel.WARNING.value: 2,
            AlarmLevel.INFO.value: 3,
        }
        total = 0
        reviewed_total = 0
        pending_items: List[Dict[str, Any]] = []

        for alarm in self.db.get_alarms(limit=1_000_000):
            if alarm.occurred_at < cutoff:
                continue
            total += 1
            workflow = self._get_workflow(alarm)
            review = workflow.get("review") if isinstance(workflow, dict) else None
            reviewed = isinstance(review, dict) and bool(str(review.get("classification") or "").strip())
            if reviewed:
                reviewed_total += 1
                continue
            payload = self._serialize_alarm_with_workflow(alarm)
            payload["review_required"] = True
            pending_items.append(payload)

        pending_items.sort(
            key=lambda item: (
                severity_rank.get(str(item.get("level") or ""), 9),
                str(item.get("occurred_at") or ""),
                str(item.get("id") or ""),
            )
        )
        required_reviewed = int((0.95 * total) + 0.999999) if total else 0
        required_to_reach = max(0, required_reviewed - reviewed_total)
        return {
            "checked_at": datetime.now().isoformat(),
            "period_days": period_days,
            "total": total,
            "reviewed_total": reviewed_total,
            "pending_total": max(0, total - reviewed_total),
            "review_coverage_rate": (reviewed_total / total) if total else 0.0,
            "required_to_reach_95pct": required_to_reach,
            "items": pending_items[:item_limit],
            "limit": item_limit,
        }

    def get_sla_summary(self, *, due_soon_minutes: int = 15, sample_limit: int = 5) -> Dict:
        now = datetime.now()
        due_soon_deadline = now + timedelta(minutes=max(1, int(due_soon_minutes or 15)))
        open_alarms = [
            alarm
            for status in (AlarmStatus.PENDING, AlarmStatus.HANDLING)
            for alarm in self.get_alarms(status=status, limit=5000)
        ]

        overdue_items = []
        due_soon_items = []
        unassigned_items = []
        priority_items = []
        for alarm in open_alarms:
            payload = self._serialize_alarm_with_workflow(alarm)
            workflow = payload.get("workflow") or {}
            due_at = None
            if workflow.get("due_at"):
                try:
                    due_at = datetime.fromisoformat(str(workflow.get("due_at")))
                except ValueError:
                    due_at = None

            assigned_to = str(workflow.get("assigned_to") or payload.get("handler") or "").strip()
            is_unassigned = not assigned_to
            is_overdue = bool(due_at and due_at < now)
            is_due_soon = bool(due_at and due_at <= due_soon_deadline and not is_overdue)
            if is_unassigned:
                unassigned_items.append(payload)
            if is_overdue:
                workflow["overdue_seconds"] = int((now - due_at).total_seconds())
                workflow["sla_bucket"] = "overdue"
                payload["workflow"] = workflow
                overdue_items.append(payload)
                priority_items.append(payload)
            elif is_due_soon:
                workflow["due_in_seconds"] = int((due_at - now).total_seconds())
                workflow["sla_bucket"] = "due_soon"
                payload["workflow"] = workflow
                due_soon_items.append(payload)
                priority_items.append(payload)
            elif is_unassigned:
                workflow["sla_bucket"] = "unassigned"
                payload["workflow"] = workflow
                priority_items.append(payload)

        overdue_items.sort(key=lambda item: int((item.get("workflow") or {}).get("overdue_seconds") or 0), reverse=True)
        due_soon_items.sort(key=lambda item: int((item.get("workflow") or {}).get("due_in_seconds") or 0))
        unassigned_items.sort(key=lambda item: str(item.get("occurred_at") or ""), reverse=False)

        def _priority_sort_key(item: Dict[str, Any]) -> tuple:
            workflow = item.get("workflow") or {}
            bucket = str(workflow.get("sla_bucket") or "")
            if bucket == "overdue":
                return (0, -int(workflow.get("overdue_seconds") or 0), str(item.get("occurred_at") or ""), str(item.get("id") or ""))
            if bucket == "due_soon":
                return (1, int(workflow.get("due_in_seconds") or 0), str(item.get("occurred_at") or ""), str(item.get("id") or ""))
            return (2, str(item.get("occurred_at") or ""), str(item.get("id") or ""))

        priority_items.sort(key=_priority_sort_key)
        return {
            "checked_at": now.isoformat(),
            "due_soon_minutes": max(1, int(due_soon_minutes or 15)),
            "open_total": len(open_alarms),
            "overdue_total": len(overdue_items),
            "due_soon_total": len(due_soon_items),
            "unassigned_total": len(unassigned_items),
            "priority_total": len(priority_items),
            "oldest_overdue_seconds": int((overdue_items[0].get("workflow") or {}).get("overdue_seconds") or 0) if overdue_items else 0,
            "overdue_items": overdue_items[: max(0, int(sample_limit or 5))],
            "due_soon_items": due_soon_items[: max(0, int(sample_limit or 5))],
            "unassigned_items": unassigned_items[: max(0, int(sample_limit or 5))],
            "priority_items": priority_items[: max(0, int(sample_limit or 5))],
        }

    def get_stats(self, days: int = 30) -> Dict:
        """获取报警统计"""
        stats = self.db.get_alarm_stats(days)
        stats["review"] = self.get_review_stats(days)
        stats["evidence"] = self.get_evidence_stats(days)
        stats["note_templates"] = self.get_note_template_stats(days)
        stats["quality"] = self.get_quality_summary(days)
        stats["recommendations"] = self.get_false_positive_recommendations(days)
        return stats

    def get_quality_summary(self, days: int = 30) -> Dict:
        cutoff = datetime.now() - timedelta(days=max(1, int(days or 30)))
        total = 0
        reviewed = 0
        multi_source_confirmed = 0
        single_source_pending = 0
        open_alarm_merge_total = 0
        merged_observation_total = 0
        external_delivery_suppressed_total = 0

        for alarm in self.db.get_alarms(limit=1_000_000):
            if alarm.occurred_at < cutoff:
                continue
            total += 1
            payload = alarm.data if isinstance(alarm.data, dict) else {}
            workflow = payload.get("workflow") if isinstance(payload.get("workflow"), dict) else {}
            review = workflow.get("review") if isinstance(workflow, dict) else None
            if isinstance(review, dict) and str(review.get("classification") or "").strip():
                reviewed += 1
            correlation = payload.get("correlation") if isinstance(payload.get("correlation"), dict) else {}
            if correlation.get("evidence_state") == "multi_source_confirmed":
                multi_source_confirmed += 1
            elif correlation.get("evidence_state") == "single_source_pending":
                single_source_pending += 1
            deduplication = payload.get("deduplication") if isinstance(payload.get("deduplication"), dict) else {}
            open_alarm_merge_total += max(0, int(deduplication.get("open_alarm_merge_count", 0) or 0))
            merged_observation_total += max(0, int(payload.get("observation_count", 1) or 1) - 1)
            delivery = payload.get("delivery") if isinstance(payload.get("delivery"), dict) else {}
            if delivery.get("external_delivery_eligible") is False:
                external_delivery_suppressed_total += 1

        return {
            "period_days": days,
            "alarm_total": total,
            "reviewed_total": reviewed,
            "review_coverage_rate": (reviewed / total) if total else 0.0,
            "multi_source_confirmed_total": multi_source_confirmed,
            "single_source_pending_total": single_source_pending,
            "open_alarm_merge_total": open_alarm_merge_total,
            "merged_observation_total": merged_observation_total,
            "external_delivery_suppressed_total": external_delivery_suppressed_total,
            "multi_source_confirmation_rate": (
                multi_source_confirmed / (multi_source_confirmed + single_source_pending)
                if multi_source_confirmed + single_source_pending
                else 0.0
            ),
        }

    def get_false_positive_recommendations(self, days: Optional[int] = None) -> List[Dict]:
        config = self.system_config or SystemConfig()
        period_days = max(
            1,
            int(days or getattr(config, "alarm_false_positive_recommendation_window_days", 30) or 30),
        )
        min_reviews = max(1, int(getattr(config, "alarm_false_positive_recommendation_min_reviews", 3) or 3))
        rate_threshold = min(
            1.0,
            max(0.0, float(getattr(config, "alarm_false_positive_recommendation_rate", 0.5) or 0.0)),
        )
        cutoff = datetime.now() - timedelta(days=period_days)
        groups: Dict[str, Dict[str, Any]] = {}

        for alarm in self.db.get_alarms(limit=1_000_000):
            if alarm.occurred_at < cutoff:
                continue
            workflow = alarm.data.get("workflow") if isinstance(alarm.data, dict) else {}
            review = workflow.get("review") if isinstance(workflow, dict) else None
            if not isinstance(review, dict) or not str(review.get("classification") or "").strip():
                continue
            source_type = str(alarm.source_type or "unknown").strip().lower() or "unknown"
            source_id = str(alarm.source_id or "unknown").strip() or "unknown"
            alarm_type = str(getattr(alarm.alarm_type, "value", alarm.alarm_type) or "other")
            room = str(alarm.room or "").strip()
            key = "|".join((source_type, source_id, alarm_type, room))
            group = groups.setdefault(
                key,
                {
                    "source_type": source_type,
                    "source_id": source_id,
                    "source_name": str(alarm.source_name or source_id).strip() or source_id,
                    "alarm_type": alarm_type,
                    "room": room,
                    "reviewed_total": 0,
                    "false_positive_total": 0,
                    "reasons": {},
                },
            )
            group["reviewed_total"] += 1
            if str(review.get("classification") or "") == "false_positive":
                group["false_positive_total"] += 1
                reason = str(review.get("reason") or "unspecified").strip() or "unspecified"
                group["reasons"][reason] = group["reasons"].get(reason, 0) + 1

        action_by_source = {
            "camera": "Review ROI framing, lighting, focus, and the configured confirmation duration.",
            "sensor": "Review sensor threshold, hysteresis, and installation or calibration condition.",
            "audio": "Re-capture the normal sound baseline and verify maintenance suppression timing.",
        }
        recommendations = []
        for group in groups.values():
            reviewed_total = group["reviewed_total"]
            false_positive_total = group["false_positive_total"]
            false_positive_rate = false_positive_total / reviewed_total if reviewed_total else 0.0
            if reviewed_total < min_reviews or false_positive_rate < rate_threshold:
                continue
            reasons = group.pop("reasons")
            predominant_reason = max(reasons, key=reasons.get) if reasons else ""
            recommendations.append(
                {
                    **group,
                    "false_positive_rate": false_positive_rate,
                    "predominant_reason": predominant_reason,
                    "recommended_action": action_by_source.get(
                        group["source_type"],
                        "Review the source configuration and collect additional field evidence.",
                    ),
                    "mode": "recommend_only",
                }
            )
        recommendations.sort(
            key=lambda item: (item["false_positive_rate"], item["false_positive_total"], item["reviewed_total"]),
            reverse=True,
        )
        return recommendations

    def get_note_template_stats(self, days: int = 30) -> Dict:
        cutoff = datetime.now() - timedelta(days=max(1, int(days or 30)))
        total_used = 0
        by_key: Dict[str, int] = {}

        for alarm in self.db.get_alarms(limit=1_000_000):
            if alarm.occurred_at < cutoff:
                continue
            workflow = alarm.data.get("workflow") if isinstance(alarm.data, dict) else {}
            if not isinstance(workflow, dict):
                continue
            template_key = str(workflow.get("note_template_key") or "").strip()
            if not template_key:
                continue
            total_used += 1
            by_key[template_key] = by_key.get(template_key, 0) + 1

        return {
            "total_used": total_used,
            "by_key": by_key,
            "period_days": days,
        }

    def get_review_stats(self, days: int = 30) -> Dict:
        cutoff = datetime.now() - timedelta(days=max(1, int(days or 30)))
        reviewed_total = 0
        false_positive_total = 0
        by_type: Dict[str, Dict[str, int]] = {}

        for alarm in self.db.get_alarms(limit=1_000_000):
            if alarm.occurred_at < cutoff:
                continue
            workflow = alarm.data.get("workflow") if isinstance(alarm.data, dict) else {}
            review = workflow.get("review") if isinstance(workflow, dict) else {}
            if not isinstance(review, dict) or not str(review.get("classification") or "").strip():
                continue
            reviewed_total += 1
            alarm_type = str(getattr(alarm.alarm_type, "value", alarm.alarm_type) or "other")
            bucket = by_type.setdefault(alarm_type, {"reviewed": 0, "false_positive": 0})
            bucket["reviewed"] += 1
            if str(review.get("classification") or "") == "false_positive":
                false_positive_total += 1
                bucket["false_positive"] += 1

        false_positive_rate = (false_positive_total / reviewed_total) if reviewed_total else 0.0
        return {
            "reviewed_total": reviewed_total,
            "false_positive_total": false_positive_total,
            "false_positive_rate": false_positive_rate,
            "by_type": by_type,
            "period_days": days,
        }

    def get_evidence_stats(self, days: int = 30) -> Dict:
        cutoff = datetime.now() - timedelta(days=max(1, int(days or 30)))
        evidence_total = 0
        alarms_with_evidence = 0
        reviewed_total = 0
        reviewed_with_evidence = 0
        by_type: Dict[str, int] = {}

        for alarm in self.db.get_alarms(limit=1_000_000):
            if alarm.occurred_at < cutoff:
                continue
            workflow = alarm.data.get("workflow") if isinstance(alarm.data, dict) else {}
            review = workflow.get("review") if isinstance(workflow, dict) else None
            is_reviewed = isinstance(review, dict) and bool(str(review.get("classification") or "").strip())
            if is_reviewed:
                reviewed_total += 1
            evidence_items = workflow.get("evidence") if isinstance(workflow, dict) else []
            if not isinstance(evidence_items, list):
                continue
            normalized_items = [item for item in evidence_items if isinstance(item, dict)]
            if not normalized_items:
                continue
            alarms_with_evidence += 1
            if is_reviewed:
                reviewed_with_evidence += 1
            evidence_total += len(normalized_items)
            for item in normalized_items:
                evidence_type = str(item.get("type") or "unknown")
                by_type[evidence_type] = by_type.get(evidence_type, 0) + 1

        return {
            "evidence_total": evidence_total,
            "alarms_with_evidence": alarms_with_evidence,
            "reviewed_total": reviewed_total,
            "reviewed_with_evidence": reviewed_with_evidence,
            "review_evidence_coverage_rate": (reviewed_with_evidence / reviewed_total) if reviewed_total else 0.0,
            "by_type": by_type,
            "period_days": days,
        }
