"""Browser-level verification for the System Health field-closure panel."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import Route, sync_playwright


PROJECT_ROOT = Path(__file__).resolve().parents[1]


FIELD_CLOSURE_PACK = {
    "summary": {
        "ready": False,
        "configuration_gap_actions": 1,
        "sensor_calibration_actions": 1,
        "operations_actions": 1,
        "total_open_actions": 3,
    },
    "actions": [
        {
            "action_id": "field-camera-a",
            "area": "camera",
            "label": "消防泵房火烟摄像机",
            "objective": "完成火烟 ROI 最小目标尺寸和遮挡样本验证。",
            "required_evidence": ["normal_scene_replay", "fire_smoke_field_manifest"],
            "acceptance": "独立现场测试集事件级召回率不低于 95%。",
        },
        {
            "action_id": "field-sensor-a",
            "area": "sensor",
            "asset_id": "temperature-a",
            "objective": "补齐传感器校准版本和寄存器映射报告。",
            "required_evidence": ["calibration_certificate_or_record", "gateway_register_report"],
            "acceptance": "校准计划完整，原始值到校准值可追溯。",
        },
        {
            "action_id": "field-operations-a",
            "area": "operations",
            "asset_id": "site-a",
            "objective": "完成七天现场稳定运行记录和物业签字。",
            "required_evidence": ["7 daily observations", "property signature reference"],
            "acceptance": "七天观察和签字记录全部通过。",
        },
    ],
}


def _json(route: Route, payload: dict) -> None:
    route.fulfill(status=200, content_type="application/json", body=json.dumps(payload, ensure_ascii=False))


def _route_api(route: Route) -> None:
    path = urlparse(route.request.url).path
    if not path.startswith("/api/"):
        route.continue_()
        return
    if path.endswith("/api/auth/me"):
        _json(route, {"auth_enabled": True, "authenticated": True, "username": "qa", "role": "admin"})
    elif path.endswith("/api/health/ready"):
        _json(route, {"checks": {"model_exists": True, "frontend_built": True, "frontend_build_current": True, "websocket_runtime_supported": True, "auth_enabled": True, "disk_free_gb": 10, "disk_free_warning_gb": 5, "backup_path_writable": True, "runtime_backup_available": True, "runtime_backup_manifest_ok": True, "runtime_backup_ready": True}, "issues": [], "checked_at": "2026-07-25T00:00:00Z"})
    elif path.endswith("/api/system/production-release/readiness"):
        _json(route, {"summary": {"active_model": "fire-smoke-hf-v1", "active_stage": "production"}, "checks": {"preflight_ready": True}, "issues": [], "warnings": [], "checked_at": "2026-07-25T00:00:00Z"})
    elif path.endswith("/api/system/field-closure-pack/latest") or path.endswith("/api/system/field-closure-pack"):
        _json(route, FIELD_CLOSURE_PACK)
    elif path.endswith("/api/system/ops-health/summary"):
        _json(route, {"summary": {"pass": 1, "fail": 0, "missing": 0}, "components": [], "blocking": [], "ready": True, "checked_at": "2026-07-25T00:00:00Z"})
    elif path.endswith("/api/operations/overview"):
        _json(route, {"cameras": [], "sensors": [], "gateways": [], "offline_risks": {}})
    elif path.endswith("/api/system/tasks/summary"):
        _json(route, {"total": 0, "active": 0, "counts": {}, "queue_depth": 0, "lease_expired": 0})
    elif path.endswith("/api/system/tasks/storage-health"):
        _json(route, {"ready": True, "legacy_total": 0, "generic_total": 0, "difference_count": 0, "can_repair": False})
    elif path.endswith("/api/system/tasks/workers"):
        _json(route, {"items": [], "counts": {"online": 0, "stale": 0, "offline": 0}})
    elif path.endswith("/api/system/tasks"):
        _json(route, {"items": []})
    elif path.endswith("/api/system/audit-events"):
        _json(route, {"items": [], "total": 0})
    else:
        _json(route, {})


def verify(base_url: str, screenshot_path: Path) -> None:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 1200})
        browser_messages: list[str] = []
        page.on("console", lambda message: browser_messages.append(f"console {message.type}: {message.text}"))
        page.on("pageerror", lambda error: browser_messages.append(f"pageerror: {error}"))
        page.route("**", _route_api)
        page.goto(f"{base_url.rstrip('/')}/health")
        page.wait_for_load_state("networkidle")
        panel = page.get_by_text("现场闭环", exact=True)
        try:
            panel.wait_for()
        except Exception as exc:
            screenshot_path.parent.mkdir(parents=True, exist_ok=True)
            debug_screenshot = screenshot_path.with_name(f"{screenshot_path.stem}-debug.png")
            page.screenshot(path=str(debug_screenshot), full_page=True)
            diagnostics = "\n".join(browser_messages[-12:])
            raise AssertionError(
                f"Field-closure panel did not render. URL: {page.url}; page body: {page.locator('body').inner_text()[:1200]}; "
                f"browser messages: {diagnostics}"
            ) from exc
        page.get_by_text("待补现场证据", exact=True).wait_for()
        try:
            page.get_by_text("消防泵房火烟摄像机").wait_for()
        except Exception as exc:
            screenshot_path.parent.mkdir(parents=True, exist_ok=True)
            debug_screenshot = screenshot_path.with_name(f"{screenshot_path.stem}-actions-debug.png")
            page.screenshot(path=str(debug_screenshot), full_page=True)
            diagnostics = "\n".join(browser_messages[-12:])
            raise AssertionError(
                f"Field-closure actions did not render. Page body: {page.locator('body').inner_text()[:1800]}; "
                f"browser messages: {diagnostics}"
            ) from exc
        page.get_by_text("normal_scene_replay、fire_smoke_field_manifest").wait_for()
        page.get_by_role("button", name="生成闭环包").click()
        page.get_by_text("待办总数 3", exact=True).wait_for()
        screenshot_path.parent.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(screenshot_path), full_page=True)
        browser.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify the field-closure panel with Playwright and mocked local APIs.")
    parser.add_argument("--base-url", default="http://127.0.0.1:5173")
    parser.add_argument("--screenshot", default=str(PROJECT_ROOT / "logs" / "ui-validation" / "field-closure-panel.png"))
    args = parser.parse_args()
    verify(args.base_url, Path(args.screenshot))
    print(Path(args.screenshot).resolve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
