"""Dry-run diff helpers for Copilot ROI configuration plans."""

from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional


ROI_COLLECTIONS = {
    "indicators": "indicator",
    "meters": "meter",
    "switches": "switch",
    "water_leak_rois": "water_leak",
}


def _item_id(item: Any) -> str:
    if isinstance(item, dict):
        return str(item.get("id", "") or "").strip()
    return str(getattr(item, "id", "") or "").strip()


def _item_name(item: Any) -> str:
    if isinstance(item, dict):
        return str(item.get("name", "") or "").strip()
    return str(getattr(item, "name", "") or "").strip()


def _item_type(item: Any) -> str:
    if isinstance(item, dict):
        return str(item.get("type", "") or "").strip()
    return str(getattr(item, "type", "") or "").strip()


def _active_alarm_rules(item: Any) -> List[Dict[str, Any]]:
    rules = item.get("alarm_rules", []) if isinstance(item, dict) else getattr(item, "alarm_rules", [])
    return [dict(rule) for rule in (rules or []) if isinstance(rule, dict) and rule.get("enabled", True) is not False]


def _iter_collection(camera: Any, collection: str) -> Iterable[Any]:
    if collection == "water_leak_rois":
        return [
            item for item in (getattr(camera, "rois", []) or [])
            if _item_type(item) == "water_leak"
        ] if camera is not None else []
    return list(getattr(camera, collection, []) or []) if camera is not None else []


def _find_by_id(items: Iterable[Any], target_id: str) -> Optional[Any]:
    for item in items:
        if _item_id(item) == target_id:
            return item
    return None


def _find_by_name(items: Iterable[Any], target_name: str) -> Optional[Any]:
    normalized_name = target_name.lower()
    for item in items:
        if _item_name(item).lower() == normalized_name:
            return item
    return None


def _find_cross_type_roi(camera: Any, target_id: str, expected_type: str) -> Optional[Any]:
    for roi in getattr(camera, "rois", []) or []:
        if _item_id(roi) == target_id and _item_type(roi) and _item_type(roi) != expected_type:
            return roi
    return None


def _reason_message(reason: str, collection: str, item: Dict[str, Any], existing: Any = None) -> str:
    name = str(item.get("name") or item.get("id") or "ROI")
    existing_name = _item_name(existing) if existing is not None else ""
    if reason == "new_roi":
        return f"将追加新的 {name} 配置，不覆盖现有 ROI。"
    if reason == "active_rule_exists":
        return f"{existing_name or name} 已存在启用中的报警规则，本次 append_only 计划会跳过，避免重复告警。"
    if reason == "roi_exists_append_only":
        return f"{existing_name or name} 已存在，本次 append_only 计划会跳过；如需替换必须显式确认 replace_existing。"
    if reason == "same_id_different_roi_type":
        return f"{name} 的 ID 已被其他 ROI 类型占用，必须人工处理后才能写入。"
    if reason == "missing_id":
        return f"{name} 缺少 ROI ID，无法安全写入。"
    return f"{collection} 计划项需要人工复核：{reason}。"


def _reason_blocking(reason: str) -> bool:
    return reason in {"same_id_different_roi_type", "missing_id"}


def _reason_requires_confirmation(reason: str) -> bool:
    return reason in {"roi_exists_append_only", "active_rule_exists"}


def _row(collection: str, item: Dict[str, Any], *, reason: str, existing: Any = None) -> Dict[str, Any]:
    payload = {
        "collection": collection,
        "roi_type": ROI_COLLECTIONS.get(collection, ""),
        "id": str(item.get("id", "") or ""),
        "name": str(item.get("name", "") or ""),
        "reason": reason,
        "message": _reason_message(reason, collection, item, existing),
        "blocking": _reason_blocking(reason),
        "requires_confirmation": _reason_requires_confirmation(reason),
    }
    if existing is not None:
        payload["existing_id"] = _item_id(existing)
        payload["existing_name"] = _item_name(existing)
        active_rules = _active_alarm_rules(existing)
        if active_rules:
            payload["existing_active_rule_count"] = len(active_rules)
    return payload


def _impact_summary(diff: Dict[str, Any]) -> Dict[str, Any]:
    append_count = len(diff.get("append") or [])
    skip_count = len(diff.get("skip") or [])
    replace_count = len(diff.get("replace") or [])
    conflict_count = len(diff.get("conflicts") or [])
    rows = []
    for key in ("append", "skip", "replace", "conflicts"):
        rows.extend(row for row in (diff.get(key) or []) if isinstance(row, dict))
    blocking_count = sum(1 for row in rows if row.get("blocking"))
    requires_confirmation_count = sum(1 for row in rows if row.get("requires_confirmation"))
    existing_active_rule_count = sum(int(row.get("existing_active_rule_count") or 0) for row in rows)
    return {
        "append_count": append_count,
        "skip_count": skip_count,
        "replace_count": replace_count,
        "conflict_count": conflict_count,
        "blocking_count": blocking_count,
        "requires_confirmation_count": requires_confirmation_count,
        "existing_active_rule_count": existing_active_rule_count,
        "will_append": append_count > 0,
        "will_skip_existing": skip_count > 0,
        "has_blocking_conflicts": conflict_count > 0,
        "requires_replace_confirmation": replace_count > 0,
    }


def build_diff_preview(plan: Dict[str, Any], camera_service=None) -> Dict[str, Any]:
    diff = {"append": [], "skip": [], "replace": [], "conflicts": []}
    target_camera = plan.get("target_camera") if isinstance(plan, dict) else None
    camera_id = str((target_camera or {}).get("id", "") or "").strip()
    payload = plan.get("payload") if isinstance(plan, dict) else {}
    if not isinstance(payload, dict):
        payload = {}

    if not camera_id:
        if any(payload.get(collection) for collection in ROI_COLLECTIONS):
            diff["conflicts"].append({
                "code": "missing_camera",
                "message": "真实写入前必须指定目标摄像机。",
                "blocking": True,
            })
        diff["impact_summary"] = _impact_summary(diff)
        return diff

    camera = camera_service.get_camera(camera_id) if camera_service else None
    if camera is None:
        diff["conflicts"].append({
            "code": "camera_not_found",
            "camera_id": camera_id,
            "message": "目标摄像机不存在。",
            "blocking": True,
        })
        diff["impact_summary"] = _impact_summary(diff)
        return diff

    for collection, roi_type in ROI_COLLECTIONS.items():
        items = [dict(item) for item in (payload.get(collection) or []) if isinstance(item, dict)]
        existing_items = list(_iter_collection(camera, collection))
        for item in items:
            item_id = str(item.get("id", "") or "").strip()
            item_name = str(item.get("name", "") or "").strip()
            if not item_id:
                diff["conflicts"].append(_row(collection, item, reason="missing_id"))
                continue

            cross_type_roi = _find_cross_type_roi(camera, item_id, roi_type)
            if cross_type_roi is not None:
                diff["conflicts"].append(_row(collection, item, reason="same_id_different_roi_type", existing=cross_type_roi))
                continue

            existing = _find_by_id(existing_items, item_id)
            if existing is None and item_name:
                existing = _find_by_name(existing_items, item_name)

            if existing is None:
                diff["append"].append(_row(collection, item, reason="new_roi"))
                continue

            if _active_alarm_rules(existing):
                diff["skip"].append(_row(collection, item, reason="active_rule_exists", existing=existing))
            else:
                diff["skip"].append(_row(collection, item, reason="roi_exists_append_only", existing=existing))

    diff["impact_summary"] = _impact_summary(diff)
    return diff
