"""Generate an actionable field-closure pack without fabricating evidence."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


# Windows filesystem mtimes and UTC timestamps can differ by a few ticks when
# a report is written immediately after its evidence. This only absorbs clock
# precision, not a genuinely stale regenerated readiness report.
P1_REPORT_FRESHNESS_TOLERANCE_SECONDS = 2


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _stamp() -> str:
    return datetime.now(UTC).strftime("%Y%m%d-%H%M%SZ")


def _load_dict(path: str | Path) -> dict:
    candidate = Path(path)
    if not str(path) or not candidate.exists():
        return {}
    try:
        payload = json.loads(candidate.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _camera_id_from_item(item: dict) -> str:
    parts = str(item.get("id") or "").split(":")
    if len(parts) >= 3 and parts[0] in {"indicator", "meter", "switch", "camera"}:
        return parts[1]
    return str(item.get("asset_id") or "")


def _stable_action_id(action: dict) -> str:
    seed = "|".join(
        [
            str(action.get("area") or "unknown"),
            str(action.get("source_item_id") or ""),
            str(action.get("asset_id") or ""),
            str(action.get("objective") or ""),
        ]
    )
    return f"field-{hashlib.sha256(seed.encode('utf-8')).hexdigest()[:16]}"


def _action_for_gap(item: dict) -> dict:
    area = str(item.get("asset_type") or "unknown")
    asset_id = str(item.get("asset_id") or "")
    camera_id = _camera_id_from_item(item)
    missing = list(item.get("missing") or [])
    base = {
        "source_item_id": str(item.get("id") or ""),
        "area": area,
        "asset_id": asset_id,
        "camera_id": camera_id if camera_id != asset_id else "",
        "label": str(item.get("label") or ""),
        "missing_configuration": missing,
        "status": "external_required",
        "do_not_autofill": True,
        "validation_rules": [
            {
                "report_key": "field_configuration_audit",
                "type": "report_item_status",
                "item_id": str(item.get("id") or ""),
                "expected": "pass",
            }
        ],
    }
    if area == "camera":
        return {
            **base,
            "objective": "按摄像机完成火烟区域诊断、最小目标尺寸和正常场景误报验证。",
            "operator_steps": [
                "采集该摄像机正常昼夜样本、反光/遮挡样本和火烟挑战样本。",
                "根据最小可见火/烟目标测量 fire_min_area_ratio 与 smoke_min_area_ratio。",
                "启用 enable_roi_diagnostics，并保留掩膜、最小面积和回放报告。",
            ],
            "api_hint": {"method": "PUT", "path": f"/api/cameras/{asset_id}", "payload_keys": ["config.enable_roi_diagnostics", "config.fire_min_area_ratio", "config.smoke_min_area_ratio"]},
            "required_evidence": ["normal_scene_replay", "fire_smoke_field_manifest", "false_alarm_report", "operator_approval"],
            "acceptance": "重新运行 field_configuration_audit 后该 camera fire-smoke 项 pass，且独立火烟现场评估召回率 >=95%。",
        }
    if area == "indicator":
        return {
            **base,
            "objective": "通过 off/on/blink 现场样本生成 HSV 与亮灭滞回建议，并经回放后人工批准。",
            "operator_steps": [
                "采集熄灭、常亮、闪烁、不同曝光/白平衡、夜间样本。",
                "调用 calibration-proposals 接口生成建议，不直接改生产配置。",
                "用回放报告证明 after_pass_rate >=98% 且不低于 before_pass_rate 后再批准应用。",
            ],
            "api_hint": {
                "propose": f"POST /api/cameras/{camera_id}/indicators/{asset_id}/calibration-proposals",
                "approve": f"POST /api/cameras/{camera_id}/indicators/{asset_id}/calibration-proposals/{{proposal_id}}/approve",
            },
            "required_evidence": ["off_on_blink_samples", "day_night_samples", "calibration_proposal", "roi_replay_report", "approval_audit"],
            "acceptance": "指示灯配置包含 hsv_calibrated、亮灭阈值、标定版本和回放报告路径；低质量样本输出 unknown/unavailable。",
        }
    if area == "meter":
        return {
            **base,
            "objective": "完成仪表几何、指针颜色和 Median+MAD 稳定参数标定。",
            "operator_steps": [
                "记录表盘中心、有效半径、指针 HSV、角度范围或至少两个标定点。",
                "采集人工参考读数和回放样本，覆盖正常/预警/严重区间。",
                "配置 meter_mad_multiplier、meter_stability_window 和低置信度 unknown 策略。",
            ],
            "api_hint": {"method": "POST", "path": f"/api/cameras/{camera_id}/meters", "payload_keys": ["dial_radius", "angle_calibration_points", "needle_hsv_lower", "needle_hsv_upper", "meter_mad_multiplier"]},
            "required_evidence": ["manual_reference_readings", "geometry_export", "pointer_hsv_export", "meter_replay_report"],
            "acceptance": "模拟表满量程误差 <=2%，数字表有效样本准确率 >=98%。",
        }
    if area == "audio":
        return {
            **base,
            "objective": "采集已确认正常的 30-60 分钟多工况音频基线，并验证采集质量状态。",
            "operator_steps": [
                "分别标记白天、夜间、空载、满载、空调/水泵/风机启停等工况。",
                "确认无音轨、静音、削波、流中断只产生采集质量状态。",
                "生成 baseline profile，并保留 24 小时正常运行误报统计。",
            ],
            "api_hint": {"method": "POST", "path": f"/api/audio-sources/{asset_id}/baseline-capture", "payload_keys": ["confirmed_normal", "operating_mode", "duration_seconds"]},
            "required_evidence": ["30min_normal_baseline", "operating_mode_labels", "source_probe", "24h_false_alarm_report"],
            "acceptance": "连续 24 小时正常运行每源误报 <=1 次；无音轨/静音/削波不得生成机械异常告警。",
        }
    return {
        **base,
        "objective": "补齐该现场配置缺口并归档证据。",
        "operator_steps": ["按缺失字段采集现场证据。", "更新配置后重新运行审计。"],
        "required_evidence": ["configuration_export", "operator_approval", "replay_or_probe_report"],
        "acceptance": "重新运行 field_configuration_audit 后该项 pass。",
    }


def _sensor_calibration_actions(monthly: dict) -> list[dict]:
    calibration = (((monthly.get("metrics") or {}).get("sensors") or {}).get("calibration") or {})
    actions = []
    for item in list(calibration.get("items") or []):
        if str(item.get("status") or "") != "unscheduled":
            continue
        sensor_id = str(item.get("sensor_id") or "")
        actions.append(
            {
                "area": "sensor",
                "asset_id": sensor_id,
                "status": "external_required",
                "objective": "补齐传感器校准版本、校准时间、物理范围和变化速率限制。",
                "operator_steps": [
                    "核对安装点、量程、单位和网关寄存器映射。",
                    "录入 calibration_version 与 calibrated_at；没有实际校准证书时不得填写。",
                    "配置 physical_min_value、physical_max_value、max_change_per_minute_override 和 register_mapping_quality。",
                ],
                "api_hint": {"method": "PUT", "path": f"/api/sensors/{sensor_id}", "payload_keys": ["physical_min_value", "physical_max_value", "max_change_per_minute_override", "calibration_version", "calibrated_at", "register_mapping_quality"]},
                "required_evidence": ["calibration_certificate_or_record", "gateway_register_report", "raw_to_calibrated_history_export"],
                "acceptance": "月报 sensor_calibration_schedule_complete 通过，且越界/乱序/时钟异常/通信中断可追溯。",
                "do_not_autofill": True,
                "validation_rules": [
                    {
                        "report_key": "monthly_quality_report",
                        "type": "boolean_path",
                        "path": "acceptance.requirements.sensor_calibration_schedule_complete",
                        "expected": True,
                    }
                ],
            }
        )
    return actions


def _operation_actions(operations: dict, monthly: dict) -> list[dict]:
    acceptance = operations.get("acceptance") if isinstance(operations.get("acceptance"), dict) else {}
    requirements = acceptance.get("requirements") if isinstance(acceptance.get("requirements"), dict) else {}
    monthly_acceptance = monthly.get("acceptance") if isinstance(monthly.get("acceptance"), dict) else {}
    monthly_requirements = monthly_acceptance.get("requirements") if isinstance(monthly_acceptance.get("requirements"), dict) else {}
    actions = []
    if requirements.get("shadow_seven_day_passed") is not True:
        actions.append({
            "area": "shadow",
            "status": "external_required",
            "objective": "启动候选模型 shadow run 并连续采样至少 7 天。",
            "api_hint": {"start": "POST /api/system/visual-models/shadow-runs", "observations": "POST /api/system/visual-models/shadow-runs/{run_id}/observations", "complete": "POST /api/system/visual-models/shadow-runs/{run_id}/complete"},
            "required_evidence": ["shadow-evaluation-report.json", "shadow-evaluation-validation-latest.json"],
            "acceptance": "shadow duration >=7 天、样本数达到门槛、未触发回滚条件，且仍需人工审批生产发布。",
            "validation_rules": [{"report_key": "operations_acceptance", "type": "boolean_path", "path": "acceptance.requirements.shadow_seven_day_passed", "expected": True}],
        })
    if requirements.get("field_seven_day_stability_passed") is not True:
        actions.append({
            "area": "operations",
            "status": "external_required",
            "objective": "完成七天现场稳定运行记录和物业签字。",
            "artifact_hint": "logs/seven-day-stability/field-run-manifest.json",
            "required_evidence": ["7 daily observations", "operator evidence uri", "property signature reference"],
            "acceptance": "operations-acceptance 中 seven_day_duration、seven_daily_observations、property_review_signed 全部通过。",
            "validation_rules": [{"report_key": "operations_acceptance", "type": "boolean_path", "path": "acceptance.requirements.field_seven_day_stability_passed", "expected": True}],
        })
    if monthly_requirements.get("alarm_review_coverage_gte_95pct") is not True or requirements.get("alarm_review_coverage_gte_95pct") is not True:
        actions.append({
            "area": "workflow",
            "status": "external_required",
            "objective": "补齐告警人工复核和处置证据，优先处理重复离线告警和关键告警。",
            "api_hint": {"review": "POST /api/alarms/{alarm_id}/review", "evidence": "POST /api/alarms/{alarm_id}/evidence"},
            "required_evidence": ["review classification", "photo/audio/work_order evidence", "reviewer"],
            "acceptance": "复核覆盖率 >=95%，证据留存率 >=90%，5 分钟重复告警率建议 <=5%。",
            "validation_rules": [
                {"report_key": "operations_acceptance", "type": "boolean_path", "path": "acceptance.requirements.alarm_review_coverage_gte_95pct", "expected": True},
                {"report_key": "operations_acceptance", "type": "boolean_path", "path": "acceptance.requirements.evidence_retention_gte_90pct", "expected": True},
                {"report_key": "operations_acceptance", "type": "boolean_path", "path": "acceptance.requirements.repeat_alarm_rate_lte_5pct", "expected": True},
                {"report_key": "operations_acceptance", "type": "boolean_path", "path": "acceptance.requirements.critical_notification_latency_lte_30_seconds", "expected": True},
            ],
        })
    return actions


def _p1_task_actions(p1_tasks: dict) -> list[dict]:
    actions = []
    for task in list(p1_tasks.get("tasks") or []):
        if not isinstance(task, dict) or str(task.get("status") or "open").lower() == "closed":
            continue
        asset = task.get("asset") if isinstance(task.get("asset"), dict) else {}
        source_item_id = str(task.get("id") or "")
        readiness_item_id = str(asset.get("readiness_item_id") or "")
        camera_id = _camera_id_from_item({"id": readiness_item_id})
        capability_id = str(task.get("capability_id") or "")
        required_evidence = [str(item) for item in list(task.get("required_evidence") or []) if str(item).strip()]
        if not source_item_id or not capability_id or not required_evidence:
            continue
        actions.append(
            {
                "source_item_id": source_item_id,
                "area": str(asset.get("type") or task.get("type") or "p1"),
                "asset_id": str(asset.get("id") or ""),
                "camera_id": camera_id if camera_id != str(asset.get("id") or "") else "",
                "label": str(asset.get("label") or task.get("capability_label") or ""),
                "p1_task_type": str(task.get("type") or ""),
                "p1_capability_id": capability_id,
                "missing_configuration": list(task.get("missing") or []),
                "status": "external_required",
                "objective": str(task.get("objective") or ""),
                "operator_steps": [
                    "Upload the required field samples, exports, replay report, and approval record for this P1 task.",
                    "Regenerate the P1 readiness report after applying approved configuration changes.",
                    "Submit the regenerated P1 readiness report for automatic capability-level verification.",
                ],
                "required_evidence": required_evidence,
                "acceptance": str(task.get("acceptance") or "The corresponding P1 capability must be ready."),
                "do_not_autofill": True,
                "validation_rules": [
                    {
                        "report_key": "p1_recognition_readiness",
                        "type": "p1_capability_ready",
                        "capability_id": capability_id,
                        "expected": True,
                    }
                ],
            }
        )
    return actions


def _templates() -> dict[str, Any]:
    return {
        "field-evidence-manifest-template.json": {
            "schema_version": "field-evidence-manifest.v1",
            "roi_evidence": [
                {
                    "camera_id": "camera-id",
                    "roi_type": "indicator|meter|switch|water_leak",
                    "roi_id": "roi-id",
                    "samples": [
                        {"coverage_class": "normal", "path": "evidence/roi/normal.jpg", "source": "field"},
                        {"coverage_class": "abnormal", "path": "evidence/roi/abnormal.jpg", "source": "field"},
                        {"coverage_class": "glare_or_occlusion", "path": "evidence/roi/glare-or-occlusion.jpg", "source": "field"},
                        {"coverage_class": "low_light", "path": "evidence/roi/low-light.jpg", "source": "field"},
                    ],
                    "replay_report_path": "evidence/roi/replay-report.json",
                    "approval": {
                        "decision": "approved",
                        "approved_by": "",
                        "approved_at": "",
                        "record_path": "evidence/roi/approval-record.json",
                    },
                    "meter_acceptance": {
                        "perspective_correction": True,
                        "geometry_calibrated": True,
                        "mad_stability_filter": True,
                        "closeup_camera_recommendation": "required|not_required|installed_camera_id",
                    },
                }
            ],
            "camera_negative_libraries": [
                {
                    "camera_id": "camera-id",
                    "samples": [
                        {"category": "reflection", "path": "evidence/negative/reflection.jpg", "source": "field"},
                        {"category": "lighting", "path": "evidence/negative/lighting.jpg", "source": "field"},
                        {"category": "steam", "path": "evidence/negative/steam.jpg", "source": "field"},
                        {"category": "passing_person", "path": "evidence/negative/passing-person.jpg", "source": "field"},
                        {"category": "compression_noise", "path": "evidence/negative/compression-noise.jpg", "source": "field"},
                        {"category": "low_light", "path": "evidence/negative/low-light.jpg", "source": "field"},
                    ],
                }
            ],
        },
        "indicator-calibration-samples-template.json": {
            "operator": "",
            "samples": [
                {"expected_state": "off", "image_base64": "", "cropped": True, "condition": "day|night|exposure_variant"},
                {"expected_state": "on", "image_base64": "", "cropped": True, "condition": "day|night|exposure_variant"},
            ],
        },
        "fire-smoke-field-evaluation-template.json": {
            "source": "field",
            "sample_count": 0,
            "label_counts": {"fire": 0, "smoke": 0},
            "recall": None,
            "false_alarms_per_camera_day": None,
            "grouping_rule": "test set must not share camera+event with training set",
        },
        "meter-calibration-template.json": {
            "center_x": None,
            "center_y": None,
            "dial_radius": None,
            "angle_calibration_points": [{"angle": None, "value": None}, {"angle": None, "value": None}],
            "needle_hsv_lower": [],
            "needle_hsv_upper": [],
            "meter_mad_multiplier": 3.0,
        },
        "audio-baseline-template.json": {
            "confirmed_normal": True,
            "duration_seconds": 1800,
            "operating_condition": "day|night|no_load|full_load|pump_start_stop|fan_start_stop|air_conditioner_start_stop|normal_inspection",
            "coverage_tags": [
                "day",
                "night",
                "no_load",
                "full_load",
                "pump_start_stop",
                "fan_start_stop",
                "air_conditioner_start_stop",
                "normal_inspection",
            ],
            "enforce_field_coverage": True,
            "quality_states_to_verify": ["no_track", "silence", "clipping", "stream_interrupted", "healthy"],
        },
        "sensor-calibration-template.json": {
            "physical_min_value": None,
            "physical_max_value": None,
            "max_change_per_minute_override": None,
            "calibration_version": "",
            "calibrated_at": "",
            "register_mapping_quality": "verified",
        },
        "shadow-run-template.json": {
            "candidate_model": "",
            "reference_model": "current production model",
            "rollback_conditions": {"min_agreement_rate": 0.95, "max_false_alarm_rate_delta": 0.05, "max_unavailable_rate_delta": 0.02, "min_sample_count": 1},
        },
        "field-run-manifest-template.json": {
            "site_id": "",
            "started_at": "",
            "ended_at": "",
            "daily_observations": [{"date": "YYYY-MM-DD", "operator": "", "evidence_uri": "", "metrics": {"system_healthy": False}}],
            "property_review": {"reviewer": "", "reviewed_at": "", "decision": "accepted", "signature_reference": ""},
        },
    }


def build_closure_pack(
    *,
    configuration_audit: dict,
    validation_tasks: dict,
    monthly_report: dict,
    operations_report: dict,
    p1_tasks: dict | None = None,
) -> dict:
    audit_items = [item for item in list(configuration_audit.get("items") or []) if isinstance(item, dict)]
    gap_actions = [_action_for_gap(item) for item in audit_items if str(item.get("status") or "") == "external_required"]
    sensor_actions = _sensor_calibration_actions(monthly_report)
    operation_actions = _operation_actions(operations_report, monthly_report)
    p1_actions = _p1_task_actions(p1_tasks or {})
    all_actions = [*gap_actions, *sensor_actions, *operation_actions, *p1_actions]
    for action in all_actions:
        action["action_id"] = _stable_action_id(action)
    summary = {
        "configuration_gap_actions": len(gap_actions),
        "sensor_calibration_actions": len(sensor_actions),
        "operations_actions": len(operation_actions),
        "p1_task_actions": len(p1_actions),
        "total_open_actions": len(all_actions),
        "ready": len(all_actions) == 0,
    }
    pack = {
        "schema_version": "field-closure-pack.v1",
        "generated_at": _utc_now(),
        "summary": summary,
        "actions": all_actions,
        "validation_task_count": len(list(validation_tasks.get("tasks") or [])),
        "source_reports": {
            "field_configuration_audit": str(configuration_audit.get("source") or "logs/field-configuration-audit/field-configuration-audit.json"),
            "field_validation_tasks": str(validation_tasks.get("source") or "logs/field-validation-tasks/field-validation-tasks-latest.json"),
            "monthly_quality_report": str(monthly_report.get("source") or "logs/monthly-quality-report/monthly-monitoring-quality-latest.json"),
            "operations_acceptance": str(operations_report.get("source") or "logs/operations-acceptance/operations-acceptance-latest.json"),
            "p1_field_closure_tasks": str((p1_tasks or {}).get("source") or "logs/p1-field-closure-tasks/p1-field-closure-tasks.json"),
        },
        "completion_rule": "Only close an action after its evidence artifact exists and the matching audit/acceptance report passes. P1 actions additionally require the corresponding capability to be ready in a freshly generated P1 readiness report. Do not fill physical calibration or field-test values from defaults.",
        "templates": _templates(),
    }
    pack["templates"]["field-closure-submission-template.json"] = build_closure_submission_template(pack)
    return pack


def build_closure_submission_template(pack: dict) -> dict:
    actions = []
    for action in list(pack.get("actions") or []):
        report_keys = sorted(
            {
                str(rule.get("report_key") or "")
                for rule in list(action.get("validation_rules") or [])
                if isinstance(rule, dict) and str(rule.get("report_key") or "")
            }
        )
        actions.append(
            {
                "action_id": str(action.get("action_id") or _stable_action_id(action)),
                "status": "pending",
                "submitted_by": "",
                "submitted_at": "",
                "reviewed_by": "",
                "review_decision": "pending",
                "evidence": [
                    {"type": str(evidence_type), "path": "", "note": ""}
                    for evidence_type in list(action.get("required_evidence") or [])
                ],
                "validation_reports": [
                    {"report_key": report_key, "path": ""} for report_key in report_keys
                ],
            }
        )
    return {
        "schema_version": "field-closure-submission.v1",
        "source_pack_generated_at": str(pack.get("generated_at") or ""),
        "completion_note": "Do not mark completed until local evidence files exist and regenerated audit/acceptance reports pass.",
        "actions": actions,
    }


def _resolve_local_path(raw_path: str, project_root: str | Path) -> Path | None:
    if not str(raw_path or "").strip():
        return None
    candidate = Path(str(raw_path).strip())
    if not candidate.is_absolute():
        candidate = Path(project_root) / candidate
    try:
        return candidate.resolve()
    except OSError:
        return None


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _value_at_path(payload: dict, dotted_path: str) -> Any:
    value: Any = payload
    for segment in str(dotted_path or "").split("."):
        if not segment or not isinstance(value, dict) or segment not in value:
            return None
        value = value[segment]
    return value


def _parse_iso_datetime(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _p1_report_is_fresh(report: dict, evidence_paths: list[Path]) -> tuple[bool, dict]:
    generated_at = _parse_iso_datetime(report.get("generated_at"))
    evidence_times = [datetime.fromtimestamp(path.stat().st_mtime, UTC) for path in evidence_paths if path.is_file()]
    latest_evidence_at = max(evidence_times) if evidence_times else None
    actual = {
        "capability_report_generated_at": generated_at.isoformat() if generated_at else "",
        "latest_evidence_modified_at": latest_evidence_at.isoformat() if latest_evidence_at else "",
        "freshness_tolerance_seconds": P1_REPORT_FRESHNESS_TOLERANCE_SECONDS,
    }
    return bool(
        generated_at
        and latest_evidence_at
        and generated_at >= latest_evidence_at - timedelta(seconds=P1_REPORT_FRESHNESS_TOLERANCE_SECONDS)
    ), actual


def _validate_rule(rule: dict, report: dict, *, evidence_paths: list[Path] | None = None) -> tuple[bool, Any]:
    rule_type = str(rule.get("type") or "")
    expected = rule.get("expected")
    if rule_type == "boolean_path":
        actual = _value_at_path(report, str(rule.get("path") or ""))
        return actual is expected, actual
    if rule_type == "report_item_status":
        item_id = str(rule.get("item_id") or "")
        item = next(
            (
                candidate
                for candidate in list(report.get("items") or [])
                if isinstance(candidate, dict) and str(candidate.get("id") or "") == item_id
            ),
            None,
        )
        actual = item.get("status") if isinstance(item, dict) else None
        return actual == expected, actual
    if rule_type == "p1_capability_ready":
        capability_id = str(rule.get("capability_id") or "")
        capability = next(
            (
                candidate
                for candidate in list(report.get("capabilities") or [])
                if isinstance(candidate, dict) and str(candidate.get("id") or "") == capability_id
            ),
            None,
        )
        capability_ready = capability.get("ready") if isinstance(capability, dict) else None
        fresh, freshness = _p1_report_is_fresh(report, list(evidence_paths or []))
        actual = {"capability_ready": capability_ready, "fresh_after_evidence": fresh, **freshness}
        return capability_ready is expected and fresh, actual
    return False, None


def validate_closure_submission(
    pack: dict,
    submission: dict,
    *,
    project_root: str | Path = PROJECT_ROOT,
) -> dict:
    expected_actions = {
        str(action.get("action_id") or _stable_action_id(action)): action
        for action in list(pack.get("actions") or [])
        if isinstance(action, dict)
    }
    submitted_actions = [item for item in list(submission.get("actions") or []) if isinstance(item, dict)]
    submitted_by_id: dict[str, dict] = {}
    duplicate_ids: set[str] = set()
    for item in submitted_actions:
        action_id = str(item.get("action_id") or "")
        if action_id in submitted_by_id:
            duplicate_ids.add(action_id)
        submitted_by_id[action_id] = item

    items = []
    for action_id, action in expected_actions.items():
        submitted = submitted_by_id.get(action_id)
        errors: list[str] = []
        evidence_results = []
        validation_results = []
        if submitted is None:
            errors.append("submission_missing")
            submitted = {}
        if action_id in duplicate_ids:
            errors.append("duplicate_action_id")
        if str(submitted.get("status") or "") != "completed":
            errors.append("status_not_completed")
        for field in ("submitted_by", "submitted_at", "reviewed_by"):
            if not str(submitted.get(field) or "").strip():
                errors.append(f"{field}_missing")
        if str(submitted.get("review_decision") or "").lower() not in {"approved", "accepted"}:
            errors.append("review_not_approved")

        evidence_by_type = {
            str(item.get("type") or ""): item
            for item in list(submitted.get("evidence") or [])
            if isinstance(item, dict)
        }
        for evidence_type in list(action.get("required_evidence") or []):
            evidence = evidence_by_type.get(str(evidence_type)) or {}
            evidence_path = _resolve_local_path(str(evidence.get("path") or ""), project_root)
            exists = bool(evidence_path and evidence_path.is_file())
            if not exists:
                errors.append(f"evidence_missing:{evidence_type}")
            evidence_results.append(
                {
                    "type": str(evidence_type),
                    "path": str(evidence_path) if evidence_path else "",
                    "exists": exists,
                    "sha256": _file_sha256(evidence_path) if exists and evidence_path else "",
                }
            )

        existing_evidence_paths = [
            Path(item["path"])
            for item in evidence_results
            if item.get("exists") and str(item.get("path") or "").strip()
        ]

        report_by_key = {
            str(item.get("report_key") or ""): item
            for item in list(submitted.get("validation_reports") or [])
            if isinstance(item, dict)
        }
        report_cache: dict[str, dict] = {}
        for rule in list(action.get("validation_rules") or []):
            if not isinstance(rule, dict):
                continue
            report_key = str(rule.get("report_key") or "")
            report_entry = report_by_key.get(report_key) or {}
            report_path = _resolve_local_path(str(report_entry.get("path") or ""), project_root)
            report_payload: dict = {}
            if report_path and report_path.is_file():
                cache_key = str(report_path)
                if cache_key not in report_cache:
                    report_cache[cache_key] = _load_dict(report_path)
                report_payload = report_cache[cache_key]
            passed, actual = _validate_rule(rule, report_payload, evidence_paths=existing_evidence_paths)
            if not passed:
                errors.append(f"validation_failed:{report_key}")
            validation_results.append(
                {
                    "report_key": report_key,
                    "path": str(report_path) if report_path else "",
                    "rule": rule,
                    "actual": actual,
                    "passed": passed,
                }
            )

        items.append(
            {
                "action_id": action_id,
                "area": str(action.get("area") or ""),
                "asset_id": str(action.get("asset_id") or ""),
                "ready": not errors,
                "errors": errors,
                "evidence": evidence_results,
                "validation": validation_results,
            }
        )

    unknown_action_ids = sorted(set(submitted_by_id) - set(expected_actions) - {""})
    ready_count = sum(1 for item in items if item["ready"])
    ready = ready_count == len(expected_actions) and not duplicate_ids and not unknown_action_ids
    return {
        "schema_version": "field-closure-submission-validation.v1",
        "validated_at": _utc_now(),
        "ready": ready,
        "summary": {
            "total_actions": len(expected_actions),
            "ready_actions": ready_count,
            "blocked_actions": len(expected_actions) - ready_count,
            "unknown_action_ids": unknown_action_ids,
            "duplicate_action_ids": sorted(duplicate_ids),
        },
        "items": items,
        "completion_rule": str(pack.get("completion_rule") or ""),
    }


def write_closure_submission_validation(report: dict, output_dir: str | Path) -> dict:
    directory = Path(output_dir).resolve()
    directory.mkdir(parents=True, exist_ok=True)
    stamp = _stamp()
    report_path = directory / f"field-closure-submission-validation-{stamp}.json"
    markdown_path = directory / f"field-closure-submission-validation-{stamp}.md"
    latest_path = directory / "field-closure-submission-validation-latest.json"
    latest_markdown_path = directory / "field-closure-submission-validation-latest.md"
    content = json.dumps(report, ensure_ascii=False, indent=2)
    report_path.write_text(content, encoding="utf-8")
    latest_path.write_text(content, encoding="utf-8")
    markdown = render_closure_submission_validation_markdown(report)
    markdown_path.write_text(markdown, encoding="utf-8")
    latest_markdown_path.write_text(markdown, encoding="utf-8")
    return {
        "report_path": str(report_path),
        "markdown_report_path": str(markdown_path),
        "latest_report_path": str(latest_path),
        "latest_markdown_report_path": str(latest_markdown_path),
    }


def render_closure_submission_validation_markdown(report: dict) -> str:
    summary = report.get("summary") if isinstance(report.get("summary"), dict) else {}
    lines = [
        "# Field Closure Submission Validation",
        "",
        f"- Validated at: `{report.get('validated_at', '')}`",
        f"- Ready: `{report.get('ready', False)}`",
        f"- Total actions: `{summary.get('total_actions', 0)}`",
        f"- Ready actions: `{summary.get('ready_actions', 0)}`",
        f"- Blocked actions: `{summary.get('blocked_actions', 0)}`",
        "",
        "## Blocked Actions",
        "",
    ]
    blocked = [item for item in list(report.get("items") or []) if isinstance(item, dict) and not item.get("ready")]
    if not blocked:
        lines.append("- None")
    for item in blocked:
        lines.append(
            f"- `{item.get('action_id', '')}` {item.get('area', '')}/{item.get('asset_id', '')}: "
            f"{', '.join(item.get('errors') or [])}"
        )
    lines.extend(["", "## Completion Rule", "", str(report.get("completion_rule") or "")])
    return "\n".join(lines)


def render_markdown(pack: dict) -> str:
    summary = pack.get("summary") if isinstance(pack.get("summary"), dict) else {}
    lines = [
        "# Field Closure Pack",
        "",
        f"- Generated at: `{pack.get('generated_at', '')}`",
        f"- Ready: `{summary.get('ready', False)}`",
        f"- Total open actions: `{summary.get('total_open_actions', 0)}`",
        f"- Configuration gaps: `{summary.get('configuration_gap_actions', 0)}`",
        f"- Sensor calibration actions: `{summary.get('sensor_calibration_actions', 0)}`",
        f"- Operations actions: `{summary.get('operations_actions', 0)}`",
        f"- P1 task actions: `{summary.get('p1_task_actions', 0)}`",
        "",
        "## Open Actions",
        "",
    ]
    for index, action in enumerate(list(pack.get("actions") or []), start=1):
        lines.extend([
            f"### {index}. {action.get('area', 'unknown')} / {action.get('asset_id', '-')}",
            "",
            f"- Status: `{action.get('status', '')}`",
            f"- Objective: {action.get('objective', '')}",
            f"- Missing: `{', '.join(action.get('missing_configuration') or []) or '-'}`",
            f"- Required evidence: `{', '.join(action.get('required_evidence') or [])}`",
            f"- Acceptance: {action.get('acceptance', '')}",
            "",
        ])
    lines.extend(["## Completion Rule", "", str(pack.get("completion_rule") or "")])
    return "\n".join(lines)


def write_closure_pack(pack: dict, output_dir: str | Path) -> dict:
    directory = Path(output_dir).resolve()
    templates_dir = directory / "templates"
    templates_dir.mkdir(parents=True, exist_ok=True)
    stamp = _stamp()
    json_path = directory / f"field-closure-pack-{stamp}.json"
    md_path = directory / f"field-closure-pack-{stamp}.md"
    latest_json = directory / "field-closure-pack-latest.json"
    latest_md = directory / "field-closure-pack-latest.md"
    content = json.dumps(pack, ensure_ascii=False, indent=2)
    json_path.write_text(content, encoding="utf-8")
    latest_json.write_text(content, encoding="utf-8")
    markdown = render_markdown(pack)
    md_path.write_text(markdown, encoding="utf-8")
    latest_md.write_text(markdown, encoding="utf-8")
    template_paths = {}
    for name, payload in (pack.get("templates") or {}).items():
        target = templates_dir / name
        target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        template_paths[name] = str(target)
    return {
        "json_report_path": str(json_path),
        "markdown_report_path": str(md_path),
        "latest_json_report_path": str(latest_json),
        "latest_markdown_report_path": str(latest_md),
        "template_paths": template_paths,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate an actionable field closure pack.")
    parser.add_argument("--configuration-audit", default=str(PROJECT_ROOT / "logs" / "field-configuration-audit" / "field-configuration-audit.json"))
    parser.add_argument("--validation-tasks", default=str(PROJECT_ROOT / "logs" / "field-validation-tasks" / "field-validation-tasks-latest.json"))
    parser.add_argument("--monthly-report", default=str(PROJECT_ROOT / "logs" / "monthly-quality-report" / "monthly-monitoring-quality-latest.json"))
    parser.add_argument("--operations-report", default=str(PROJECT_ROOT / "logs" / "operations-acceptance" / "operations-acceptance-latest.json"))
    parser.add_argument("--p1-tasks", default=str(PROJECT_ROOT / "logs" / "p1-field-closure-tasks" / "p1-field-closure-tasks.json"))
    parser.add_argument("--output-dir", default=str(PROJECT_ROOT / "logs" / "field-closure-pack"))
    parser.add_argument("--validate-submission", default="", help="Validate a field-closure submission JSON against the generated pack.")
    parser.add_argument("--validation-output-dir", default="", help="Output directory for field-closure submission validation reports.")
    args = parser.parse_args(argv)
    sources = {
        "configuration_audit": _load_dict(args.configuration_audit),
        "validation_tasks": _load_dict(args.validation_tasks),
        "monthly_report": _load_dict(args.monthly_report),
        "operations_report": _load_dict(args.operations_report),
        "p1_tasks": _load_dict(args.p1_tasks),
    }
    for key, path in (
        ("configuration_audit", args.configuration_audit),
        ("validation_tasks", args.validation_tasks),
        ("monthly_report", args.monthly_report),
        ("operations_report", args.operations_report),
        ("p1_tasks", args.p1_tasks),
    ):
        if sources[key]:
            sources[key]["source"] = str(Path(path).resolve())
    pack = build_closure_pack(**sources)
    pack["artifacts"] = write_closure_pack(pack, args.output_dir)
    validation = None
    if str(args.validate_submission or "").strip():
        submission = _load_dict(args.validate_submission)
        validation = validate_closure_submission(pack, submission, project_root=PROJECT_ROOT)
        validation_output_dir = args.validation_output_dir or str(Path(args.output_dir) / "validations")
        validation["artifacts"] = write_closure_submission_validation(validation, validation_output_dir)
    print(json.dumps({"ready": pack["summary"]["ready"], "summary": pack["summary"], "artifacts": pack["artifacts"]}, ensure_ascii=False))
    if validation is not None:
        print(json.dumps({"validation_ready": validation["ready"], "validation_summary": validation["summary"], "validation_artifacts": validation["artifacts"]}, ensure_ascii=False))
        return 0 if validation["ready"] and pack["summary"]["ready"] else 1
    return 0 if pack["summary"]["ready"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
