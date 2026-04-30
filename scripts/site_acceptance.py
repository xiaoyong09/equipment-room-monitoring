from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Dict, Iterable, Optional

import httpx

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


MANUAL_ITEMS = [
    {
        "id": "manual.camera_live",
        "status": "manual_pending",
        "summary": "Confirm live camera stream quality and AI results on real hardware.",
        "detail": "Use the real site camera and verify snapshot, analysis state, and alarm behavior.",
    },
    {
        "id": "manual.sensor_gateway",
        "status": "manual_pending",
        "summary": "Confirm real sensor or gateway ingestion works.",
        "detail": "Check last report time, threshold alarms, and device offline behavior.",
    },
    {
        "id": "manual.voice_audible",
        "status": "manual_pending",
        "summary": "Confirm the site speaker output is actually audible.",
        "detail": "The script can only verify that the API returned successfully.",
    },
    {
        "id": "manual.https_firewall",
        "status": "manual_pending",
        "summary": "Confirm HTTPS, reverse proxy, and firewall policy are correct.",
        "detail": "Check the certificate chain, port 443 exposure, and allowlist policy.",
    },
]

DEFAULT_ACCEPTANCE_TARGETS = {
    "fire_smoke_water": [
        "precision",
        "recall",
        "false_alarm_rate_per_8h",
        "first_alarm_latency_seconds",
    ],
    "indicator": [
        "state_classification_accuracy",
        "continuous_stability_runs",
    ],
    "meter": [
        "mean_absolute_error",
        "full_scale_error_percent",
    ],
    "switch": [
        "state_classification_accuracy",
        "confusion_matrix",
    ],
}


def _append_check(checks: list[dict], check_id: str, category: str, status: str, summary: str, detail: str = "") -> None:
    checks.append(
        {
            "id": check_id,
            "category": category,
            "status": status,
            "summary": summary,
            "detail": detail,
        }
    )


def _request(client, method: str, path: str, **kwargs):
    try:
        response = getattr(client, method.lower())(path, **kwargs)
        return response, None
    except Exception as exc:
        return None, str(exc)


def _resolve_runtime_root() -> Path:
    default_config_path = PROJECT_ROOT / "config" / "system.json"
    override = Path(os.environ.get("MONITOR_CONFIG_PATH", str(default_config_path))).resolve()
    if override.parent.name.lower() == "config":
        return override.parent.parent
    return override.parent


def _discover_latest_annotation_export_path(runtime_root: Path) -> str:
    export_root = runtime_root / "data" / "annotation-exports"
    if not export_root.exists():
        return ""
    candidates = [path for path in export_root.iterdir() if path.is_dir() and (path / "data.yaml").exists()]
    if not candidates:
        return ""
    latest = max(candidates, key=lambda path: path.stat().st_mtime)
    return str(latest)


def _collect_visual_recognition_evidence(client) -> tuple[dict, Optional[dict]]:
    config_response, config_error = _request(client, "get", "/api/config")
    if not config_response or config_response.status_code != 200:
        return (
            {
                "model_name": "",
                "model_path": "",
                "metrics_path": "",
                "dataset_export_path": "",
            },
            {
                "id": "visual.model_metadata",
                "category": "visual",
                "status": "fail",
                "summary": "Visual recognition metadata could not be loaded.",
                "detail": config_error or f"HTTP {config_response.status_code if config_response else 'n/a'}",
            },
        )

    config = config_response.json()
    runtime_root = _resolve_runtime_root()
    evidence = {
        "model_name": str(config.get("visual_model_name", "") or ""),
        "model_path": str(config.get("visual_model_path", "") or config.get("model_path", "") or ""),
        "metrics_path": str(config.get("visual_model_metrics_path", "") or ""),
        "dataset_export_path": _discover_latest_annotation_export_path(runtime_root),
    }

    if evidence["model_name"]:
        return (
            evidence,
            {
                "id": "visual.model_metadata",
                "category": "visual",
                "status": "pass",
                "summary": "Visual recognition metadata is available.",
                "detail": json.dumps(evidence, ensure_ascii=False),
            },
        )

    return (
        evidence,
        {
            "id": "visual.model_metadata",
            "category": "visual",
            "status": "skip",
            "summary": "Visual recognition model is not configured.",
            "detail": json.dumps(evidence, ensure_ascii=False),
        },
    )


def _summarize_report(report: dict) -> dict:
    counter = Counter(item["status"] for item in report["checks"])
    counter.update(item["status"] for item in report["manual_items"])
    summary = {
        "pass": counter.get("pass", 0),
        "fail": counter.get("fail", 0),
        "warn": counter.get("warn", 0),
        "manual_pending": counter.get("manual_pending", 0),
        "skip": counter.get("skip", 0),
    }
    report["summary"] = summary
    if summary["fail"] > 0:
        report["overall_status"] = "fail"
    elif summary["warn"] > 0:
        report["overall_status"] = "warn"
    elif summary["manual_pending"] > 0:
        report["overall_status"] = "manual_pending"
    else:
        report["overall_status"] = "pass"
    return report


