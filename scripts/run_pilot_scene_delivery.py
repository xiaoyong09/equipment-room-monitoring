from __future__ import annotations

import argparse
from datetime import UTC, datetime
import json
import sys
from pathlib import Path
from typing import Any, Dict

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts import browser_smoke_camera_scene_template as browser_smoke
from scripts.apply_camera_scene_template import (
    DEFAULT_CONFIG_PATH,
    DEFAULT_INDICATORS_PATH,
    DEFAULT_METERS_PATH,
    DEFAULT_SWITCHES_PATH,
    _request,
    apply_scene_template,
    authenticate_client,
    build_client,
    build_validation_summary,
    load_template_bundle,
)


DEFAULT_ARCHIVE_ROOT = PROJECT_ROOT / "logs" / "pilot-scene-delivery"


def _utc_stamp() -> str:
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")


def _safe_name(value: str) -> str:
    text = "".join(char if char.isalnum() or char in ("-", "_") else "-" for char in value.strip())
    return text.strip("-") or "camera"


def build_archive_dir(root: str | Path, camera_id: str) -> Path:
    return Path(root).resolve() / f"{_utc_stamp()}-{_safe_name(camera_id)}"


def _write_json(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def get_roi_preview_status(client, camera_id: str) -> Dict[str, Any]:
    path = f"/api/cameras/{camera_id}/roi-preview"
    response = _request(client, "get", path)
    result: Dict[str, Any] = {
        "ok": response.status_code < 400,
        "camera_id": camera_id,
        "path": path,
        "status_code": response.status_code,
    }
    try:
        payload = response.json()
    except Exception:
        payload = {"text": response.text}
    result["response"] = payload
    preview = payload.get("preview") if isinstance(payload, dict) else None
    result["preview_active"] = bool(preview)
    return result


def render_delivery_markdown(summary: Dict[str, Any]) -> str:
    steps = summary.get("steps") or {}
    lines = [
        "# 试点模板交付归档",
        "",
        f"- 状态: `{'通过' if summary.get('ok') else '失败'}`",
        f"- 相机 ID: `{summary.get('camera_id', '')}`",
        f"- Base URL: `{summary.get('base_url', '')}`",
        f"- 归档目录: `{summary.get('archive_dir', '')}`",
        f"- 模板版本: `{summary.get('template_version', '')}`",
        f"- 模板校验摘要: `{summary.get('template_validation_summary', '')}`",
        "",
        "## 步骤",
        "",
    ]
    for step_id, title in (
        ("template_validation", "模板 validate-only"),
        ("dry_run", "模板 dry-run"),
        ("apply", "正式下发"),
        ("roi_preview", "ROI 预览状态"),
        ("browser_smoke", "浏览器冒烟"),
    ):
        step = steps.get(step_id) or {}
        lines.append(f"- {title}: `{'通过' if step.get('ok') else '失败'}`")
        if step.get("error"):
            lines.append(f"  错误: `{step['error']}`")

    lines.extend(["", "## 关键文件", ""])
    for label, path in (summary.get("artifact_paths") or {}).items():
        lines.append(f"- {label}: `{path}`")
    lines.append("")
    return "\n".join(lines)


def _copy_step_to_archive(archive_dir: Path, filename: str, payload: Dict[str, Any]) -> str:
    path = archive_dir / filename
    _write_json(path, payload)
    return str(path)


def write_delivery_archive(summary: Dict[str, Any], archive_dir: str | Path) -> Dict[str, str]:
    target_dir = Path(archive_dir).resolve()
    target_dir.mkdir(parents=True, exist_ok=True)
    steps = summary.get("steps") or {}
    artifact_paths: Dict[str, str] = {}
    step_files = {
        "template_validation": "template-validation.json",
        "dry_run": "template-dry-run.json",
        "apply": "template-apply.json",
        "roi_preview": "roi-preview-status.json",
        "browser_smoke": "browser-smoke-result.json",
    }
    for step_id, filename in step_files.items():
        if step_id in steps:
            artifact_paths[step_id] = _copy_step_to_archive(target_dir, filename, steps[step_id])

    summary["archive_dir"] = str(target_dir)
    summary["artifact_paths"] = {**artifact_paths, **dict(summary.get("artifact_paths") or {})}
    summary_json = target_dir / "pilot-scene-delivery-summary.json"
    summary_markdown = target_dir / "pilot-scene-delivery-summary.md"
    _write_json(summary_json, summary)
    summary_markdown.write_text(render_delivery_markdown(summary), encoding="utf-8")
    return {
        "summary_json": str(summary_json),
        "summary_markdown": str(summary_markdown),
        **artifact_paths,
    }


def _step_error(exc: Exception) -> Dict[str, Any]:
    return {
        "ok": False,
        "error": str(exc),
    }


def run_delivery(args: argparse.Namespace) -> Dict[str, Any]:
    bundle = load_template_bundle(
        config_path=args.config_path,
        indicators_path=args.indicators_path,
        meters_path=args.meters_path,
        switches_path=args.switches_path,
    )
    archive_dir = build_archive_dir(args.archive_dir, args.camera_id)
    summary: Dict[str, Any] = {
        "ok": False,
        "base_url": args.base_url.rstrip("/"),
        "checked_at": datetime.now(UTC).isoformat(),
        "camera_id": args.camera_id,
        "archive_dir": str(archive_dir),
        "steps": {},
        "artifact_paths": {},
    }

    validation = build_validation_summary(bundle)
    summary["steps"]["template_validation"] = validation
    summary["template_version"] = validation.get("template_version", "")
    summary["template_hash"] = validation.get("template_hash", "")
    summary["template_validation_summary"] = (
        f"ok={validation.get('ok')}, counts={validation.get('counts')}, issues={len(validation.get('issues') or [])}"
    )
    if not validation["ok"]:
        write_delivery_archive(summary, archive_dir)
        return summary

    with build_client(args.base_url, timeout_seconds=args.timeout_seconds) as client:
        auth_state = authenticate_client(client, username=args.username, password=args.password)
        summary["auth_enabled"] = bool(auth_state.get("auth_enabled"))
        summary["authenticated_username"] = auth_state.get("username")

        try:
            summary["steps"]["dry_run"] = apply_scene_template(
                client,
                args.camera_id,
                bundle,
                dry_run=True,
                backup_dir=archive_dir / "backups",
            )
        except Exception as exc:
            summary["steps"]["dry_run"] = _step_error(exc)
            write_delivery_archive(summary, archive_dir)
            return summary

        try:
            summary["steps"]["apply"] = apply_scene_template(
                client,
                args.camera_id,
                bundle,
                dry_run=False,
                backup_dir=archive_dir / "backups",
            )
        except Exception as exc:
            summary["steps"]["apply"] = _step_error(exc)
            write_delivery_archive(summary, archive_dir)
            return summary

        try:
            summary["steps"]["roi_preview"] = get_roi_preview_status(client, args.camera_id)
        except Exception as exc:
            summary["steps"]["roi_preview"] = _step_error(exc)

    if args.skip_browser_smoke:
        summary["steps"]["browser_smoke"] = {
            "ok": True,
            "skipped": True,
            "reason": "skip_browser_smoke",
        }
    else:
        try:
            browser_result = browser_smoke.run_browser_check(args, args.camera_id)
            browser_summary = {
                "ok": not browser_result["missing_hsv_labels"] and not browser_result["console_errors"],
                "camera_id": args.camera_id,
                **browser_result,
            }
            report_paths = browser_smoke.write_report(browser_summary, archive_dir)
            browser_summary["report_paths"] = report_paths
            summary["artifact_paths"]["browser_smoke_json"] = report_paths["json"]
            summary["artifact_paths"]["browser_smoke_markdown"] = report_paths["markdown"]
            summary["steps"]["browser_smoke"] = browser_summary
        except Exception as exc:
            summary["steps"]["browser_smoke"] = _step_error(exc)

    summary["ok"] = all(bool(step.get("ok")) for step in (summary.get("steps") or {}).values())
    write_delivery_archive(summary, archive_dir)
    return summary


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the full pilot camera scene template delivery flow.")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--username", default="admin")
    parser.add_argument("--password", default="")
    parser.add_argument("--camera-id", required=True)
    parser.add_argument("--config-path", default=str(DEFAULT_CONFIG_PATH))
    parser.add_argument("--indicators-path", default=str(DEFAULT_INDICATORS_PATH))
    parser.add_argument("--meters-path", default=str(DEFAULT_METERS_PATH))
    parser.add_argument("--switches-path", default=str(DEFAULT_SWITCHES_PATH))
    parser.add_argument("--archive-dir", default=str(DEFAULT_ARCHIVE_ROOT))
    parser.add_argument("--skip-browser-smoke", action="store_true")
    parser.add_argument("--headless", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--timeout-ms", type=int, default=15000)
    parser.add_argument("--timeout-seconds", type=float, default=20.0)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        summary = run_delivery(args)
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0 if summary["ok"] else 1
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
