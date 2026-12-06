from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Dict, Iterable, Optional

import httpx

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


MANUAL_ITEMS = [
    {
        "id": "manual.camera_live",
        "status": "manual_pending",
        "summary": "确认真实摄像头画面质量和 AI 识别结果。",
        "detail": "使用现场真实摄像头，核对快照、分析状态和报警行为是否符合预期。",
    },
    {
        "id": "manual.sensor_gateway",
        "status": "manual_pending",
        "summary": "确认真实传感器或网关接入链路可用。",
        "detail": "检查最后上报时间、阈值报警以及设备离线表现。",
    },
    {
        "id": "manual.camera_commissioning",
        "status": "manual_pending",
        "summary": "确认现场摄像机调试、分析启动和 ROI 运行状态正常。",
        "detail": "核对抓图、分析运行、启动报错排查和 ROI 在线运行表现是否符合预期。",
    },
    {
        "id": "manual.audio_monitoring",
        "status": "manual_pending",
        "summary": "确认现场声纹/音频监测链路可正常探测、建基线并启动监测。",
        "detail": "核对音频源、关联摄像机主码流、基线采集和现场可听声源是否一致。",
    },
    {
        "id": "manual.voice_audible",
        "status": "manual_pending",
        "summary": "确认现场扬声器实际可听见。",
        "detail": "脚本只能校验接口返回成功，不能代替现场听感确认。",
    },
    {
        "id": "manual.https_firewall",
        "status": "manual_pending",
        "summary": "确认 HTTPS、反向代理和防火墙策略正确。",
        "detail": "检查证书链、443 端口暴露情况以及白名单策略。",
    },
]

MANUAL_EVIDENCE_FIELDS = {
    "manual.camera_live": ["operator", "confirmed_at", "camera_id", "snapshot_ok", "ai_result_ok", "note"],
    "manual.sensor_gateway": [
        "operator",
        "confirmed_at",
        "gateway_id",
        "sensor_id",
        "gateway_online",
        "data_ready",
        "poll_ok",
        "protocol_confirmed",
        "register_map_confirmed",
        "last_value_ok",
        "note",
    ],
    "manual.camera_commissioning": [
        "operator",
        "confirmed_at",
        "camera_id",
        "snapshot_ok",
        "analysis_running",
        "start_error_checked",
        "roi_runtime_ok",
        "note",
    ],
    "manual.audio_monitoring": [
        "operator",
        "confirmed_at",
        "audio_source_id",
        "linked_camera_id",
        "stream_probe_ok",
        "attempted_sources_checked",
        "preview_stream_matches_probe",
        "resolved_stream_source",
        "attempted_streams_screenshot",
        "baseline_ready",
        "monitoring_started",
        "audible_source_confirmed",
        "note",
    ],
    "manual.voice_audible": [
        "operator",
        "confirmed_at",
        "playback_target",
        "host_tts",
        "audible",
        "main_flow_unblocked",
        "note",
    ],
    "manual.https_firewall": ["operator", "confirmed_at", "https_ok", "firewall_ok", "note"],
}


def _build_manual_items() -> list[dict]:
    items = []
    for item in MANUAL_ITEMS:
        enriched = dict(item)
        enriched["evidence_fields"] = list(MANUAL_EVIDENCE_FIELDS.get(enriched.get("id"), []))
        enriched.setdefault("evidence", {})
        items.append(enriched)
    return items

DEFAULT_ACCEPTANCE_TARGETS = {
    "fire_smoke_water": [
        "precision",
        "recall",
        "false_alarm_rate_per_8h",
        "first_alarm_latency_seconds",
    ],
    "indicator": [
        "state_classification_accuracy",
        "continuous_stability_runs",
    ],
    "meter": [
        "mean_absolute_error",
        "full_scale_error_percent",
    ],
    "switch": [
        "state_classification_accuracy",
        "confusion_matrix",
    ],
}

ROI_REPLAY_ACCEPTANCE_BUDGETS = {
    "meter_mean_absolute_error_max": 3.0,
    "meter_max_full_scale_error_percent_max": 5.0,
    "indicator_state_classification_accuracy_min": 0.9,
    "switch_state_classification_accuracy_min": 0.9,
    "water_leak_state_classification_accuracy_min": 0.9,
}


