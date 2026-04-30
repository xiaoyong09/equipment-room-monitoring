from __future__ import annotations

import argparse
from datetime import UTC, datetime
import hashlib
import json
import sys
from pathlib import Path
from typing import Any, Dict

import httpx

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "docs" / "pilot-a01-camera-config-patch.json"
DEFAULT_INDICATORS_PATH = PROJECT_ROOT / "docs" / "pilot-a01-indicators.json"
DEFAULT_METERS_PATH = PROJECT_ROOT / "docs" / "pilot-a01-meters.json"
DEFAULT_SWITCHES_PATH = PROJECT_ROOT / "docs" / "pilot-a01-switches.json"
DEFAULT_BACKUP_DIR = PROJECT_ROOT / "backups" / "camera-scene-templates"
TEMPLATE_VERSION = "pilot-a01-v1"


def _read_json(path: str | Path, expected_type: type, label: str) -> Any:
    file_path = Path(path)
    data = json.loads(file_path.read_text(encoding="utf-8"))
    if not isinstance(data, expected_type):
        raise ValueError(f"{label} must be a {expected_type.__name__}.")
    return data


def _request(client, method: str, path: str, **kwargs):
    try:
        response = getattr(client, method.lower())(path, **kwargs)
    except Exception as exc:  # pragma: no cover - exercised by caller tests
        raise RuntimeError(f"{method.upper()} {path} failed: {exc}") from exc
    return response


def _require_ok(response, method: str, path: str):
    if response.status_code >= 400:
        detail = ""
        try:
            payload = response.json()
            detail = payload.get("detail") or payload
        except Exception:
            detail = response.text
        raise RuntimeError(f"{method.upper()} {path} returned HTTP {response.status_code}: {detail}")
    return response


def build_client(base_url: str, timeout_seconds: float = 20.0):
    return httpx.Client(
        base_url=base_url.rstrip("/"),
        timeout=timeout_seconds,
        follow_redirects=True,
    )


