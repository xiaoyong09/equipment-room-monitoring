from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlparse


def default_routes() -> list[dict[str, str]]:
    return [
        {"name": "Dashboard", "path": "/"},
        {"name": "Cameras", "path": "/cameras"},
        {"name": "Sensors", "path": "/sensors"},
        {"name": "AudioSources", "path": "/audio-sources"},
        {"name": "Alarms", "path": "/alarms"},
        {"name": "Settings", "path": "/settings"},
        {"name": "SystemHealth", "path": "/health"},
        {"name": "Watchboard", "path": "/watchboard"},
    ]


def build_page_url(base_url: str, path: str) -> str:
    return f"{base_url.rstrip('/')}{path if path.startswith('/') else '/' + path}"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run a browser smoke check for the core authenticated pages.")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--username", default="admin")
    parser.add_argument("--password", default="")
    parser.add_argument("--password-env", default="", help="Read the smoke login password from this environment variable.")
    parser.add_argument("--headless", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--timeout-ms", type=int, default=15000)
    parser.add_argument("--settle-ms", type=int, default=800)
    parser.add_argument("--output-report", default="", help="Write JSON and Markdown smoke reports to this file or directory.")
    parser.add_argument("--seed-gateway", action="store_true", help="Create a minimal HTTP JSON gateway before checking the Sensors page.")
    return parser.parse_args(argv)


def prepare_auth_args(args: argparse.Namespace, environ: dict[str, str] | None = None) -> argparse.Namespace:
    args.login_attempted = False
    args.login_error = ""

    if args.password:
        args.password_source = "argument"
        return args

    env_name = str(getattr(args, "password_env", "") or "").strip()
    if env_name:
        env = os.environ if environ is None else environ
        args.password = str(env.get(env_name, "") or "")
        args.password_source = f"env:{env_name}" if args.password else f"missing-env:{env_name}"
        return args

    args.password_source = "none"
    return args


def _require_playwright():
    try:
        from playwright.sync_api import sync_playwright
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "Python Playwright is required for browser smoke checks. "
            "Install it on the test machine with: python -m pip install playwright && python -m playwright install chromium"
        ) from exc
    return sync_playwright


def _path_from_url(url: str) -> str:
    parsed = urlparse(url)
    return parsed.path or "/"


def _has_login_form(page) -> bool:
    try:
        return (
            page.get_by_label("用户名").count() > 0
            and page.get_by_label("密码").count() > 0
            and page.get_by_role("button", name="登录").count() > 0
        )
    except Exception:
        return False


def _login_if_needed(page, args: argparse.Namespace) -> bool:
    if not hasattr(args, "login_attempted"):
        args.login_attempted = False
    if not hasattr(args, "login_error"):
        args.login_error = ""

    page.wait_for_timeout(args.settle_ms)
    if not _path_from_url(page.url).startswith("/login") and not _has_login_form(page):
        return False

    if not args.password:
        return False

    args.login_attempted = True

    page.get_by_label("用户名").fill(args.username)
    page.get_by_label("密码").fill(args.password)
    page.get_by_role("button", name="登录").click()
    try:
        page.wait_for_url(lambda value: not _path_from_url(value).startswith("/login"), timeout=args.timeout_ms)
        args.login_error = ""
        return True
    except Exception as exc:
        args.login_error = str(exc)
        return False


def _record_request_failure(request, bucket: list[str]) -> None:
    failure = str(getattr(request, "failure", "") or "")
    if "ERR_ABORTED" in failure:
        return
    bucket.append(f"{request.method} {request.url} :: {failure}")


def _attach_route_event_recorders(
    page,
    page_console_errors: list[str],
    page_errors: list[str],
    request_failures: list[str],
) -> list[tuple[str, Any]]:
    def record_console_error(message) -> None:
        if getattr(message, "type", "") == "error":
            page_console_errors.append(str(getattr(message, "text", "")))

    def record_page_error(error) -> None:
        page_errors.append(str(error))

    def record_request_failure(request) -> None:
        _record_request_failure(request, request_failures)

    handlers = [
        ("console", record_console_error),
        ("pageerror", record_page_error),
        ("requestfailed", record_request_failure),
    ]
    for event_name, handler in handlers:
        page.on(event_name, handler)
    return handlers


def _detach_route_event_recorders(page, handlers: list[tuple[str, Any]]) -> None:
    remove_listener = getattr(page, "remove_listener", None) or getattr(page, "off", None)
    if not callable(remove_listener):
        return

    for event_name, handler in handlers:
        try:
            remove_listener(event_name, handler)
        except Exception:
            pass


