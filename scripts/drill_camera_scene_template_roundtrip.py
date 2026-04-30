from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Dict

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.apply_camera_scene_template import (
    DEFAULT_BACKUP_DIR,
    DEFAULT_CONFIG_PATH,
    DEFAULT_INDICATORS_PATH,
    DEFAULT_METERS_PATH,
    DEFAULT_SWITCHES_PATH,
    _request,
    _require_ok,
    authenticate_client,
    build_client,
    load_template_bundle,
    apply_scene_template,
)
from scripts.restore_camera_scene_template_backup import (
    load_camera_backup,
    restore_camera_from_backup,
)


DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "logs" / "camera-scene-roundtrip"


def _append_step(steps: list[dict], step_id: str, status: str, summary: str, detail: str = "") -> None:
    steps.append(
        {
            "id": step_id,
            "status": status,
            "summary": summary,
            "detail": detail,
        }
    )


def _camera_state(camera: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "config": dict(camera.get("config") or {}),
        "indicators": [dict(item) for item in (camera.get("indicators") or []) if isinstance(item, dict)],
        "meters": [dict(item) for item in (camera.get("meters") or []) if isinstance(item, dict)],
        "switches": [dict(item) for item in (camera.get("switches") or []) if isinstance(item, dict)],
    }


def _load_camera(client, camera_id: str) -> Dict[str, Any]:
    response = _require_ok(_request(client, "get", f"/api/cameras/{camera_id}"), "get", f"/api/cameras/{camera_id}")
    return response.json()


def _summarize_report(report: Dict[str, Any]) -> Dict[str, Any]:
    counter = Counter(item["status"] for item in report.get("steps", []))
    summary = {
        "pass": counter.get("pass", 0),
        "fail": counter.get("fail", 0),
    }
    report["summary"] = summary
    report["overall_status"] = "fail" if summary["fail"] > 0 else "pass"
    return report


def run_roundtrip_drill(
    client,
    base_url: str,
    camera_id: str,
    bundle: Dict[str, Any],
    backup_dir: str | Path = DEFAULT_BACKUP_DIR,
) -> Dict[str, Any]:
    camera = _load_camera(client, camera_id)
    report = {
        "base_url": base_url.rstrip("/"),
        "checked_at": datetime.now(UTC).isoformat(),
        "camera_id": camera_id,
        "camera_name": str(camera.get("name", "") or ""),
        "steps": [],
        "artifacts": {
            "backup_path": "",
        },
    }

    dry_apply = apply_scene_template(client, camera_id, bundle, dry_run=True, backup_dir=backup_dir)
    _append_step(
        report["steps"],
        "apply.dry_run",
        "pass",
        "Dry-run template apply completed.",
        json.dumps(dry_apply, ensure_ascii=False),
    )

    apply_result = apply_scene_template(client, camera_id, bundle, dry_run=False, backup_dir=backup_dir)
    backup_path = str(apply_result.get("backup", {}).get("path") or "")
    report["artifacts"]["backup_path"] = backup_path
    _append_step(
        report["steps"],
        "apply.commit",
        "pass",
        "Template apply completed and backup captured.",
        json.dumps(apply_result, ensure_ascii=False),
    )

    backup_payload = load_camera_backup(backup_path)

    dry_restore = restore_camera_from_backup(client, backup_payload, dry_run=True)
    _append_step(
        report["steps"],
        "restore.dry_run",
        "pass",
        "Dry-run restore completed.",
        json.dumps(dry_restore, ensure_ascii=False),
    )

    restore_result = restore_camera_from_backup(client, backup_payload, dry_run=False)
    _append_step(
        report["steps"],
        "restore.commit",
        "pass",
        "Restore from backup completed.",
        json.dumps(restore_result, ensure_ascii=False),
    )

    restored_camera = _load_camera(client, camera_id)
    expected_state = _camera_state(dict(backup_payload.get("camera") or {}))
    actual_state = _camera_state(restored_camera)
    if actual_state == expected_state:
        _append_step(
            report["steps"],
            "restore.verify",
            "pass",
            "Restored camera state matches backup.",
        )
    else:
        _append_step(
            report["steps"],
            "restore.verify",
            "fail",
            "Restored camera state does not match backup.",
            json.dumps(
                {
                    "expected": expected_state,
                    "actual": actual_state,
                },
                ensure_ascii=False,
            ),
        )

    return _summarize_report(report)


def render_markdown_report(report: Dict[str, Any]) -> str:
    lines = [
        "# Camera Scene Roundtrip Drill Report",
        "",
        f"- Base URL: `{report.get('base_url', '')}`",
        f"- Checked At: `{report.get('checked_at', '')}`",
        f"- Camera ID: `{report.get('camera_id', '')}`",
        f"- Camera Name: `{report.get('camera_name', '')}`",
        f"- Overall Status: `{report.get('overall_status', '')}`",
        "",
        "## Summary",
        "",
        f"- pass: `{report.get('summary', {}).get('pass', 0)}`",
        f"- fail: `{report.get('summary', {}).get('fail', 0)}`",
        "",
        "## Artifacts",
        "",
        f"- backup_path: `{report.get('artifacts', {}).get('backup_path', '')}`",
        "",
        "## Steps",
        "",
    ]
    for item in report.get("steps", []):
        lines.append(f"- `{item['id']}` [{item['status']}] {item['summary']}")
        if item.get("detail"):
            lines.append(f"  detail: {item['detail']}")
    lines.append("")
    return "\n".join(lines)


def write_report(report: Dict[str, Any], output_dir: str | Path) -> Dict[str, str]:
    target_dir = Path(output_dir).resolve()
    target_dir.mkdir(parents=True, exist_ok=True)
    json_path = target_dir / "camera-scene-roundtrip-report.json"
    markdown_path = target_dir / "camera-scene-roundtrip-report.md"
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    markdown_path.write_text(render_markdown_report(report), encoding="utf-8")
    return {
        "json_path": str(json_path),
        "markdown_path": str(markdown_path),
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run a full camera scene template apply/restore roundtrip drill.")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--username", default="admin")
    parser.add_argument("--password", default="")
    parser.add_argument("--camera-id", required=True)
    parser.add_argument("--config-path", default=str(DEFAULT_CONFIG_PATH))
    parser.add_argument("--indicators-path", default=str(DEFAULT_INDICATORS_PATH))
    parser.add_argument("--meters-path", default=str(DEFAULT_METERS_PATH))
    parser.add_argument("--switches-path", default=str(DEFAULT_SWITCHES_PATH))
    parser.add_argument("--backup-dir", default=str(DEFAULT_BACKUP_DIR))
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR))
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
        with build_client(args.base_url, timeout_seconds=args.timeout_seconds) as client:
            auth_state = authenticate_client(client, username=args.username, password=args.password)
            report = run_roundtrip_drill(
                client=client,
                base_url=args.base_url,
                camera_id=args.camera_id,
                bundle=bundle,
                backup_dir=args.backup_dir,
            )
        output = write_report(report, args.output_dir)
        print(
            json.dumps(
                {
                    "overall_status": report["overall_status"],
                    "summary": report["summary"],
                    "auth_enabled": bool(auth_state.get("auth_enabled")),
                    "authenticated_username": auth_state.get("username"),
                    **output,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0 if report["overall_status"] != "fail" else 1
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
