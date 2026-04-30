"""
System configuration model.
"""

from dataclasses import dataclass, field
from datetime import datetime
import json
from pathlib import Path
from typing import Any, Dict, List


DEFAULT_ALARM_NOTE_TEMPLATES = [
    {"key": "power_reset", "label": "断电重启", "note": "已执行断电重启并观察恢复情况。"},
    {"key": "check_network", "label": "检查网络", "note": "已检查网络链路和交换机端口。"},
    {"key": "onsite_confirmed", "label": "现场确认", "note": "现场已确认原因并完成处置。"},
]

DEFAULT_ALARM_SNAPSHOT_DIR = "./data/alarm_snapshots"
DEFAULT_ALARM_DISPATCH_DUE_MINUTES = 30
DEFAULT_ALARM_DISPATCH_PRIORITY = "warning"
DEFAULT_WATER_ACCEPTANCE_REPORT_RETENTION_COUNT = 20


def _parse_datetime(value: Any, fallback: datetime) -> datetime:
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            return fallback
    return fallback


def _normalize_text(value: Any) -> str:
    return str(value or "").strip()


def _normalize_alarm_snapshot_dir(value: Any) -> str:
    normalized = _normalize_text(value)
    return normalized or DEFAULT_ALARM_SNAPSHOT_DIR


def _normalize_due_minutes(value: Any) -> int:
    if value in (None, ""):
        return DEFAULT_ALARM_DISPATCH_DUE_MINUTES
    try:
        return int(value)
    except (TypeError, ValueError):
        return DEFAULT_ALARM_DISPATCH_DUE_MINUTES


def _normalize_non_negative_int(value: Any, default: int) -> int:
    if value in (None, ""):
        return default
    try:
        normalized = int(value)
    except (TypeError, ValueError):
        return default
    return normalized if normalized >= 0 else default


def _normalize_enabled(value: Any, default: bool = True) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    return str(value).strip().lower() not in {"", "0", "false", "no", "off"}


def _normalize_contact_ids(value: Any) -> List[str]:
    if isinstance(value, list):
        raw_items = value
    elif value in (None, ""):
        raw_items = []
    else:
        raw_items = [value]

    result: List[str] = []
    for item in raw_items:
        normalized = _normalize_text(item)
        if normalized and normalized not in result:
            result.append(normalized)
    return result


def normalize_alarm_contacts(items: Any) -> List[Dict[str, Any]]:
    normalized_contacts: List[Dict[str, Any]] = []
    for raw_item in list(items or []):
        item = dict(raw_item or {})
        normalized_contacts.append(
            {
                "id": _normalize_text(item.get("id")),
                "name": _normalize_text(item.get("name")),
                "role": _normalize_text(item.get("role")),
                "webhook_url": _normalize_text(item.get("webhook_url")),
                "wechat_openid": _normalize_text(item.get("wechat_openid")),
                "enabled": _normalize_enabled(item.get("enabled"), default=True),
            }
        )
    return normalized_contacts


def normalize_alarm_dispatch_rules(items: Any) -> List[Dict[str, Any]]:
    normalized_rules: List[Dict[str, Any]] = []
    for raw_item in list(items or []):
        item = dict(raw_item or {})
        priority = _normalize_text(item.get("priority")) or DEFAULT_ALARM_DISPATCH_PRIORITY
        normalized_rules.append(
            {
                "id": _normalize_text(item.get("id")),
                "name": _normalize_text(item.get("name")),
                "alarm_type": _normalize_text(item.get("alarm_type")),
                "room": _normalize_text(item.get("room")),
                "source_type": _normalize_text(item.get("source_type")),
                "contact_ids": _normalize_contact_ids(item.get("contact_ids")),
                "priority": priority,
                "due_minutes": _normalize_due_minutes(item.get("due_minutes")),
                "enabled": _normalize_enabled(item.get("enabled"), default=True),
            }
        )
    return normalized_rules


