"""Summarize release, field, and PostgreSQL health evidence into one report."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _utc_timestamp() -> str:
    return datetime.now(UTC).strftime("%Y%m%d-%H%M%SZ")


def _load_json(path: Path | None) -> dict:
    if path is None or not path.exists() or not path.is_file():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _latest_glob(root: Path, pattern: str) -> Path | None:
    if not root.exists():
        return None
    candidates = [path for path in root.glob(pattern) if path.is_file()]
    if not candidates:
        return None
    return max(candidates, key=lambda path: (path.stat().st_mtime, str(path)))


def _report_path(project_root: Path, relative: str, fallback_pattern: str = "") -> Path | None:
    candidate = project_root / relative
    if candidate.exists() and candidate.is_file():
        return candidate
    if fallback_pattern:
        return _latest_glob(candidate.parent, fallback_pattern)
    return None


def _status_from_bool(value: Any, *, missing: bool = False) -> str:
    if missing:
        return "missing"
    return "pass" if bool(value) else "fail"


def _component(component_id: str, label: str, status: str, path: Path | None, detail: str = "", metrics: dict | None = None) -> dict:
    return {
        "id": component_id,
        "label": label,
        "status": status,
        "path": str(path or ""),
        "detail": detail,
        "metrics": metrics or {},
    }


def _release_regression_component(project_root: Path) -> dict:
    path = _report_path(project_root, "logs/release-regression/release-regression-latest.json")
    report = _load_json(path)
    summary = report.get("summary") if isinstance(report.get("summary"), dict) else {}
    steps = {
        str(step.get("id") or ""): str(step.get("status") or "")
        for step in list(report.get("steps") or [])
        if isinstance(step, dict)
    }
    return _component(
        "release_regression",
        "Release regression",
        _status_from_bool(report.get("ready"), missing=not bool(report)),
        path,
        f"pass={summary.get('pass', 0)}, fail={summary.get('fail', 0)}, skipped={summary.get('skipped', 0)}",
        {
            "checked_at": report.get("checked_at", ""),
            "pass": int(summary.get("pass") or 0),
            "fail": int(summary.get("fail") or 0),
            "skipped": int(summary.get("skipped") or 0),
            "steps": steps,
        },
    )


def _production_readiness_component(project_root: Path) -> dict:
    path = _report_path(
        project_root,
        "logs/production-release-readiness/production-release-readiness-latest.json",
        "production-release-readiness-*.json",
    )
    report = _load_json(path)
    summary = report.get("summary") if isinstance(report.get("summary"), dict) else {}
    return _component(
        "production_release_readiness",
        "Production release readiness",
        _status_from_bool(report.get("ready"), missing=not bool(report)),
        path,
        f"issues={len(report.get('issues') or [])}, warnings={len(report.get('warnings') or [])}",
        {
            "checked_at": report.get("checked_at", ""),
            "issue_count": len(report.get("issues") or []),
            "warning_count": len(report.get("warnings") or []),
            "phase_delivery_pass": int(summary.get("phase_delivery_pass") or 0),
            "phase_delivery_external_required": int(summary.get("phase_delivery_external_required") or 0),
            "postgresql_cutover_drill_ready": bool(summary.get("postgresql_cutover_drill_ready")),
        },
    )


def _field_resource_closure_component(project_root: Path) -> dict:
    path = _report_path(project_root, "logs/field-resource-closure/field-resource-closure-manifest.json")
    report = _load_json(path)
    summary = report.get("summary") if isinstance(report.get("summary"), dict) else {}
    status = "pass" if report.get("ready") and int(summary.get("external_required") or 0) == 0 else _status_from_bool(False, missing=not bool(report))
    return _component(
        "field_resource_closure",
        "Field resource closure",
        status,
        path,
        f"pass={summary.get('pass', 0)}, fail={summary.get('fail', 0)}, external_required={summary.get('external_required', 0)}",
        {
            "pass": int(summary.get("pass") or 0),
            "warn": int(summary.get("warn") or 0),
            "fail": int(summary.get("fail") or 0),
            "external_required": int(summary.get("external_required") or 0),
        },
    )


def _field_enhanced_acceptance_component(project_root: Path) -> dict:
    path = _report_path(project_root, "logs/field-enhanced-acceptance/field-enhanced-acceptance-report.json")
    report = _load_json(path)
    summary = report.get("summary") if isinstance(report.get("summary"), dict) else {}
    status = "pass" if report.get("ready") and report.get("field_ready") and not report.get("external_required") else _status_from_bool(False, missing=not bool(report))
    return _component(
        "field_enhanced_acceptance",
        "Field enhanced acceptance",
        status,
        path,
        f"field_ready={bool(report.get('field_ready'))}, external_required={bool(report.get('external_required'))}",
        {
            "pass": int(summary.get("pass") or 0),
            "warn": int(summary.get("warn") or 0),
            "fail": int(summary.get("fail") or 0),
            "external_required": int(summary.get("external_required") or 0),
        },
    )


def _postgresql_cutover_component(project_root: Path) -> dict:
    path = _report_path(project_root, "logs/postgresql-cutover-drill/postgresql-cutover-drill-latest.json")
    report = _load_json(path)
    summary = report.get("summary") if isinstance(report.get("summary"), dict) else {}
    return _component(
        "postgresql_cutover_drill",
        "PostgreSQL cutover drill",
        _status_from_bool(report.get("ready"), missing=not bool(report)),
        path,
        f"source={report.get('database_url_source', '') or '-'}, fail={summary.get('fail', 0)}, external_required={summary.get('external_required', 0)}",
        {
            "checked_at": report.get("checked_at", ""),
            "database_url_source": report.get("database_url_source", ""),
            "pass": int(summary.get("pass") or 0),
            "fail": int(summary.get("fail") or 0),
            "external_required": int(summary.get("external_required") or 0),
        },
    )


def _postgresql_runtime_smoke_component(project_root: Path) -> dict:
    path = _report_path(project_root, "logs/postgresql-runtime-smoke/postgresql-runtime-smoke-report.json")
    report = _load_json(path)
    checked = list(report.get("checked") or [])
    status = "pass" if report.get("ok") and len(checked) >= 8 else _status_from_bool(False, missing=not bool(report))
    return _component(
        "postgresql_runtime_smoke",
        "PostgreSQL runtime smoke",
        status,
        path,
        f"checked_tables={len(checked)}",
        {
            "checked_at": report.get("checked_at", ""),
            "checked_table_count": len(checked),
            "skipped": bool(report.get("skipped")),
        },
    )


def collect_ops_health(project_root: str | Path = PROJECT_ROOT) -> dict:
    root = Path(project_root).resolve()
    components = [
        _release_regression_component(root),
        _production_readiness_component(root),
        _field_resource_closure_component(root),
        _field_enhanced_acceptance_component(root),
        _postgresql_cutover_component(root),
        _postgresql_runtime_smoke_component(root),
    ]
    counts = {"pass": 0, "fail": 0, "missing": 0, "warn": 0}
    for component in components:
        status = str(component.get("status") or "")
        counts[status] = counts.get(status, 0) + 1

    blocking = [item for item in components if item.get("status") in {"fail", "missing"}]
    payload = {
        "schema_version": "ops-health-summary.v1",
        "checked_at": _utc_now(),
        "ready": not blocking,
        "summary": counts,
        "components": components,
        "blocking": blocking,
        "project_root": str(root),
    }
    return payload


def render_markdown_report(payload: dict) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), dict) else {}
    lines = [
        "# Operations Health Summary",
        "",
        f"- Ready: `{payload.get('ready')}`",
        f"- Checked at: `{payload.get('checked_at', '')}`",
        f"- Summary: pass `{summary.get('pass', 0)}`, fail `{summary.get('fail', 0)}`, missing `{summary.get('missing', 0)}`, warn `{summary.get('warn', 0)}`",
        "",
        "## Components",
        "",
    ]
    for item in list(payload.get("components") or []):
        lines.append(f"- `{item.get('status', '')}` {item.get('label', '')}: {item.get('detail') or '-'}")
    blocking = list(payload.get("blocking") or [])
    lines.extend(["", "## Blocking", ""])
    if blocking:
        for item in blocking:
            lines.append(f"- `{item.get('id', '')}`: {item.get('path') or item.get('detail') or '-'}")
    else:
        lines.append("- None")
    lines.append("")
    return "\n".join(lines)


def write_report(payload: dict, output_dir: str | Path) -> dict:
    target = Path(output_dir).resolve()
    target.mkdir(parents=True, exist_ok=True)
    stem = f"ops-health-summary-{_utc_timestamp()}"
    json_path = target / f"{stem}.json"
    markdown_path = target / f"{stem}.md"
    latest_json = target / "ops-health-summary-latest.json"
    latest_md = target / "ops-health-summary-latest.md"
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    markdown_path.write_text(render_markdown_report(payload), encoding="utf-8")
    latest_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    latest_md.write_text(render_markdown_report(payload), encoding="utf-8")
    return {
        "json_report_path": str(json_path),
        "markdown_report_path": str(markdown_path),
        "latest_json_report_path": str(latest_json),
        "latest_markdown_report_path": str(latest_md),
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Summarize operations health evidence into one report.")
    parser.add_argument("--project-root", default=str(PROJECT_ROOT))
    parser.add_argument("--output-dir", default=str(PROJECT_ROOT / "logs" / "ops-health-summary"))
    return parser


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args(argv)
    payload = collect_ops_health(args.project_root)
    payload["artifacts"] = write_report(payload, args.output_dir)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload.get("ready") else 1


if __name__ == "__main__":
    raise SystemExit(main())