def build_smoke_gateway_payload() -> dict[str, Any]:
    return {
        "name": "Browser Smoke HTTP Gateway",
        "device_type": "lora",
        "protocol_type": "http-json",
        "protocol_config": {"register_map": []},
        "ip": "127.0.0.1",
        "room": "SMOKE",
    }


def _response_json(response) -> Any:
    try:
        return response.json()
    except Exception:
        return None


def _response_ok(response) -> bool:
    if hasattr(response, "ok"):
        return bool(response.ok)
    status = int(getattr(response, "status", 0) or 0)
    return 200 <= status < 300


def _seed_gateway_for_smoke(page, args: argparse.Namespace) -> dict[str, Any]:
    request_context = getattr(getattr(page, "context", None), "request", None) or getattr(page, "request", None)
    if request_context is None:
        return {
            "name": "seed_gateway",
            "ok": False,
            "skipped": False,
            "detail": "No Playwright request context is available for gateway seed.",
        }

    payload = build_smoke_gateway_payload()
    gateway_url = build_page_url(args.base_url, "/api/gateways")

    try:
        list_response = request_context.get(gateway_url)
        if not _response_ok(list_response):
            return {
                "name": "seed_gateway",
                "ok": False,
                "skipped": False,
                "detail": f"Gateway list request failed with status {getattr(list_response, 'status', '')}.",
            }

        existing_payload = _response_json(list_response)
        if isinstance(existing_payload, list):
            existing_items = existing_payload
        elif isinstance(existing_payload, dict):
            existing_items = existing_payload.get("items", [])
        else:
            existing_items = []

        if any(str(item.get("name", "")) == payload["name"] for item in existing_items if isinstance(item, dict)):
            return {
                "name": "seed_gateway",
                "ok": True,
                "skipped": True,
                "detail": "Smoke gateway already exists.",
            }

        create_response = request_context.post(
            gateway_url,
            data=json.dumps(payload),
            headers={"Content-Type": "application/json"},
        )
        if not _response_ok(create_response):
            return {
                "name": "seed_gateway",
                "ok": False,
                "skipped": False,
                "detail": f"Gateway seed request failed with status {getattr(create_response, 'status', '')}.",
            }
    except Exception as exc:
        return {
            "name": "seed_gateway",
            "ok": False,
            "skipped": False,
            "detail": str(exc),
        }

    return {
        "name": "seed_gateway",
        "ok": True,
        "skipped": False,
        "detail": "Smoke gateway created.",
    }


def build_auth_summary(visited: list[dict[str, Any]], did_login: bool, args: argparse.Namespace) -> dict[str, Any]:
    login_redirect_count = sum(1 for item in visited if item.get("redirected_to_login"))
    password_supplied = bool(args.password)
    password_source = getattr(args, "password_source", "argument" if password_supplied else "none")
    login_attempted = bool(getattr(args, "login_attempted", did_login))
    login_error = str(getattr(args, "login_error", "") or "")
    blocked_by_login = login_redirect_count > 0 and not did_login

    if blocked_by_login and not password_supplied:
        detail = "Authentication is required, but no smoke password was supplied."
    elif blocked_by_login and login_attempted and login_error:
        detail = "Authentication login failed; checked pages still redirected to login."
    elif blocked_by_login:
        detail = "Authentication is required and checked pages still redirected to login."
    elif did_login:
        detail = "Login completed and all checked pages stayed past the login route."
    else:
        detail = "Authentication was not required."

    return {
        "did_login": did_login,
        "login_attempted": login_attempted,
        "login_error": login_error,
        "password_supplied": password_supplied,
        "password_source": password_source,
        "blocked_by_login": blocked_by_login,
        "login_redirect_count": login_redirect_count,
        "detail": detail,
    }


def _locator_count(locator) -> int:
    try:
        return locator.count()
    except Exception:
        return 0


def _check_sensor_gateway_ingest_sample(page, args: argparse.Namespace) -> dict[str, Any]:
    detail_buttons = page.get_by_role("button", name="详情")
    if _locator_count(detail_buttons) == 0:
        if getattr(args, "seed_gateway", False):
            return {
                "name": "sensor_gateway_ingest_sample",
                "ok": False,
                "skipped": False,
                "detail": "No gateway detail button found after gateway seed.",
            }
        return {
            "name": "sensor_gateway_ingest_sample",
            "ok": True,
            "skipped": True,
            "detail": "No gateway detail button found; skipped gateway ingest sample check.",
        }

    detail_buttons.first.click()
    page.wait_for_timeout(args.settle_ms)

    required_locators = [
        ("ingest sample title", page.get_by_text("入站模拟样例", exact=True)),
        ("PowerShell curl label", page.get_by_text("PowerShell curl.exe", exact=True)),
        ("copy curl button", page.get_by_role("button", name="复制 curl")),
        ("curl command", page.locator("pre").filter(has_text="curl.exe -X POST")),
    ]
    missing = [label for label, locator in required_locators if _locator_count(locator) == 0]

    return {
        "name": "sensor_gateway_ingest_sample",
        "ok": not missing,
        "skipped": False,
        "detail": "Gateway ingest sample is visible." if not missing else f"Missing: {', '.join(missing)}",
    }