def _append_check(checks: list[dict], check_id: str, category: str, status: str, summary: str, detail: str = "") -> None:
    checks.append(
        {
            "id": check_id,
            "category": category,
            "status": status,
            "summary": summary,
            "detail": detail,
        }
    )


def _status_text(status: str) -> str:
    return {
        "pass": "通过",
        "fail": "失败",
        "warn": "告警",
        "manual_pending": "待人工确认",
        "skip": "跳过",
    }.get(str(status or "").strip(), str(status or "").strip())


def _request(client, method: str, path: str, **kwargs):
    try:
        response = getattr(client, method.lower())(path, **kwargs)
        return response, None
    except Exception as exc:
        return None, str(exc)


def _resolve_runtime_root() -> Path:
    default_config_path = PROJECT_ROOT / "config" / "system.json"
    override = Path(os.environ.get("MONITOR_CONFIG_PATH", str(default_config_path))).resolve()
    if override.parent.name.lower() == "config":
        return override.parent.parent
    return override.parent


def _discover_latest_annotation_export_path(runtime_root: Path) -> str:
    export_root = runtime_root / "data" / "annotation-exports"
    if not export_root.exists():
        return ""
    candidates = [path for path in export_root.iterdir() if path.is_dir() and (path / "data.yaml").exists()]
    if not candidates:
        return ""
    latest = max(candidates, key=lambda path: path.stat().st_mtime)
    return str(latest)


def _discover_latest_roi_replay_evidence(runtime_root: Path) -> dict:
    report_path = runtime_root / "logs" / "roi-sample-replay" / "roi-sample-replay-report.json"
    if not report_path.exists():
        return {
            "report_path": "",
            "checked_at": "",
            "meter_mean_absolute_error": None,
            "meter_max_full_scale_error_percent": None,
            "indicator_state_classification_accuracy": None,
            "switch_state_classification_accuracy": None,
            "water_leak_state_classification_accuracy": None,
            "switch_confusion_matrix": {},
        }

    payload = json.loads(report_path.read_text(encoding="utf-8-sig"))
    meter = payload.get("meter_error_report") or {}
    state_accuracy = payload.get("state_accuracy_report") or {}
    coverage_summary = payload.get("coverage_summary") or {}
    return {
        "report_path": str(report_path),
        "checked_at": str(payload.get("checked_at", "") or ""),
        "meter_mean_absolute_error": meter.get("mean_absolute_error"),
        "meter_max_full_scale_error_percent": meter.get("max_full_scale_error_percent"),
        "indicator_state_classification_accuracy": (state_accuracy.get("indicator") or {}).get("state_classification_accuracy"),
        "switch_state_classification_accuracy": (state_accuracy.get("switch") or {}).get("state_classification_accuracy"),
        "water_leak_state_classification_accuracy": (state_accuracy.get("water_leak") or {}).get("state_classification_accuracy"),
        "switch_confusion_matrix": (state_accuracy.get("switch") or {}).get("confusion_matrix") or {},
        "coverage_gaps": {
            roi_type: list((summary or {}).get("missing_recommended_tags") or [])
            for roi_type, summary in coverage_summary.items()
        },
    }


def _evaluate_roi_replay_evidence(roi_replay: dict) -> tuple[str, list[str]]:
    issues: list[str] = []

    meter_mae = roi_replay.get("meter_mean_absolute_error")
    if meter_mae is not None and float(meter_mae) > ROI_REPLAY_ACCEPTANCE_BUDGETS["meter_mean_absolute_error_max"]:
        issues.append(
            f"meter_mean_absolute_error={meter_mae} 超过阈值 {ROI_REPLAY_ACCEPTANCE_BUDGETS['meter_mean_absolute_error_max']}"
        )

    meter_fs = roi_replay.get("meter_max_full_scale_error_percent")
    if meter_fs is not None and float(meter_fs) > ROI_REPLAY_ACCEPTANCE_BUDGETS["meter_max_full_scale_error_percent_max"]:
        issues.append(
            "meter_max_full_scale_error_percent="
            f"{meter_fs} 超过阈值 {ROI_REPLAY_ACCEPTANCE_BUDGETS['meter_max_full_scale_error_percent_max']}"
        )

    for key in (
        "indicator_state_classification_accuracy",
        "switch_state_classification_accuracy",
        "water_leak_state_classification_accuracy",
    ):
        value = roi_replay.get(key)
        if value is None:
            continue
        minimum = ROI_REPLAY_ACCEPTANCE_BUDGETS[f"{key}_min"]
        if float(value) < minimum:
            issues.append(f"{key}={value} 低于阈值 {minimum}")

    return ("warn" if issues else "pass"), issues


