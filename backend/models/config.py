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
DEFAULT_ALARM_AUDIO_DIR = "./data/alarm_audio"
DEFAULT_ALARM_DISPATCH_DUE_MINUTES = 30
DEFAULT_ALARM_DISPATCH_PRIORITY = "warning"
DEFAULT_ALARM_NOTIFICATION_RETRY_ATTEMPTS = 2
DEFAULT_ALARM_NOTIFICATION_RETRY_BACKOFF_SECONDS = 0.0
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


def _normalize_alarm_audio_dir(value: Any) -> str:
    normalized = _normalize_text(value)
    return normalized or DEFAULT_ALARM_AUDIO_DIR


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


def _normalize_positive_int(value: Any, default: int) -> int:
    return max(1, _normalize_non_negative_int(value, default))


def _normalize_non_negative_float(value: Any, default: float) -> float:
    if value in (None, ""):
        return default
    try:
        normalized = float(value)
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


def normalize_auth_users(items: Any) -> List[Dict[str, Any]]:
    normalized_users: List[Dict[str, Any]] = []
    for raw_item in list(items or []):
        item = dict(raw_item or {})
        normalized_users.append(
            {
                "username": _normalize_text(item.get("username")),
                "password_hash": _normalize_text(item.get("password_hash")),
                "role": _normalize_text(item.get("role")) or "admin",
                "enabled": _normalize_enabled(item.get("enabled"), default=True),
            }
        )
    return normalized_users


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
    # This product is intentionally read-only. The flag is persisted so that
    # health/readiness evidence and field exports state the safety boundary.
    # It is normalized to True in from_dict and cannot be disabled by a site
    # configuration payload.
    monitoring_only: bool = True

    database_backend: str = "sqlite"
    database_url: str = ""
    db_path: str = "./data/monitor.db"

    model_path: str = "./assets/models/yolov8n.pt"
    fire_smoke_model_path: str = ""
    ffmpeg_path: str = ""
    visual_model_name: str = ""
    visual_model_path: str = ""
    visual_model_stage: str = ""
    visual_model_labels: List[str] = field(default_factory=list)
    visual_model_metrics_path: str = ""
    use_gpu: bool = True
    analyze_interval: float = 5.0

    enable_voice: bool = False
    enable_push: bool = True
    alarm_cooldown: int = 60
    alarm_ack_timeout_minutes: int = 30
    alarm_notification_retry_attempts: int = DEFAULT_ALARM_NOTIFICATION_RETRY_ATTEMPTS
    alarm_notification_retry_backoff_seconds: float = DEFAULT_ALARM_NOTIFICATION_RETRY_BACKOFF_SECONDS

    tts_enabled: bool = False
    voice_volume: float = 0.8
    audio_monitoring_autostart: bool = False
    audio_monitoring_interval_seconds: int = 5
    audio_monitoring_sample_seconds: int = 1

    push_webhook: str = ""
    alarm_snapshot_dir: str = DEFAULT_ALARM_SNAPSHOT_DIR
    alarm_audio_dir: str = DEFAULT_ALARM_AUDIO_DIR
    alarm_audio_preroll_seconds: int = 10
    alarm_audio_postroll_seconds: int = 15
    alarm_audio_retention_days: int = 15
    alarm_audio_max_storage_mb: int = 2048
    alarm_contacts: List[Dict[str, Any]] = field(default_factory=list)
    alarm_dispatch_rules: List[Dict[str, Any]] = field(default_factory=list)
    wechat_enabled: bool = False
    wechat_app_id: str = ""
    wechat_app_secret: str = ""
    wechat_template_id: str = ""
    wechat_miniprogram_appid: str = ""
    alarm_note_templates: List[Dict[str, str]] = field(default_factory=lambda: [dict(item) for item in DEFAULT_ALARM_NOTE_TEMPLATES])
    alarm_correlation_enabled: bool = True
    alarm_correlation_window_seconds: int = 120
    alarm_correlation_min_sources: int = 2
    alarm_correlation_require_category_match: bool = True
    alarm_delivery_require_confirmation: bool = True
    alarm_delivery_confirmation_alarm_types: List[str] = field(
        default_factory=lambda: ["fire", "smoke"]
    )
    alarm_false_positive_recommendation_min_reviews: int = 3
    alarm_false_positive_recommendation_rate: float = 0.5
    alarm_false_positive_recommendation_window_days: int = 30
    camera_offline_after_seconds: int = 30
    sensor_offline_after_seconds: int = 300
    sensor_confirmation_samples: int = 3
    sensor_recovery_samples: int = 3
    sensor_hysteresis: float = 0.0
    sensor_max_change_per_minute: float = 0.0
    sensor_filter_window: int = 5
    sensor_mad_multiplier: float = 3.5
    sensor_mad_min_delta: float = 0.0
    sensor_max_past_skew_seconds: int = 300
    sensor_max_future_skew_seconds: int = 60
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
    structured_logging_enabled: bool = False

    backup_path: str = "./backups"

    auth_enabled: bool = False
    auth_username: str = "admin"
    auth_password_hash: str = ""
    auth_users: List[Dict[str, Any]] = field(default_factory=list)
    session_secret: str = "change-this-session-secret-before-delivery"
    session_ttl_minutes: int = 480
    cors_allowed_origins: List[str] = field(default_factory=list)
    trusted_hosts: List[str] = field(default_factory=list)
    copilot_enabled: bool = True
    copilot_persist_enabled: bool = False
    copilot_allowed_roles: List[str] = field(default_factory=lambda: ["admin"])
    llm_enabled: bool = False
    llm_provider: str = ""
    llm_model: str = ""
    llm_api_key: str = ""
    llm_local_model_url: str = ""
    llm_parse_enabled: bool = False
    llm_copywriting_enabled: bool = True
    llm_timeout_seconds: float = 8.0
    inference_policy: Dict[str, Any] = field(default_factory=dict)

    created_at: datetime = field(default_factory=datetime.now)
    updated_at: datetime = field(default_factory=datetime.now)

    def _normalized_database_backend(self) -> str:
        database_backend = _normalize_text(self.database_backend).lower() or "sqlite"
        if database_backend in {"postgres", "psql"}:
            return "postgresql"
        return database_backend

    def to_dict(self, *, include_secrets: bool = True) -> Dict[str, Any]:
        return {
            "host": self.host,
            "port": self.port,
            "debug": self.debug,
            "monitoring_only": True,
            "database_backend": self._normalized_database_backend(),
            "database_url": _normalize_text(self.database_url),
            "db_path": self.db_path,
            "model_path": self.model_path,
            "fire_smoke_model_path": _normalize_text(self.fire_smoke_model_path),
            "ffmpeg_path": _normalize_text(self.ffmpeg_path),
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
            "alarm_notification_retry_attempts": _normalize_positive_int(
                self.alarm_notification_retry_attempts,
                DEFAULT_ALARM_NOTIFICATION_RETRY_ATTEMPTS,
            ),
            "alarm_notification_retry_backoff_seconds": _normalize_non_negative_float(
                self.alarm_notification_retry_backoff_seconds,
                DEFAULT_ALARM_NOTIFICATION_RETRY_BACKOFF_SECONDS,
            ),
            "tts_enabled": self.tts_enabled,
            "voice_volume": self.voice_volume,
            "audio_monitoring_autostart": bool(self.audio_monitoring_autostart),
            "audio_monitoring_interval_seconds": _normalize_positive_int(
                self.audio_monitoring_interval_seconds,
                5,
            ),
            "audio_monitoring_sample_seconds": _normalize_positive_int(
                self.audio_monitoring_sample_seconds,
                1,
            ),
            "push_webhook": self.push_webhook,
            "alarm_snapshot_dir": _normalize_alarm_snapshot_dir(self.alarm_snapshot_dir),
            "alarm_audio_dir": _normalize_alarm_audio_dir(self.alarm_audio_dir),
            "alarm_audio_preroll_seconds": _normalize_non_negative_int(self.alarm_audio_preroll_seconds, 10),
            "alarm_audio_postroll_seconds": _normalize_non_negative_int(self.alarm_audio_postroll_seconds, 15),
            "alarm_audio_retention_days": _normalize_non_negative_int(self.alarm_audio_retention_days, 15),
            "alarm_audio_max_storage_mb": _normalize_non_negative_int(self.alarm_audio_max_storage_mb, 2048),
            "alarm_contacts": normalize_alarm_contacts(self.alarm_contacts),
            "alarm_dispatch_rules": normalize_alarm_dispatch_rules(self.alarm_dispatch_rules),
            "wechat_enabled": self.wechat_enabled,
            "wechat_app_id": self.wechat_app_id,
            "wechat_app_secret": self.wechat_app_secret,
            "wechat_template_id": self.wechat_template_id,
            "wechat_miniprogram_appid": self.wechat_miniprogram_appid,
            "alarm_note_templates": [dict(item) for item in self.alarm_note_templates],
            "alarm_correlation_enabled": bool(self.alarm_correlation_enabled),
            "alarm_correlation_window_seconds": _normalize_positive_int(self.alarm_correlation_window_seconds, 120),
            "alarm_correlation_min_sources": max(2, _normalize_positive_int(self.alarm_correlation_min_sources, 2)),
            "alarm_correlation_require_category_match": bool(self.alarm_correlation_require_category_match),
            "alarm_delivery_require_confirmation": bool(self.alarm_delivery_require_confirmation),
            "alarm_delivery_confirmation_alarm_types": [
                _normalize_text(alarm_type).lower()
                for alarm_type in (self.alarm_delivery_confirmation_alarm_types or [])
                if _normalize_text(alarm_type)
            ],
            "alarm_false_positive_recommendation_min_reviews": _normalize_positive_int(
                self.alarm_false_positive_recommendation_min_reviews,
                3,
            ),
            "alarm_false_positive_recommendation_rate": min(
                1.0,
                _normalize_non_negative_float(self.alarm_false_positive_recommendation_rate, 0.5),
            ),
            "alarm_false_positive_recommendation_window_days": _normalize_positive_int(
                self.alarm_false_positive_recommendation_window_days,
                30,
            ),
            "camera_offline_after_seconds": self.camera_offline_after_seconds,
            "sensor_offline_after_seconds": self.sensor_offline_after_seconds,
            "sensor_confirmation_samples": _normalize_positive_int(self.sensor_confirmation_samples, 3),
            "sensor_recovery_samples": _normalize_positive_int(self.sensor_recovery_samples, 3),
            "sensor_hysteresis": _normalize_non_negative_float(self.sensor_hysteresis, 0.0),
            "sensor_max_change_per_minute": _normalize_non_negative_float(self.sensor_max_change_per_minute, 0.0),
            "sensor_filter_window": _normalize_positive_int(self.sensor_filter_window, 5),
            "sensor_mad_multiplier": _normalize_non_negative_float(self.sensor_mad_multiplier, 3.5),
            "sensor_mad_min_delta": _normalize_non_negative_float(self.sensor_mad_min_delta, 0.0),
            "sensor_max_past_skew_seconds": _normalize_non_negative_int(self.sensor_max_past_skew_seconds, 300),
            "sensor_max_future_skew_seconds": _normalize_non_negative_int(self.sensor_max_future_skew_seconds, 60),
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
            "structured_logging_enabled": bool(self.structured_logging_enabled),
            "backup_path": self.backup_path,
            "auth_enabled": self.auth_enabled,
            "auth_username": self.auth_username,
            "auth_password_hash": self.auth_password_hash,
            "auth_users": normalize_auth_users(self.auth_users),
            "session_secret": self.session_secret,
            "session_ttl_minutes": self.session_ttl_minutes,
            "cors_allowed_origins": list(self.cors_allowed_origins),
            "trusted_hosts": list(self.trusted_hosts),
            "copilot_enabled": bool(self.copilot_enabled),
            "copilot_persist_enabled": bool(self.copilot_persist_enabled),
            "copilot_allowed_roles": [
                str(role).strip()
                for role in (self.copilot_allowed_roles or [])
                if str(role).strip()
            ],
            "llm_enabled": bool(self.llm_enabled),
            "llm_provider": _normalize_text(self.llm_provider),
            "llm_model": _normalize_text(self.llm_model),
            "llm_api_key": _normalize_text(self.llm_api_key) if include_secrets else "",
            "llm_api_key_set": bool(_normalize_text(self.llm_api_key)),
            "llm_local_model_url": _normalize_text(self.llm_local_model_url),
            "llm_parse_enabled": bool(self.llm_parse_enabled),
            "llm_copywriting_enabled": bool(self.llm_copywriting_enabled),
            "llm_timeout_seconds": _normalize_non_negative_float(self.llm_timeout_seconds, 8.0) or 8.0,
            "inference_policy": dict(self.inference_policy or {}),
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(include_secrets=True), indent=2, ensure_ascii=False)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "SystemConfig":
        normalized = dict(data)
        # Do not allow a configuration import to turn this monitoring-only
        # product into a control plane. Keep the explicit capability visible
        # in exported configuration while making it immutable.
        normalized["monitoring_only"] = True
        now = datetime.now()
        normalized["created_at"] = _parse_datetime(normalized.get("created_at"), now)
        normalized["updated_at"] = _parse_datetime(normalized.get("updated_at"), now)
        normalized["cors_allowed_origins"] = list(normalized.get("cors_allowed_origins") or [])
        normalized["trusted_hosts"] = list(normalized.get("trusted_hosts") or [])
        database_backend = _normalize_text(normalized.get("database_backend")).lower() or "sqlite"
        if database_backend in {"postgres", "psql"}:
            database_backend = "postgresql"
        normalized["database_backend"] = database_backend
        normalized["database_url"] = _normalize_text(normalized.get("database_url"))
        normalized["copilot_enabled"] = _normalize_enabled(normalized.get("copilot_enabled"), default=True)
        normalized["copilot_persist_enabled"] = _normalize_enabled(
            normalized.get("copilot_persist_enabled"),
            default=False,
        )
        normalized["copilot_allowed_roles"] = [
            _normalize_text(role)
            for role in list(normalized.get("copilot_allowed_roles") or ["admin"])
            if _normalize_text(role)
        ] or ["admin"]
        normalized["llm_enabled"] = _normalize_enabled(normalized.get("llm_enabled"), default=False)
        normalized["llm_provider"] = _normalize_text(normalized.get("llm_provider"))
        normalized["llm_model"] = _normalize_text(normalized.get("llm_model"))
        normalized["llm_api_key"] = _normalize_text(normalized.get("llm_api_key"))
        normalized["llm_local_model_url"] = _normalize_text(normalized.get("llm_local_model_url"))
        normalized["llm_parse_enabled"] = _normalize_enabled(normalized.get("llm_parse_enabled"), default=False)
        normalized["llm_copywriting_enabled"] = _normalize_enabled(normalized.get("llm_copywriting_enabled"), default=True)
        normalized["llm_timeout_seconds"] = _normalize_non_negative_float(normalized.get("llm_timeout_seconds"), 8.0) or 8.0
        normalized["inference_policy"] = dict(normalized.get("inference_policy") or {})
        normalized["audio_monitoring_autostart"] = _normalize_enabled(
            normalized.get("audio_monitoring_autostart"),
            default=False,
        )
        normalized["audio_monitoring_interval_seconds"] = _normalize_positive_int(
            normalized.get("audio_monitoring_interval_seconds"),
            5,
        )
        normalized["audio_monitoring_sample_seconds"] = _normalize_positive_int(
            normalized.get("audio_monitoring_sample_seconds"),
            1,
        )
        normalized["alarm_snapshot_dir"] = _normalize_alarm_snapshot_dir(normalized.get("alarm_snapshot_dir"))
        normalized["alarm_audio_dir"] = _normalize_alarm_audio_dir(normalized.get("alarm_audio_dir"))
        normalized["alarm_audio_preroll_seconds"] = _normalize_non_negative_int(
            normalized.get("alarm_audio_preroll_seconds"),
            10,
        )
        normalized["alarm_audio_postroll_seconds"] = _normalize_non_negative_int(
            normalized.get("alarm_audio_postroll_seconds"),
            15,
        )
        normalized["alarm_audio_retention_days"] = _normalize_non_negative_int(
            normalized.get("alarm_audio_retention_days"),
            15,
        )
        normalized["alarm_audio_max_storage_mb"] = _normalize_non_negative_int(
            normalized.get("alarm_audio_max_storage_mb"),
            2048,
        )
        normalized["alarm_notification_retry_attempts"] = _normalize_positive_int(
            normalized.get("alarm_notification_retry_attempts"),
            DEFAULT_ALARM_NOTIFICATION_RETRY_ATTEMPTS,
        )
        normalized["alarm_notification_retry_backoff_seconds"] = _normalize_non_negative_float(
            normalized.get("alarm_notification_retry_backoff_seconds"),
            DEFAULT_ALARM_NOTIFICATION_RETRY_BACKOFF_SECONDS,
        )
        normalized["alarm_contacts"] = normalize_alarm_contacts(normalized.get("alarm_contacts") or [])
        normalized["alarm_dispatch_rules"] = normalize_alarm_dispatch_rules(normalized.get("alarm_dispatch_rules") or [])
        normalized["auth_users"] = normalize_auth_users(normalized.get("auth_users") or [])
        normalized["alarm_note_templates"] = [dict(item) for item in (normalized.get("alarm_note_templates") or DEFAULT_ALARM_NOTE_TEMPLATES)]
        normalized["alarm_correlation_enabled"] = _normalize_enabled(normalized.get("alarm_correlation_enabled"), default=True)
        normalized["alarm_correlation_window_seconds"] = _normalize_positive_int(
            normalized.get("alarm_correlation_window_seconds"),
            120,
        )
        normalized["alarm_correlation_min_sources"] = max(2, _normalize_positive_int(
            normalized.get("alarm_correlation_min_sources"),
            2,
        ))
        normalized["alarm_correlation_require_category_match"] = _normalize_enabled(
            normalized.get("alarm_correlation_require_category_match"),
            default=True,
        )
        normalized["alarm_delivery_require_confirmation"] = _normalize_enabled(
            normalized.get("alarm_delivery_require_confirmation"),
            default=True,
        )
        normalized["alarm_delivery_confirmation_alarm_types"] = [
            _normalize_text(alarm_type).lower()
            for alarm_type in list(normalized.get("alarm_delivery_confirmation_alarm_types") or ["fire", "smoke"])
            if _normalize_text(alarm_type)
        ]
        normalized["alarm_false_positive_recommendation_min_reviews"] = _normalize_positive_int(
            normalized.get("alarm_false_positive_recommendation_min_reviews"),
            3,
        )
        normalized["alarm_false_positive_recommendation_rate"] = min(
            1.0,
            _normalize_non_negative_float(normalized.get("alarm_false_positive_recommendation_rate"), 0.5),
        )
        normalized["alarm_false_positive_recommendation_window_days"] = _normalize_positive_int(
            normalized.get("alarm_false_positive_recommendation_window_days"),
            30,
        )
        normalized["visual_model_labels"] = list(normalized.get("visual_model_labels") or [])
        normalized["visual_model_stage"] = _normalize_text(normalized.get("visual_model_stage"))
        normalized["fire_smoke_model_path"] = _normalize_text(normalized.get("fire_smoke_model_path"))
        normalized["ffmpeg_path"] = _normalize_text(normalized.get("ffmpeg_path"))
        normalized["structured_logging_enabled"] = _normalize_enabled(
            normalized.get("structured_logging_enabled"),
            default=False,
        )
        normalized["water_acceptance_report_retention_count"] = _normalize_non_negative_int(
            normalized.get("water_acceptance_report_retention_count"),
            DEFAULT_WATER_ACCEPTANCE_REPORT_RETENTION_COUNT,
        )
        normalized["sensor_confirmation_samples"] = _normalize_positive_int(
            normalized.get("sensor_confirmation_samples"),
            3,
        )
        normalized["sensor_recovery_samples"] = _normalize_positive_int(
            normalized.get("sensor_recovery_samples"),
            3,
        )
        normalized["sensor_hysteresis"] = _normalize_non_negative_float(
            normalized.get("sensor_hysteresis"),
            0.0,
        )
        normalized["sensor_max_change_per_minute"] = _normalize_non_negative_float(
            normalized.get("sensor_max_change_per_minute"),
            0.0,
        )
        normalized["sensor_filter_window"] = _normalize_positive_int(
            normalized.get("sensor_filter_window"),
            5,
        )
        normalized["sensor_mad_multiplier"] = _normalize_non_negative_float(
            normalized.get("sensor_mad_multiplier"),
            3.5,
        )
        normalized["sensor_mad_min_delta"] = _normalize_non_negative_float(
            normalized.get("sensor_mad_min_delta"),
            0.0,
        )
        normalized["sensor_max_past_skew_seconds"] = _normalize_non_negative_int(
            normalized.get("sensor_max_past_skew_seconds"),
            300,
        )
        normalized["sensor_max_future_skew_seconds"] = _normalize_non_negative_int(
            normalized.get("sensor_max_future_skew_seconds"),
            60,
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
