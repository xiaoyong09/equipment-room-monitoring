"""Rule-based natural-language parsing for ROI Copilot dry-runs."""

from __future__ import annotations

import re
from typing import Any, Dict, Optional


_NUMBER_PATTERN = re.compile(r"[-+]?\d+(?:\.\d+)?")
_DURATION_PATTERN = re.compile(r"([-+]?\d+(?:\.\d+)?)\s*(秒|s|S|分钟|分|min|小时|h)")


def _contains_any(text: str, keywords: tuple[str, ...]) -> bool:
    return any(keyword in text for keyword in keywords)


def _first_number(text: str) -> Optional[float]:
    match = _NUMBER_PATTERN.search(text)
    if not match:
        return None
    try:
        return float(match.group(0))
    except ValueError:
        return None


def _detect_duration_seconds(text: str) -> Optional[int]:
    match = _DURATION_PATTERN.search(text)
    if not match:
        return None
    try:
        value = float(match.group(1))
    except ValueError:
        return None
    unit = match.group(2).lower()
    if unit in {"秒", "s"}:
        multiplier = 1
    elif unit in {"分钟", "分", "min"}:
        multiplier = 60
    else:
        multiplier = 3600
    seconds = int(round(value * multiplier))
    return seconds if seconds >= 0 else None


def _detect_severity(text: str) -> str:
    if _contains_any(text, ("严重", "紧急", "高危", "立即", "马上")):
        return "critical"
    if _contains_any(text, ("提醒", "提示", "低优先级", "关注")):
        return "info"
    return "warning"


def _detect_contact_hint(text: str) -> str:
    match = re.search(r"(?:通知|提醒|推送给|发给)([^，。,.；;]+)", text)
    if not match:
        return ""
    return match.group(1).strip()


def _detect_unit(text: str) -> str:
    unit_candidates = ("MPa", "kPa", "℃", "度", "V", "A", "%")
    for unit in unit_candidates:
        if unit.lower() in text.lower():
            return "℃" if unit == "度" else unit
    if _contains_any(text, ("温度", "温度表")):
        return "℃"
    if _contains_any(text, ("压力", "压力表")):
        return "MPa"
    if _contains_any(text, ("电压", "电压表")):
        return "V"
    if _contains_any(text, ("电流", "电流表")):
        return "A"
    return ""


def _detect_scene(text: str) -> str:
    scene_keywords = (
        "配电房",
        "水泵房",
        "消防泵房",
        "电梯机房",
        "设备房",
        "发电机房",
        "空调机房",
    )
    for keyword in scene_keywords:
        if keyword in text:
            return keyword
    return ""


def _detect_target_name(text: str, roi_type: str) -> str:
    if roi_type == "meter":
        if "温度" in text:
            return "温度表"
        if "压力" in text:
            return "压力表"
        if "电压" in text:
            return "电压表"
        if "电流" in text:
            return "电流表"
        return "仪表"
    if roi_type == "indicator":
        if "故障" in text:
            return "故障指示灯"
        if "运行" in text:
            return "运行指示灯"
        if "电源" in text:
            return "电源指示灯"
        return "指示灯"
    if roi_type == "switch":
        if "手自动" in text:
            return "手自动开关"
        if "旋钮" in text:
            return "旋钮开关"
        if "空开" in text:
            return "空开"
        return "开关"
    if roi_type == "water_leak":
        return "积水区域"
    return "ROI"


def _detect_roi_type(text: str) -> str:
    if _contains_any(text, ("积水", "漏水", "渗水", "水浸", "地面水", "水位", "干燥", "无水")):
        return "water_leak"
    if _contains_any(text, ("开关", "旋钮", "手自动", "空开")):
        return "switch"
    if _contains_any(text, ("指示灯", "故障灯", "运行灯", "电源灯", "灯")):
        return "indicator"
    if _contains_any(text, ("仪表", "温度表", "压力表", "电压表", "电流表", "读数", "数值")):
        return "meter"
    return "unknown"


def _detect_operation(text: str) -> str:
    if _contains_any(text, ("修改", "调整", "更新", "改成", "改为", "把已有", "现有")):
        return "modify_existing"
    return "create"


def _parse_meter(text: str) -> Dict[str, Any]:
    threshold = _first_number(text)
    condition = ""
    if _contains_any(text, ("超过", "大于", "高于", "偏高", "上限")):
        condition = "value_gt"
    elif _contains_any(text, ("低于", "小于", "少于", "偏低", "下限")):
        condition = "value_lt"
    elif threshold is not None:
        condition = "value_gt"

    meter_type = "analog" if _contains_any(text, ("压力表", "指针", "机械表")) else "digital"
    return {
        "meter_type": meter_type,
        "condition": condition,
        "threshold": threshold,
        "unit": _detect_unit(text),
    }


def _parse_indicator(text: str) -> Dict[str, Any]:
    if _contains_any(text, ("熄灭", "灭", "不亮")):
        state = "off"
    else:
        state = "on"

    normal_state = "off" if _contains_any(text, ("故障", "故障灯", "报警灯", "告警灯")) else "on"
    condition = "state_is" if state != normal_state else "state_not"
    return {
        "condition": condition,
        "state": state if condition == "state_is" else normal_state,
        "normal_state": normal_state,
    }


def _parse_switch(text: str) -> Dict[str, Any]:
    normal_state = "auto" if _contains_any(text, ("自动", "手自动")) else "on"
    return {
        "condition": "state_not",
        "state": normal_state,
        "normal_state": normal_state,
        "switch_type": "selector" if normal_state == "auto" else "breaker",
    }


def _parse_water_leak(text: str) -> Dict[str, Any]:
    if _contains_any(text, ("干燥", "无水", "没有水")):
        state = "dry"
        condition = "state_not"
    else:
        state = "wet"
        condition = "state_is"
    return {
        "condition": condition,
        "state": state,
        "normal_state": "dry",
    }


def parse_copilot_message(message: str, *, camera_id: str = "") -> Dict[str, Any]:
    text = str(message or "").strip()
    normalized = text.lower()
    roi_type = _detect_roi_type(text)
    details: Dict[str, Any] = {}
    if roi_type == "meter":
        details = _parse_meter(text)
    elif roi_type == "indicator":
        details = _parse_indicator(text)
    elif roi_type == "switch":
        details = _parse_switch(text)
    elif roi_type == "water_leak":
        details = _parse_water_leak(text)

    duration_seconds = _detect_duration_seconds(text)
    if duration_seconds is not None:
        details["duration_seconds"] = duration_seconds
    severity = _detect_severity(text)
    if severity:
        details["severity"] = severity
    contact_hint = _detect_contact_hint(text)
    if contact_hint:
        details["contact_hint"] = contact_hint

    return {
        "message": text,
        "normalized_message": normalized,
        "intent": "create_roi_alarm_rule" if roi_type != "unknown" else "unknown",
        "operation": _detect_operation(text),
        "roi_type": roi_type,
        "target_name": _detect_target_name(text, roi_type),
        "scene": _detect_scene(text),
        "camera_id": str(camera_id or "").strip(),
        "details": details,
    }