def _run_field_e2e_flow(client) -> tuple[dict, list[dict]]:
    e2e: dict[str, Any] = {
        "camera_id": "",
        "sensor_id": "",
        "alarm_id": "",
        "diagnostics_archive_path": "",
    }
    checks: list[dict] = []

    def add(check_id: str, status: str, summary: str, detail: str = "") -> None:
        _append_check(checks, check_id, "e2e", status, summary, detail)

    camera_response, camera_error = _request(
        client,
        "post",
        "/api/cameras",
        json={
            "name": f"site-e2e-camera-{datetime.now(UTC).strftime('%Y%m%d%H%M%S')}",
            "ip": "192.0.2.230",
            "camera_type": "hikvision",
            "room": "site-e2e",
            "location": "acceptance bench",
            "config": {
                "scene_name": "E2E验收柜体",
                "cabinet_name": "E2E配电柜",
                "primary_task": "cabinet-status",
                "cabinet_template_category": "power_distribution",
            },
        },
    )
    camera_ok = bool(camera_response) and camera_response.status_code == 200
    if camera_ok:
        camera_body = camera_response.json()
        e2e["camera_id"] = camera_body.get("id", "")
    add(
        "e2e.create_camera",
        "pass" if camera_ok else "fail",
        "E2E 验收相机创建成功。" if camera_ok else "E2E 验收相机创建失败。",
        camera_error or (f"HTTP {camera_response.status_code}" if camera_response else ""),
    )
    if not camera_ok:
        return e2e, checks

    camera_id = e2e["camera_id"]
    indicator_payload = [
        {
            "id": "e2e-run-light",
            "name": "运行灯",
            "x": 0,
            "y": 0,
            "width": 96,
            "height": 96,
            "hsv_lower": [35, 60, 60],
            "hsv_upper": [95, 255, 255],
            "brightness_min": 40,
            "alarm_rules": [
                {
                    "id": "run-light-off",
                    "name": "运行灯熄灭",
                    "condition": "state_not",
                    "state": "on",
                    "severity": "warning",
                    "enabled": True,
                }
            ],
        }
    ]
    meter_payload = [
        {
            "id": "e2e-current-meter",
            "name": "电流表",
            "x": 0,
            "y": 0,
            "width": 220,
            "height": 220,
            "meter_type": "analog",
            "scale_min": 0,
            "scale_max": 100,
            "threshold_min": 20,
            "threshold_max": 80,
            "center_x": 110,
            "center_y": 110,
            "angle_min": 0,
            "angle_max": 90,
        }
    ]
    switch_payload = [
        {
            "id": "e2e-mode-switch",
            "name": "模式开关",
            "x": 0,
            "y": 0,
            "width": 120,
            "height": 120,
            "detect_mode": "angle",
            "center_x": 60,
            "center_y": 60,
            "states": [
                {"code": "auto", "label": "自动", "angle": 90},
                {"code": "manual", "label": "手动", "angle": 270},
            ],
            "normal_state": "auto",
        }
    ]

    apply_steps = [
        ("indicators", f"/api/cameras/{camera_id}/indicators", indicator_payload),
        ("meters", f"/api/cameras/{camera_id}/meters", meter_payload),
        ("switches", f"/api/cameras/{camera_id}/switches", switch_payload),
    ]
    apply_failures = []
    for name, path, payload in apply_steps:
        response, error = _request(client, "post", path, json=payload)
        if not response or response.status_code != 200:
            apply_failures.append({"step": name, "error": error or f"HTTP {response.status_code if response else 'n/a'}"})
    add(
        "e2e.apply_template",
        "pass" if not apply_failures else "fail",
        "E2E 场景模板与 ROI 已下发。" if not apply_failures else "E2E 场景模板或 ROI 下发失败。",
        json.dumps(apply_failures, ensure_ascii=False),
    )

    preview_response, preview_error = _request(
        client,
        "post",
        f"/api/cameras/{camera_id}/roi-preview",
        json={
            "indicators": indicator_payload,
            "meters": meter_payload,
            "switches": switch_payload,
            "duration_seconds": 30,
        },
    )
    preview_ok = bool(preview_response) and preview_response.status_code == 200 and preview_response.json().get("preview_active")
    add(
        "e2e.roi_preview",
        "pass" if preview_ok else "fail",
        "E2E ROI 预览已启动。" if preview_ok else "E2E ROI 预览启动失败。",
        preview_error or (f"HTTP {preview_response.status_code}" if preview_response else ""),
    )

    sensor_response, sensor_error = _request(
        client,
        "post",
        "/api/sensors",
        json={
            "name": "E2E温度传感器",
            "sensor_type": "temperature",
            "device_serial": "E2E-TEMP-001",
            "room": "site-e2e",
            "unit": "℃",
            "warning_high": 30,
            "critical_high": 40,
        },
    )
    sensor_ok = bool(sensor_response) and sensor_response.status_code == 200
    if sensor_ok:
        e2e["sensor_id"] = sensor_response.json().get("id", "")
    if not sensor_ok:
        add("e2e.trigger_alarm", "fail", "E2E 报警触发前传感器创建失败。", sensor_error or f"HTTP {sensor_response.status_code if sensor_response else 'n/a'}")
        return e2e, checks

    alarm_response = None
    alarm_error = None
    for _ in range(3):
        alarm_response, alarm_error = _request(
            client,
            "post",
            f"/api/sensors/{e2e['sensor_id']}/report",
            json={"value": 45},
        )
        if alarm_error:
            break
    alarm_body = alarm_response.json() if alarm_response and alarm_response.status_code == 200 else {}
    e2e["alarm_id"] = str((alarm_body.get("alarm") or {}).get("id") or "")
    trigger_ok = bool(e2e["alarm_id"])
    add(
        "e2e.trigger_alarm",
        "pass" if trigger_ok else "fail",
        "E2E 阈值报警已触发。" if trigger_ok else "E2E 阈值报警未触发。",
        alarm_error or json.dumps(alarm_body, ensure_ascii=False),
    )

    detail_response = None
    detail_error = None
    for _ in range(20):
        detail_response, detail_error = _request(client, "get", f"/api/alarms/{e2e['alarm_id']}/detail")
        if detail_response and detail_response.status_code == 200:
            break
        time.sleep(0.05)
    detail_ok = bool(detail_response) and detail_response.status_code == 200 and detail_response.json().get("alarm", {}).get("id") == e2e["alarm_id"]
    add(
        "e2e.alarm_detail",
        "pass" if detail_ok else "fail",
        "E2E 报警详情可读取。" if detail_ok else "E2E 报警详情读取失败。",
        detail_error or (f"HTTP {detail_response.status_code}" if detail_response else ""),
    )

    export_response, export_error = _request(client, "post", "/api/system/diagnostics/export")
    export_body = export_response.json() if export_response and export_response.status_code == 200 else {}
    e2e["diagnostics_archive_path"] = str(export_body.get("archive_path", "") or "")
    export_ok = bool(e2e["diagnostics_archive_path"])
    add(
        "e2e.export_report",
        "pass" if export_ok else "fail",
        "E2E 诊断报告已导出。" if export_ok else "E2E 诊断报告导出失败。",
        export_error or json.dumps(export_body, ensure_ascii=False),
    )

    return e2e, checks


