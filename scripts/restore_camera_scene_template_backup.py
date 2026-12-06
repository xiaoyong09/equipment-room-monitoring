from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.apply_camera_scene_template import (
    _read_json,
    _request,
    _require_ok,
    authenticate_client,
    build_client,
)


def _restore_water_leak_roi_payload(roi: Dict[str, Any]) -> Dict[str, Any]:
    """Flatten persisted CameraROI fields back into the water-leak API payload."""
    config = dict(roi.get("config") or {})
    payload = {
        "id": str(roi.get("id", "") or ""),
        "name": str(roi.get("name", "") or ""),
        "x": int(roi.get("x", 0) or 0),
        "y": int(roi.get("y", 0) or 0),
        "width": int(roi.get("width", 0) or 0),
        "height": int(roi.get("height", 0) or 0),
        "enabled": bool(roi.get("enabled", True)),
        "diff_threshold": config.get("diff_threshold"),
        "change_ratio_threshold": config.get("change_ratio_threshold"),
        "alarm_severity": config.get("alarm_severity"),
    }
    payload.update({
        key: value
        for key, value in config.items()
        if str(key).startswith("baseline_") and value not in (None, "")
    })
    if payload.get("baseline_image_path"):
        payload["restore_baseline_metadata"] = True
    return {key: value for key, value in payload.items() if value is not None}


def load_camera_backup(path: str | Path) -> Dict[str, Any]:
    file_path = Path(path).resolve()
    payload = _read_json(file_path, dict, "camera backup")
    camera = payload.get("camera")
    if not isinstance(camera, dict):
        raise ValueError("camera backup must contain a top-level 'camera' object.")
    payload["_backup_path"] = str(file_path)
    return payload


def restore_camera_from_backup(
    client,
    backup_payload: Dict[str, Any],
    camera_id: str | None = None,
    dry_run: bool = False,
) -> Dict[str, Any]:
    backup_camera = dict(backup_payload.get("camera") or {})
    target_camera_id = str(camera_id or backup_camera.get("id") or "").strip()
    if not target_camera_id:
        raise ValueError("Backup does not contain a camera id, and no --camera-id override was provided.")

    current_response = _require_ok(_request(client, "get", f"/api/cameras/{target_camera_id}"), "get", f"/api/cameras/{target_camera_id}")
    current_camera = current_response.json()

    restored_config = dict(backup_camera.get("config") or {})
    restored_indicators = [dict(item) for item in (backup_camera.get("indicators") or []) if isinstance(item, dict)]
    restored_meters = [dict(item) for item in (backup_camera.get("meters") or []) if isinstance(item, dict)]
    restored_switches = [dict(item) for item in (backup_camera.get("switches") or []) if isinstance(item, dict)]
    restored_water_leak_rois = [
        _restore_water_leak_roi_payload(item)
        for item in (backup_camera.get("rois") or [])
        if isinstance(item, dict) and item.get("type") == "water_leak"
    ]

    summary = {
        "ok": True,
        "camera_id": target_camera_id,
        "camera_name": str(current_camera.get("name", "") or ""),
        "dry_run": dry_run,
        "backup_path": str(backup_payload.get("_backup_path") or ""),
        "source_camera_id": str(backup_camera.get("id", "") or ""),
        "restored": {
            "config": False,
            "indicators": 0,
            "meters": 0,
            "switches": 0,
            "water_leak_rois": 0,
        },
        "counts": {
            "indicators": len(restored_indicators),
            "meters": len(restored_meters),
            "switches": len(restored_switches),
            "water_leak_rois": len(restored_water_leak_rois),
        },
        "scene": restored_config,
    }

    if dry_run:
        return summary

    _require_ok(
        _request(client, "put", f"/api/cameras/{target_camera_id}", json={"config": restored_config}),
        "put",
        f"/api/cameras/{target_camera_id}",
    )
    summary["restored"]["config"] = True

    _require_ok(
        _request(client, "post", f"/api/cameras/{target_camera_id}/indicators", json=restored_indicators),
        "post",
        f"/api/cameras/{target_camera_id}/indicators",
    )
    summary["restored"]["indicators"] = len(restored_indicators)

    _require_ok(
        _request(client, "post", f"/api/cameras/{target_camera_id}/meters", json=restored_meters),
        "post",
        f"/api/cameras/{target_camera_id}/meters",
    )
    summary["restored"]["meters"] = len(restored_meters)

    _require_ok(
        _request(client, "post", f"/api/cameras/{target_camera_id}/switches", json=restored_switches),
        "post",
        f"/api/cameras/{target_camera_id}/switches",
    )
    summary["restored"]["switches"] = len(restored_switches)

    _require_ok(
        _request(client, "post", f"/api/cameras/{target_camera_id}/water-leak-rois", json=restored_water_leak_rois),
        "post",
        f"/api/cameras/{target_camera_id}/water-leak-rois",
    )
    summary["restored"]["water_leak_rois"] = len(restored_water_leak_rois)
    return summary


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Restore a camera scene template backup to a target camera.")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--username", default="admin")
    parser.add_argument("--password", default="")
    parser.add_argument("--backup-path", required=True)
    parser.add_argument("--camera-id", default="")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--timeout-seconds", type=float, default=20.0)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        backup_payload = load_camera_backup(args.backup_path)
        with build_client(args.base_url, timeout_seconds=args.timeout_seconds) as client:
            auth_state = authenticate_client(client, username=args.username, password=args.password)
            summary = restore_camera_from_backup(
                client,
                backup_payload,
                camera_id=args.camera_id or None,
                dry_run=args.dry_run,
            )
        summary["auth_enabled"] = bool(auth_state.get("auth_enabled"))
        summary["authenticated_username"] = auth_state.get("username")
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        print(
            json.dumps(
                {
                    "ok": False,
                    "error": str(exc),
                },
                ensure_ascii=False,
                indent=2,
            ),
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