def run_site_acceptance(
    client,
    base_url: str,
    username: str = "",
    password: str = "",
    run_voice_test: bool = False,
) -> dict:
    report = {
        "base_url": base_url.rstrip("/"),
        "checked_at": datetime.now(UTC).isoformat(),
        "auth_enabled": False,
        "checks": [],
        "manual_items": [dict(item) for item in MANUAL_ITEMS],
        "visual_recognition": {
            "model_name": "",
            "model_path": "",
            "metrics_path": "",
            "dataset_export_path": "",
        },
        "acceptance_targets": dict(DEFAULT_ACCEPTANCE_TARGETS),
    }

    root_response, root_error = _request(client, "get", "/")
    root_ok = bool(root_response) and root_response.status_code == 200 and (
        "<html" in getattr(root_response, "text", "").lower()
        or "html" in str(getattr(root_response, "headers", {}).get("content-type", "")).lower()
    )
    _append_check(
        report["checks"],
        "http.root",
        "http",
        "pass" if root_ok else "fail",
        "Root path served the frontend page." if root_ok else "Root path did not serve the frontend page.",
        root_error or f"HTTP {root_response.status_code}",
    )

    docs_response, docs_error = _request(client, "get", "/docs")
    _append_check(
        report["checks"],
        "http.docs",
        "http",
        "pass" if docs_response and docs_response.status_code == 200 else "fail",
        "Docs page is reachable." if docs_response and docs_response.status_code == 200 else "Docs page request failed.",
        docs_error or f"HTTP {docs_response.status_code}",
    )

    health_response, health_error = _request(client, "get", "/api/health")
    health_json = health_response.json() if health_response and health_response.status_code == 200 else {}
    _append_check(
        report["checks"],
        "http.health",
        "http",
        "pass" if health_response and health_response.status_code == 200 and health_json.get("status") == "healthy" else "fail",
        "Health endpoint returned healthy."
        if health_response and health_response.status_code == 200 and health_json.get("status") == "healthy"
        else "Health endpoint did not return healthy.",
        health_error or f"HTTP {health_response.status_code}",
    )

    ready_response, ready_error = _request(client, "get", "/api/health/ready")
    ready_json = ready_response.json() if ready_response and ready_response.status_code in (200, 503) else {}
    _append_check(
        report["checks"],
        "http.ready",
        "http",
        "pass" if ready_response and ready_response.status_code == 200 and ready_json.get("ready") else "fail",
        "Readiness endpoint passed." if ready_response and ready_response.status_code == 200 and ready_json.get("ready") else "Readiness endpoint did not pass.",
        ready_error or f"HTTP {ready_response.status_code}",
    )

    auth_me, auth_me_error = _request(client, "get", "/api/auth/me")
    auth_me_json = auth_me.json() if auth_me and auth_me.status_code == 200 else {}
    report["auth_enabled"] = bool(auth_me_json.get("auth_enabled")) if auth_me else False
    _append_check(
        report["checks"],
        "auth.me",
        "auth",
        "pass" if auth_me and auth_me.status_code == 200 else "fail",
        "Auth state endpoint is reachable." if auth_me and auth_me.status_code == 200 else "Auth state endpoint request failed.",
        auth_me_error or f"HTTP {auth_me.status_code}",
    )

    if report["auth_enabled"]:
        if not username or not password:
            _append_check(
                report["checks"],
                "auth.login",
                "auth",
                "fail",
                "Authentication is enabled but credentials were not provided.",
                "Provide both --username and --password.",
            )
            for endpoint_id, path in (
                ("api.cameras", "/api/cameras"),
                ("api.sensors", "/api/sensors"),
                ("api.alarms", "/api/alarms"),
            ):
                _append_check(
                    report["checks"],
                    endpoint_id,
                    "api",
                    "skip",
                    f"Skipped {path} because login was not executed.",
                    "",
                )
            return _summarize_report(report)

        login_response, login_error = _request(
            client,
            "post",
            "/api/auth/login",
            json={
                "username": username,
                "password": password,
            },
        )
        login_ok = bool(login_response) and login_response.status_code == 200 and login_response.json().get("authenticated") is True
        _append_check(
            report["checks"],
            "auth.login",
            "auth",
            "pass" if login_ok else "fail",
            "Login succeeded." if login_ok else "Login failed.",
            login_error or f"HTTP {login_response.status_code}",
        )
    else:
        _append_check(
            report["checks"],
            "auth.login",
            "auth",
            "skip",
            "Authentication is disabled, skipping login check.",
            "",
        )

    for endpoint_id, path, evaluator in (
        ("api.cameras", "/api/cameras", lambda body: isinstance(body, list)),
        ("api.sensors", "/api/sensors", lambda body: isinstance(body, list)),
        ("api.alarms", "/api/alarms", lambda body: isinstance(body, dict) and "items" in body),
    ):
        response, response_error = _request(client, "get", path)
        body: Any
        try:
            body = response.json() if response else None
        except Exception:
            body = None

        passed = bool(response) and response.status_code == 200 and evaluator(body)
        _append_check(
            report["checks"],
            endpoint_id,
            "api",
            "pass" if passed else "fail",
            f"{path} returned the expected response." if passed else f"{path} did not return the expected response.",
            response_error or f"HTTP {response.status_code}",
        )

    visual_evidence, visual_check = _collect_visual_recognition_evidence(client)
    report["visual_recognition"] = visual_evidence
    if visual_check:
        report["checks"].append(visual_check)

    if run_voice_test:
        voice_response, voice_error = _request(client, "post", "/api/voice/test")
        _append_check(
            report["checks"],
            "api.voice_test",
            "api",
            "pass" if voice_response and voice_response.status_code == 200 else "fail",
            "Voice test endpoint succeeded." if voice_response and voice_response.status_code == 200 else "Voice test endpoint failed.",
            voice_error or f"HTTP {voice_response.status_code}",
        )

    return _summarize_report(report)


