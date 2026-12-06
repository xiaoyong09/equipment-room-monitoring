"""Build dry-run ROI configuration plans from parsed Copilot intents."""

from __future__ import annotations

import hashlib
from typing import Any, Dict, Iterable, List, Optional, Tuple


def _stable_id(prefix: str, *parts: object) -> str:
    seed = "|".join(str(part or "") for part in parts)
    digest = hashlib.sha1(seed.encode("utf-8")).hexdigest()[:8]
    return f"{prefix}-{digest}"


def _camera_payload(camera) -> Optional[Dict[str, Any]]:
    if not camera:
        return None
    return {
        "id": str(getattr(camera, "id", "") or ""),
        "name": str(getattr(camera, "name", "") or ""),
        "room": str(getattr(camera, "room", "") or ""),
        "location": str(getattr(camera, "location", "") or ""),
        "scene_name": str(getattr(getattr(camera, "config", None), "scene_name", "") or ""),
        "cabinet_name": str(getattr(getattr(camera, "config", None), "cabinet_name", "") or ""),
    }


def _iter_cameras(camera_service) -> Iterable:
    if not camera_service:
        return []
    try:
        return camera_service.get_all_cameras()
    except AttributeError:
        try:
            return camera_service.list_cameras()
        except AttributeError:
            return []


def _camera_haystack(camera: Any) -> Dict[str, str]:
    return {
        "name": str(getattr(camera, "name", "") or "").strip(),
        "room": str(getattr(camera, "room", "") or "").strip(),
        "location": str(getattr(camera, "location", "") or "").strip(),
        "scene_name": str(getattr(getattr(camera, "config", None), "scene_name", "") or "").strip(),
        "cabinet_name": str(getattr(getattr(camera, "config", None), "cabinet_name", "") or "").strip(),
    }


def _camera_match_score(camera: Any, scene: str) -> Tuple[int, List[str]]:
    scene = str(scene or "").strip()
    if not scene:
        return 0, []
    fields = _camera_haystack(camera)
    score = 0
    reasons: List[str] = []
    weights = {
        "room": 100,
        "scene_name": 95,
        "cabinet_name": 90,
        "name": 70,
        "location": 40,
    }
    for field, weight in weights.items():
        value = fields.get(field, "")
        if not value:
            continue
        if scene == value:
            score += weight + 25
            reasons.append(f"{field}:exact")
        elif scene in value or value in scene:
            score += weight
            reasons.append(f"{field}:contains")
    return score, reasons


def _camera_match_entry(camera: Any, *, score: int = 0, reasons: Optional[List[str]] = None) -> Dict[str, Any]:
    payload = _camera_payload(camera) or {}
    payload["score"] = int(score)
    payload["reasons"] = list(reasons or [])
    return payload


def _select_camera(camera_service, intent: Dict[str, Any]):
    camera_id = str(intent.get("camera_id") or "").strip()
    if camera_id and camera_service:
        camera = camera_service.get_camera(camera_id)
        if camera:
            return camera, [], {
                "selected_by": "explicit",
                "scene": str(intent.get("scene") or "").strip(),
                "selected_camera": _camera_match_entry(camera, score=1000, reasons=["explicit"]),
                "candidate_count": 1,
                "candidates": [_camera_match_entry(camera, score=1000, reasons=["explicit"])],
                "ambiguous": False,
                "selection_reason": "用户已显式指定摄像机。",
            }
        return None, [f"未找到指定摄像机：{camera_id}"], {
            "selected_by": "explicit",
            "scene": str(intent.get("scene") or "").strip(),
            "selected_camera": None,
            "candidate_count": 0,
            "candidates": [],
            "ambiguous": False,
            "selection_reason": f"未找到指定摄像机：{camera_id}",
        }

    scene = str(intent.get("scene") or "").strip()
    cameras = list(_iter_cameras(camera_service))
    if scene:
        matches: List[Dict[str, Any]] = []
        for camera in cameras:
            score, reasons = _camera_match_score(camera, scene)
            if score > 0:
                matches.append(_camera_match_entry(camera, score=score, reasons=reasons))
        matches.sort(key=lambda item: (-int(item.get("score", 0)), str(item.get("name", "")), str(item.get("id", ""))))
        if matches:
            selected = matches[0]
            warning = []
            if len(matches) > 1:
                warning.append(f"场景“{scene}”匹配到 {len(matches)} 台候选摄像机，已优先选中 {selected.get('name') or selected.get('id') or '候选摄像机'}。")
            return (
                next((camera for camera in cameras if str(getattr(camera, "id", "") or "") == str(selected.get("id") or "")), None),
                warning,
                {
                    "selected_by": "scene",
                    "scene": scene,
                    "selected_camera": selected,
                    "candidate_count": len(matches),
                    "candidates": matches[:5],
                    "ambiguous": len(matches) > 1,
                    "selection_reason": f"根据场景“{scene}”匹配到 {len(matches)} 台候选摄像机。",
                },
            )
    if cameras:
        selected = _camera_match_entry(cameras[0], reasons=["fallback"], score=1)
        return cameras[0], ["未指定摄像机，dry-run 使用第一路摄像机作为候选。"], {
            "selected_by": "fallback",
            "scene": scene,
            "selected_camera": selected,
            "candidate_count": len(cameras),
            "candidates": [_camera_match_entry(camera) for camera in cameras[:5]],
            "ambiguous": len(cameras) > 1,
            "selection_reason": "未指定摄像机，使用第一路可用摄像机作为候选。",
        }
    return None, ["当前没有可用摄像机，计划只生成通用 ROI 草案。"], {
        "selected_by": "none",
        "scene": scene,
        "selected_camera": None,
        "candidate_count": 0,
        "candidates": [],
        "ambiguous": False,
        "selection_reason": "当前没有可用摄像机。",
    }


