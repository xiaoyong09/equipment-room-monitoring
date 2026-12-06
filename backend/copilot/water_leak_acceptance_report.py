"""Copilot helpers for generating water leak acceptance reports."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List

from backend.core.water_leak_acceptance import BASELINE_STATUS_TEXT, DEFAULT_CHECKLIST_LABELS


def _text(value: Any) -> str:
    return str(value or "").strip()


def _build_rows(summary: Dict[str, Any]) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for item in summary.get("items") or []:
        if not isinstance(item, dict):
            continue
        base = {
            "camera_id": _text(item.get("camera_id")),
            "camera_name": _text(item.get("camera_name")),
            "room": _text(item.get("room")),
            "location": _text(item.get("location")),
        }
        rois = item.get("rois") if isinstance(item.get("rois"), list) else []
        if not rois:
            rows.append(
                {
                    **base,
                    "roi_id": "",
                    "roi_name": "",
                    "enabled": False,
                    "baseline_status": "no_roi",
                    "baseline_status_text": BASELINE_STATUS_TEXT.get("no_roi", "no_roi"),
                    "baseline_captured_at": "",
                    "diff_threshold": "",
                    "change_ratio_threshold": "",
                    "alarm_severity": "",
                    "last_audit_action": "",
                    "last_audit_operator": "",
                    "last_audit_at": "",
                }
            )
            continue

        for roi in rois:
            if not isinstance(roi, dict):
                continue
            status = _text(roi.get("baseline_status"))
            last_audit = roi.get("last_audit") if isinstance(roi.get("last_audit"), dict) else {}
            rows.append(
                {
                    **base,
                    "roi_id": _text(roi.get("roi_id")),
                    "roi_name": _text(roi.get("roi_name")),
                    "enabled": bool(roi.get("enabled", True)),
                    "baseline_status": status,
                    "baseline_status_text": BASELINE_STATUS_TEXT.get(status, status),
                    "baseline_captured_at": _text(roi.get("baseline_captured_at")),
                    "diff_threshold": roi.get("diff_threshold", ""),
                    "change_ratio_threshold": roi.get("change_ratio_threshold", ""),
                    "alarm_severity": _text(roi.get("alarm_severity")),
                    "last_audit_action": _text(last_audit.get("action")),
                    "last_audit_operator": _text(last_audit.get("operator")),
                    "last_audit_at": _text(last_audit.get("at")),
                }
            )
    return rows


def _summarize_rows(rows: List[Dict[str, Any]]) -> Dict[str, int]:
    camera_ids = {_text(row.get("camera_id")) for row in rows if _text(row.get("camera_id"))}
    summary = {
        "selected_camera_count": len(camera_ids),
        "total_roi_count": 0,
        "captured_roi_count": 0,
        "pending_roi_count": 0,
        "file_missing_count": 0,
        "disabled_roi_count": 0,
        "no_roi_camera_count": 0,
    }
    for row in rows:
        status = _text(row.get("baseline_status"))
        if status == "no_roi":
            summary["no_roi_camera_count"] += 1
            continue
        summary["total_roi_count"] += 1
        if status == "captured":
            summary["captured_roi_count"] += 1
        elif status == "file_missing":
            summary["file_missing_count"] += 1
            summary["pending_roi_count"] += 1
        elif status == "disabled":
            summary["disabled_roi_count"] += 1
        else:
            summary["pending_roi_count"] += 1
    return summary


def _checklist_item(item_id: str, status: str, note: str = "") -> Dict[str, str]:
    return {
        "id": item_id,
        "label": DEFAULT_CHECKLIST_LABELS.get(item_id, item_id),
        "status": status,
        "note": note,
    }


def _build_checklist(summary: Dict[str, int]) -> List[Dict[str, str]]:
    baseline_ready = summary["total_roi_count"] > 0 and summary["pending_roi_count"] == 0 and summary["file_missing_count"] == 0
    return [
        _checklist_item("dry_baseline", "pass" if baseline_ready else "pending"),
        _checklist_item("wet_alarm", "pending"),
        _checklist_item("dry_recovery", "pending"),
        _checklist_item("baseline_warning", "pass" if summary["file_missing_count"] == 0 else "fail"),
    ]


def _overall_status(rows: List[Dict[str, Any]], checklist: List[Dict[str, str]]) -> str:
    if any(_text(row.get("baseline_status")) in {"missing", "file_missing"} for row in rows):
        return "fail"
    if any(item.get("status") == "fail" for item in checklist):
        return "fail"
    if any(item.get("status") != "pass" for item in checklist):
        return "manual_pending"
    return "pass"


def build_copilot_water_leak_acceptance_report(
    *,
    commissioning_summary: Dict[str, Any],
    workflow: Dict[str, Any],
    operator: str = "",
) -> Dict[str, Any]:
    rows = _build_rows(commissioning_summary)
    summary = _summarize_rows(rows)
    checklist = _build_checklist(summary)
    first_item = next((item for item in commissioning_summary.get("items", []) if isinstance(item, dict)), {})
    room_name = _text(first_item.get("room")) or _text(workflow.get("intent", {}).get("room")) or _text(workflow.get("camera_id"))
    report_name = f"Copilot water leak acceptance - {room_name or _text(workflow.get('workflow_id'))}"
    return {
        "report_type": "water_leak_acceptance",
        "checked_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "overall_status": _overall_status(rows, checklist),
        "metadata": {
            "report_name": report_name,
            "room_name": room_name,
            "operator": _text(operator),
            "reviewer": "",
            "notes": f"Generated by Copilot workflow {_text(workflow.get('workflow_id'))}. Manual wet alarm and dry recovery checks remain pending.",
        },
        "summary": summary,
        "commissioning_summary": commissioning_summary,
        "checklist": checklist,
        "rows": rows,
    }
