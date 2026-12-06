from __future__ import annotations

import argparse
import json
import os
import sys
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.core.deployment import collect_delivery_readiness
from backend.models.config import SystemConfig
from backend.models.model_registry import (
    describe_visual_model_activation_readiness,
    load_visual_model_registry,
)
from backend.core.gateway_adapter import validate_gateway_protocol_plugin_package
from backend.services.alarm_service import AlarmService
from backend.services.database import DatabaseService, normalize_database_backend

EXTERNAL_ROI_REPLAY_REPORT_FILENAME = "external-roi-service-replay-report.json"
FIELD_ENHANCED_ACCEPTANCE_REPORT_FILENAME = "field-enhanced-acceptance-report.json"
FIELD_RESOURCE_CLOSURE_MANIFEST_FILENAME = "field-resource-closure-manifest.json"
FIELD_CONFIGURATION_AUDIT_FILENAME = "field-configuration-audit.json"
FIELD_CLOSURE_PACK_FILENAME = "field-closure-pack-latest.json"
FIELD_CLOSURE_SUBMISSION_VALIDATION_FILENAME = "field-closure-submission-validation-latest.json"
P1_RECOGNITION_READINESS_FILENAME = "p1-recognition-readiness.json"
P1_FIELD_CLOSURE_TASKS_FILENAME = "p1-field-closure-tasks.json"
P2_OPERATIONS_READINESS_FILENAME = "p2-operations-readiness.json"
POSTGRESQL_RUNTIME_SMOKE_REPORT_FILENAME = "postgresql-runtime-smoke-report.json"
POSTGRESQL_MIGRATION_MANIFEST_FILENAME = "manifest.json"
POSTGRESQL_CUTOVER_DRILL_REPORT_FILENAME = "postgresql-cutover-drill-latest.json"
OPERATIONS_ACCEPTANCE_REPORT_FILENAME = "operations-acceptance-latest.json"
SHADOW_VALIDATION_REPORT_FILENAME = "shadow-evaluation-validation-latest.json"
ROLLBACK_DRILL_REPORT_FILENAME = "visual-model-rollback-drill-latest.json"
POSTGRESQL_REQUIRED_CORE_TABLES = {
    "asset_sites",
    "asset_rooms",
    "asset_records",
    "visual_model_release_records",
    "alarms",
    "work_orders",
    "notification_events",
    "audit_events",
    "ops_health_refresh_jobs",
}
POSTGRESQL_RUNTIME_SMOKE_REQUIRED_TABLES = POSTGRESQL_REQUIRED_CORE_TABLES


def _utc_timestamp() -> str:
    return datetime.now(UTC).strftime("%Y%m%d-%H%M%SZ")


def _load_config(config_path: str | Path) -> SystemConfig:
    path = Path(config_path)
    return SystemConfig.load(str(path)) if path.exists() else SystemConfig()


def _path_exists(value: Any) -> bool:
    raw = str(value or "").strip()
    return bool(raw) and Path(raw).exists()


def _project_root_from_config_path(config_path: str | Path) -> Path:
    config_file = Path(config_path).resolve()
    return config_file.parent.parent if config_file.parent.name.lower() == "config" else config_file.parent


