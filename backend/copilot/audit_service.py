"""File-backed Copilot audit, snapshot, and rollback helpers."""

from __future__ import annotations

import copy
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List


COPILOT_AUDIT_VERSION = "copilot.audit.v1"
PERSISTED_COLLECTIONS = ("rois", "indicators", "meters", "switches")


def _utc_now_text() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _safe_text(value: Any) -> str:
    return str(value or "").strip()


def _audit_root(system_config: Any) -> Path:
    backup_path = _safe_text(getattr(system_config, "backup_path", "")) or "./backups"
    root = Path(backup_path).resolve() / "copilot-audit"
    root.mkdir(parents=True, exist_ok=True)
    (root / "snapshots").mkdir(parents=True, exist_ok=True)
    return root


def _snapshot_path(root: Path, snapshot_id: str) -> Path:
    return root / "snapshots" / f"{snapshot_id}.json"


def _index_path(root: Path) -> Path:
    return root / "snapshots" / "index.json"


def _events_path(root: Path) -> Path:
    return root / "events.jsonl"


def _copy_state(state: Dict[str, Any]) -> Dict[str, List[Dict[str, Any]]]:
    return {
        collection: copy.deepcopy(list((state or {}).get(collection) or []))
        for collection in PERSISTED_COLLECTIONS
    }


def _write_json(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _load_index(root: Path) -> List[Dict[str, Any]]:
    path = _index_path(root)
    if not path.exists():
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []
    return [dict(item) for item in payload.get("items", []) if isinstance(item, dict)]


def _save_index(root: Path, items: List[Dict[str, Any]]) -> None:
    _write_json(_index_path(root), {"version": COPILOT_AUDIT_VERSION, "items": items[-200:]})


def _summarize_state(state: Dict[str, Any]) -> Dict[str, int]:
    return {collection: len(list((state or {}).get(collection) or [])) for collection in PERSISTED_COLLECTIONS}


def _assign_camera_state(camera: Any, state: Dict[str, Any]) -> None:
    for collection in PERSISTED_COLLECTIONS:
        setattr(camera, collection, copy.deepcopy(list((state or {}).get(collection) or [])))


def create_copilot_snapshot(
    system_config: Any,
    prepared_apply: Dict[str, Any],
    *,
    metadata: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    root = _audit_root(system_config)
    snapshot_id = f"copilot-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:8]}"
    before = _copy_state(prepared_apply.get("before") or {})
    item = {
        "version": COPILOT_AUDIT_VERSION,
        "snapshot_id": snapshot_id,
        "created_at": _utc_now_text(),
        "camera_id": _safe_text(prepared_apply.get("camera_id")),
        "operator": _safe_text((metadata or {}).get("operator")),
        "message": _safe_text((metadata or {}).get("message")),
        "apply_token": _safe_text((metadata or {}).get("apply_token")),
        "mode": _safe_text(prepared_apply.get("mode")) or "append_only",
        "state_summary": _summarize_state(before),
        "state": before,
    }
    _write_json(_snapshot_path(root, snapshot_id), item)

    index_items = _load_index(root)
    index_items.append({
        key: item[key]
        for key in ("snapshot_id", "created_at", "camera_id", "operator", "message", "mode", "state_summary")
    })
    _save_index(root, index_items)
    return {key: item[key] for key in item if key != "state"}


def append_copilot_audit_event(system_config: Any, event: Dict[str, Any]) -> Dict[str, Any]:
    root = _audit_root(system_config)
    payload = {
        "version": COPILOT_AUDIT_VERSION,
        "event_id": f"event-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:8]}",
        "created_at": _utc_now_text(),
        **dict(event or {}),
    }
    with _events_path(root).open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n")
    return payload


def list_copilot_snapshots(system_config: Any, camera_id: str = "") -> Dict[str, Any]:
    root = _audit_root(system_config)
    items = _load_index(root)
    target_camera_id = _safe_text(camera_id)
    if target_camera_id:
        items = [item for item in items if _safe_text(item.get("camera_id")) == target_camera_id]
    return {"version": COPILOT_AUDIT_VERSION, "items": list(reversed(items)), "total": len(items)}


def load_copilot_snapshot(system_config: Any, snapshot_id: str) -> Dict[str, Any]:
    root = _audit_root(system_config)
    path = _snapshot_path(root, _safe_text(snapshot_id))
    if not path.exists():
        raise FileNotFoundError(_safe_text(snapshot_id))
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("version") != COPILOT_AUDIT_VERSION:
        raise ValueError("Unsupported Copilot snapshot version.")
    return payload


def rollback_copilot_snapshot(
    camera_service: Any,
    system_config: Any,
    snapshot_id: str,
    *,
    operator: str = "",
) -> Dict[str, Any]:
    snapshot = load_copilot_snapshot(system_config, snapshot_id)
    camera_id = _safe_text(snapshot.get("camera_id"))
    if not camera_id:
        raise ValueError({"message": "snapshot camera_id is missing.", "code": "snapshot_camera_id_missing"})
    camera = camera_service.get_camera(camera_id)
    if camera is None:
        raise ValueError({"message": "camera not found.", "code": "camera_not_found", "camera_id": camera_id})

    before_rollback = {
        collection: copy.deepcopy(list(getattr(camera, collection, []) or []))
        for collection in PERSISTED_COLLECTIONS
    }
    try:
        _assign_camera_state(camera, snapshot.get("state") or {})
        saved = bool(camera_service.update_camera(camera))
        if not saved:
            raise RuntimeError("camera_service.update_camera returned false")
        runtime_sync = camera_service.sync_runtime_config(camera_id)
        event = append_copilot_audit_event(system_config, {
            "event_type": "rollback",
            "status": "success",
            "snapshot_id": snapshot_id,
            "camera_id": camera_id,
            "operator": _safe_text(operator),
            "restored_summary": _summarize_state(snapshot.get("state") or {}),
            "runtime_sync": runtime_sync,
        })
        return {
            "rolled_back": True,
            "snapshot_id": snapshot_id,
            "camera_id": camera_id,
            "runtime_sync": runtime_sync,
            "audit_event": event,
        }
    except Exception as exc:
        _assign_camera_state(camera, before_rollback)
        append_copilot_audit_event(system_config, {
            "event_type": "rollback",
            "status": "failed",
            "snapshot_id": snapshot_id,
            "camera_id": camera_id,
            "operator": _safe_text(operator),
            "error": str(exc),
        })
        raise