def _check_audio_sources_page(page, args: argparse.Namespace) -> dict[str, Any]:
    add_button = page.get_by_role("button", name="新增声纹点位")
    if _locator_count(add_button) == 0:
        return {
            "name": "audio_sources_controls",
            "ok": False,
            "skipped": False,
            "detail": "Missing add audio source button.",
        }

    required_locators = [
        ("page title", page.get_by_text("声纹监测", exact=True)),
    ]
    missing = [label for label, locator in required_locators if _locator_count(locator) == 0]
    if missing:
        return {
            "name": "audio_sources_controls",
            "ok": False,
            "skipped": False,
            "detail": f"Missing: {', '.join(missing)}",
        }

    add_button.first.click()
    page.wait_for_timeout(args.settle_ms)

    dialog_locators = [
        ("stream url field", page.get_by_text("音频流地址", exact=True)),
        ("dialog linked camera field", page.get_by_text("联动摄像头", exact=True)),
    ]
    missing_dialog = [label for label, locator in dialog_locators if _locator_count(locator) == 0]
    if missing_dialog:
        return {
            "name": "audio_sources_controls",
            "ok": False,
            "skipped": False,
            "detail": f"Missing dialog fields: {', '.join(missing_dialog)}",
        }

    row_action_locators = [
        ("test stream button", page.get_by_role("button", name="音频流检测")),
        ("capture baseline button", page.get_by_role("button", name="采集正常声音")),
        ("start monitoring button", page.get_by_role("button", name="开始监测")),
    ]
    missing_row_actions = [label for label, locator in row_action_locators if _locator_count(locator) == 0]
    if missing_row_actions:
        return {
            "name": "audio_sources_controls",
            "ok": True,
            "skipped": True,
            "detail": f"No audio source row actions found; skipped row-action checks ({', '.join(missing_row_actions)}).",
        }

    return {
        "name": "audio_sources_controls",
        "ok": True,
        "skipped": False,
        "detail": "Audio sources page controls are visible.",
    }


def _run_route_extra_checks(page, route: dict[str, str], args: argparse.Namespace) -> list[dict[str, Any]]:
    if route["name"] == "Sensors":
        try:
            return [_check_sensor_gateway_ingest_sample(page, args)]
        except Exception as exc:
            return [
                {
                    "name": "sensor_gateway_ingest_sample",
                    "ok": False,
                    "skipped": False,
                    "detail": str(exc),
                }
            ]
    if route["name"] == "AudioSources":
        try:
            return [_check_audio_sources_page(page, args)]
        except Exception as exc:
            return [
                {
                    "name": "audio_sources_controls",
                    "ok": False,
                    "skipped": False,
                    "detail": str(exc),
                }
            ]
    return []