def _load_json_dict(path: str | Path | None) -> dict:
    if not path:
        return {}
    candidate = Path(path)
    if not candidate.exists():
        return {}
    try:
        payload = json.loads(candidate.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _resolve_runtime_path(project_root: Path, raw_path: str) -> Path:
    candidate = Path(str(raw_path or "").strip())
    if candidate.is_absolute():
        return candidate.resolve()
    return (project_root / candidate).resolve()


def _collect_alarm_closure_stats(config: SystemConfig, project_root: Path, days: int = 30) -> dict:
    backend = normalize_database_backend(str(getattr(config, "database_backend", "sqlite") or "sqlite"))
    result = {
        "available": False,
        "reason": "",
        "period_days": int(days or 30),
        "total": 0,
        "pending": 0,
        "reviewed_total": 0,
        "review_coverage_rate": 0.0,
        "false_positive_total": 0,
        "false_positive_rate": 0.0,
        "evidence_total": 0,
        "alarms_with_evidence": 0,
        "reviewed_with_evidence": 0,
        "review_evidence_coverage_rate": 0.0,
    }

    db_path = _resolve_runtime_path(project_root, getattr(config, "db_path", "./data/monitor.db") or "./data/monitor.db")
    database_url = str(getattr(config, "database_url", "") or "").strip()
    if backend == "sqlite" and not db_path.exists():
        result["reason"] = f"sqlite database not found: {db_path}"
        return result
    if backend == "postgresql" and not database_url:
        result["reason"] = "postgresql database_url is not configured"
        return result
    if backend == "postgresql" and str(os.environ.get("MONITOR_POSTGRESQL_LIVE_CHECK", "")).strip().lower() not in {"1", "true", "yes", "on"}:
        result["reason"] = "postgresql alarm stats require MONITOR_POSTGRESQL_LIVE_CHECK=1"
        return result

    try:
        db = DatabaseService(
            str(db_path),
            database_backend=backend,
            database_url=database_url,
        )
        stats = AlarmService(db).get_stats(days=days)
    except Exception as exc:
        result["reason"] = str(exc)
        return result

    review = stats.get("review") if isinstance(stats.get("review"), dict) else {}
    evidence = stats.get("evidence") if isinstance(stats.get("evidence"), dict) else {}
    result.update(
        {
            "available": True,
            "reason": "",
            "period_days": int(stats.get("period_days") or days or 30),
            "total": int(stats.get("total") or 0),
            "pending": int(stats.get("pending") or 0),
            "reviewed_total": int(review.get("reviewed_total") or 0),
            "review_coverage_rate": (
                int(review.get("reviewed_total") or 0) / int(stats.get("total") or 0)
                if int(stats.get("total") or 0) > 0
                else 0.0
            ),
            "false_positive_total": int(review.get("false_positive_total") or 0),
            "false_positive_rate": float(review.get("false_positive_rate") or 0.0),
            "evidence_total": int(evidence.get("evidence_total") or 0),
            "alarms_with_evidence": int(evidence.get("alarms_with_evidence") or 0),
            "reviewed_with_evidence": int(evidence.get("reviewed_with_evidence") or 0),
            "review_evidence_coverage_rate": float(evidence.get("review_evidence_coverage_rate") or 0.0),
        }
    )
    return result


def _collect_gateway_protocol_validation() -> dict:
    plugin_dir = str(os.environ.get("MONITOR_GATEWAY_PROTOCOL_PLUGIN_DIR", "") or "").strip()
    if not plugin_dir:
        field_report_path = _latest_named_report(PROJECT_ROOT / "logs", FIELD_ENHANCED_ACCEPTANCE_REPORT_FILENAME)
        field_report = _load_json_dict(field_report_path)
        steps = list(field_report.get("steps") or []) if isinstance(field_report.get("steps"), list) else []
        step = next((item for item in steps if item.get("id") == "gateway_protocol_validation"), {})
        payload = step.get("payload") if isinstance(step.get("payload"), dict) else {}
        if step.get("status") == "pass" and payload.get("ok") is True:
            result = dict(payload)
            result["configured"] = bool(result.get("plugin_dir"))
            result["checked_at"] = datetime.now(UTC).isoformat()
            result["reused_from"] = str(field_report_path or "")
            return result
        return {
            "configured": False,
            "ok": False,
            "plugin_dir": "",
            "manifest_count": 0,
            "runtime_loading_enabled": False,
            "descriptors": [],
            "manifests": [],
            "errors": [{"manifest": "", "error": "MONITOR_GATEWAY_PROTOCOL_PLUGIN_DIR is not configured."}],
            "checked_at": datetime.now(UTC).isoformat(),
        }
    try:
        result = validate_gateway_protocol_plugin_package(plugin_dir)
    except Exception as exc:
        result = {
            "ok": False,
            "plugin_dir": plugin_dir,
            "manifest_count": 0,
            "runtime_loading_enabled": str(os.environ.get("MONITOR_GATEWAY_PROTOCOL_PLUGIN_ALLOW_CODE", "")).strip().lower()
            in {"1", "true", "yes", "on"},
            "descriptors": [],
            "manifests": [],
            "errors": [{"manifest": "", "error": str(exc)}],
        }
    result["configured"] = True
    result["checked_at"] = datetime.now(UTC).isoformat()
    return result


def _summarize_field_enhanced_acceptance(report: dict, report_path: Path | None) -> dict:
    summary = report.get("summary") if isinstance(report.get("summary"), dict) else {}
    steps = list(report.get("steps") or []) if isinstance(report.get("steps"), list) else []

    counts = {"pass": 0, "warn": 0, "fail": 0, "external_required": 0}
    for status in counts:
        if status in summary:
            counts[status] = int(summary.get(status) or 0)
    if not any(counts.values()) and steps:
        for step in steps:
            status = str(step.get("status") or "")
            if status in counts:
                counts[status] += 1

    report_exists = report_path is not None and bool(report)
    return {
        "report_path": str(report_path or ""),
        "report_exists": report_exists,
        "ready": bool(report.get("ready")) if report_exists else False,
        "field_ready": bool(report.get("field_ready")) if report_exists else False,
        "external_required": bool(report.get("external_required")) if report_exists else True,
        "pass": counts["pass"],
        "warn": counts["warn"],
        "fail": counts["fail"],
        "external_required_count": counts["external_required"],
        "step_count": len(steps),
    }


def _summarize_field_resource_closure(report: dict, report_path: Path | None) -> dict:
    summary = report.get("summary") if isinstance(report.get("summary"), dict) else {}
    report_exists = report_path is not None and bool(report)
    return {
        "report_path": str(report_path or ""),
        "report_exists": report_exists,
        "ready": bool(report.get("ready")) if report_exists else False,
        "pass": int(summary.get("pass") or 0),
        "warn": int(summary.get("warn") or 0),
        "fail": int(summary.get("fail") or 0),
        "external_required": int(summary.get("external_required") or 0),
    }


def _latest_named_report(root: Path, filename: str) -> Path | None:
    if not root.exists():
        return None
    candidates = [path for path in root.rglob(filename) if path.is_file()]
    if not candidates:
        return None
    return max(candidates, key=lambda path: (path.stat().st_mtime, str(path)))


def _latest_postgresql_migration_manifest(project_root: Path) -> Path | None:
    candidates = [
        project_root / "data" / "migration-postgresql" / POSTGRESQL_MIGRATION_MANIFEST_FILENAME,
        project_root / "logs" / "postgresql-migration" / POSTGRESQL_MIGRATION_MANIFEST_FILENAME,
    ]
    existing = [path for path in candidates if path.exists() and path.is_file()]
    if existing:
        return max(existing, key=lambda path: (path.stat().st_mtime, str(path)))
    return _latest_named_report(project_root / "logs", POSTGRESQL_MIGRATION_MANIFEST_FILENAME)


def _has_rollback_candidate(registry: dict) -> bool:
    active_model = str(registry.get("active_model") or "").strip()
    return any(
        str(item.get("model_name") or "").strip()
        and str(item.get("model_name") or "").strip() != active_model
        for item in list(registry.get("activation_history") or [])
    )


def _append_issue(issues: list[dict], check: str, message: str) -> None:
    issues.append({"check": check, "message": message})


def _append_warning(warnings: list[dict], check: str, message: str) -> None:
    warnings.append({"check": check, "message": message})


def _phase_item(item_id: str, label: str, status: str, evidence: str, detail: str = "") -> dict:
    return {
        "id": item_id,
        "label": label,
        "status": status,
        "evidence": evidence,
        "detail": detail,
    }


def _phase_status(items: list[dict]) -> str:
    statuses = {str(item.get("status") or "") for item in items}
    if "fail" in statuses:
        return "fail"
    if "external_required" in statuses:
        return "external_required"
    if "warn" in statuses:
        return "warn"
    return "pass"


def _build_phase_delivery_status(checks: dict, issues: list[dict], warnings: list[dict]) -> dict:
    issue_checks = {str(item.get("check") or "") for item in issues}
    warning_checks = {str(item.get("check") or "") for item in warnings}

    def check_status(key: str, *, external_when_missing: bool = False, warn_when_missing: bool = False) -> str:
        if key in issue_checks:
            return "fail"
        value = checks.get(key)
        if value is True:
            return "pass"
        if value is None and external_when_missing:
            return "external_required"
        if value is False and external_when_missing:
            return "external_required"
        if value is False and warn_when_missing:
            return "warn"
        if key in warning_checks:
            return "warn"
        return "pass" if value not in {False, None, ""} else "warn"

    postgresql_cutover_drill_status = "pass"
    if checks.get("database_backend") == "postgresql" or checks.get("postgresql_cutover_drill_report_exists"):
        postgresql_cutover_drill_status = check_status("postgresql_cutover_drill_ready", warn_when_missing=True)

    phase_items = {
        "phase1_baseline": [
            _phase_item("field_resource_closure_manifest_exists", "Field resource closure manifest", check_status("field_resource_closure_manifest_exists", warn_when_missing=True), str(checks.get("field_resource_closure_manifest_path") or "")),
            _phase_item("field_enhanced_acceptance_report_exists", "Field enhanced acceptance drill report", check_status("field_enhanced_acceptance_report_exists", warn_when_missing=True), str(checks.get("field_enhanced_acceptance_report_path") or "")),
            _phase_item("preflight_ready", "交付预检基线", check_status("preflight_ready"), "collect_delivery_readiness"),
            _phase_item("metrics_path_exists", "模型评估基线", check_status("metrics_path_exists"), str(checks.get("metrics_path") or "")),
            _phase_item("field_replay_report_exists", "ROI 样本回放基线", check_status("field_replay_report_exists"), str(checks.get("field_replay_report_path") or "")),
            _phase_item("field_coverage_report_exists", "现场样本清单和覆盖报告", check_status("field_coverage_report_exists"), str(checks.get("field_coverage_report_path") or "")),
        ],
        "phase2_roi_stability": [
            _phase_item("p1_recognition_ready", "P1 recognition readiness", check_status("p1_recognition_ready", warn_when_missing=True), str(checks.get("p1_recognition_readiness_path") or "")),
            _phase_item("p2_operations_ready", "P2 operations readiness", check_status("p2_operations_ready", warn_when_missing=True), str(checks.get("p2_operations_readiness_path") or "")),
            _phase_item("field_replay_report_exists", "ROI 回放评测报告", check_status("field_replay_report_exists"), str(checks.get("field_replay_report_path") or "")),
            _phase_item("field_coverage_report_exists", "现场样本集 v1 覆盖报告", check_status("field_coverage_report_exists"), str(checks.get("field_coverage_report_path") or "")),
            _phase_item("external_roi_compare_report_exists", "外部 ROI 服务批量对比报告", check_status("external_roi_compare_report_exists", warn_when_missing=True), str(checks.get("external_roi_compare_report_path") or "")),
            _phase_item("external_roi_compare_local_quality_gate_ready", "本地/外部 ROI 对比质量门", check_status("external_roi_compare_local_quality_gate_ready", warn_when_missing=True), "external_roi_compare.local_compare_quality_gate"),
        ],
        "phase3_alarm_closure": [
            _phase_item("alarm_closure_stats_available", "告警闭环统计可读取", check_status("alarm_closure_stats_available", warn_when_missing=True), "alarm_closure.json"),
            _phase_item("alarm_reviewed_total", "误报复盘统计", "pass" if int(checks.get("alarm_reviewed_total") or 0) > 0 else "warn", str(checks.get("alarm_reviewed_total") or 0), "新安装环境可能没有现场复盘记录。"),
            _phase_item("alarm_evidence_total", "处置证据留存统计", "pass" if int(checks.get("alarm_evidence_total") or 0) > 0 else "warn", str(checks.get("alarm_evidence_total") or 0), "新安装环境可能没有现场处置证据。"),
            _phase_item(
                "alarm_review_coverage_rate",
                "告警复核覆盖率",
                check_status("alarm_review_coverage_rate"),
                f"{float(checks.get('alarm_review_coverage_rate') or 0.0):.1%}",
                "正式现场验收要求不低于 95%。",
            ),
            _phase_item(
                "alarm_review_evidence_coverage_rate",
                "已复核告警证据覆盖率",
                check_status("alarm_review_evidence_coverage_rate"),
                f"{float(checks.get('alarm_review_evidence_coverage_rate') or 0.0):.1%}",
                "正式现场验收要求不低于 90%，并补齐照片、录音、波形或工单等至少一项处置证据。",
            ),
        ],
        "phase4_ops_security": [
            _phase_item("auth_enabled", "认证/RBAC 基线", check_status("auth_enabled"), "delivery checks.auth_enabled"),
            _phase_item("log_path_writable", "结构化日志/日志目录可写", check_status("log_path_writable"), str(checks.get("log_path") or "")),
            _phase_item("backup_path_writable", "备份目录可写", check_status("backup_path_writable"), str(checks.get("backup_path") or "")),
            _phase_item("runtime_backup_manifest_ok", "最近备份清单可归档", check_status("runtime_backup_manifest_ok", warn_when_missing=True), str(checks.get("runtime_backup_manifest_path") or "")),
            _phase_item("ffmpeg_available", "音频/ffmpeg 运行依赖", check_status("ffmpeg_available", warn_when_missing=True), str(checks.get("ffmpeg_command") or "")),
        ],
        "phase5_platformization": [
            _phase_item("field_resource_closure_ready", "Field resource closure gate", check_status("field_resource_closure_ready", warn_when_missing=True), "field-resource-closure-manifest.json"),
            _phase_item("field_enhanced_acceptance_field_ready", "Field enhanced acceptance failure gate", check_status("field_enhanced_acceptance_field_ready", warn_when_missing=True), "field-enhanced-acceptance.json"),
            _phase_item("field_enhanced_acceptance_external_required", "Field external-resource closure state", "external_required" if checks.get("field_enhanced_acceptance_external_required") else "pass", "field-enhanced-acceptance.json", "Marked external_required until PostgreSQL, gateway plugin, and external ROI checks are all closed."),
            _phase_item("database_backend_supported", "SQLite/PostgreSQL 数据库后端门禁", check_status("database_backend_supported"), str(checks.get("database_backend") or "")),
            _phase_item("postgresql_runtime_smoke_ok", "PostgreSQL CRUD smoke 证据", check_status("postgresql_runtime_smoke_ok", external_when_missing=True), str(checks.get("postgresql_runtime_smoke_report_path") or ""), "真实 PostgreSQL 环境可用后执行。"),
            _phase_item("postgresql_migration_manifest_exists", "SQLite 到 PostgreSQL 迁移清单", check_status("postgresql_migration_manifest_exists", warn_when_missing=True), str(checks.get("postgresql_migration_manifest_path") or "")),
            _phase_item("postgresql_cutover_drill_ready", "PostgreSQL cutover drill", postgresql_cutover_drill_status, str(checks.get("postgresql_cutover_drill_report_path") or ""), "Required before a formal SQLite-to-PostgreSQL cutover."),
            _phase_item("gateway_protocol_validation_ok", "协议插件包校验报告", check_status("gateway_protocol_validation_ok", external_when_missing=True), "gateway-protocol-validation.json", "真实 MQTT/SNMP/BACnet 插件和现场网关需要现场网络与凭证。"),
            _phase_item("rollback_candidate_available", "模型灰度/回滚候选", check_status("rollback_candidate_available", warn_when_missing=True), "visual_model_registry.activation_history"),
        ],
    }

    phases = []
    for key, items in phase_items.items():
        phases.append({
            "id": key,
            "status": _phase_status(items),
            "items": items,
        })

    summary = {
        "phase_count": len(phases),
        "pass": sum(1 for phase in phases if phase["status"] == "pass"),
        "warn": sum(1 for phase in phases if phase["status"] == "warn"),
        "fail": sum(1 for phase in phases if phase["status"] == "fail"),
        "external_required": sum(1 for phase in phases if phase["status"] == "external_required"),
    }
    return {
        "schema_version": "phase-delivery-status.v1",
        "checked_at": datetime.now(UTC).isoformat(),
        "summary": summary,
        "phases": phases,
    }


def render_phase_delivery_markdown(phase_delivery: dict) -> str:
    lines = [
        "# Phase 1-5 Delivery Status",
        "",
        f"- Checked at: `{phase_delivery.get('checked_at', '')}`",
    ]
    summary = phase_delivery.get("summary") if isinstance(phase_delivery.get("summary"), dict) else {}
    lines.append(
        f"- Summary: pass `{summary.get('pass', 0)}`, warn `{summary.get('warn', 0)}`, "
        f"fail `{summary.get('fail', 0)}`, external_required `{summary.get('external_required', 0)}`"
    )
    lines.append("")
    for phase in list(phase_delivery.get("phases") or []):
        lines.append(f"## {phase.get('id', '')} - `{phase.get('status', '')}`")
        lines.append("")
        for item in list(phase.get("items") or []):
            detail = f" - {item.get('detail')}" if item.get("detail") else ""
            lines.append(
                f"- `{item.get('status', '')}` {item.get('label', '')}: "
                f"`{item.get('evidence', '') or '-'}`{detail}"
            )
        lines.append("")
    return "\n".join(lines)


def collect_production_release_readiness(
    *,
    config_path: str | Path,
    registry_root: str | Path,
    require_production_stage: bool = True,
    require_alarm_evidence: bool = False,
    require_field_configuration_audit: bool = False,
    require_p1_recognition_readiness: bool = False,
    require_p2_operations_readiness: bool = False,
    require_shadow_evidence: bool = False,
    require_operations_acceptance: bool = False,
) -> dict:
    config = _load_config(config_path)
    project_root = _project_root_from_config_path(config_path)
    preflight = collect_delivery_readiness(config, str(config_path))
    registry = load_visual_model_registry(registry_root)
    active_model = str(registry.get("active_model") or getattr(config, "visual_model_name", "") or "").strip()
    active_stage = str(registry.get("active_stage") or getattr(config, "visual_model_stage", "") or "").strip()
    active_entry = registry.get("active_entry") or (registry.get("models") or {}).get(active_model) or {}
    activation_readiness = describe_visual_model_activation_readiness(active_entry, "production") if active_entry else {
        "stage": "production",
        "ready": False,
        "requires_registration_gate": True,
        "block_text": "active visual model is not registered",
        "registration_gate": None,
    }
    gate = activation_readiness.get("registration_gate") if isinstance(activation_readiness, dict) else None
    evidence = gate.get("evidence", {}) if isinstance(gate, dict) else {}
    external_roi_report_path = _latest_named_report(project_root / "logs", EXTERNAL_ROI_REPLAY_REPORT_FILENAME)
    external_roi_report = _load_json_dict(external_roi_report_path)
    external_roi_summary = external_roi_report.get("summary") if isinstance(external_roi_report.get("summary"), dict) else {}
    external_roi_local_gate = (
        external_roi_summary.get("local_compare_quality_gate")
        if isinstance(external_roi_summary.get("local_compare_quality_gate"), dict)
        else {}
    )
    field_enhanced_acceptance_report_path = _latest_named_report(project_root / "logs", FIELD_ENHANCED_ACCEPTANCE_REPORT_FILENAME)
    field_enhanced_acceptance_report = _load_json_dict(field_enhanced_acceptance_report_path)
    field_enhanced_acceptance_summary = _summarize_field_enhanced_acceptance(
        field_enhanced_acceptance_report,
        field_enhanced_acceptance_report_path,
    )
    field_resource_closure_manifest_path = _latest_named_report(project_root / "logs", FIELD_RESOURCE_CLOSURE_MANIFEST_FILENAME)
    field_resource_closure_manifest = _load_json_dict(field_resource_closure_manifest_path)
    field_resource_closure_summary = _summarize_field_resource_closure(
        field_resource_closure_manifest,
        field_resource_closure_manifest_path,
    )
    field_configuration_audit_path = _latest_named_report(project_root / "logs", FIELD_CONFIGURATION_AUDIT_FILENAME)
    field_configuration_audit = _load_json_dict(field_configuration_audit_path)
    field_configuration_summary = (
        field_configuration_audit.get("summary")
        if isinstance(field_configuration_audit.get("summary"), dict)
        else {}
    )
    field_closure_pack_path = _latest_named_report(project_root / "logs", FIELD_CLOSURE_PACK_FILENAME)
    field_closure_pack = _load_json_dict(field_closure_pack_path)
    field_closure_summary = field_closure_pack.get("summary") if isinstance(field_closure_pack.get("summary"), dict) else {}
    field_closure_submission_validation_path = _latest_named_report(
        project_root / "logs", FIELD_CLOSURE_SUBMISSION_VALIDATION_FILENAME
    )
    field_closure_submission_validation = _load_json_dict(field_closure_submission_validation_path)
    field_closure_submission_summary = (
        field_closure_submission_validation.get("summary")
        if isinstance(field_closure_submission_validation.get("summary"), dict)
        else {}
    )
    p1_recognition_readiness_path = _latest_named_report(project_root / "logs", P1_RECOGNITION_READINESS_FILENAME)
    p1_recognition_readiness = _load_json_dict(p1_recognition_readiness_path)
    p1_recognition_summary = (
        p1_recognition_readiness.get("summary")
        if isinstance(p1_recognition_readiness.get("summary"), dict)
        else {}
    )
    p1_field_closure_tasks_path = _latest_named_report(project_root / "logs", P1_FIELD_CLOSURE_TASKS_FILENAME)
    p1_field_closure_tasks = _load_json_dict(p1_field_closure_tasks_path)
    p1_field_closure_task_items = [
        item for item in list(p1_field_closure_tasks.get("tasks") or []) if isinstance(item, dict)
    ]
    p2_operations_readiness_path = _latest_named_report(project_root / "logs", P2_OPERATIONS_READINESS_FILENAME)
    p2_operations_readiness = _load_json_dict(p2_operations_readiness_path)
    p2_operations_summary = (
        p2_operations_readiness.get("summary")
        if isinstance(p2_operations_readiness.get("summary"), dict)
        else {}
    )
    gateway_protocol_validation = _collect_gateway_protocol_validation()
    database_backend = str((preflight.get("checks") or {}).get("database_backend") or getattr(config, "database_backend", "sqlite") or "").strip().lower()
    postgresql_live_check_requested = bool((preflight.get("checks") or {}).get("postgresql_live_check_requested"))
    postgresql_live_check_ok = (preflight.get("checks") or {}).get("postgresql_live_check_ok")
    postgresql_runtime_smoke_report_path = _latest_named_report(project_root / "logs", POSTGRESQL_RUNTIME_SMOKE_REPORT_FILENAME)
    postgresql_runtime_smoke_report = _load_json_dict(postgresql_runtime_smoke_report_path)
    postgresql_migration_manifest_path = _latest_postgresql_migration_manifest(project_root)
    postgresql_migration_manifest = _load_json_dict(postgresql_migration_manifest_path)
    postgresql_cutover_drill_report_path = _latest_named_report(project_root / "logs", POSTGRESQL_CUTOVER_DRILL_REPORT_FILENAME)
    postgresql_cutover_drill_report = _load_json_dict(postgresql_cutover_drill_report_path)
    gateway_protocol_plugin_configured = bool((preflight.get("checks") or {}).get("gateway_protocol_plugin_configured"))
    gateway_protocol_plugin_ok = (preflight.get("checks") or {}).get("gateway_protocol_plugin_ok")
    gateway_protocol_plugin_manifest_count = int((preflight.get("checks") or {}).get("gateway_protocol_plugin_manifest_count") or 0)
    gateway_protocol_plugin_descriptor_count = int((preflight.get("checks") or {}).get("gateway_protocol_plugin_descriptor_count") or 0)
    alarm_closure_stats = _collect_alarm_closure_stats(config, project_root)
    operations_acceptance_report_path = _latest_named_report(project_root / "logs", OPERATIONS_ACCEPTANCE_REPORT_FILENAME)
    operations_acceptance_report = _load_json_dict(operations_acceptance_report_path)
    operations_acceptance = operations_acceptance_report.get("acceptance") if isinstance(operations_acceptance_report.get("acceptance"), dict) else {}
    shadow_validation_report_path = _latest_named_report(project_root / "logs", SHADOW_VALIDATION_REPORT_FILENAME)
    shadow_validation_report = _load_json_dict(shadow_validation_report_path)
    rollback_drill_report_path = _latest_named_report(project_root / "logs", ROLLBACK_DRILL_REPORT_FILENAME)
    rollback_drill_report = _load_json_dict(rollback_drill_report_path)
    postgresql_runtime_smoke_checked = set(str(item or "").strip() for item in list(postgresql_runtime_smoke_report.get("checked") or []))
    postgresql_runtime_smoke_missing_tables = sorted(POSTGRESQL_RUNTIME_SMOKE_REQUIRED_TABLES - postgresql_runtime_smoke_checked)
    postgresql_migration_tables = {
        str(item.get("table") or "").strip()
        for item in list(postgresql_migration_manifest.get("tables") or [])
        if isinstance(item, dict)
    }
    postgresql_migration_missing_tables = sorted(POSTGRESQL_REQUIRED_CORE_TABLES - postgresql_migration_tables)

    checks = {
        "preflight_ready": bool(preflight.get("ready")),
        "database_backend": database_backend,
        "database_backend_supported": bool((preflight.get("checks") or {}).get("database_backend_supported")),
        "auth_enabled": bool((preflight.get("checks") or {}).get("auth_enabled")),
        "log_path": str((preflight.get("checks") or {}).get("log_path") or ""),
        "log_path_writable": bool((preflight.get("checks") or {}).get("log_path_writable")),
        "backup_path": str((preflight.get("checks") or {}).get("backup_path") or ""),
        "backup_path_writable": bool((preflight.get("checks") or {}).get("backup_path_writable")),
        "runtime_backup_available": bool((preflight.get("checks") or {}).get("runtime_backup_available")),
        "runtime_backup_manifest_path": str((preflight.get("checks") or {}).get("runtime_backup_manifest_path") or ""),
        "runtime_backup_manifest_ok": bool((preflight.get("checks") or {}).get("runtime_backup_manifest_ok")),
        "runtime_backup_ready": bool((preflight.get("checks") or {}).get("runtime_backup_ready")),
        "ffmpeg_command": str((preflight.get("checks") or {}).get("ffmpeg_command") or ""),
        "ffmpeg_available": bool((preflight.get("checks") or {}).get("ffmpeg_available")),
        "postgresql_live_check_requested": postgresql_live_check_requested,
        "postgresql_live_check_ok": postgresql_live_check_ok,
        "postgresql_runtime_smoke_report_path": str(postgresql_runtime_smoke_report_path or ""),
        "postgresql_runtime_smoke_report_exists": postgresql_runtime_smoke_report_path is not None,
        "postgresql_runtime_smoke_ok": bool(postgresql_runtime_smoke_report.get("ok")) if postgresql_runtime_smoke_report else False,
        "postgresql_runtime_smoke_skipped": bool(postgresql_runtime_smoke_report.get("skipped")) if postgresql_runtime_smoke_report else False,
        "postgresql_runtime_smoke_checked": sorted(postgresql_runtime_smoke_checked),
        "postgresql_runtime_smoke_checked_count": len(postgresql_runtime_smoke_checked),
        "postgresql_runtime_smoke_missing_tables": postgresql_runtime_smoke_missing_tables,
        "postgresql_migration_manifest_path": str(postgresql_migration_manifest_path or ""),
        "postgresql_migration_manifest_exists": postgresql_migration_manifest_path is not None,
        "postgresql_migration_exported_tables": sorted(postgresql_migration_tables),
        "postgresql_migration_exported_table_count": len(postgresql_migration_tables),
        "postgresql_migration_missing_tables": postgresql_migration_missing_tables,
        "postgresql_cutover_drill_report_path": str(postgresql_cutover_drill_report_path or ""),
        "postgresql_cutover_drill_report_exists": postgresql_cutover_drill_report_path is not None,
        "postgresql_cutover_drill_ready": bool(postgresql_cutover_drill_report.get("ready")) if postgresql_cutover_drill_report else False,
        "postgresql_cutover_drill_fail": int((postgresql_cutover_drill_report.get("summary") or {}).get("fail") or 0) if postgresql_cutover_drill_report else 0,
        "postgresql_cutover_drill_external_required": int((postgresql_cutover_drill_report.get("summary") or {}).get("external_required") or 0) if postgresql_cutover_drill_report else 0,
        "postgresql_cutover_drill_database_url_source": str(postgresql_cutover_drill_report.get("database_url_source") or "") if postgresql_cutover_drill_report else "",
        "gateway_protocol_plugin_configured": gateway_protocol_plugin_configured,
        "gateway_protocol_plugin_ok": gateway_protocol_plugin_ok,
        "gateway_protocol_plugin_manifest_count": gateway_protocol_plugin_manifest_count,
        "gateway_protocol_plugin_descriptor_count": gateway_protocol_plugin_descriptor_count,
        "gateway_protocol_validation_configured": bool(gateway_protocol_validation.get("configured")),
        "gateway_protocol_validation_ok": bool(gateway_protocol_validation.get("ok")),
        "gateway_protocol_validation_manifest_count": int(gateway_protocol_validation.get("manifest_count") or 0),
        "alarm_closure_stats_available": bool(alarm_closure_stats.get("available")),
        "alarm_closure_stats_reason": str(alarm_closure_stats.get("reason") or ""),
        "alarm_total": int(alarm_closure_stats.get("total") or 0),
        "alarm_pending_total": int(alarm_closure_stats.get("pending") or 0),
        "alarm_reviewed_total": int(alarm_closure_stats.get("reviewed_total") or 0),
        "alarm_review_coverage_rate": float(alarm_closure_stats.get("review_coverage_rate") or 0.0),
        "alarm_false_positive_total": int(alarm_closure_stats.get("false_positive_total") or 0),
        "alarm_false_positive_rate": float(alarm_closure_stats.get("false_positive_rate") or 0.0),
        "alarm_evidence_total": int(alarm_closure_stats.get("evidence_total") or 0),
        "alarm_alarms_with_evidence": int(alarm_closure_stats.get("alarms_with_evidence") or 0),
        "alarm_reviewed_with_evidence": int(alarm_closure_stats.get("reviewed_with_evidence") or 0),
        "alarm_review_evidence_coverage_rate": float(alarm_closure_stats.get("review_evidence_coverage_rate") or 0.0),
        "sensor_confirmation_samples": int(getattr(config, "sensor_confirmation_samples", 0) or 0),
        "sensor_recovery_samples": int(getattr(config, "sensor_recovery_samples", 0) or 0),
        "sensor_reliability_confirmation_ready": (
            int(getattr(config, "sensor_confirmation_samples", 0) or 0) >= 3
            and int(getattr(config, "sensor_recovery_samples", 0) or 0) >= 3
        ),
        "field_configuration_audit_path": str(field_configuration_audit_path or ""),
        "field_configuration_audit_exists": field_configuration_audit_path is not None,
        "field_configuration_audit_ready": bool(field_configuration_audit.get("ready")) if field_configuration_audit else False,
        "field_configuration_audit_external_required": int(field_configuration_summary.get("external_required") or 0),
        "field_closure_pack_path": str(field_closure_pack_path or ""),
        "field_closure_pack_exists": field_closure_pack_path is not None,
        "field_closure_pack_ready": field_closure_summary.get("ready") is True,
        "field_closure_pack_open_actions": int(field_closure_summary.get("total_open_actions") or 0),
        "field_closure_submission_validation_path": str(field_closure_submission_validation_path or ""),
        "field_closure_submission_validation_exists": field_closure_submission_validation_path is not None,
        "field_closure_submission_validation_ready": field_closure_submission_validation.get("ready") is True,
        "field_closure_submission_ready_actions": int(field_closure_submission_summary.get("ready_actions") or 0),
        "field_closure_submission_blocked_actions": int(field_closure_submission_summary.get("blocked_actions") or 0),
        "p1_recognition_readiness_path": str(p1_recognition_readiness_path or ""),
        "p1_recognition_readiness_exists": p1_recognition_readiness_path is not None,
        "p1_recognition_ready": p1_recognition_readiness.get("ready") is True,
        "p1_recognition_external_required": p1_recognition_readiness.get("external_required") is True,
        "p1_recognition_software_ready": p1_recognition_summary.get("software_ready") is True,
        "p1_recognition_field_ready": p1_recognition_summary.get("field_ready") is True,
        "p1_recognition_release_ready": p1_recognition_summary.get("release_ready") is True,
        "p1_recognition_pass": int(p1_recognition_summary.get("pass") or 0),
        "p1_recognition_external_required_count": int(p1_recognition_summary.get("external_required") or 0),
        "p1_recognition_fail": int(p1_recognition_summary.get("fail") or 0),
        "p1_field_closure_tasks_path": str(p1_field_closure_tasks_path or ""),
        "p1_field_closure_tasks_exists": p1_field_closure_tasks_path is not None,
        "p1_field_closure_task_total": len(p1_field_closure_task_items),
        "p1_field_closure_task_open": sum(
            str(item.get("status") or "open").lower() != "closed" for item in p1_field_closure_task_items
        ),
        "p2_operations_readiness_path": str(p2_operations_readiness_path or ""),
        "p2_operations_readiness_exists": p2_operations_readiness_path is not None,
        "p2_operations_ready": p2_operations_readiness.get("ready") is True,
        "p2_operations_external_required": p2_operations_readiness.get("external_required") is True,
        "p2_operations_monthly_ready": p2_operations_summary.get("monthly_ready") is True,
        "p2_operations_acceptance_ready": p2_operations_summary.get("operations_ready") is True,
        "p2_operations_shadow_ready": p2_operations_summary.get("shadow_ready") is True,
        "p2_operations_rollback_ready": p2_operations_summary.get("rollback_ready") is True,
        "p2_operations_external_required_count": int(p2_operations_summary.get("external_required") or 0),
        "p2_operations_fail": int(p2_operations_summary.get("fail") or 0),
        "active_model": active_model,
        "active_stage": active_stage,
        "active_model_registered": bool(active_entry),
        "production_stage_required": bool(require_production_stage),
        "active_stage_is_production": active_stage == "production",
        "production_activation_ready": bool(activation_readiness.get("ready")),
        "production_activation_block_text": str(activation_readiness.get("block_text") or ""),
        "rollback_candidate_available": _has_rollback_candidate(registry),
        "metrics_path": str(evidence.get("metrics_path") or active_entry.get("metrics_path") or ""),
        "metrics_path_exists": _path_exists(evidence.get("metrics_path") or active_entry.get("metrics_path")),
        "field_replay_report_path": str(evidence.get("field_replay_report_path") or active_entry.get("field_replay_report_path") or ""),
        "field_replay_report_exists": _path_exists(evidence.get("field_replay_report_path") or active_entry.get("field_replay_report_path")),
        "field_coverage_report_path": str(evidence.get("field_coverage_report_path") or active_entry.get("field_coverage_report_path") or ""),
        "field_coverage_report_exists": _path_exists(evidence.get("field_coverage_report_path") or active_entry.get("field_coverage_report_path")),
        "external_roi_compare_report_path": str(external_roi_report_path or ""),
        "external_roi_compare_report_exists": external_roi_report_path is not None,
        "external_roi_compare_ok": bool(external_roi_report.get("ok")) if external_roi_report else False,
        "external_roi_compare_local_enabled": bool(external_roi_report.get("local_compare_enabled")) if external_roi_report else False,
        "external_roi_compare_total": int(external_roi_summary.get("total") or 0),
        "external_roi_compare_failed": int(external_roi_summary.get("failed") or 0),
        "external_roi_compare_local_total": int(external_roi_summary.get("local_compare_total") or 0),
        "external_roi_compare_local_passed": int(external_roi_summary.get("local_compare_passed") or 0),
        "external_roi_compare_local_failed": int(external_roi_summary.get("local_compare_failed") or 0),
        "external_roi_compare_local_unavailable": int(external_roi_summary.get("local_compare_unavailable") or 0),
        "external_roi_compare_local_agreement": int(external_roi_summary.get("local_compare_agreement") or 0),
        "external_roi_compare_local_disagreement": int(external_roi_summary.get("local_compare_disagreement") or 0),
        "external_roi_compare_local_coverage_rate": float(external_roi_summary.get("local_compare_coverage_rate") or 0.0),
        "external_roi_compare_local_agreement_rate": float(external_roi_summary.get("local_compare_agreement_rate") or 0.0),
        "external_roi_compare_local_quality_gate_enabled": bool(external_roi_local_gate.get("enabled")) if external_roi_report else False,
        "external_roi_compare_local_quality_gate_ready": bool(external_roi_local_gate.get("ready")) if external_roi_report else False,
        "external_roi_compare_local_quality_gate_coverage_rate": float(external_roi_local_gate.get("coverage_rate") or 0.0),
        "external_roi_compare_local_quality_gate_agreement_rate": float(external_roi_local_gate.get("agreement_rate") or 0.0),
        "external_roi_compare_by_roi_type": external_roi_summary.get("by_roi_type") if isinstance(external_roi_summary.get("by_roi_type"), dict) else {},
        "field_enhanced_acceptance_report_path": field_enhanced_acceptance_summary["report_path"],
        "field_enhanced_acceptance_report_exists": field_enhanced_acceptance_summary["report_exists"],
        "field_enhanced_acceptance_ready": field_enhanced_acceptance_summary["ready"],
        "field_enhanced_acceptance_field_ready": field_enhanced_acceptance_summary["field_ready"],
        "field_enhanced_acceptance_external_required": field_enhanced_acceptance_summary["external_required"],
        "field_enhanced_acceptance_pass": field_enhanced_acceptance_summary["pass"],
        "field_enhanced_acceptance_warn": field_enhanced_acceptance_summary["warn"],
        "field_enhanced_acceptance_fail": field_enhanced_acceptance_summary["fail"],
        "field_enhanced_acceptance_external_required_count": field_enhanced_acceptance_summary["external_required_count"],
        "field_enhanced_acceptance_step_count": field_enhanced_acceptance_summary["step_count"],
        "field_resource_closure_manifest_path": field_resource_closure_summary["report_path"],
        "field_resource_closure_manifest_exists": field_resource_closure_summary["report_exists"],
        "field_resource_closure_ready": field_resource_closure_summary["ready"],
        "field_resource_closure_pass": field_resource_closure_summary["pass"],
        "field_resource_closure_warn": field_resource_closure_summary["warn"],
        "field_resource_closure_fail": field_resource_closure_summary["fail"],
        "field_resource_closure_external_required": field_resource_closure_summary["external_required"],
        "operations_acceptance_report_path": str(operations_acceptance_report_path or ""),
        "operations_acceptance_report_exists": operations_acceptance_report_path is not None,
        "operations_acceptance_ready": operations_acceptance.get("ready") is True,
        "shadow_validation_report_path": str(shadow_validation_report_path or ""),
        "shadow_validation_report_exists": shadow_validation_report_path is not None,
        "shadow_seven_day_ready": shadow_validation_report.get("ready") is True,
        "rollback_drill_report_path": str(rollback_drill_report_path or ""),
        "rollback_drill_report_exists": rollback_drill_report_path is not None,
        "rollback_drill_ready": rollback_drill_report.get("ready") is True,
    }

    issues: list[dict] = []
    warnings: list[dict] = []
    if not checks["preflight_ready"]:
        _append_issue(issues, "preflight_ready", "Delivery preflight is not ready.")
    if not checks["sensor_reliability_confirmation_ready"]:
        _append_issue(
            issues,
            "sensor_reliability_confirmation_ready",
            "Production monitoring requires at least three consecutive sensor samples for alarm entry and recovery.",
        )
    if require_alarm_evidence and checks["alarm_reviewed_total"] <= 0:
        _append_issue(
            issues,
            "alarm_reviewed_total",
            "Formal field acceptance requires at least one reviewed alarm with disposition evidence.",
        )
    elif require_alarm_evidence and checks["alarm_review_coverage_rate"] < 0.95:
        _append_issue(
            issues,
            "alarm_review_coverage_rate",
            "Formal field acceptance requires alarm review coverage of at least 95% in the acceptance period.",
        )
    if require_alarm_evidence and checks["alarm_review_evidence_coverage_rate"] < 0.90:
        _append_issue(
            issues,
            "alarm_review_evidence_coverage_rate",
            "Formal field acceptance requires disposition evidence on at least 90% of reviewed alarms.",
        )
    if require_field_configuration_audit and not checks["field_configuration_audit_ready"]:
        _append_issue(
            issues,
            "field_configuration_audit_ready",
            "Formal field acceptance requires a complete site calibration and configuration audit.",
        )
    elif not checks["field_configuration_audit_exists"]:
        _append_warning(
            warnings,
            "field_configuration_audit_exists",
            "Site calibration/configuration audit is not available. Run scripts/field_configuration_audit.py before formal field release.",
        )
    elif not checks["field_configuration_audit_ready"]:
        _append_warning(
            warnings,
            "field_configuration_audit_ready",
            "Site calibration/configuration audit still has external_required items.",
        )
    if require_p1_recognition_readiness and not checks["p1_recognition_readiness_exists"]:
        _append_issue(
            issues,
            "p1_recognition_readiness_exists",
            "Formal P1 recognition acceptance requires scripts/generate_p1_recognition_readiness.py evidence.",
        )
    elif checks["p1_recognition_readiness_exists"] and checks["p1_recognition_fail"] > 0:
        _append_issue(
            issues,
            "p1_recognition_fail",
            "P1 recognition readiness reports missing software capabilities.",
        )
    elif require_p1_recognition_readiness and not checks["p1_recognition_ready"]:
        _append_issue(
            issues,
            "p1_recognition_ready",
            "Formal P1 recognition acceptance requires software, field calibration, and release evidence to be ready.",
        )
    elif not checks["p1_recognition_readiness_exists"]:
        _append_warning(
            warnings,
            "p1_recognition_readiness_exists",
            "P1 recognition readiness report is not available. Run scripts/generate_p1_recognition_readiness.py before recognition acceptance.",
        )
    elif not checks["p1_recognition_ready"]:
        _append_warning(
            warnings,
            "p1_recognition_ready",
            "P1 recognition readiness still has external_required field or release evidence.",
        )
    if require_p2_operations_readiness and not checks["p2_operations_readiness_exists"]:
        _append_issue(
            issues,
            "p2_operations_readiness_exists",
            "Formal P2 operations acceptance requires scripts/generate_p2_operations_readiness.py evidence.",
        )
    elif checks["p2_operations_readiness_exists"] and checks["p2_operations_fail"] > 0:
        _append_issue(
            issues,
            "p2_operations_fail",
            "P2 operations readiness reports failed automated gates.",
        )
    elif require_p2_operations_readiness and not checks["p2_operations_ready"]:
        _append_issue(
            issues,
            "p2_operations_ready",
            "Formal P2 operations acceptance requires monthly, seven-day, shadow, rollback, review, evidence, and notification gates to be ready.",
        )
    elif not checks["p2_operations_readiness_exists"]:
        _append_warning(
            warnings,
            "p2_operations_readiness_exists",
            "P2 operations readiness report is not available. Run scripts/generate_p2_operations_readiness.py before operations acceptance.",
        )
    elif not checks["p2_operations_ready"]:
        _append_warning(
            warnings,
            "p2_operations_ready",
            "P2 operations readiness still has external_required field or runtime evidence.",
        )
    if not checks["field_closure_pack_exists"]:
        _append_warning(
            warnings,
            "field_closure_pack_exists",
            "Field closure pack is not available. Run scripts/generate_field_closure_pack.py to create an actionable closure checklist.",
        )
    elif checks["field_closure_pack_open_actions"] > 0:
        formal_field_release = require_field_configuration_audit or require_shadow_evidence or require_operations_acceptance
        if not checks["field_closure_submission_validation_exists"]:
            if formal_field_release:
                _append_issue(
                    issues,
                    "field_closure_submission_validation_exists",
                    "Formal field release requires a validated field-closure submission for all open closure-pack actions.",
                )
            else:
                _append_warning(
                    warnings,
                    "field_closure_submission_validation_exists",
                    "Field closure pack still has open actions; validate a field-closure submission before field sign-off.",
                )
        elif not checks["field_closure_submission_validation_ready"]:
            if formal_field_release:
                _append_issue(
                    issues,
                    "field_closure_submission_validation_ready",
                    "Field-closure submission validation still has blocked actions or missing evidence.",
                )
            else:
                _append_warning(
                    warnings,
                    "field_closure_submission_validation_ready",
                    "Field-closure submission validation still has blocked actions or missing evidence.",
                )
    if require_shadow_evidence and not checks["shadow_validation_report_exists"]:
        _append_issue(issues, "shadow_validation_report_exists", "Formal release requires an archived seven-day shadow validation report.")
    elif require_shadow_evidence and not checks["shadow_seven_day_ready"]:
        _append_issue(issues, "shadow_seven_day_ready", "Shadow run has not met its seven-day or rollback-threshold requirements.")
    if require_shadow_evidence and not checks["rollback_drill_report_exists"]:
        _append_issue(issues, "rollback_drill_report_exists", "Formal release requires a successful rollback drill report.")
    elif require_shadow_evidence and not checks["rollback_drill_ready"]:
        _append_issue(issues, "rollback_drill_ready", "Latest rollback drill did not restore a previous model on a disposable registry copy.")
    if require_operations_acceptance and not checks["operations_acceptance_report_exists"]:
        _append_issue(issues, "operations_acceptance_report_exists", "Formal release requires a seven-day operations acceptance report with property sign-off.")
    elif require_operations_acceptance and not checks["operations_acceptance_ready"]:
        _append_issue(issues, "operations_acceptance_ready", "Operations acceptance has not met review, evidence, duplicate-alert, notification, shadow, or signed field-run requirements.")
    if checks["database_backend"] == "postgresql" and not checks["postgresql_live_check_requested"]:
        _append_warning(warnings, "postgresql_live_check_requested", "PostgreSQL backend is configured but the live smoke probe was not requested. Set MONITOR_POSTGRESQL_LIVE_CHECK=1 before formal release.")
    elif checks["database_backend"] == "postgresql" and checks["postgresql_live_check_requested"] and not checks["postgresql_live_check_ok"]:
        _append_issue(issues, "postgresql_live_check_ok", "PostgreSQL live smoke probe failed.")
    if checks["database_backend"] == "postgresql" and not checks["postgresql_runtime_smoke_report_exists"]:
        _append_warning(
            warnings,
            "postgresql_runtime_smoke_report_exists",
            "PostgreSQL runtime CRUD smoke report is not available. Run scripts/smoke_postgresql_runtime.py with --output-dir logs/postgresql-runtime-smoke before formal release.",
        )
    elif checks["database_backend"] == "postgresql" and not checks["postgresql_runtime_smoke_ok"]:
        _append_issue(issues, "postgresql_runtime_smoke_ok", "PostgreSQL runtime CRUD smoke report did not pass.")
    elif checks["database_backend"] == "postgresql" and checks["postgresql_runtime_smoke_missing_tables"]:
        _append_issue(
            issues,
            "postgresql_runtime_smoke_missing_tables",
            "PostgreSQL runtime CRUD smoke report does not cover all required tables.",
        )
    if checks["database_backend"] == "postgresql" and not checks["postgresql_migration_manifest_exists"]:
        _append_warning(
            warnings,
            "postgresql_migration_manifest_exists",
            "SQLite-to-PostgreSQL migration manifest is not available. This is acceptable for a fresh PostgreSQL install, but cutover releases should archive data/migration-postgresql/manifest.json.",
        )
    elif checks["database_backend"] == "postgresql" and checks["postgresql_migration_missing_tables"]:
        _append_warning(
            warnings,
            "postgresql_migration_missing_tables",
            "SQLite-to-PostgreSQL migration manifest does not include all core tables.",
        )
    if checks["database_backend"] == "postgresql" and not checks["postgresql_cutover_drill_report_exists"]:
        _append_warning(
            warnings,
            "postgresql_cutover_drill_report_exists",
            "PostgreSQL cutover drill report is not available. Run scripts/drill_postgresql_cutover.py before a formal SQLite-to-PostgreSQL cutover.",
        )
    elif checks["postgresql_cutover_drill_report_exists"] and not checks["postgresql_cutover_drill_ready"]:
        _append_issue(issues, "postgresql_cutover_drill_ready", "PostgreSQL cutover drill did not pass.")
    if not checks["active_model_registered"]:
        _append_issue(issues, "active_model_registered", "Active visual model is not registered in the model registry.")
    if require_production_stage and not checks["active_stage_is_production"]:
        _append_issue(issues, "active_stage_is_production", "Active visual model stage must be production for a formal release.")
    if not checks["production_activation_ready"]:
        _append_issue(
            issues,
            "production_activation_ready",
            checks["production_activation_block_text"] or "Production visual model activation gate is not ready.",
        )
    if not checks["metrics_path_exists"]:
        _append_issue(issues, "metrics_path_exists", "Active visual model metrics evidence file is missing.")
    if not checks["field_replay_report_exists"]:
        _append_issue(issues, "field_replay_report_exists", "Field ROI replay report evidence file is missing.")
    if not checks["field_coverage_report_exists"]:
        _append_issue(issues, "field_coverage_report_exists", "Field ROI coverage report evidence file is missing.")
    if not checks["rollback_candidate_available"]:
        _append_warning(warnings, "rollback_candidate_available", "No previous visual model activation is available for rollback.")
    if not checks["external_roi_compare_report_exists"]:
        _append_warning(warnings, "external_roi_compare_report_exists", "External ROI service comparison report is not available.")
    elif not checks["external_roi_compare_ok"]:
        _append_warning(warnings, "external_roi_compare_ok", "Latest external ROI service comparison report did not pass.")
    if checks["external_roi_compare_report_exists"] and not checks["external_roi_compare_local_enabled"]:
        _append_warning(warnings, "external_roi_compare_local_enabled", "Latest external ROI report does not include local engine comparison evidence.")
    if checks["external_roi_compare_local_enabled"] and not checks["external_roi_compare_local_quality_gate_enabled"]:
        _append_warning(
            warnings,
            "external_roi_compare_local_quality_gate_enabled",
            "Latest external ROI report does not include a local comparison quality gate.",
        )
    elif checks["external_roi_compare_local_enabled"] and not checks["external_roi_compare_local_quality_gate_ready"]:
        _append_warning(
            warnings,
            "external_roi_compare_local_quality_gate_ready",
            "Latest external ROI report local comparison quality gate did not pass.",
        )
    if checks["external_roi_compare_local_enabled"] and checks["external_roi_compare_local_unavailable"] > 0:
        _append_warning(
            warnings,
            "external_roi_compare_local_unavailable",
            "Latest external ROI report includes samples that were not replayed by the local engine.",
        )
    if not checks["field_enhanced_acceptance_report_exists"]:
        _append_warning(
            warnings,
            "field_enhanced_acceptance_report_exists",
            "Field enhanced acceptance report is not available. Run scripts/field_enhanced_acceptance.py before formal field release.",
        )
    elif not checks["field_enhanced_acceptance_field_ready"]:
        _append_issue(
            issues,
            "field_enhanced_acceptance_field_ready",
            "Field enhanced acceptance drill contains failed steps.",
        )
    elif checks["field_enhanced_acceptance_external_required"]:
        _append_warning(
            warnings,
            "field_enhanced_acceptance_external_required",
            "Field enhanced acceptance drill still requires external field resources.",
        )
    if not checks["field_resource_closure_manifest_exists"]:
        _append_warning(
            warnings,
            "field_resource_closure_manifest_exists",
            "Field resource closure manifest is not available. Run scripts/field_resource_closure_manifest.py before formal field release.",
        )
    elif checks["field_resource_closure_fail"] > 0:
        _append_issue(
            issues,
            "field_resource_closure_fail",
            "Field resource closure manifest contains failed items.",
        )
    elif checks["field_resource_closure_external_required"] > 0:
        _append_warning(
            warnings,
            "field_resource_closure_external_required",
            "Field resource closure manifest still contains external_required items.",
        )
    elif checks["field_resource_closure_warn"] > 0:
        _append_warning(
            warnings,
            "field_resource_closure_warn",
            "Field resource closure manifest contains warning items.",
        )
    phase_delivery = _build_phase_delivery_status(checks, issues, warnings)

    result = {
        "ready": len(issues) == 0,
        "checked_at": datetime.now(UTC).isoformat(),
        "schema_version": "production-release-readiness.v1",
        "config_path": str(Path(config_path).resolve()),
        "registry_root": str(Path(registry_root).resolve()),
        "summary": {
            "active_model": active_model,
            "active_stage": active_stage,
            "preflight_ready": checks["preflight_ready"],
            "database_backend": checks["database_backend"],
            "production_activation_ready": checks["production_activation_ready"],
            "rollback_candidate_available": checks["rollback_candidate_available"],
            "external_roi_compare_ok": checks["external_roi_compare_ok"],
            "external_roi_compare_local_enabled": checks["external_roi_compare_local_enabled"],
            "external_roi_compare_total": checks["external_roi_compare_total"],
            "external_roi_compare_failed": checks["external_roi_compare_failed"],
            "external_roi_compare_local_total": checks["external_roi_compare_local_total"],
            "external_roi_compare_local_passed": checks["external_roi_compare_local_passed"],
            "external_roi_compare_local_failed": checks["external_roi_compare_local_failed"],
            "external_roi_compare_local_unavailable": checks["external_roi_compare_local_unavailable"],
            "external_roi_compare_local_agreement": checks["external_roi_compare_local_agreement"],
            "external_roi_compare_local_disagreement": checks["external_roi_compare_local_disagreement"],
            "external_roi_compare_local_coverage_rate": checks["external_roi_compare_local_coverage_rate"],
            "external_roi_compare_local_agreement_rate": checks["external_roi_compare_local_agreement_rate"],
            "external_roi_compare_local_quality_gate_enabled": checks["external_roi_compare_local_quality_gate_enabled"],
            "external_roi_compare_local_quality_gate_ready": checks["external_roi_compare_local_quality_gate_ready"],
            "external_roi_compare_local_quality_gate_coverage_rate": checks["external_roi_compare_local_quality_gate_coverage_rate"],
            "external_roi_compare_local_quality_gate_agreement_rate": checks["external_roi_compare_local_quality_gate_agreement_rate"],
            "field_enhanced_acceptance_ready": checks["field_enhanced_acceptance_ready"],
            "field_enhanced_acceptance_field_ready": checks["field_enhanced_acceptance_field_ready"],
            "field_enhanced_acceptance_external_required": checks["field_enhanced_acceptance_external_required"],
            "field_enhanced_acceptance_pass": checks["field_enhanced_acceptance_pass"],
            "field_enhanced_acceptance_warn": checks["field_enhanced_acceptance_warn"],
            "field_enhanced_acceptance_fail": checks["field_enhanced_acceptance_fail"],
            "field_enhanced_acceptance_external_required_count": checks["field_enhanced_acceptance_external_required_count"],
            "field_resource_closure_ready": checks["field_resource_closure_ready"],
            "field_resource_closure_pass": checks["field_resource_closure_pass"],
            "field_resource_closure_warn": checks["field_resource_closure_warn"],
            "field_resource_closure_fail": checks["field_resource_closure_fail"],
            "field_resource_closure_external_required": checks["field_resource_closure_external_required"],
            "postgresql_live_check_requested": checks["postgresql_live_check_requested"],
            "postgresql_live_check_ok": checks["postgresql_live_check_ok"],
            "postgresql_runtime_smoke_report_exists": checks["postgresql_runtime_smoke_report_exists"],
            "postgresql_runtime_smoke_ok": checks["postgresql_runtime_smoke_ok"],
            "postgresql_runtime_smoke_checked_count": checks["postgresql_runtime_smoke_checked_count"],
            "postgresql_runtime_smoke_missing_tables": checks["postgresql_runtime_smoke_missing_tables"],
            "postgresql_migration_manifest_exists": checks["postgresql_migration_manifest_exists"],
            "postgresql_migration_exported_table_count": checks["postgresql_migration_exported_table_count"],
            "postgresql_migration_missing_tables": checks["postgresql_migration_missing_tables"],
            "postgresql_cutover_drill_report_exists": checks["postgresql_cutover_drill_report_exists"],
            "postgresql_cutover_drill_ready": checks["postgresql_cutover_drill_ready"],
            "postgresql_cutover_drill_external_required": checks["postgresql_cutover_drill_external_required"],
            "postgresql_cutover_drill_database_url_source": checks["postgresql_cutover_drill_database_url_source"],
            "gateway_protocol_plugin_configured": checks["gateway_protocol_plugin_configured"],
            "gateway_protocol_plugin_ok": checks["gateway_protocol_plugin_ok"],
            "gateway_protocol_plugin_manifest_count": checks["gateway_protocol_plugin_manifest_count"],
            "gateway_protocol_plugin_descriptor_count": checks["gateway_protocol_plugin_descriptor_count"],
            "gateway_protocol_validation_configured": checks["gateway_protocol_validation_configured"],
            "gateway_protocol_validation_ok": checks["gateway_protocol_validation_ok"],
            "gateway_protocol_validation_manifest_count": checks["gateway_protocol_validation_manifest_count"],
            "phase_delivery_pass": (phase_delivery.get("summary") or {}).get("pass", 0),
            "phase_delivery_warn": (phase_delivery.get("summary") or {}).get("warn", 0),
            "phase_delivery_fail": (phase_delivery.get("summary") or {}).get("fail", 0),
            "phase_delivery_external_required": (phase_delivery.get("summary") or {}).get("external_required", 0),
            "alarm_closure_stats_available": checks["alarm_closure_stats_available"],
            "alarm_reviewed_total": checks["alarm_reviewed_total"],
            "alarm_review_coverage_rate": checks["alarm_review_coverage_rate"],
            "alarm_evidence_total": checks["alarm_evidence_total"],
            "alarm_review_evidence_coverage_rate": checks["alarm_review_evidence_coverage_rate"],
            "field_configuration_audit_ready": checks["field_configuration_audit_ready"],
            "field_configuration_audit_external_required": checks["field_configuration_audit_external_required"],
            "field_closure_pack_ready": checks["field_closure_pack_ready"],
            "field_closure_pack_open_actions": checks["field_closure_pack_open_actions"],
            "field_closure_submission_validation_ready": checks["field_closure_submission_validation_ready"],
            "field_closure_submission_ready_actions": checks["field_closure_submission_ready_actions"],
            "field_closure_submission_blocked_actions": checks["field_closure_submission_blocked_actions"],
            "p1_recognition_ready": checks["p1_recognition_ready"],
            "p1_recognition_software_ready": checks["p1_recognition_software_ready"],
            "p1_recognition_field_ready": checks["p1_recognition_field_ready"],
            "p1_recognition_release_ready": checks["p1_recognition_release_ready"],
            "p1_recognition_external_required_count": checks["p1_recognition_external_required_count"],
            "p1_recognition_fail": checks["p1_recognition_fail"],
            "p1_field_closure_task_total": checks["p1_field_closure_task_total"],
            "p1_field_closure_task_open": checks["p1_field_closure_task_open"],
            "p2_operations_ready": checks["p2_operations_ready"],
            "p2_operations_monthly_ready": checks["p2_operations_monthly_ready"],
            "p2_operations_acceptance_ready": checks["p2_operations_acceptance_ready"],
            "p2_operations_shadow_ready": checks["p2_operations_shadow_ready"],
            "p2_operations_rollback_ready": checks["p2_operations_rollback_ready"],
            "p2_operations_external_required_count": checks["p2_operations_external_required_count"],
            "p2_operations_fail": checks["p2_operations_fail"],
            "shadow_seven_day_ready": checks["shadow_seven_day_ready"],
            "rollback_drill_ready": checks["rollback_drill_ready"],
            "operations_acceptance_ready": checks["operations_acceptance_ready"],
        },
        "checks": checks,
        "issues": issues,
        "warnings": warnings,
        "preflight": preflight,
        "visual_model_registry": {
            "active_model": registry.get("active_model", ""),
            "active_stage": registry.get("active_stage", ""),
            "registration_gate": gate,
            "activation_history_count": len(list(registry.get("activation_history") or [])),
        },
        "external_roi_compare": external_roi_report,
        "field_enhanced_acceptance": field_enhanced_acceptance_report,
        "field_resource_closure": field_resource_closure_manifest,
        "field_configuration_audit": field_configuration_audit,
        "field_closure_pack": field_closure_pack,
        "field_closure_submission_validation": field_closure_submission_validation,
        "p1_recognition_readiness": p1_recognition_readiness,
        "p1_field_closure_tasks": p1_field_closure_tasks,
        "p2_operations_readiness": p2_operations_readiness,
        "gateway_protocol_validation": gateway_protocol_validation,
        "phase_delivery": phase_delivery,
        "postgresql_runtime_smoke": postgresql_runtime_smoke_report,
        "postgresql_migration": postgresql_migration_manifest,
        "postgresql_cutover_drill": postgresql_cutover_drill_report,
        "alarm_closure": alarm_closure_stats,
        "shadow_validation": shadow_validation_report,
        "rollback_drill": rollback_drill_report,
        "operations_acceptance": operations_acceptance_report,
    }
    return result


def render_markdown_report(result: dict) -> str:
    status = "READY" if result.get("ready") else "BLOCKED"
    lines = [
        "# Production Release Readiness",
        "",
        f"- Status: `{status}`",
        f"- Checked at: `{result.get('checked_at', '')}`",
        f"- Config: `{result.get('config_path', '')}`",
        f"- Registry: `{result.get('registry_root', '')}`",
        f"- Active model: `{(result.get('summary') or {}).get('active_model', '') or '-'}`",
        f"- Active stage: `{(result.get('summary') or {}).get('active_stage', '') or '-'}`",
        "",
        "## Checks",
        "",
    ]
    checks = result.get("checks") or {}
    for key in (
        "preflight_ready",
        "database_backend",
        "postgresql_live_check_requested",
        "postgresql_live_check_ok",
        "postgresql_runtime_smoke_report_exists",
        "postgresql_runtime_smoke_ok",
        "postgresql_runtime_smoke_checked_count",
        "postgresql_migration_manifest_exists",
        "postgresql_migration_exported_table_count",
        "postgresql_cutover_drill_report_exists",
        "postgresql_cutover_drill_ready",
        "postgresql_cutover_drill_database_url_source",
        "gateway_protocol_plugin_configured",
        "gateway_protocol_plugin_ok",
        "gateway_protocol_plugin_manifest_count",
        "gateway_protocol_plugin_descriptor_count",
        "gateway_protocol_validation_configured",
        "gateway_protocol_validation_ok",
        "gateway_protocol_validation_manifest_count",
        "alarm_closure_stats_available",
        "alarm_reviewed_total",
        "alarm_review_coverage_rate",
        "alarm_false_positive_total",
        "alarm_evidence_total",
        "alarm_alarms_with_evidence",
        "alarm_reviewed_with_evidence",
        "alarm_review_evidence_coverage_rate",
        "active_model_registered",
        "active_stage_is_production",
        "production_activation_ready",
        "metrics_path_exists",
        "field_replay_report_exists",
        "field_coverage_report_exists",
        "external_roi_compare_report_exists",
        "external_roi_compare_ok",
        "external_roi_compare_local_enabled",
        "external_roi_compare_local_quality_gate_enabled",
        "external_roi_compare_local_quality_gate_ready",
        "field_enhanced_acceptance_report_exists",
        "field_enhanced_acceptance_ready",
        "field_enhanced_acceptance_field_ready",
        "field_enhanced_acceptance_external_required",
        "field_enhanced_acceptance_pass",
        "field_enhanced_acceptance_warn",
        "field_enhanced_acceptance_fail",
        "field_enhanced_acceptance_external_required_count",
        "field_resource_closure_manifest_exists",
        "field_resource_closure_ready",
        "field_resource_closure_pass",
        "field_resource_closure_warn",
        "field_resource_closure_fail",
        "field_resource_closure_external_required",
        "field_configuration_audit_exists",
        "field_configuration_audit_ready",
        "field_configuration_audit_external_required",
        "field_closure_pack_exists",
        "field_closure_pack_ready",
        "field_closure_pack_open_actions",
        "field_closure_submission_validation_exists",
        "field_closure_submission_validation_ready",
        "field_closure_submission_ready_actions",
        "field_closure_submission_blocked_actions",
        "p1_recognition_readiness_exists",
        "p1_recognition_ready",
        "p1_recognition_software_ready",
        "p1_recognition_field_ready",
        "p1_recognition_release_ready",
        "p1_recognition_external_required_count",
        "p1_recognition_fail",
        "p1_field_closure_tasks_exists",
        "p1_field_closure_task_total",
        "p1_field_closure_task_open",
        "p2_operations_readiness_exists",
        "p2_operations_ready",
        "p2_operations_monthly_ready",
        "p2_operations_acceptance_ready",
        "p2_operations_shadow_ready",
        "p2_operations_rollback_ready",
        "p2_operations_external_required_count",
        "p2_operations_fail",
        "rollback_candidate_available",
        "shadow_validation_report_exists",
        "shadow_seven_day_ready",
        "rollback_drill_report_exists",
        "rollback_drill_ready",
        "operations_acceptance_report_exists",
        "operations_acceptance_ready",
    ):
        lines.append(f"- `{key}`: `{checks.get(key)}`")

    lines.extend(["", "## Issues", ""])
    issues = list(result.get("issues") or [])
    if issues:
        for issue in issues:
            lines.append(f"- `{issue.get('check', '')}`: {issue.get('message', '')}")
    else:
        lines.append("- None")

    lines.extend(["", "## Warnings", ""])
    warnings = list(result.get("warnings") or [])
    if warnings:
        for warning in warnings:
            lines.append(f"- `{warning.get('check', '')}`: {warning.get('message', '')}")
    else:
        lines.append("- None")

    lines.extend(["", "## Evidence", ""])
    for key in (
        "metrics_path",
        "field_replay_report_path",
        "field_coverage_report_path",
        "external_roi_compare_report_path",
        "field_enhanced_acceptance_report_path",
        "field_resource_closure_manifest_path",
        "field_configuration_audit_path",
        "field_closure_pack_path",
        "field_closure_submission_validation_path",
        "p1_recognition_readiness_path",
        "p1_field_closure_tasks_path",
        "p2_operations_readiness_path",
        "postgresql_runtime_smoke_report_path",
        "postgresql_migration_manifest_path",
        "postgresql_cutover_drill_report_path",
        "shadow_validation_report_path",
        "rollback_drill_report_path",
        "operations_acceptance_report_path",
    ):
        lines.append(f"- `{key}`: `{checks.get(key) or '-'}`")
    lines.append(f"- `postgresql_runtime_smoke_missing_tables`: `{checks.get('postgresql_runtime_smoke_missing_tables')}`")
    lines.append(f"- `postgresql_migration_missing_tables`: `{checks.get('postgresql_migration_missing_tables')}`")
    lines.append(f"- `external_roi_compare_local_coverage_rate`: `{checks.get('external_roi_compare_local_coverage_rate')}`")
    lines.append(f"- `external_roi_compare_local_agreement_rate`: `{checks.get('external_roi_compare_local_agreement_rate')}`")
    lines.append("")
    phase_delivery = result.get("phase_delivery") if isinstance(result.get("phase_delivery"), dict) else {}
    if phase_delivery:
        lines.extend(["## Phase Delivery", ""])
        summary = phase_delivery.get("summary") if isinstance(phase_delivery.get("summary"), dict) else {}
        lines.append(
            f"- pass `{summary.get('pass', 0)}`, warn `{summary.get('warn', 0)}`, "
            f"fail `{summary.get('fail', 0)}`, external_required `{summary.get('external_required', 0)}`"
        )
        for phase in list(phase_delivery.get("phases") or []):
            lines.append(f"- `{phase.get('id', '')}`: `{phase.get('status', '')}`")
        lines.append("")
    return "\n".join(lines)


def write_reports(result: dict, output_dir: str | Path) -> dict:
    target = Path(output_dir).resolve()
    target.mkdir(parents=True, exist_ok=True)
    stem = f"production-release-readiness-{_utc_timestamp()}"
    json_path = target / f"{stem}.json"
    markdown_path = target / f"{stem}.md"
    json_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    markdown_path.write_text(render_markdown_report(result), encoding="utf-8")
    return {
        "json_report_path": str(json_path),
        "markdown_report_path": str(markdown_path),
    }


def _json_bytes(payload: Any) -> bytes:
    return json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")


def write_evidence_pack(result: dict, output_dir: str | Path) -> dict:
    target = Path(output_dir).resolve()
    target.mkdir(parents=True, exist_ok=True)
    archive_path = target / f"production-release-evidence-pack-{_utc_timestamp()}.zip"
    checks = result.get("checks") if isinstance(result.get("checks"), dict) else {}
    manifest = {
        "schema_version": "production-release-evidence-pack.v1",
        "created_at": datetime.now(UTC).isoformat(),
        "ready": bool(result.get("ready")),
        "included": [],
        "missing": [],
    }

    payload_entries = {
        "production-release-readiness.json": result,
        "production-release-readiness.md": render_markdown_report(result),
        "preflight.json": result.get("preflight") or {},
        "external-roi-compare.json": result.get("external_roi_compare") or {},
        "field-enhanced-acceptance.json": result.get("field_enhanced_acceptance") or {},
        "field-resource-closure-manifest.json": result.get("field_resource_closure") or {},
        "field-configuration-audit.json": result.get("field_configuration_audit") or {},
        "field-closure-pack.json": result.get("field_closure_pack") or {},
        "field-closure-submission-validation.json": result.get("field_closure_submission_validation") or {},
        "p1-recognition-readiness.json": result.get("p1_recognition_readiness") or {},
        "p1-field-closure-tasks.json": result.get("p1_field_closure_tasks") or {},
        "p2-operations-readiness.json": result.get("p2_operations_readiness") or {},
        "gateway-protocol-validation.json": result.get("gateway_protocol_validation") or {},
        "phase-delivery-status.json": result.get("phase_delivery") or {},
        "phase-delivery-status.md": render_phase_delivery_markdown(result.get("phase_delivery") or {}),
        "postgresql-runtime-smoke.json": result.get("postgresql_runtime_smoke") or {},
        "postgresql-migration.json": result.get("postgresql_migration") or {},
        "postgresql-cutover-drill.json": result.get("postgresql_cutover_drill") or {},
        "alarm-closure.json": result.get("alarm_closure") or {},
        "shadow-validation.json": result.get("shadow_validation") or {},
        "rollback-drill.json": result.get("rollback_drill") or {},
        "operations-acceptance.json": result.get("operations_acceptance") or {},
    }
    evidence_path_keys = (
        "metrics_path",
        "field_replay_report_path",
        "field_coverage_report_path",
        "external_roi_compare_report_path",
        "field_enhanced_acceptance_report_path",
        "field_resource_closure_manifest_path",
        "field_configuration_audit_path",
        "field_closure_pack_path",
        "field_closure_submission_validation_path",
        "p1_recognition_readiness_path",
        "p1_field_closure_tasks_path",
        "p2_operations_readiness_path",
        "postgresql_runtime_smoke_report_path",
        "postgresql_migration_manifest_path",
        "postgresql_cutover_drill_report_path",
        "shadow_validation_report_path",
        "rollback_drill_report_path",
        "operations_acceptance_report_path",
    )

    with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
        for arcname, payload in payload_entries.items():
            data = payload.encode("utf-8") if isinstance(payload, str) else _json_bytes(payload)
            bundle.writestr(arcname, data)
            manifest["included"].append({"kind": "payload", "name": arcname})

        for key in evidence_path_keys:
            raw_path = str(checks.get(key) or "").strip()
            if not raw_path:
                manifest["missing"].append({"key": key, "reason": "not configured"})
                continue
            source = Path(raw_path)
            if not source.exists() or not source.is_file():
                manifest["missing"].append({"key": key, "path": raw_path, "reason": "not found"})
                continue
            arcname = f"evidence/{key}/{source.name}"
            bundle.write(source, arcname)
            manifest["included"].append({"kind": "file", "key": key, "path": str(source), "name": arcname})

        bundle.writestr("manifest.json", _json_bytes(manifest))

    return {
        "archive_path": str(archive_path),
        "filename": archive_path.name,
        "included_count": len(manifest["included"]),
        "missing": manifest["missing"],
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Verify production release readiness.")
    parser.add_argument(
        "--config",
        default=os.environ.get("MONITOR_CONFIG_PATH", str(PROJECT_ROOT / "config" / "system.json")),
        help="System config path.",
    )
    parser.add_argument(
        "--registry-root",
        default=str(PROJECT_ROOT / "assets" / "models" / "registry"),
        help="Visual model registry root.",
    )
    parser.add_argument(
        "--output-dir",
        default=str(PROJECT_ROOT / "logs" / "production-release-readiness"),
        help="Directory for JSON and Markdown reports.",
    )
    parser.add_argument(
        "--allow-pilot",
        action="store_true",
        help="Do not require the active visual model stage to be production. Intended for pilot dry-runs only.",
    )
    parser.add_argument(
        "--require-alarm-evidence",
        action="store_true",
        help="Require reviewed-alert evidence coverage before declaring formal field acceptance ready.",
    )
    parser.add_argument(
        "--require-field-configuration-audit",
        action="store_true",
        help="Require all deployed camera, ROI, sensor, and audio point calibration checks to be closed.",
    )
    parser.add_argument(
        "--require-p1-recognition-readiness",
        action="store_true",
        help="Require P1 recognition readiness report to pass software, field, and release evidence gates.",
    )
    parser.add_argument(
        "--require-p2-operations-readiness",
        action="store_true",
        help="Require P2 monthly, seven-day, shadow, rollback, review, evidence, and notification gates to pass.",
    )
    parser.add_argument(
        "--require-shadow-evidence",
        action="store_true",
        help="Require seven-day shadow evidence and a safe rollback drill before formal release.",
    )
    parser.add_argument(
        "--require-operations-acceptance",
        action="store_true",
        help="Require seven-day field stability, property sign-off, and operations SLA evidence.",
    )
    parser.add_argument(
        "--evidence-pack-dir",
        default="",
        help="Optional directory for a zipped production release evidence pack.",
    )
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    result = collect_production_release_readiness(
        config_path=args.config,
        registry_root=args.registry_root,
        require_production_stage=not args.allow_pilot,
        require_alarm_evidence=args.require_alarm_evidence,
        require_field_configuration_audit=args.require_field_configuration_audit,
        require_p1_recognition_readiness=args.require_p1_recognition_readiness,
        require_p2_operations_readiness=args.require_p2_operations_readiness,
        require_shadow_evidence=args.require_shadow_evidence,
        require_operations_acceptance=args.require_operations_acceptance,
    )
    artifacts = write_reports(result, args.output_dir)
    if args.evidence_pack_dir:
        artifacts["evidence_pack"] = write_evidence_pack(result, args.evidence_pack_dir)
    result["artifacts"] = artifacts
    Path(artifacts["json_report_path"]).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ready"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