def _collect_visual_recognition_evidence(client) -> tuple[dict, Optional[dict]]:
    config_response, config_error = _request(client, "get", "/api/config")
    if not config_response or config_response.status_code != 200:
        return (
            {
                "model_name": "",
                "model_path": "",
                "metrics_path": "",
                "dataset_export_path": "",
                "roi_replay": {
                    "report_path": "",
                    "checked_at": "",
                    "meter_mean_absolute_error": None,
                    "meter_max_full_scale_error_percent": None,
                    "indicator_state_classification_accuracy": None,
                    "switch_state_classification_accuracy": None,
                    "water_leak_state_classification_accuracy": None,
                    "switch_confusion_matrix": {},
                },
            },
            [
                {
                    "id": "visual.model_metadata",
                    "category": "visual",
                    "status": "fail",
                    "summary": "未能加载视觉识别元数据。",
                    "detail": config_error or f"HTTP {config_response.status_code if config_response else 'n/a'}",
                }
            ],
        )

    config = config_response.json()
    runtime_root = _resolve_runtime_root()
    evidence = {
        "model_name": str(config.get("visual_model_name", "") or ""),
        "model_path": str(config.get("visual_model_path", "") or config.get("model_path", "") or ""),
        "metrics_path": str(config.get("visual_model_metrics_path", "") or ""),
        "dataset_export_path": _discover_latest_annotation_export_path(runtime_root),
        "roi_replay": _discover_latest_roi_replay_evidence(runtime_root),
    }

    checks = []
    roi_replay = evidence["roi_replay"]
    if roi_replay.get("report_path"):
        roi_replay_status, roi_replay_issues = _evaluate_roi_replay_evidence(roi_replay)
        checks.append(
            {
                "id": "visual.roi_replay",
                "category": "visual",
                "status": roi_replay_status,
                "summary": (
                    "ROI 回放证据已生成，且指标位于验收阈值内。"
                    if roi_replay_status == "pass"
                    else "ROI 回放证据已生成，但部分指标超出验收阈值。"
                ),
                "detail": json.dumps(
                    {
                        "roi_replay": roi_replay,
                        "acceptance_budgets": ROI_REPLAY_ACCEPTANCE_BUDGETS,
                        "issues": roi_replay_issues,
                    },
                    ensure_ascii=False,
                ),
            }
        )
    else:
        checks.append(
            {
                "id": "visual.roi_replay",
                "category": "visual",
                "status": "skip",
                "summary": "暂无 ROI 回放证据。",
                "detail": "",
            }
        )

    if evidence["model_name"]:
        return (
            evidence,
            [
                {
                    "id": "visual.model_metadata",
                    "category": "visual",
                    "status": "pass",
                    "summary": "视觉识别元数据已就绪。",
                    "detail": json.dumps(evidence, ensure_ascii=False),
                },
                *checks,
            ],
        )

    return (
        evidence,
        [
            {
                "id": "visual.model_metadata",
                "category": "visual",
                "status": "skip",
                "summary": "未配置视觉识别模型。",
                "detail": json.dumps(evidence, ensure_ascii=False),
            },
            *checks,
        ],
    )


