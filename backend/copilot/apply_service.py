"""In-memory apply helpers for future Copilot ROI writes.

This module prepares before/after snapshots and append-only merge results. It
does not call database save APIs or runtime sync. The API layer must explicitly
decide when to persist a returned after-state in a later phase.
"""

from __future__ import annotations

import copy
from typing import Any, Dict, Iterable, List, Tuple


COLLECTION_TO_ROI_TYPE = {
    "indicators": "indicator",
    "meters": "meter",
    "switches": "switch",
    "water_leak_rois": "water_leak",
}


def _to_plain_dict(item: Any) -> Dict[str, Any]:
    if isinstance(item, dict):
        return copy.deepcopy(item)
    if hasattr(item, "to_dict"):
        return copy.deepcopy(item.to_dict())
    if hasattr(item, "__dict__"):
        return {
            key: copy.deepcopy(value)
            for key, value in vars(item).items()
            if not key.startswith("_")
        }
    return {}


def _plain_list(items: Iterable[Any]) -> List[Dict[str, Any]]:
    return [_to_plain_dict(item) for item in (items or [])]


def build_camera_roi_snapshot(camera: Any) -> Dict[str, Any]:
    return {
        "camera_id": str(getattr(camera, "id", "") or ""),
        "rois": _plain_list(getattr(camera, "rois", []) or []),
        "indicators": _plain_list(getattr(camera, "indicators", []) or []),
        "meters": _plain_list(getattr(camera, "meters", []) or []),
        "switches": _plain_list(getattr(camera, "switches", []) or []),
        "water_leak_rois": [
            item for item in _plain_list(getattr(camera, "rois", []) or [])
            if str(item.get("type", "") or "").strip() == "water_leak"
        ],
    }


def _find_index_by_id(items: List[Dict[str, Any]], item_id: str) -> int:
    for index, item in enumerate(items):
        if str(item.get("id", "") or "").strip() == item_id:
            return index
    return -1


def _find_index_by_name(items: List[Dict[str, Any]], name: str) -> int:
    normalized_name = name.strip().lower()
    if not normalized_name:
        return -1
    for index, item in enumerate(items):
        if str(item.get("name", "") or "").strip().lower() == normalized_name:
            return index
    return -1


def _roi_from_item(item: Dict[str, Any], roi_type: str) -> Dict[str, Any]:
    roi = {
        "id": str(item.get("id", "") or ""),
        "name": str(item.get("name", "") or ""),
        "type": roi_type,
        "x": int(item.get("x", 0) or 0),
        "y": int(item.get("y", 0) or 0),
        "width": int(item.get("width", 0) or 0),
        "height": int(item.get("height", 0) or 0),
        "enabled": bool(item.get("enabled", True)),
    }
    if roi_type == "water_leak":
        roi["config"] = {
            "diff_threshold": item.get("diff_threshold", 20),
            "change_ratio_threshold": item.get("change_ratio_threshold", 0.12),
            "alarm_severity": item.get("alarm_severity", "warning"),
            "alarm_rules": copy.deepcopy(item.get("alarm_rules") or []),
        }
    return roi


def _active_alarm_rules(item: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [
        dict(rule)
        for rule in (item.get("alarm_rules") or [])
        if isinstance(rule, dict) and rule.get("enabled", True) is not False
    ]


def _append_row(collection: str, item: Dict[str, Any], reason: str) -> Dict[str, Any]:
    return {
        "collection": collection,
        "id": str(item.get("id", "") or ""),
        "name": str(item.get("name", "") or ""),
        "reason": reason,
    }


def _append_item_if_absent(
    after: Dict[str, Any],
    collection: str,
    item: Dict[str, Any],
) -> Tuple[str, Dict[str, Any]]:
    item_id = str(item.get("id", "") or "").strip()
    item_name = str(item.get("name", "") or "").strip()
    if not item_id:
        return "conflict", _append_row(collection, item, "missing_id")

    items = after[collection]
    existing_index = _find_index_by_id(items, item_id)
    if existing_index < 0:
        existing_index = _find_index_by_name(items, item_name)
    if existing_index >= 0:
        reason = "active_rule_exists" if _active_alarm_rules(items[existing_index]) else "roi_exists_append_only"
        return "skip", _append_row(collection, item, reason)

    after[collection].append(copy.deepcopy(item))
    roi_type = COLLECTION_TO_ROI_TYPE[collection]
    if _find_index_by_id(after["rois"], item_id) < 0:
        after["rois"].append(_roi_from_item(item, roi_type))
    return "apply", _append_row(collection, item, "new_roi")


def build_append_only_after_state(camera: Any, plan: Dict[str, Any]) -> Dict[str, Any]:
    before = build_camera_roi_snapshot(camera)
    after = copy.deepcopy(before)
    payload = plan.get("payload") if isinstance(plan, dict) else {}
    if not isinstance(payload, dict):
        payload = {}

    applied: List[Dict[str, Any]] = []
    skipped: List[Dict[str, Any]] = []
    conflicts: List[Dict[str, Any]] = []

    for collection in ("indicators", "meters", "switches", "water_leak_rois"):
        for raw_item in payload.get(collection) or []:
            if not isinstance(raw_item, dict):
                continue
            status, row = _append_item_if_absent(after, collection, raw_item)
            if status == "apply":
                applied.append(row)
            elif status == "skip":
                skipped.append(row)
            else:
                conflicts.append(row)

    return {
        "camera_id": before["camera_id"],
        "mode": "append_only",
        "before": before,
        "after": after,
        "applied_changes": applied,
        "skipped_changes": skipped,
        "conflicts": conflicts,
        "will_persist": False,
    }
