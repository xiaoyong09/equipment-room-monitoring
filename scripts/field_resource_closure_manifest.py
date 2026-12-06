"""Summarize field resource closure evidence for production delivery."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.models.config import SystemConfig  # noqa: E402


FIELD_ACCEPTANCE_REPORT_FILENAME = "field-enhanced-acceptance-report.json"
EXTERNAL_ROI_REPORT_FILENAME = "external-roi-service-replay-report.json"
POSTGRESQL_SMOKE_REPORT_FILENAME = "postgresql-runtime-smoke-report.json"
FIELD_CONFIGURATION_AUDIT_FILENAME = "field-configuration-audit.json"
REPORT_JSON_FILENAME = "field-resource-closure-manifest.json"
REPORT_MARKDOWN_FILENAME = "field-resource-closure-manifest.md"


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _load_json_dict(path: str | Path | None) -> dict:
    if not path:
        return {}
    candidate = Path(path)
    if not candidate.exists() or not candidate.is_file():
        return {}
    try:
        payload = json.loads(candidate.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _latest_named_report(root: Path, filename: str) -> Path | None:
    if not root.exists():
        return None
    candidates = [path for path in root.rglob(filename) if path.is_file()]
    if not candidates:
        return None
    return max(candidates, key=lambda path: (path.stat().st_mtime, str(path)))


def _display_path(project_root: Path, path: Path | None) -> str:
    if not path:
        return ""
    resolved = Path(path).resolve()
    try:
        return str(resolved.relative_to(project_root.resolve()))
    except ValueError:
        return str(resolved)


def _status_from_report(report: dict, *, ok_key: str = "ok") -> str:
    if not report:
        return "external_required"
    if report.get(ok_key) is True:
        return "pass"
    return "fail"


def _item(
    item_id: str,
    label: str,
    status: str,
    evidence_path: str = "",
    detail: str = "",
    next_command: str = "",
    alternative_command: str = "",
    payload: dict | None = None,
) -> dict:
    return {
        "id": item_id,
        "label": label,
        "status": status,
        "evidence_path": evidence_path,
        "detail": detail,
        "next_command": next_command,
        "alternative_command": alternative_command,
        "payload": payload or {},
    }


def _load_config(config_path: str | Path) -> SystemConfig:
    path = Path(config_path)
    return SystemConfig.load(str(path)) if path.exists() else SystemConfig()


def _postgresql_item(project_root: Path, config: SystemConfig) -> dict:
    report_path = _latest_named_report(project_root / "logs", POSTGRESQL_SMOKE_REPORT_FILENAME)
    report = _load_json_dict(report_path)
    configured_url = str(
        os.environ.get("MONITOR_POSTGRESQL_DATABASE_URL")
        or (getattr(config, "database_url", "") if str(getattr(config, "database_backend", "")).lower() == "postgresql" else "")
        or ""
    ).strip()
    status = _status_from_report(report)
    if report and report.get("skipped"):
        status = "external_required"
    detail = ""
    if not report:
        detail = "PostgreSQL smoke evidence is missing."
    elif status == "fail":
        detail = str(report.get("error") or "PostgreSQL smoke report did not pass.")
    elif not configured_url:
        detail = "Evidence exists, but current environment does not expose a PostgreSQL URL."
    return _item(
        "postgresql_runtime_smoke",
        "PostgreSQL runtime CRUD smoke",
        status,
        _display_path(project_root, report_path),
        detail,
        "python .\\scripts\\smoke_postgresql_runtime.py --database-url $env:MONITOR_POSTGRESQL_DATABASE_URL --output-dir logs\\postgresql-runtime-smoke",
        "python .\\scripts\\run_postgresql_smoke_docker.py --image postgres:18 --output-dir logs\\postgresql-runtime-smoke; or python .\\scripts\\run_postgresql_smoke_docker.py --image-tar <postgres-image.tar> --output-dir logs\\postgresql-runtime-smoke",
        payload={"configured": bool(configured_url), "report_exists": bool(report_path)},
    )


def _gateway_item(project_root: Path) -> dict:
    field_report_path = _latest_named_report(project_root / "logs", FIELD_ACCEPTANCE_REPORT_FILENAME)
    field_report = _load_json_dict(field_report_path)
    steps = list(field_report.get("steps") or []) if isinstance(field_report.get("steps"), list) else []
    step = next((item for item in steps if item.get("id") == "gateway_protocol_validation"), {})
    plugin_dir = str(os.environ.get("MONITOR_GATEWAY_PROTOCOL_PLUGIN_DIR") or "").strip()
    status = str(step.get("status") or "")
    if not status:
        status = "external_required"
    detail = str(step.get("detail") or "")
    if not detail and not step:
        detail = "Gateway protocol validation evidence is missing."
    return _item(
        "gateway_protocol_validation",
        "Gateway protocol plugin validation",
        status,
        _display_path(project_root, field_report_path),
        detail,
        "python .\\scripts\\validate_gateway_protocol_package.py --plugin-dir $env:MONITOR_GATEWAY_PROTOCOL_PLUGIN_DIR",
        payload={"configured": bool(plugin_dir), "report_exists": bool(field_report_path)},
    )


def _external_roi_item(project_root: Path) -> dict:
    report_path = _latest_named_report(project_root / "logs", EXTERNAL_ROI_REPORT_FILENAME)
    report = _load_json_dict(report_path)
    summary = report.get("summary") if isinstance(report.get("summary"), dict) else {}
    gate = summary.get("local_compare_quality_gate") if isinstance(summary.get("local_compare_quality_gate"), dict) else {}
    status = _status_from_report(report)
    detail = ""
    if not report:
        detail = "External ROI service comparison evidence is missing."
    elif not report.get("ok"):
        detail = "External ROI service replay did not pass."
    elif gate and not gate.get("ready"):
        status = "fail"
        detail = "Local/external ROI comparison quality gate did not pass."
    elif not gate:
        status = "warn"
        detail = "External ROI report exists, but local comparison quality gate is missing."
    return _item(
        "external_roi_replay",
        "External ROI service replay comparison",
        status,
        _display_path(project_root, report_path),
        detail,
        "python .\\scripts\\replay_external_roi_service_samples.py --include-local --service-url $env:ROI_RECOGNITION_SERVICE_URL --output-dir logs\\external-roi-service-replay",
        payload={"report_exists": bool(report_path), "quality_gate_ready": bool(gate.get("ready")) if gate else False},
    )


def _field_acceptance_item(project_root: Path) -> dict:
    report_path = _latest_named_report(project_root / "logs", FIELD_ACCEPTANCE_REPORT_FILENAME)
    report = _load_json_dict(report_path)
    if not report:
        status = "external_required"
        detail = "Field enhanced acceptance report is missing."
    elif not report.get("field_ready"):
        status = "fail"
        detail = "Field enhanced acceptance contains failed steps."
    elif report.get("external_required"):
        status = "external_required"
        detail = "Field enhanced acceptance still requires external resources."
    else:
        status = "pass"
        detail = ""
    return _item(
        "field_enhanced_acceptance",
        "Field enhanced acceptance drill",
        status,
        _display_path(project_root, report_path),
        detail,
        "python .\\scripts\\field_enhanced_acceptance.py --postgresql-url $env:MONITOR_POSTGRESQL_DATABASE_URL --gateway-plugin-dir $env:MONITOR_GATEWAY_PROTOCOL_PLUGIN_DIR --external-roi-service-url $env:ROI_RECOGNITION_SERVICE_URL",
        payload={"report_exists": bool(report_path), "ready": bool(report.get("ready")) if report else False},
    )


def _field_configuration_item(project_root: Path) -> dict:
    report_path = _latest_named_report(project_root / "logs", FIELD_CONFIGURATION_AUDIT_FILENAME)
    report = _load_json_dict(report_path)
    if not report:
        status = "external_required"
        detail = "Site calibration/configuration audit evidence is missing."
    elif report.get("ready"):
        status = "pass"
        detail = ""
    else:
        status = "external_required"
        summary = report.get("summary") if isinstance(report.get("summary"), dict) else {}
        detail = f"{int(summary.get('external_required') or 0)} site-specific configuration items remain incomplete."
    return _item(
        "field_configuration_audit",
        "Site calibration and configuration audit",
        status,
        _display_path(project_root, report_path),
        detail,
        "python .\\scripts\\field_configuration_audit.py --config .\\config\\system.json --output-dir logs\\field-configuration-audit",
        payload={"report_exists": bool(report_path), "ready": bool(report.get("ready")) if report else False},
    )


def collect_field_resource_closure(*, project_root: str | Path, config_path: str | Path) -> dict:
    root = Path(project_root).resolve()
    config = _load_config(config_path)
    items = [
        _postgresql_item(root, config),
        _gateway_item(root),
        _external_roi_item(root),
        _field_configuration_item(root),
        _field_acceptance_item(root),
    ]
    counts = {"pass": 0, "warn": 0, "fail": 0, "external_required": 0}
    for item in items:
        status = str(item.get("status") or "")
        counts[status] = counts.get(status, 0) + 1
    return {
        "schema_version": "field-resource-closure.v1",
        "checked_at": _utc_now(),
        "ready": counts.get("fail", 0) == 0 and counts.get("external_required", 0) == 0,
        "summary": counts,
        "items": items,
        "project_root": str(root),
        "config_path": str(Path(config_path).resolve()),
    }


def render_markdown_report(payload: dict) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), dict) else {}
    lines = [
        "# Field Resource Closure Manifest",
        "",
        f"- Ready: `{payload.get('ready')}`",
        f"- Checked at: `{payload.get('checked_at', '')}`",
        f"- Summary: pass `{summary.get('pass', 0)}`, warn `{summary.get('warn', 0)}`, fail `{summary.get('fail', 0)}`, external_required `{summary.get('external_required', 0)}`",
        "",
        "## Items",
        "",
    ]
    for item in list(payload.get("items") or []):
        lines.append(f"- `{item.get('status', '')}` {item.get('label', '')}: `{item.get('evidence_path') or '-'}`")
        if item.get("detail"):
            lines.append(f"  - Detail: {item.get('detail')}")
        if item.get("next_command"):
            lines.append(f"  - Next: `{item.get('next_command')}`")
        if item.get("alternative_command"):
            lines.append(f"  - Alternative: `{item.get('alternative_command')}`")
    lines.append("")
    return "\n".join(lines)


def write_report(payload: dict, output_dir: str | Path) -> dict:
    target = Path(output_dir).resolve()
    target.mkdir(parents=True, exist_ok=True)
    json_path = target / REPORT_JSON_FILENAME
    markdown_path = target / REPORT_MARKDOWN_FILENAME
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    markdown_path.write_text(render_markdown_report(payload), encoding="utf-8")
    return {"json_report_path": str(json_path), "markdown_report_path": str(markdown_path)}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Summarize field resource closure evidence.")
    parser.add_argument("--project-root", default=str(PROJECT_ROOT))
    parser.add_argument("--config", default=str(PROJECT_ROOT / "config" / "system.json"))
    parser.add_argument("--output-dir", default=str(PROJECT_ROOT / "logs" / "field-resource-closure"))
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    payload = collect_field_resource_closure(project_root=args.project_root, config_path=args.config)
    artifacts = write_report(payload, args.output_dir)
    print(json.dumps({"ready": payload["ready"], "summary": payload["summary"], "artifacts": artifacts}, ensure_ascii=False, indent=2))
    return 0 if payload["ready"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