def _summarize_report(report: dict) -> dict:
    counter = Counter(item["status"] for item in report["checks"])
    counter.update(item["status"] for item in report["manual_items"])
    summary = {
        "pass": counter.get("pass", 0),
        "fail": counter.get("fail", 0),
        "warn": counter.get("warn", 0),
        "manual_pending": counter.get("manual_pending", 0),
        "skip": counter.get("skip", 0),
    }
    report["summary"] = summary
    if summary["fail"] > 0:
        report["overall_status"] = "fail"
    elif summary["warn"] > 0:
        report["overall_status"] = "warn"
    elif summary["manual_pending"] > 0:
        report["overall_status"] = "manual_pending"
    else:
        report["overall_status"] = "pass"
    return report


def run_site_acceptance(
    client,
    base_url: str,
    username: str = "",
    password: str = "",
    run_voice_test: bool = False,
    run_field_e2e: bool = False,
) -> dict:
    report = {
        "base_url": base_url.rstrip("/"),
        "checked_at": datetime.now(UTC).isoformat(),
        "auth_enabled": False,
        "checks": [],
        "manual_items": _build_manual_items(),
        "field_e2e": {},
        "visual_recognition": {
            "model_name": "",
            "model_path": "",
            "metrics_path": "",
            "dataset_export_path": "",
        },
        "acceptance_targets": dict(DEFAULT_ACCEPTANCE_TARGETS),
    }

    root_response, root_error = _request(client, "get", "/")
    root_ok = bool(root_response) and root_response.status_code == 200 and (
        "<html" in getattr(root_response, "text", "").lower()
        or "html" in str(getattr(root_response, "headers", {}).get("content-type", "")).lower()
    )
    _append_check(
        report["checks"],
        "http.root",
        "http",
        "pass" if root_ok else "fail",
        "根路径已正确返回前端页面。" if root_ok else "根路径未正确返回前端页面。",
        root_error or f"HTTP {root_response.status_code}",
    )

    docs_response, docs_error = _request(client, "get", "/docs")
    _append_check(
        report["checks"],
        "http.docs",
        "http",
        "pass" if docs_response and docs_response.status_code == 200 else "fail",
        "接口文档页面可访问。" if docs_response and docs_response.status_code == 200 else "接口文档页面访问失败。",
        docs_error or f"HTTP {docs_response.status_code}",
    )

    health_response, health_error = _request(client, "get", "/api/health")
    health_json = health_response.json() if health_response and health_response.status_code == 200 else {}
    _append_check(
        report["checks"],
        "http.health",
        "http",
        "pass" if health_response and health_response.status_code == 200 and health_json.get("status") == "healthy" else "fail",
        "健康检查接口返回 healthy。"
        if health_response and health_response.status_code == 200 and health_json.get("status") == "healthy"
        else "健康检查接口未返回 healthy。",
        health_error or f"HTTP {health_response.status_code}",
    )

    ready_response, ready_error = _request(client, "get", "/api/health/ready")
    ready_json = ready_response.json() if ready_response and ready_response.status_code in (200, 503) else {}
    _append_check(
        report["checks"],
        "http.ready",
        "http",
        "pass" if ready_response and ready_response.status_code == 200 and ready_json.get("ready") else "fail",
        "就绪检查接口通过。" if ready_response and ready_response.status_code == 200 and ready_json.get("ready") else "就绪检查接口未通过。",
        ready_error or f"HTTP {ready_response.status_code}",
    )

    auth_me, auth_me_error = _request(client, "get", "/api/auth/me")
    auth_me_json = auth_me.json() if auth_me and auth_me.status_code == 200 else {}
    report["auth_enabled"] = bool(auth_me_json.get("auth_enabled")) if auth_me else False
    _append_check(
        report["checks"],
        "auth.me",
        "auth",
        "pass" if auth_me and auth_me.status_code == 200 else "fail",
        "认证状态接口可访问。" if auth_me and auth_me.status_code == 200 else "认证状态接口访问失败。",
        auth_me_error or f"HTTP {auth_me.status_code}",
    )

    if report["auth_enabled"]:
        if not username or not password:
            _append_check(
                report["checks"],
                "auth.login",
                "auth",
                "fail",
                "系统已启用认证，但未提供账号密码。",
                "请同时提供 --username 和 --password。",
            )
            for endpoint_id, path in (
                ("api.cameras", "/api/cameras"),
                ("api.sensors", "/api/sensors"),
                ("api.gateways", "/api/gateways"),
                ("api.audio_sources", "/api/audio-sources"),
                ("api.alarms", "/api/alarms"),
            ):
                _append_check(
                    report["checks"],
                    endpoint_id,
                    "api",
                    "skip",
                    f"由于未执行登录，已跳过 {path} 检查。",
                    "",
                )
            return _summarize_report(report)

        login_response, login_error = _request(
            client,
            "post",
            "/api/auth/login",
            json={
                "username": username,
                "password": password,
            },
        )
        login_ok = bool(login_response) and login_response.status_code == 200 and login_response.json().get("authenticated") is True
        _append_check(
            report["checks"],
            "auth.login",
            "auth",
            "pass" if login_ok else "fail",
            "登录成功。" if login_ok else "登录失败。",
            login_error or f"HTTP {login_response.status_code}",
        )
    else:
        _append_check(
            report["checks"],
            "auth.login",
            "auth",
            "skip",
            "系统未启用认证，跳过登录检查。",
            "",
        )

    for endpoint_id, path, evaluator in (
        ("api.cameras", "/api/cameras", lambda body: isinstance(body, list)),
        ("api.sensors", "/api/sensors", lambda body: isinstance(body, list)),
        ("api.gateways", "/api/gateways", lambda body: isinstance(body, list)),
        ("api.audio_sources", "/api/audio-sources", lambda body: isinstance(body, list)),
        ("api.alarms", "/api/alarms", lambda body: isinstance(body, dict) and "items" in body),
    ):
        response, response_error = _request(client, "get", path)
        body: Any
        try:
            body = response.json() if response else None
        except Exception:
            body = None

        passed = bool(response) and response.status_code == 200 and evaluator(body)
        _append_check(
            report["checks"],
            endpoint_id,
            "api",
            "pass" if passed else "fail",
            f"{path} 返回结果符合预期。" if passed else f"{path} 返回结果不符合预期。",
            response_error or f"HTTP {response.status_code}",
        )

    visual_evidence, visual_checks = _collect_visual_recognition_evidence(client)
    report["visual_recognition"] = visual_evidence
    if visual_checks:
        report["checks"].extend(visual_checks)

    if run_field_e2e:
        field_e2e, e2e_checks = _run_field_e2e_flow(client)
        report["field_e2e"] = field_e2e
        report["checks"].extend(e2e_checks)

    if run_voice_test:
        voice_response, voice_error = _request(client, "post", "/api/voice/test")
        voice_body = {}
        if voice_response is not None:
            try:
                voice_body = voice_response.json()
            except ValueError:
                voice_body = {"raw": voice_response.text}
        voice_status = voice_body.get("status") or {}
        voice_detail = voice_error or json.dumps(voice_body, ensure_ascii=False, sort_keys=True)
        voice_http_ok = bool(voice_response) and voice_response.status_code == 200
        voice_runtime_warn = (
            voice_http_ok
            and (
                voice_status.get("engine_available") is False
                or bool(voice_status.get("last_error"))
            )
        )
        voice_check_status = "pass" if voice_http_ok else "fail"
        if voice_runtime_warn:
            voice_check_status = "warn"
        _append_check(
            report["checks"],
            "api.voice_test",
            "api",
            voice_check_status,
            "语音测试接口已触发，但运行态需要现场确认。" if voice_runtime_warn else (
                "语音测试接口调用成功。" if voice_http_ok else "语音测试接口调用失败。"
            ),
            voice_detail,
        )

    return _summarize_report(report)