def validate_alarm_delivery_config(contacts: List[Dict[str, Any]], rules: List[Dict[str, Any]]) -> None:
    seen_contact_ids = set()
    enabled_contact_ids = set()

    for contact in contacts:
        contact_id = contact["id"]
        if not contact_id:
            raise ValueError("Alarm contact id is required.")
        if contact_id in seen_contact_ids:
            raise ValueError(f"Duplicate alarm contact id: {contact_id}")
        seen_contact_ids.add(contact_id)
        if contact["enabled"]:
            if not contact["webhook_url"]:
                raise ValueError(f"Enabled alarm contact '{contact_id}' requires a webhook URL.")
            enabled_contact_ids.add(contact_id)

    seen_rule_ids = set()
    for rule in rules:
        rule_id = rule["id"]
        if not rule_id:
            raise ValueError("Alarm dispatch rule id is required.")
        if rule_id in seen_rule_ids:
            raise ValueError(f"Duplicate alarm dispatch rule id: {rule_id}")
        seen_rule_ids.add(rule_id)

        if not rule["enabled"]:
            continue

        if rule["due_minutes"] < 1:
            raise ValueError(f"Alarm dispatch rule '{rule_id}' requires due_minutes >= 1.")
        if not rule["contact_ids"]:
            raise ValueError(f"Alarm dispatch rule '{rule_id}' requires at least one contact.")

        missing_contact_ids = [contact_id for contact_id in rule["contact_ids"] if contact_id not in enabled_contact_ids]
        if missing_contact_ids:
            missing = ", ".join(missing_contact_ids)
            raise ValueError(f"Alarm dispatch rule '{rule_id}' references unavailable contacts: {missing}")


