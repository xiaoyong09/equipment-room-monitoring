from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

import httpx

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.apply_camera_scene_template import (
    DEFAULT_CONFIG_PATH,
    DEFAULT_INDICATORS_PATH,
    DEFAULT_METERS_PATH,
    DEFAULT_SWITCHES_PATH,
    apply_scene_template,
    authenticate_client,
    build_client,
    load_template_bundle,
)


def expected_hsv_labels() -> List[str]:
    return [
        "Needle HSV Low H",
        "Needle HSV Low S",
        "Needle HSV Low V",
        "Needle HSV High H",
        "Needle HSV High S",
        "Needle HSV High V",
    ]


def build_camera_detail_url(base_url: str, camera_id: str) -> str:
    return f"{base_url.rstrip('/')}/cameras/{camera_id}"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run a browser smoke check for a camera scene template.")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--username", default="admin")
    parser.add_argument("--password", default="")
    parser.add_argument("--camera-id", default="")
    parser.add_argument("--create-camera", action="store_true")
    parser.add_argument("--apply-template", action="store_true")
    parser.add_argument("--camera-name", default="CAM-A01-browser-smoke")
    parser.add_argument("--camera-ip", default="192.0.2.81")
    parser.add_argument("--config-path", default=str(DEFAULT_CONFIG_PATH))
    parser.add_argument("--indicators-path", default=str(DEFAULT_INDICATORS_PATH))
    parser.add_argument("--meters-path", default=str(DEFAULT_METERS_PATH))
    parser.add_argument("--switches-path", default=str(DEFAULT_SWITCHES_PATH))
    parser.add_argument("--headless", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--timeout-ms", type=int, default=15000)
    parser.add_argument("--output-report", default="", help="Write JSON and Markdown smoke reports to this file or directory.")
    return parser.parse_args(argv)


def _require_playwright():
    try:
        from playwright.sync_api import sync_playwright
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "Python Playwright is required for browser smoke checks. "
            "Install it on the test machine with: python -m pip install playwright && python -m playwright install chromium"
        ) from exc
    return sync_playwright


def create_smoke_camera(client: httpx.Client, name: str, ip: str) -> str:
    response = client.post(
        "/api/cameras",
        json={
            "name": name,
            "ip": ip,
            "room": "A01",
            "location": "browser-smoke",
            "config": {"scene_name": "browser-smoke-before-template"},
        },
    )
    response.raise_for_status()
    return str(response.json()["id"])


def prepare_camera(args: argparse.Namespace) -> Dict[str, Any]:
    with build_client(args.base_url) as client:
        auth_state = authenticate_client(client, username=args.username, password=args.password)
        camera_id = args.camera_id
        if args.create_camera:
            camera_id = create_smoke_camera(client, args.camera_name, args.camera_ip)
        if not camera_id:
            raise ValueError("--camera-id is required unless --create-camera is set.")
        applied = None
        if args.apply_template:
            bundle = load_template_bundle(
                config_path=args.config_path,
                indicators_path=args.indicators_path,
                meters_path=args.meters_path,
                switches_path=args.switches_path,
            )
            applied = apply_scene_template(client, camera_id, bundle, dry_run=False, skip_backup=True)
        return {
            "camera_id": camera_id,
            "auth_enabled": bool(auth_state.get("auth_enabled")),
            "template_applied": applied,
        }


def run_browser_check(args: argparse.Namespace, camera_id: str) -> Dict[str, Any]:
    sync_playwright = _require_playwright()
    detail_url = build_camera_detail_url(args.base_url, camera_id)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=args.headless)
        page = browser.new_page()
        console_errors: list[str] = []
        page.on("console", lambda message: console_errors.append(message.text) if message.type == "error" else None)
        page.goto(args.base_url.rstrip("/"), wait_until="load", timeout=args.timeout_ms)
        if page.url.rstrip("/").endswith("/login"):
            page.get_by_label("密码").fill(args.password)
            page.get_by_role("button", name="登录").click()
            page.wait_for_url(args.base_url.rstrip("/") + "/", timeout=args.timeout_ms)

        page.goto(detail_url, wait_until="load", timeout=args.timeout_ms)
        page.get_by_text("A相电流表", exact=True).click(timeout=args.timeout_ms)
        missing_labels = [label for label in expected_hsv_labels() if page.get_by_label(label).count() != 1]
        browser.close()

    return {
        "detail_url": detail_url,
        "missing_hsv_labels": missing_labels,
        "console_errors": console_errors,
    }


def render_markdown_report(summary: Dict[str, Any]) -> str:
    missing_labels = summary.get("missing_hsv_labels") or []
    console_errors = summary.get("console_errors") or []
    lines = [
        "# 浏览器冒烟报告",
        "",
        f"- 状态: `{'通过' if summary.get('ok') else '失败'}`",
        f"- 相机 ID: `{summary.get('camera_id', '')}`",
        f"- 相机详情页: `{summary.get('detail_url', '')}`",
        f"- 认证启用: `{summary.get('auth_enabled', False)}`",
        "",
        "## 检查项",
        "",
        f"- HSV 输入标签缺失数: `{len(missing_labels)}`",
        f"- 浏览器控制台错误数: `{len(console_errors)}`",
        "",
        "## 缺失 HSV 标签",
        "",
    ]
    if missing_labels:
        lines.extend(f"- `{label}`" for label in missing_labels)
    else:
        lines.append("- 无")

    lines.extend(["", "## 控制台错误", ""])
    if console_errors:
        lines.extend(f"- `{error}`" for error in console_errors)
    else:
        lines.append("- 无")
    lines.append("")
    return "\n".join(lines)


def _resolve_report_paths(output_report: str | Path) -> tuple[Path, Path]:
    target = Path(output_report).resolve()
    if target.suffix.lower() == ".json":
        return target, target.with_suffix(".md")
    if target.suffix.lower() == ".md":
        return target.with_suffix(".json"), target
    return target / "browser-smoke-report.json", target / "browser-smoke-report.md"


def write_report(summary: Dict[str, Any], output_report: str | Path) -> Dict[str, str]:
    json_path, markdown_path = _resolve_report_paths(output_report)
    json_path.parent.mkdir(parents=True, exist_ok=True)
    markdown_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    markdown_path.write_text(render_markdown_report(summary), encoding="utf-8")
    return {
        "json": str(json_path),
        "markdown": str(markdown_path),
    }


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        prepared = prepare_camera(args)
        browser_result = run_browser_check(args, prepared["camera_id"])
        summary = {
            "ok": not browser_result["missing_hsv_labels"] and not browser_result["console_errors"],
            **prepared,
            **browser_result,
        }
        if args.output_report:
            summary["report_paths"] = write_report(summary, args.output_report)
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0 if summary["ok"] else 1
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