def _write_camera_backup(camera: Dict[str, Any], backup_dir: str | Path) -> Path:
    target_dir = Path(backup_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    camera_id = str(camera.get("id", "camera")).strip() or "camera"
    backup_path = target_dir / f"{camera_id}-before-scene-template-{timestamp}.json"
    payload = {
        "exported_at": datetime.now(UTC).isoformat(),
        "camera": camera,
    }
    backup_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return backup_path


def load_template_bundle(
    config_path: str | Path = DEFAULT_CONFIG_PATH,
    indicators_path: str | Path = DEFAULT_INDICATORS_PATH,
    meters_path: str | Path = DEFAULT_METERS_PATH,
    switches_path: str | Path = DEFAULT_SWITCHES_PATH,
) -> Dict[str, Any]:
    config_payload = _read_json(config_path, dict, "config template")
    config = config_payload.get("config")
    if not isinstance(config, dict):
        raise ValueError("config template must contain a top-level 'config' object.")

    indicators = _read_json(indicators_path, list, "indicators template")
    meters = _read_json(meters_path, list, "meters template")
    switches = _read_json(switches_path, list, "switches template")

    return {
        "config": dict(config),
        "indicators": [dict(item) for item in indicators if isinstance(item, dict)],
        "meters": [dict(item) for item in meters if isinstance(item, dict)],
        "switches": [dict(item) for item in switches if isinstance(item, dict)],
        "paths": {
            "config_path": str(Path(config_path).resolve()),
            "indicators_path": str(Path(indicators_path).resolve()),
            "meters_path": str(Path(meters_path).resolve()),
            "switches_path": str(Path(switches_path).resolve()),
        },
    }


def _require_fields(item: Dict[str, Any], fields: tuple[str, ...], label: str, issues: list[Dict[str, str]]) -> None:
    item_id = str(item.get("id") or "<missing-id>")
    for field in fields:
        if field not in item:
            issues.append(
                {
                    "check": f"{label}.{field}",
                    "message": f"{label} '{item_id}' is missing required field '{field}'.",
                }
            )


def validate_template_bundle(bundle: Dict[str, Any]) -> list[Dict[str, str]]:
    issues: list[Dict[str, str]] = []
    config = dict(bundle.get("config") or {})
    for field in ("scene_name", "cabinet_name", "primary_task", "scene_notes"):
        if field not in config:
            issues.append(
                {
                    "check": f"config.{field}",
                    "message": f"config is missing recommended field '{field}'.",
                }
            )

    common_roi_fields = ("id", "name", "x", "y", "width", "height", "enabled")
    for item in bundle.get("indicators") or []:
        _require_fields(dict(item), common_roi_fields, "indicator", issues)
        _require_fields(dict(item), ("hsv_lower", "hsv_upper", "normal_state"), "indicator", issues)

    for item in bundle.get("meters") or []:
        _require_fields(dict(item), common_roi_fields, "meter", issues)
        _require_fields(
            dict(item),
            (
                "meter_type",
                "scale_min",
                "scale_max",
                "unit",
                "center_x",
                "center_y",
                "angle_min",
                "angle_max",
                "needle_hsv_lower",
                "needle_hsv_upper",
            ),
            "meter",
            issues,
        )

    for item in bundle.get("switches") or []:
        _require_fields(dict(item), common_roi_fields, "switch", issues)
        _require_fields(dict(item), ("switch_type", "detect_mode", "states", "normal_state"), "switch", issues)
    return issues


def _bundle_counts(bundle: Dict[str, Any]) -> Dict[str, int]:
    return {
        "indicators": len(bundle.get("indicators") or []),
        "meters": len(bundle.get("meters") or []),
        "switches": len(bundle.get("switches") or []),
    }


def build_template_hash(bundle: Dict[str, Any]) -> str:
    payload = {
        "version": TEMPLATE_VERSION,
        "config": bundle.get("config") or {},
        "indicators": bundle.get("indicators") or [],
        "meters": bundle.get("meters") or [],
        "switches": bundle.get("switches") or [],
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def build_template_validation(bundle: Dict[str, Any]) -> Dict[str, Any]:
    issues = validate_template_bundle(bundle)
    return {
        "ok": not issues,
        "template_version": TEMPLATE_VERSION,
        "template_hash": build_template_hash(bundle),
        "counts": _bundle_counts(bundle),
        "issues": issues,
    }


def build_validation_summary(bundle: Dict[str, Any]) -> Dict[str, Any]:
    validation = build_template_validation(bundle)
    return {
        "ok": validation["ok"],
        "validate_only": True,
        "template_version": validation["template_version"],
        "template_hash": validation["template_hash"],
        "template_validation": validation,
        "bundle_paths": dict(bundle.get("paths") or {}),
        "counts": validation["counts"],
        "scene": dict(bundle.get("config") or {}),
        "issues": validation["issues"],
    }


def authenticate_client(client, username: str = "admin", password: str = "") -> Dict[str, Any]:
    me_response = _require_ok(_request(client, "get", "/api/auth/me"), "get", "/api/auth/me")
    me_payload = me_response.json()
    if not bool(me_payload.get("auth_enabled")):
        return {
            "auth_enabled": False,
            "authenticated": True,
            "username": None,
        }

    if not password:
        raise ValueError("Authentication is enabled; --password is required.")

    login_response = _require_ok(
        _request(
            client,
            "post",
            "/api/auth/login",
            json={"username": username, "password": password},
        ),
        "post",
        "/api/auth/login",
    )
    payload = login_response.json()
    if not bool(payload.get("authenticated")):
        raise RuntimeError("Authentication did not complete successfully.")
    return payload


def apply_scene_template(
    client,
    camera_id: str,
    bundle: Dict[str, Any],
    dry_run: bool = False,
    backup_dir: str | Path = DEFAULT_BACKUP_DIR,
    skip_backup: bool = False,
) -> Dict[str, Any]:
    camera_response = _require_ok(_request(client, "get", f"/api/cameras/{camera_id}"), "get", f"/api/cameras/{camera_id}")
    camera = camera_response.json()
    validation = build_template_validation(bundle)

    summary = {
        "ok": True,
        "camera_id": camera_id,
        "camera_name": str(camera.get("name", "") or ""),
        "dry_run": dry_run,
        "template_version": validation["template_version"],
        "template_hash": validation["template_hash"],
        "template_validation": validation,
        "bundle_paths": dict(bundle.get("paths") or {}),
        "counts": validation["counts"],
        "applied": {
            "config": False,
            "indicators": 0,
            "meters": 0,
            "switches": 0,
        },
        "scene": dict(bundle.get("config") or {}),
        "backup": {
            "created": False,
            "path": "",
            "reason": "",
        },
    }

    if dry_run:
        summary["backup"]["reason"] = "dry_run"
        return summary

    if skip_backup:
        summary["backup"]["reason"] = "skip_backup"
    else:
        backup_path = _write_camera_backup(camera, backup_dir)
        summary["backup"]["created"] = True
        summary["backup"]["path"] = str(backup_path.resolve())

    _require_ok(
        _request(client, "put", f"/api/cameras/{camera_id}", json={"config": bundle["config"]}),
        "put",
        f"/api/cameras/{camera_id}",
    )
    summary["applied"]["config"] = True

    _require_ok(
        _request(client, "post", f"/api/cameras/{camera_id}/indicators", json=bundle["indicators"]),
        "post",
        f"/api/cameras/{camera_id}/indicators",
    )
    summary["applied"]["indicators"] = len(bundle["indicators"])

    _require_ok(
        _request(client, "post", f"/api/cameras/{camera_id}/meters", json=bundle["meters"]),
        "post",
        f"/api/cameras/{camera_id}/meters",
    )
    summary["applied"]["meters"] = len(bundle["meters"])

    _require_ok(
        _request(client, "post", f"/api/cameras/{camera_id}/switches", json=bundle["switches"]),
        "post",
        f"/api/cameras/{camera_id}/switches",
    )
    summary["applied"]["switches"] = len(bundle["switches"])
    return summary


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Apply a fixed-camera scene template to a target camera.")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--username", default="admin")
    parser.add_argument("--password", default="")
    parser.add_argument("--camera-id", required=True)
    parser.add_argument("--config-path", default=str(DEFAULT_CONFIG_PATH))
    parser.add_argument("--indicators-path", default=str(DEFAULT_INDICATORS_PATH))
    parser.add_argument("--meters-path", default=str(DEFAULT_METERS_PATH))
    parser.add_argument("--switches-path", default=str(DEFAULT_SWITCHES_PATH))
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--validate-only", action="store_true", help="Validate template files without contacting the API.")
    parser.add_argument("--backup-dir", default=str(DEFAULT_BACKUP_DIR))
    parser.add_argument("--skip-backup", action="store_true")
    parser.add_argument("--timeout-seconds", type=float, default=20.0)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        bundle = load_template_bundle(
            config_path=args.config_path,
            indicators_path=args.indicators_path,
            meters_path=args.meters_path,
            switches_path=args.switches_path,
        )
        if args.validate_only:
            summary = build_validation_summary(bundle)
            print(json.dumps(summary, ensure_ascii=False, indent=2))
            return 0 if summary["ok"] else 1

        with build_client(args.base_url, timeout_seconds=args.timeout_seconds) as client:
            auth_state = authenticate_client(client, username=args.username, password=args.password)
            summary = apply_scene_template(
                client,
                args.camera_id,
                bundle,
                dry_run=args.dry_run,
                backup_dir=args.backup_dir,
                skip_backup=args.skip_backup,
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