def render_markdown_report(report: dict) -> str:
    acceptance_targets = report.get("acceptance_targets") or DEFAULT_ACCEPTANCE_TARGETS
    lines = [
        "# 现场验收报告",
        "",
        f"- 地址：`{report.get('base_url', '')}`",
        f"- 检查时间：`{report.get('checked_at', '')}`",
        f"- 总体状态：`{_status_text(report.get('overall_status', ''))}`",
        "",
        "## 汇总",
        "",
        f"- 通过：`{report.get('summary', {}).get('pass', 0)}`",
        f"- 失败：`{report.get('summary', {}).get('fail', 0)}`",
        f"- 告警：`{report.get('summary', {}).get('warn', 0)}`",
        f"- 待人工确认：`{report.get('summary', {}).get('manual_pending', 0)}`",
        f"- 跳过：`{report.get('summary', {}).get('skip', 0)}`",
        "",
        "## 视觉识别",
        "",
        f"- 模型名称：`{report.get('visual_recognition', {}).get('model_name', '')}`",
        f"- 模型路径：`{report.get('visual_recognition', {}).get('model_path', '')}`",
        f"- 指标文件：`{report.get('visual_recognition', {}).get('metrics_path', '')}`",
        f"- 数据集导出目录：`{report.get('visual_recognition', {}).get('dataset_export_path', '')}`",
        "",
        "## ROI 回放证据",
        "",
        f"- 报告路径：`{report.get('visual_recognition', {}).get('roi_replay', {}).get('report_path', '')}`",
        f"- 检查时间：`{report.get('visual_recognition', {}).get('roi_replay', {}).get('checked_at', '')}`",
        f"- meter_mean_absolute_error: `{report.get('visual_recognition', {}).get('roi_replay', {}).get('meter_mean_absolute_error', '')}`",
        f"- meter_max_full_scale_error_percent: `{report.get('visual_recognition', {}).get('roi_replay', {}).get('meter_max_full_scale_error_percent', '')}`",
        f"- indicator_state_classification_accuracy: `{report.get('visual_recognition', {}).get('roi_replay', {}).get('indicator_state_classification_accuracy', '')}`",
        f"- switch_state_classification_accuracy: `{report.get('visual_recognition', {}).get('roi_replay', {}).get('switch_state_classification_accuracy', '')}`",
        f"- water_leak_state_classification_accuracy: `{report.get('visual_recognition', {}).get('roi_replay', {}).get('water_leak_state_classification_accuracy', '')}`",
        f"- switch_confusion_matrix: `{json.dumps(report.get('visual_recognition', {}).get('roi_replay', {}).get('switch_confusion_matrix', {}), ensure_ascii=False)}`",
        f"- coverage_gaps: `{json.dumps(report.get('visual_recognition', {}).get('roi_replay', {}).get('coverage_gaps', {}), ensure_ascii=False)}`",
        "",
        "## E2E 验收链路",
        "",
        f"- camera_id: `{report.get('field_e2e', {}).get('camera_id', '')}`",
        f"- sensor_id: `{report.get('field_e2e', {}).get('sensor_id', '')}`",
        f"- alarm_id: `{report.get('field_e2e', {}).get('alarm_id', '')}`",
        f"- diagnostics_archive_path: `{report.get('field_e2e', {}).get('diagnostics_archive_path', '')}`",
        "",
        "## 识别专项验收指标",
        "",
        f"- fire_smoke_water: `{', '.join(acceptance_targets.get('fire_smoke_water', []))}`",
        f"- indicator: `{', '.join(acceptance_targets.get('indicator', []))}`",
        f"- meter: `{', '.join(acceptance_targets.get('meter', []))}`",
        f"- switch: `{', '.join(acceptance_targets.get('switch', []))}`",
        "",
        "## 自动检查项",
        "",
    ]

    for item in report.get("checks", []):
        lines.append(f"- `{item['id']}` [{_status_text(item['status'])}] {item['summary']}")
        if item.get("evidence_fields"):
            lines.append(f"  evidence_fields: {', '.join(item.get('evidence_fields') or [])}")
        if item.get("evidence"):
            lines.append(f"  evidence: `{json.dumps(item.get('evidence'), ensure_ascii=False)}`")
        if item.get("detail"):
            lines.append(f"  详情：{item['detail']}")

    lines.extend(["", "## 人工确认项", ""])
    for item in report.get("manual_items", []):
        lines.append(f"- `{item['id']}` [{_status_text(item['status'])}] {item['summary']}")
        if item.get("detail"):
            lines.append(f"  详情：{item['detail']}")

    manual_evidence_items = [
        item for item in report.get("manual_items", [])
        if item.get("evidence_fields") or item.get("evidence")
    ]
    if manual_evidence_items:
        lines.extend(["", "## 人工确认证据字段", ""])
        for item in manual_evidence_items:
            lines.append(f"- `{item.get('id', '')}` evidence_fields: {', '.join(item.get('evidence_fields') or [])}")
            if item.get("evidence"):
                lines.append(f"  evidence: `{json.dumps(item.get('evidence'), ensure_ascii=False)}`")

    return "\n".join(lines) + "\n"