@dataclass
class SystemConfig:
    """Application runtime configuration."""

    host: str = "0.0.0.0"
    port: int = 8000
    debug: bool = False

    db_path: str = "./data/monitor.db"

    model_path: str = "./assets/models/yolov8n.pt"
    fire_smoke_model_path: str = ""
    visual_model_name: str = ""
    visual_model_path: str = ""
    visual_model_stage: str = ""
    visual_model_labels: List[str] = field(default_factory=list)
    visual_model_metrics_path: str = ""
    use_gpu: bool = True
    analyze_interval: float = 5.0

    enable_voice: bool = True
    enable_push: bool = True
    alarm_cooldown: int = 60
    alarm_ack_timeout_minutes: int = 30

    tts_enabled: bool = False
    voice_volume: float = 0.8

    push_webhook: str = ""
    alarm_snapshot_dir: str = DEFAULT_ALARM_SNAPSHOT_DIR
    alarm_contacts: List[Dict[str, Any]] = field(default_factory=list)
    alarm_dispatch_rules: List[Dict[str, Any]] = field(default_factory=list)
    wechat_enabled: bool = False
    wechat_app_id: str = ""
    wechat_app_secret: str = ""
    wechat_template_id: str = ""
    wechat_miniprogram_appid: str = ""
    alarm_note_templates: List[Dict[str, str]] = field(default_factory=lambda: [dict(item) for item in DEFAULT_ALARM_NOTE_TEMPLATES])
    camera_offline_after_seconds: int = 30
    sensor_offline_after_seconds: int = 300
    gateway_offline_after_seconds: int = 300
    gateway_poll_interval_seconds: int = 30
    disk_free_warning_gb: float = 5.0
    operations_check_interval_seconds: int = 30
    diagnostics_retention_count: int = 20
    diagnostics_retention_days: int = 30
    water_acceptance_report_retention_count: int = DEFAULT_WATER_ACCEPTANCE_REPORT_RETENTION_COUNT
    watchboard_page_size: int = 4
    watchboard_rotation_seconds: int = 8
    watchboard_priority_mode: str = "risk_first"
    watchboard_group_mode: str = "all"
    watchboard_filter_mode: str = "all"
    watchboard_risk_type_filter: str = "all"
    watchboard_saved_room: str = ""

    log_level: str = "INFO"
    log_path: str = "./logs"
    log_max_mb: int = 10
    log_backup_count: int = 10

    backup_path: str = "./backups"

    auth_enabled: bool = False
    auth_username: str = "admin"
    auth_password_hash: str = ""
    session_secret: str = "change-this-session-secret-before-delivery"
    session_ttl_minutes: int = 480
    cors_allowed_origins: List[str] = field(default_factory=list)
    trusted_hosts: List[str] = field(default_factory=list)

    created_at: datetime = field(default_factory=datetime.now)
    updated_at: datetime = field(default_factory=datetime.now)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "host": self.host,
            "port": self.port,
            "debug": self.debug,
            "db_path": self.db_path,
            "model_path": self.model_path,
            "fire_smoke_model_path": _normalize_text(self.fire_smoke_model_path),
            "visual_model_name": self.visual_model_name,
            "visual_model_path": self.visual_model_path,
            "visual_model_stage": self.visual_model_stage,
            "visual_model_labels": list(self.visual_model_labels),
            "visual_model_metrics_path": self.visual_model_metrics_path,
            "use_gpu": self.use_gpu,
            "analyze_interval": self.analyze_interval,
            "enable_voice": self.enable_voice,
            "enable_push": self.enable_push,
            "alarm_cooldown": self.alarm_cooldown,
            "alarm_ack_timeout_minutes": self.alarm_ack_timeout_minutes,
            "tts_enabled": self.tts_enabled,
            "voice_volume": self.voice_volume,
            "push_webhook": self.push_webhook,
            "alarm_snapshot_dir": _normalize_alarm_snapshot_dir(self.alarm_snapshot_dir),
            "alarm_contacts": normalize_alarm_contacts(self.alarm_contacts),
            "alarm_dispatch_rules": normalize_alarm_dispatch_rules(self.alarm_dispatch_rules),
            "wechat_enabled": self.wechat_enabled,
            "wechat_app_id": self.wechat_app_id,
            "wechat_app_secret": self.wechat_app_secret,
            "wechat_template_id": self.wechat_template_id,
            "wechat_miniprogram_appid": self.wechat_miniprogram_appid,
            "alarm_note_templates": [dict(item) for item in self.alarm_note_templates],
            "camera_offline_after_seconds": self.camera_offline_after_seconds,
            "sensor_offline_after_seconds": self.sensor_offline_after_seconds,
            "gateway_offline_after_seconds": self.gateway_offline_after_seconds,
            "gateway_poll_interval_seconds": self.gateway_poll_interval_seconds,
            "disk_free_warning_gb": self.disk_free_warning_gb,
            "operations_check_interval_seconds": self.operations_check_interval_seconds,
            "diagnostics_retention_count": self.diagnostics_retention_count,
            "diagnostics_retention_days": self.diagnostics_retention_days,
            "water_acceptance_report_retention_count": _normalize_non_negative_int(
                self.water_acceptance_report_retention_count,
                DEFAULT_WATER_ACCEPTANCE_REPORT_RETENTION_COUNT,
            ),
            "watchboard_page_size": self.watchboard_page_size,
            "watchboard_rotation_seconds": self.watchboard_rotation_seconds,
            "watchboard_priority_mode": self.watchboard_priority_mode,
            "watchboard_group_mode": self.watchboard_group_mode,
            "watchboard_filter_mode": self.watchboard_filter_mode,
            "watchboard_risk_type_filter": self.watchboard_risk_type_filter,
            "watchboard_saved_room": self.watchboard_saved_room,
            "log_level": self.log_level,
            "log_path": self.log_path,
            "log_max_mb": self.log_max_mb,
            "log_backup_count": self.log_backup_count,
            "backup_path": self.backup_path,
            "auth_enabled": self.auth_enabled,
            "auth_username": self.auth_username,
            "auth_password_hash": self.auth_password_hash,
            "session_secret": self.session_secret,
            "session_ttl_minutes": self.session_ttl_minutes,
            "cors_allowed_origins": list(self.cors_allowed_origins),
            "trusted_hosts": list(self.trusted_hosts),
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2, ensure_ascii=False)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "SystemConfig":
        normalized = dict(data)
        now = datetime.now()
        normalized["created_at"] = _parse_datetime(normalized.get("created_at"), now)
        normalized["updated_at"] = _parse_datetime(normalized.get("updated_at"), now)
        normalized["cors_allowed_origins"] = list(normalized.get("cors_allowed_origins") or [])
        normalized["trusted_hosts"] = list(normalized.get("trusted_hosts") or [])
        normalized["alarm_snapshot_dir"] = _normalize_alarm_snapshot_dir(normalized.get("alarm_snapshot_dir"))
        normalized["alarm_contacts"] = normalize_alarm_contacts(normalized.get("alarm_contacts") or [])
        normalized["alarm_dispatch_rules"] = normalize_alarm_dispatch_rules(normalized.get("alarm_dispatch_rules") or [])
        normalized["alarm_note_templates"] = [dict(item) for item in (normalized.get("alarm_note_templates") or DEFAULT_ALARM_NOTE_TEMPLATES)]
        normalized["visual_model_labels"] = list(normalized.get("visual_model_labels") or [])
        normalized["visual_model_stage"] = _normalize_text(normalized.get("visual_model_stage"))
        normalized["fire_smoke_model_path"] = _normalize_text(normalized.get("fire_smoke_model_path"))
        normalized["water_acceptance_report_retention_count"] = _normalize_non_negative_int(
            normalized.get("water_acceptance_report_retention_count"),
            DEFAULT_WATER_ACCEPTANCE_REPORT_RETENTION_COUNT,
        )
        allowed_fields = set(cls.__dataclass_fields__.keys())
        filtered = {key: value for key, value in normalized.items() if key in allowed_fields}
        return cls(**filtered)

    @classmethod
    def from_json(cls, json_str: str) -> "SystemConfig":
        return cls.from_dict(json.loads(json_str))

    def save(self, filepath: str):
        path = Path(filepath)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.updated_at = datetime.now()
        path.write_text(self.to_json(), encoding="utf-8")

    @classmethod
    def load(cls, filepath: str) -> "SystemConfig":
        path = Path(filepath)
        if not path.exists():
            return cls()
        return cls.from_json(path.read_text(encoding="utf-8-sig"))