def render_markdown_report(report: dict) -> str:
    acceptance_targets = report.get("acceptance_targets") or DEFAULT_ACCEPTANCE_TARGETS
    lines = [
        "# Site Acceptance Report",
        "",
        f"- Base URL: `{report.get('base_url', '')}`",
        f"- Checked At: `{report.get('checked_at', '')}`",
        f"- Overall Status: `{report.get('overall_status', '')}`",
        "",
        "## Summary",
        "",
        f"- pass: `{report.get('summary', {}).get('pass', 0)}`",
        f"- fail: `{report.get('summary', {}).get('fail', 0)}`",
        f"- warn: `{report.get('summary', {}).get('warn', 0)}`",
        f"- manual_pending: `{report.get('summary', {}).get('manual_pending', 0)}`",
        f"- skip: `{report.get('summary', {}).get('skip', 0)}`",
        "",
        "## Visual Recognition",
        "",
        f"- model_name: `{report.get('visual_recognition', {}).get('model_name', '')}`",
        f"- model_path: `{report.get('visual_recognition', {}).get('model_path', '')}`",
        f"- metrics_path: `{report.get('visual_recognition', {}).get('metrics_path', '')}`",
        f"- dataset_export_path: `{report.get('visual_recognition', {}).get('dataset_export_path', '')}`",
        "",
        "## Recognition Acceptance Targets",
        "",
        f"- fire_smoke_water: `{', '.join(acceptance_targets.get('fire_smoke_water', []))}`",
        f"- indicator: `{', '.join(acceptance_targets.get('indicator', []))}`",
        f"- meter: `{', '.join(acceptance_targets.get('meter', []))}`",
        f"- switch: `{', '.join(acceptance_targets.get('switch', []))}`",
        "",
        "## Automated Checks",
        "",
    ]

    for item in report.get("checks", []):
        lines.append(f"- `{item['id']}` [{item['status']}] {item['summary']}")
        if item.get("detail"):
            lines.append(f"  detail: {item['detail']}")

    lines.extend(["", "## Manual Follow-up", ""])
    for item in report.get("manual_items", []):
        lines.append(f"- `{item['id']}` [{item['status']}] {item['summary']}")
        if item.get("detail"):
            lines.append(f"  detail: {item['detail']}")

    return "\n".join(lines) + "\n"


def write_report(report: dict, output_dir: str | Path) -> dict:
    output_dir = Path(output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / "site-acceptance-report.json"
    markdown_path = output_dir / "site-acceptance-report.md"

    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    markdown_path.write_text(render_markdown_report(report), encoding="utf-8")

    return {
        "json_path": str(json_path),
        "markdown_path": str(markdown_path),
    }


def _build_client(base_url: str, timeout_seconds: float):
    return httpx.Client(base_url=base_url.rstrip("/"), timeout=timeout_seconds, follow_redirects=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run automated site acceptance checks and write a report.")
    parser.add_argument("--base-url", required=False, default="http://127.0.0.1:8000")
    parser.add_argument("--username", default="")
    parser.add_argument("--password", default="")
    parser.add_argument("--output-dir", default=str(PROJECT_ROOT / "logs" / "site-acceptance"))
    parser.add_argument("--timeout-seconds", type=float, default=10.0)
    parser.add_argument("--run-voice-test", action="store_true")
    parser.add_argument("--render-only", default="")
    args = parser.parse_args()

    if args.render_only:
        report_path = Path(args.render_only).resolve()
        report = json.loads(report_path.read_text(encoding="utf-8-sig"))
        markdown_path = report_path.with_suffix(".md")
        markdown_path.write_text(render_markdown_report(report), encoding="utf-8")
        print(json.dumps({"markdown_path": str(markdown_path)}, ensure_ascii=False, indent=2))
        return 0

    with _build_client(args.base_url, args.timeout_seconds) as client:
        report = run_site_acceptance(
            client=client,
            base_url=args.base_url,
            username=args.username,
            password=args.password,
            run_voice_test=args.run_voice_test,
        )

    output = write_report(report, args.output_dir)
    print(
        json.dumps(
            {
                "overall_status": report["overall_status"],
                "summary": report["summary"],
                **output,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if report["overall_status"] != "fail" else 1


if __name__ == "__main__":
    raise SystemExit(main())
