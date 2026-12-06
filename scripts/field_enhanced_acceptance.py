"""Run field-only enhanced acceptance checks and archive evidence.

This drill intentionally separates local product readiness from checks that
require real field resources such as PostgreSQL, gateway credentials, or an
external ROI recognition service.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.models.config import SystemConfig  # noqa: E402
from backend.core.gateway_adapter import validate_gateway_protocol_plugin_package  # noqa: E402
from scripts.replay_external_roi_service_samples import (  # noqa: E402
    DEFAULT_MANIFEST_PATH,
    run_replay as run_external_roi_replay,
    write_report as write_external_roi_report,
)
from scripts.smoke_postgresql_runtime import run_smoke as run_postgresql_smoke  # noqa: E402
from scripts.smoke_postgresql_runtime import write_report as write_postgresql_smoke_report  # noqa: E402
from scripts.verify_production_release import (  # noqa: E402
    collect_production_release_readiness,
    write_evidence_pack,
)


FIELD_ACCEPTANCE_REPORT_FILENAME = "field-enhanced-acceptance-report.json"
FIELD_ACCEPTANCE_MARKDOWN_FILENAME = "field-enhanced-acceptance-report.md"
POSTGRESQL_SMOKE_REPORT_FILENAME = "postgresql-runtime-smoke-report.json"
EXTERNAL_ROI_REPORT_FILENAME = "external-roi-service-replay-report.json"


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _load_config(config_path: str | Path) -> SystemConfig:
    path = Path(config_path)
    return SystemConfig.load(str(path)) if path.exists() else SystemConfig()


def _step(step_id: str, label: str, status: str, detail: str = "", artifacts: dict | None = None, payload: dict | None = None) -> dict:
    return {
        "id": step_id,
        "label": label,
        "status": status,
        "detail": detail,
        "artifacts": artifacts or {},
        "payload": payload or {},
        "checked_at": _utc_now(),
    }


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


def _status_counts(steps: list[dict]) -> dict:
    counts = {"pass": 0, "warn": 0, "fail": 0, "external_required": 0}
    for step in steps:
        status = str(step.get("status") or "")
        counts[status] = counts.get(status, 0) + 1
    return counts


def _run_postgresql_step(database_url: str, output_dir: Path, *, reuse_report: bool = False) -> dict:
    if reuse_report:
        report_path = _latest_named_report(PROJECT_ROOT / "logs", POSTGRESQL_SMOKE_REPORT_FILENAME)
        report = _load_json_dict(report_path)
        if report.get("ok") is True:
            return _step(
                "postgresql_runtime_smoke",
                "PostgreSQL runtime CRUD smoke",
                "pass",
                "Reused existing PostgreSQL runtime smoke evidence.",
                artifacts={"json_report_path": str(report_path)},
                payload={"ok": True, "checked": report.get("checked") or []},
            )
    if not database_url:
        return _step(
            "postgresql_runtime_smoke",
            "PostgreSQL runtime CRUD smoke",
            "external_required",
            "PostgreSQL URL is not configured. Provide --postgresql-url or MONITOR_POSTGRESQL_DATABASE_URL.",
        )
    try:
        payload = run_postgresql_smoke(database_url)
        artifacts = write_postgresql_smoke_report(payload, output_dir / "postgresql-runtime-smoke")
        return _step(
            "postgresql_runtime_smoke",
            "PostgreSQL runtime CRUD smoke",
            "pass" if payload.get("ok") else "fail",
            "",
            artifacts=artifacts,
            payload=payload,
        )
    except Exception as exc:
        return _step("postgresql_runtime_smoke", "PostgreSQL runtime CRUD smoke", "fail", str(exc))


def _run_gateway_plugin_step(plugin_dir: str) -> dict:
    if not plugin_dir:
        return _step(
            "gateway_protocol_validation",
            "Gateway protocol plugin validation",
            "external_required",
            "Gateway plugin directory is not configured. Provide --gateway-plugin-dir or MONITOR_GATEWAY_PROTOCOL_PLUGIN_DIR.",
        )
    try:
        payload = validate_gateway_protocol_plugin_package(plugin_dir)
        return _step(
            "gateway_protocol_validation",
            "Gateway protocol plugin validation",
            "pass" if payload.get("ok") else "fail",
            "",
            payload=payload,
        )
    except Exception as exc:
        return _step("gateway_protocol_validation", "Gateway protocol plugin validation", "fail", str(exc))


def _run_external_roi_step(args: argparse.Namespace, output_dir: Path) -> dict:
    if getattr(args, "reuse_external_roi_report", False):
        report_path = _latest_named_report(PROJECT_ROOT / "logs", EXTERNAL_ROI_REPORT_FILENAME)
        report = _load_json_dict(report_path)
        summary = report.get("summary") if isinstance(report.get("summary"), dict) else {}
        gate = summary.get("local_compare_quality_gate") if isinstance(summary.get("local_compare_quality_gate"), dict) else {}
        if report.get("ok") is True and (not gate or gate.get("ready") is True):
            return _step(
                "external_roi_replay",
                "External ROI service replay comparison",
                "pass",
                "Reused existing external ROI replay evidence.",
                artifacts={"json_report_path": str(report_path)},
                payload={"ok": True, "summary": summary},
            )
    service_url = str(args.external_roi_service_url or os.environ.get("ROI_RECOGNITION_SERVICE_URL") or "").strip()
    if not service_url and not args.start_external_roi_service:
        return _step(
            "external_roi_replay",
            "External ROI service replay comparison",
            "external_required",
            "External ROI service URL is not configured. Provide --external-roi-service-url, ROI_RECOGNITION_SERVICE_URL, or --start-external-roi-service.",
        )
    try:
        replay_args = SimpleNamespace(
            manifest=str(args.external_roi_manifest or DEFAULT_MANIFEST_PATH),
            output_dir=str(output_dir / "external-roi-service-replay"),
            service_url=service_url,
            timeout=float(args.external_roi_timeout),
            start_service=bool(args.start_external_roi_service),
            visionos_service_dir=str(args.visionos_service_dir or ""),
            port=int(args.external_roi_port or 0),
            per_sample=bool(args.external_roi_per_sample),
            include_local=True,
        )
        payload = run_external_roi_replay(replay_args)
        artifacts = write_external_roi_report(payload, replay_args.output_dir)
        return _step(
            "external_roi_replay",
            "External ROI service replay comparison",
            "pass" if payload.get("ok") else "fail",
            "",
            artifacts=artifacts,
            payload={"ok": payload.get("ok"), "summary": payload.get("summary") or {}},
        )
    except Exception as exc:
        return _step("external_roi_replay", "External ROI service replay comparison", "fail", str(exc))


def _run_production_release_step(args: argparse.Namespace, output_dir: Path) -> dict:
    try:
        payload = collect_production_release_readiness(
            config_path=args.config,
            registry_root=args.registry_root,
            require_production_stage=not args.allow_pilot,
        )
        artifacts = write_evidence_pack(payload, output_dir / "production-release-evidence")
        return _step(
            "production_release_evidence_pack",
            "Production release readiness and evidence pack",
            "pass" if payload.get("ready") else "fail",
            "",
            artifacts=artifacts,
            payload={
                "ready": payload.get("ready"),
                "summary": payload.get("summary") or {},
                "issue_count": len(payload.get("issues") or []),
                "warning_count": len(payload.get("warnings") or []),
            },
        )
    except Exception as exc:
        return _step("production_release_evidence_pack", "Production release readiness and evidence pack", "fail", str(exc))


def run_field_enhanced_acceptance(args: argparse.Namespace) -> dict:
    output_dir = Path(args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    config = _load_config(args.config)
    postgresql_url = str(
        args.postgresql_url
        or os.environ.get("MONITOR_POSTGRESQL_DATABASE_URL")
        or (getattr(config, "database_url", "") if str(getattr(config, "database_backend", "")).lower() == "postgresql" else "")
        or ""
    ).strip()
    gateway_plugin_dir = str(args.gateway_plugin_dir or os.environ.get("MONITOR_GATEWAY_PROTOCOL_PLUGIN_DIR") or "").strip()

    steps = [
        _run_postgresql_step(postgresql_url, output_dir, reuse_report=bool(getattr(args, "reuse_postgresql_smoke_report", False))),
        _run_gateway_plugin_step(gateway_plugin_dir),
        _run_external_roi_step(args, output_dir),
        _run_production_release_step(args, output_dir),
    ]
    counts = _status_counts(steps)
    payload = {
        "schema_version": "field-enhanced-acceptance.v1",
        "checked_at": _utc_now(),
        "ready": counts.get("fail", 0) == 0 and counts.get("external_required", 0) == 0,
        "field_ready": counts.get("fail", 0) == 0,
        "external_required": counts.get("external_required", 0) > 0,
        "summary": counts,
        "steps": steps,
        "output_dir": str(output_dir),
    }
    artifacts = write_report(payload, output_dir)
    payload["artifacts"] = artifacts
    Path(artifacts["json_report_path"]).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload


def render_markdown_report(payload: dict) -> str:
    lines = [
        "# Field Enhanced Acceptance",
        "",
        f"- Ready: `{payload.get('ready')}`",
        f"- Field ready: `{payload.get('field_ready')}`",
        f"- External required: `{payload.get('external_required')}`",
        f"- Checked at: `{payload.get('checked_at', '')}`",
        "",
        "## Steps",
        "",
    ]
    for step in list(payload.get("steps") or []):
        lines.append(f"- `{step.get('status')}` {step.get('label')}: {step.get('detail') or '-'}")
    lines.append("")
    return "\n".join(lines)


def write_report(payload: dict, output_dir: str | Path) -> dict:
    target = Path(output_dir).resolve()
    target.mkdir(parents=True, exist_ok=True)
    json_path = target / FIELD_ACCEPTANCE_REPORT_FILENAME
    markdown_path = target / FIELD_ACCEPTANCE_MARKDOWN_FILENAME
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    markdown_path.write_text(render_markdown_report(payload), encoding="utf-8")
    return {
        "json_report_path": str(json_path),
        "markdown_report_path": str(markdown_path),
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run enhanced field acceptance checks that require external resources.")
    parser.add_argument("--config", default=os.environ.get("MONITOR_CONFIG_PATH", str(PROJECT_ROOT / "config" / "system.json")))
    parser.add_argument("--registry-root", default=str(PROJECT_ROOT / "assets" / "models" / "registry"))
    parser.add_argument("--output-dir", default=str(PROJECT_ROOT / "logs" / "field-enhanced-acceptance"))
    parser.add_argument("--allow-pilot", action="store_true")
    parser.add_argument("--postgresql-url", default="")
    parser.add_argument("--reuse-postgresql-smoke-report", action="store_true")
    parser.add_argument("--gateway-plugin-dir", default="")
    parser.add_argument("--external-roi-service-url", default="")
    parser.add_argument("--reuse-external-roi-report", action="store_true")
    parser.add_argument("--external-roi-manifest", default=str(DEFAULT_MANIFEST_PATH))
    parser.add_argument("--external-roi-timeout", type=float, default=3.0)
    parser.add_argument("--external-roi-port", type=int, default=0)
    parser.add_argument("--external-roi-per-sample", action="store_true")
    parser.add_argument("--start-external-roi-service", action="store_true")
    parser.add_argument("--visionos-service-dir", default="")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    payload = run_field_enhanced_acceptance(args)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload["field_ready"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