def _default_box(roi_type: str) -> Dict[str, int]:
    boxes = {
        "meter": {"x": 120, "y": 80, "width": 160, "height": 90},
        "indicator": {"x": 340, "y": 90, "width": 64, "height": 64},
        "switch": {"x": 430, "y": 150, "width": 96, "height": 96},
        "water_leak": {"x": 120, "y": 420, "width": 220, "height": 120},
    }
    return dict(boxes.get(roi_type, {"x": 120, "y": 80, "width": 120, "height": 80}))


def _alarm_rule(intent: Dict[str, Any], roi_id: str) -> Dict[str, Any]:
    details = dict(intent.get("details") or {})
    condition = str(details.get("condition") or "").strip()
    rule = {
        "id": _stable_id("rule", roi_id, condition, details.get("threshold"), details.get("state")),
        "name": f"{intent.get('target_name') or 'ROI'}异常",
        "condition": condition,
        "severity": details.get("severity") or "warning",
        "message": f"{intent.get('target_name') or 'ROI'}触发 Copilot 规则。",
        "enabled": True,
    }
    if condition in {"value_gt", "value_lt"}:
        rule["threshold"] = details.get("threshold")
    if condition in {"state_is", "state_not"}:
        rule["state"] = details.get("state")
    if details.get("duration_seconds") is not None:
        rule["duration_seconds"] = details.get("duration_seconds")
    if details.get("contact_hint"):
        rule["contact_hint"] = details.get("contact_hint")
    return rule


def _build_meter(intent: Dict[str, Any], camera_id: str) -> Dict[str, Any]:
    details = dict(intent.get("details") or {})
    roi_id = _stable_id("copilot-meter", camera_id, intent.get("message"))
    item = {
        "id": roi_id,
        "name": intent.get("target_name") or "仪表",
        "enabled": True,
        "meter_type": details.get("meter_type") or "digital",
        "scale_min": 0,
        "scale_max": 100,
        "threshold_min": None,
        "threshold_max": None,
        "unit": details.get("unit") or "",
        "alarm_rules": [_alarm_rule(intent, roi_id)],
        **_default_box("meter"),
    }
    threshold = details.get("threshold")
    if details.get("condition") == "value_gt":
        item["threshold_max"] = threshold
    elif details.get("condition") == "value_lt":
        item["threshold_min"] = threshold
    if item["meter_type"] == "digital":
        item.update({"ocr_enabled": True, "ocr_backend": "opencv_digit", "ocr_min_confidence": 0.75})
    return item


def _build_indicator(intent: Dict[str, Any], camera_id: str) -> Dict[str, Any]:
    details = dict(intent.get("details") or {})
    roi_id = _stable_id("copilot-indicator", camera_id, intent.get("message"))
    normal_state = str(details.get("normal_state") or "on")
    return {
        "id": roi_id,
        "name": intent.get("target_name") or "指示灯",
        "enabled": True,
        "hsv_lower": [0, 0, 0],
        "hsv_upper": [179, 255, 255],
        "brightness_min": 60,
        "normal_state": normal_state,
        "on_meaning": "亮",
        "off_meaning": "灭",
        "alarm_rules": [_alarm_rule(intent, roi_id)],
        **_default_box("indicator"),
    }


