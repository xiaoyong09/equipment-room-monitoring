"""Safety validation for future Copilot execute writes.

This module is intentionally side-effect free. It validates whether a dry-run
plan is eligible for a later write, but it never mutates camera configuration.
"""

from __future__ import annotations

from typing import Any, Dict, List

from .schemas import build_apply_token


SUPPORTED_WRITE_MODES = {"append_only"}


def _append_error(errors: List[Dict[str, Any]], code: str, message: str, **extra) -> None:
    payload = {"code": code, "message": message}
    payload.update(extra)
    errors.append(payload)


def _iter_conflicts(diff_preview: Dict[str, Any]) -> List[Dict[str, Any]]:
    if not isinstance(diff_preview, dict):
        return [{"code": "invalid_diff_preview", "message": "diff_preview must be an object."}]
    return [dict(item) for item in (diff_preview.get("conflicts") or []) if isinstance(item, dict)]


def validate_execute_safety(
    request_payload: Dict[str, Any],
    *,
    intent: Dict[str, Any],
    plan: Dict[str, Any],
    diff_preview: Dict[str, Any],
) -> Dict[str, Any]:
    """Validate a future non-dry-run Copilot execute request.

    The result is a structured report so the API layer can decide whether to
    return a 400 response, show warnings, or keep the request in dry-run mode.
    """

    errors: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []
    dry_run = bool(request_payload.get("dry_run", True))
    expected_token = build_apply_token(intent, plan)
    provided_token = str(request_payload.get("apply_token", "") or "").strip()
    mode = str(request_payload.get("mode", "append_only") or "append_only").strip()

    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "expected_apply_token": expected_token,
            "errors": [],
            "warnings": [],
        }

    if not bool(request_payload.get("confirm_apply", False)):
        _append_error(errors, "confirm_apply_required", "confirm_apply=true is required for writes.")

    if mode not in SUPPORTED_WRITE_MODES:
        _append_error(errors, "unsupported_mode", "Only append_only mode is supported.", mode=mode)

    camera_id = str(request_payload.get("camera_id") or intent.get("camera_id") or "").strip()
    if not camera_id:
        _append_error(errors, "camera_id_required", "camera_id is required for writes.")

    if not provided_token:
        _append_error(errors, "apply_token_required", "apply_token is required for writes.")
    elif provided_token != expected_token:
        _append_error(errors, "apply_token_mismatch", "apply_token does not match the current plan.")

    if str(plan.get("status") or "").strip() != "ready":
        _append_error(errors, "plan_not_ready", "Only ready plans can be applied.", status=plan.get("status"))

    conflicts = _iter_conflicts(diff_preview)
    for conflict in conflicts:
        _append_error(
            errors,
            str(conflict.get("code") or conflict.get("reason") or "diff_conflict"),
            str(conflict.get("message") or "diff_preview contains a blocking conflict."),
            conflict=conflict,
        )

    if diff_preview.get("replace") and not bool(request_payload.get("replace_existing", False)):
        _append_error(errors, "replace_not_confirmed", "replace_existing=true is required for replace changes.")

    for warning in plan.get("warnings", []) or []:
        if isinstance(warning, str) and warning.strip():
            warnings.append({"code": "plan_warning", "message": warning.strip()})

    return {
        "ok": not errors,
        "dry_run": False,
        "expected_apply_token": expected_token,
        "errors": errors,
        "warnings": warnings,
    }
