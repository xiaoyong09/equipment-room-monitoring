"""Alarm rule evaluation for cabinet ROI runtime results."""

from __future__ import annotations

from typing import Any, Dict, Iterable, Optional
import math


def _coerce_float(value: Any) -> Optional[float]:
    if value is None or value == "":
        return None
    try:
        number = float(value)
        return number if math.isfinite(number) else None
    except (TypeError, ValueError):
        return None


def _normalize_condition(rule: Dict[str, Any]) -> str:
    return str(rule.get("condition") or rule.get("type") or "").strip().lower()


def is_roi_unreadable(roi_result: Dict[str, Any]) -> bool:
    if roi_result.get("meter_reference_only") or roi_result.get("meter_value_status") in {
        "held_last_good", "rejected_spike", "rejected_mad_outlier",
    }:
        return True
    state = str(roi_result.get("state") or "").strip().lower()
    if roi_result.get("quality_ok") is False or state in {
        "unknown", "unavailable", "unstable", "stale", "quality_bad", "communication_lost",
        "baseline_pending", "suppressed",
    }:
        return True
    if roi_result.get("roi_type") == "meter":
        return _coerce_float(roi_result.get("value")) is None
    return False


def _rule_matches(roi_result: Dict[str, Any], rule: Dict[str, Any]) -> bool:
    condition = _normalize_condition(rule)
    state = str(roi_result.get("state") or "").strip()
    expected_state = str(rule.get("state") or rule.get("expected_state") or "").strip()
    value = _coerce_float(roi_result.get("value"))

    if is_roi_unreadable(roi_result):
        return condition == "unavailable"

    if condition == "state_is":
        return bool(expected_state) and state == expected_state
    if condition == "state_not":
        return bool(expected_state) and state != expected_state
    if condition == "unavailable":
        # State-only switches do not require a numeric reading. Legacy callers
        # without a type still use None as their explicit unavailable value.
        return not roi_result.get("roi_type") and roi_result.get("value") is None

    threshold = _coerce_float(rule.get("threshold"))
    if condition == "value_gt":
        return value is not None and threshold is not None and value > threshold
    if condition == "value_lt":
        return value is not None and threshold is not None and value < threshold
    if condition == "value_outside_range":
        minimum = _coerce_float(rule.get("min"))
        maximum = _coerce_float(rule.get("max"))
        if value is None:
            return False
        if minimum is not None and value < minimum:
            return True
        if maximum is not None and value > maximum:
            return True
    return False


def _iter_enabled_rules(rules: Iterable[Any]) -> Iterable[Dict[str, Any]]:
    for rule in rules or []:
        if not isinstance(rule, dict):
            continue
        if rule.get("enabled", True) is False:
            continue
        if not _normalize_condition(rule):
            continue
        yield rule


def evaluate_roi_alarm_rules(roi_result: Dict[str, Any], rules: Iterable[Any]) -> Dict[str, Any]:
    """Return an ROI result enriched with the first matching alarm rule.

    This function is intentionally stateless. Runtime confirmation and duration
    gates are handled by the video processor because they depend on frame time.
    """

    enriched = dict(roi_result)
    for rule in _iter_enabled_rules(rules):
        if not _rule_matches(enriched, rule):
            continue
        severity = str(rule.get("severity") or enriched.get("severity") or "warning").strip() or "warning"
        rule_id = str(rule.get("id") or rule.get("name") or "").strip()
        rule_name = str(rule.get("name") or rule_id).strip()
        rule_message = str(rule.get("message") or rule_name).strip()
        enriched.update(
            {
                "is_abnormal": True,
                "severity": severity,
                "matched_rule": dict(rule),
                "rule_id": rule_id,
                "rule_name": rule_name,
                "rule_message": rule_message,
                "rule_condition": _normalize_condition(rule),
                "alarm_category": "recognition_unavailable" if _normalize_condition(rule) == "unavailable" else "equipment_state",
            }
        )
        return enriched
    return enriched