def _build_switch(intent: Dict[str, Any], camera_id: str) -> Dict[str, Any]:
    details = dict(intent.get("details") or {})
    roi_id = _stable_id("copilot-switch", camera_id, intent.get("message"))
    normal_state = str(details.get("normal_state") or "auto")
    if normal_state == "auto":
        states = [
            {"code": "auto", "label": "自动", "angle": 90.0},
            {"code": "manual", "label": "手动", "angle": 270.0},
        ]
    else:
        states = [
            {"code": "on", "label": "合闸", "angle": 90.0},
            {"code": "off", "label": "分闸", "angle": 270.0},
        ]
    return {
        "id": roi_id,
        "name": intent.get("target_name") or "开关",
        "enabled": True,
        "switch_type": details.get("switch_type") or "selector",
        "detect_mode": "angle",
        "states": states,
        "normal_state": normal_state,
        "alarm_severity": "warning",
        "alarm_rules": [_alarm_rule(intent, roi_id)],
        **_default_box("switch"),
    }


def _build_water_leak(intent: Dict[str, Any], camera_id: str) -> Dict[str, Any]:
    details = dict(intent.get("details") or {})
    roi_id = _stable_id("copilot-water-leak", camera_id, intent.get("message"))
    return {
        "id": roi_id,
        "name": intent.get("target_name") or "积水区域",
        "enabled": True,
        "diff_threshold": 20,
        "change_ratio_threshold": 0.12,
        "alarm_severity": details.get("severity") or "warning",
        "alarm_rules": [_alarm_rule(intent, roi_id)],
        **_default_box("water_leak"),
    }


def build_copilot_plan(intent: Dict[str, Any], camera_service=None) -> Dict[str, Any]:
    warnings: List[str] = []
    missing_inputs: List[str] = []
    operations: List[Dict[str, Any]] = []
    payload = {"indicators": [], "meters": [], "switches": [], "water_leak_rois": []}

    if intent.get("intent") == "unknown":
        missing_inputs.append("未识别到仪表、指示灯、开关或积水 ROI 类型。")
    if intent.get("operation") == "modify_existing":
        missing_inputs.append("当前 Copilot 只支持追加新 ROI 草稿，暂不支持修改已有 ROI。")

    camera, camera_warnings, camera_match = _select_camera(camera_service, intent)
    warnings.extend(camera_warnings)
    camera_info = _camera_payload(camera)
    camera_id = str((camera_info or {}).get("id") or intent.get("camera_id") or "")

    roi_type = str(intent.get("roi_type") or "")
    if roi_type == "meter":
        if intent.get("details", {}).get("threshold") is None:
            missing_inputs.append("仪表规则缺少阈值。")
        item = _build_meter(intent, camera_id)
        payload["meters"].append(item)
        operations.append({"action": "preview_update_meters", "camera_id": camera_id, "item": item})
    elif roi_type == "indicator":
        item = _build_indicator(intent, camera_id)
        payload["indicators"].append(item)
        operations.append({"action": "preview_update_indicators", "camera_id": camera_id, "item": item})
    elif roi_type == "switch":
        item = _build_switch(intent, camera_id)
        payload["switches"].append(item)
        operations.append({"action": "preview_update_switches", "camera_id": camera_id, "item": item})
    elif roi_type == "water_leak":
        item = _build_water_leak(intent, camera_id)
        payload["water_leak_rois"].append(item)
        operations.append({"action": "preview_update_water_leak_rois", "camera_id": camera_id, "item": item})

    if any(payload.get(collection) for collection in payload):
        warnings.append("Copilot 生成的 ROI 坐标是占位框，保存前必须在画面上人工拖拽校准。")
        if roi_type == "indicator":
            warnings.append("指示灯 HSV 和亮度阈值使用默认值，保存前必须结合 ROI 预览校准。")
        if roi_type == "meter":
            warnings.append("仪表量程、指针/数字识别参数使用默认值，保存前必须结合现场读数校准。")
        if roi_type == "water_leak":
            warnings.append("积水 ROI 需要采集干燥基线后才能稳定验收。")

    return {
        "status": "ready" if not missing_inputs else "needs_input",
        "target_camera": camera_info,
        "camera_match": camera_match,
        "payload": payload,
        "operations": operations,
        "warnings": warnings,
        "missing_inputs": missing_inputs,
        "summary": _build_summary(intent, camera_info, missing_inputs),
    }


def _build_summary(intent: Dict[str, Any], camera_info: Optional[Dict[str, Any]], missing_inputs: List[str]) -> str:
    if missing_inputs:
        return "Copilot 已生成部分计划，但还需要补充信息。"
    camera_name = (camera_info or {}).get("name") or "候选摄像机"
    roi_name = intent.get("target_name") or "ROI"
    return f"将为 {camera_name} 预览创建 {roi_name} 的 ROI 报警配置。"