def run_browser_check(args: argparse.Namespace) -> dict[str, Any]:
    args = prepare_auth_args(args)
    sync_playwright = _require_playwright()
    visited: list[dict[str, Any]] = []
    setup_checks: list[dict[str, Any]] = []

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=args.headless)
        page = browser.new_page()

        page.goto(build_page_url(args.base_url, "/"), wait_until="load", timeout=args.timeout_ms)
        did_login = _login_if_needed(page, args)
        if args.seed_gateway and not _path_from_url(page.url).startswith("/login"):
            setup_checks.append(_seed_gateway_for_smoke(page, args))

        for route in default_routes():
            page_console_errors: list[str] = []
            page_errors: list[str] = []
            request_failures: list[str] = []
            event_handlers = _attach_route_event_recorders(page, page_console_errors, page_errors, request_failures)

            target_url = build_page_url(args.base_url, route["path"])
            visit_error = ""
            try:
                page.goto(target_url, wait_until="load", timeout=args.timeout_ms)
                page.wait_for_timeout(args.settle_ms)
            except Exception as exc:
                visit_error = str(exc)

            current_path = _path_from_url(page.url)
            redirected_to_login = current_path.startswith("/login")
            extra_checks = []
            if not visit_error and not redirected_to_login:
                extra_checks = _run_route_extra_checks(page, route, args)
            extra_checks_ok = all(item.get("ok") for item in extra_checks)
            route_console_errors = list(page_console_errors)
            route_page_errors = list(page_errors)
            route_request_failures = list(request_failures)
            visited.append(
                {
                    "name": route["name"],
                    "path": route["path"],
                    "url": target_url,
                    "current_url": page.url,
                    "visit_error": visit_error,
                    "redirected_to_login": redirected_to_login,
                    "console_errors": route_console_errors,
                    "page_errors": route_page_errors,
                    "request_failures": route_request_failures,
                    "extra_checks": extra_checks,
                    "ok": not visit_error
                    and not redirected_to_login
                    and not route_console_errors
                    and not route_page_errors
                    and not route_request_failures
                    and extra_checks_ok,
                }
            )
            _detach_route_event_recorders(page, event_handlers)

        browser.close()

    failed_pages = [item["name"] for item in visited if not item["ok"]]
    console_error_count = sum(len(item["console_errors"]) for item in visited)
    page_error_count = sum(len(item["page_errors"]) for item in visited)
    request_failure_count = sum(len(item["request_failures"]) for item in visited)
    setup_checks_ok = all(item.get("ok") for item in setup_checks)
    return {
        "ok": not failed_pages and setup_checks_ok,
        "did_login": did_login,
        "auth": build_auth_summary(visited, did_login, args),
        "setup_checks": setup_checks,
        "visited": visited,
        "failed_pages": failed_pages,
        "console_error_count": console_error_count,
        "page_error_count": page_error_count,
        "request_failure_count": request_failure_count,
    }


def render_markdown_report(summary: dict[str, Any]) -> str:
    auth = summary.get("auth") or {}
    lines = [
        "# 核心页面冒烟报告",
        "",
        f"- 状态: `{'通过' if summary.get('ok') else '失败'}`",
        f"- 登录执行: `{summary.get('did_login', False)}`",
        f"- 页面总数: `{len(summary.get('visited') or [])}`",
        f"- 控制台错误数: `{summary.get('console_error_count', 0)}`",
        f"- 页面异常数: `{summary.get('page_error_count', 0)}`",
        f"- 请求失败数: `{summary.get('request_failure_count', 0)}`",
        "",
        "## 页面结果",
        "",
    ]

    lines[4:4] = [
        f"- Auth blocked by login: `{auth.get('blocked_by_login', False)}`",
        f"- Auth login redirects: `{auth.get('login_redirect_count', 0)}`",
        f"- Auth login attempted: `{auth.get('login_attempted', False)}`",
        f"- Auth login error: {auth.get('login_error', '')}",
        f"- Auth password source: `{auth.get('password_source', 'none')}`",
        f"- Auth detail: {auth.get('detail', 'Authentication status was not recorded.')}",
    ]

    for check in summary.get("setup_checks") or []:
        status = "跳过" if check.get("skipped") else ("通过" if check.get("ok") else "失败")
        lines.append(f"- setup_check `{check.get('name', '')}`: `{status}` / {check.get('detail', '')}")
    if summary.get("setup_checks"):
        lines.append("")

    for item in summary.get("visited") or []:
        lines.append(
            f"- `{item['name']}` `{item['path']}` -> `{'通过' if item.get('ok') else '失败'}` / 当前地址 `{item.get('current_url', '')}`"
        )
        if item.get("visit_error"):
            lines.append(f"  visit_error: `{item['visit_error']}`")
        if item.get("redirected_to_login"):
            lines.append("  redirected_to_login: `true`")
        for error in item.get("console_errors") or []:
            lines.append(f"  console_error: `{error}`")
        for error in item.get("page_errors") or []:
            lines.append(f"  page_error: `{error}`")
        for error in item.get("request_failures") or []:
            lines.append(f"  request_failure: `{error}`")
        for check in item.get("extra_checks") or []:
            status = "跳过" if check.get("skipped") else ("通过" if check.get("ok") else "失败")
            lines.append(f"  extra_check `{check.get('name', '')}`: `{status}` / {check.get('detail', '')}")
    lines.append("")
    return "\n".join(lines)


def _resolve_report_paths(output_report: str | Path) -> tuple[Path, Path]:
    target = Path(output_report).resolve()
    if target.suffix.lower() == ".json":
        return target, target.with_suffix(".md")
    if target.suffix.lower() == ".md":
        return target.with_suffix(".json"), target
    return target / "browser-smoke-core-pages.json", target / "browser-smoke-core-pages.md"


def write_report(summary: dict[str, Any], output_report: str | Path) -> dict[str, str]:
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
        summary = run_browser_check(args)
        if args.output_report:
            summary["report_paths"] = write_report(summary, args.output_report)
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0 if summary["ok"] else 1
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