def write_report(report: dict, output_dir: str | Path) -> dict:
    output_dir = Path(output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / "site-acceptance-report.json"
    markdown_path = output_dir / "site-acceptance-report.md"

    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    markdown_path.write_text(render_markdown_report(report), encoding="utf-8")

    return {
        "json_path": str(json_path),
        "markdown_path": str(markdown_path),
    }


def _build_client(base_url: str, timeout_seconds: float):
    return httpx.Client(base_url=base_url.rstrip("/"), timeout=timeout_seconds, follow_redirects=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run automated site acceptance checks and write a report.")
    parser.add_argument("--base-url", required=False, default="http://127.0.0.1:8000")
    parser.add_argument("--username", default="")
    parser.add_argument("--password", default="")
    parser.add_argument("--output-dir", default=str(PROJECT_ROOT / "logs" / "site-acceptance"))
    parser.add_argument("--timeout-seconds", type=float, default=10.0)
    parser.add_argument("--run-voice-test", action="store_true")
    parser.add_argument("--run-field-e2e", action="store_true")
    parser.add_argument("--render-only", default="")
    args = parser.parse_args()

    if args.render_only:
        report_path = Path(args.render_only).resolve()
        report = json.loads(report_path.read_text(encoding="utf-8-sig"))
        markdown_path = report_path.with_suffix(".md")
        markdown_path.write_text(render_markdown_report(report), encoding="utf-8")
        print(json.dumps({"markdown_path": str(markdown_path)}, ensure_ascii=False, indent=2))
        return 0

    with _build_client(args.base_url, args.timeout_seconds) as client:
        report = run_site_acceptance(
            client=client,
            base_url=args.base_url,
            username=args.username,
            password=args.password,
            run_voice_test=args.run_voice_test,
            run_field_e2e=args.run_field_e2e,
        )

    output = write_report(report, args.output_dir)
    print(
        json.dumps(
            {
                "overall_status": report["overall_status"],
                "summary": report["summary"],
                **output,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if report["overall_status"] != "fail" else 1


if __name__ == "__main__":
    raise SystemExit(main())
