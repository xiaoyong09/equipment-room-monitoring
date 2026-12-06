"""Persistence wrapper for future Copilot ROI writes.

This service is intentionally not wired to the public API yet. It encapsulates
the save/sync/rollback sequence so it can be tested before real execute writes
are enabled.
"""

from __future__ import annotations

import copy
from typing import Any, Dict


PERSISTED_COLLECTIONS = ("rois", "indicators", "meters", "switches")


def _copy_state(state: Dict[str, Any]) -> Dict[str, Any]:
    return {
        collection: copy.deepcopy(list(state.get(collection) or []))
        for collection in PERSISTED_COLLECTIONS
    }


def _assign_camera_state(camera: Any, state: Dict[str, Any]) -> None:
    for collection in PERSISTED_COLLECTIONS:
        setattr(camera, collection, copy.deepcopy(list(state.get(collection) or [])))


def persist_prepared_apply(camera_service: Any, prepared_apply: Dict[str, Any]) -> Dict[str, Any]:
    """Persist a prepared apply report with rollback on failure.

    The caller must run safety validation before invoking this function. This
    function assumes `prepared_apply` came from build_append_only_after_state.
    """

    camera_id = str(prepared_apply.get("camera_id", "") or "").strip()
    if not camera_id:
        raise ValueError({"message": "camera_id is required for persistence.", "code": "camera_id_required"})
    if prepared_apply.get("conflicts"):
        raise ValueError({
            "message": "prepared_apply contains conflicts.",
            "code": "prepared_apply_conflicts",
            "conflicts": prepared_apply.get("conflicts"),
        })

    camera = camera_service.get_camera(camera_id)
    if camera is None:
        raise ValueError({"message": "camera not found.", "code": "camera_not_found", "camera_id": camera_id})

    before = _copy_state(prepared_apply.get("before") or {})
    after = _copy_state(prepared_apply.get("after") or {})
    rollback_attempted = False
    rollback_success = None

    try:
        _assign_camera_state(camera, after)
        saved = bool(camera_service.update_camera(camera))
        if not saved:
            raise RuntimeError("camera_service.update_camera returned false")
        runtime_sync = camera_service.sync_runtime_config(camera_id)
        return {
            "persisted": True,
            "camera_id": camera_id,
            "applied_changes": copy.deepcopy(prepared_apply.get("applied_changes") or []),
            "skipped_changes": copy.deepcopy(prepared_apply.get("skipped_changes") or []),
            "runtime_sync": runtime_sync,
            "rollback_attempted": False,
            "rollback_success": None,
        }
    except Exception as exc:
        rollback_attempted = True
        try:
            _assign_camera_state(camera, before)
            rollback_success = bool(camera_service.update_camera(camera))
        except Exception:
            rollback_success = False
        raise RuntimeError({
            "message": "Copilot prepared apply persistence failed.",
            "camera_id": camera_id,
            "error": str(exc),
            "rollback_attempted": rollback_attempted,
            "rollback_success": rollback_success,
        }) from exc
