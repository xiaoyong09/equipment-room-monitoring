"""Run the post-Phase-5 release regression gate and archive a summary."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


DEFAULT_PYTEST_TARGETS = [
    "tests/test_field_resource_closure_manifest.py",
    "tests/test_field_enhanced_acceptance.py",
    "tests/test_field_validation_tasks.py",
    "tests/test_postgresql_local_smoke_script.py",
    "tests/test_postgresql_docker_smoke_script.py",
    "tests/test_postgresql_runtime_smoke_script.py",
    "tests/test_postgresql_cutover_drill_script.py",
    "tests/test_database_backend_config.py",
    "tests/test_background_job_runner.py",
    "tests/test_background_worker.py",
    "tests/test_ops_health_refresh_job_persistence.py",
    "tests/test_ops_health_summary_script.py",
    "tests/test_production_release_readiness.py",
    "tests/test_release_bundle.py",
    "tests/test_delivery_scripts.py",
    "tests/test_gateway_protocol_package_validation_script.py",
    "tests/test_release_regression_script.py",
    "tests/test_alarm_open_deduplication.py",
    "tests/test_alarm_notifications.py",
    "tests/test_alarm_detail_api.py",
    "tests/test_alarm_flow.py",
    "tests/test_reliability_improvements.py",
    "tests/test_video_confirmation.py",
    "tests/test_camera_reliability_config.py",
    "tests/test_replay_roi_samples.py",
    "tests/test_site_acceptance.py",
    "tests/test_monthly_quality_report.py",
]


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _utc_timestamp() -> str:
    return datetime.now(UTC).strftime("%Y%m%d-%H%M%SZ")


def _run_command(command: list[str], *, cwd: Path, timeout: int) -> dict:
    resolved_command = list(command)
    executable = shutil.which(resolved_command[0])
    if executable:
        resolved_command[0] = executable
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}
    try:
        result = subprocess.run(
            resolved_command,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=timeout,
            check=False,
        )
        return {
            "ok": result.returncode == 0,
            "returncode": result.returncode,
            "command": resolved_command,
            "cwd": str(cwd),
            "stdout_tail": (result.stdout or "")[-4000:],
            "stderr_tail": (result.stderr or "")[-4000:],
        }
    except FileNotFoundError as exc:
        return {
            "ok": False,
            "returncode": 127,
            "command": resolved_command,
            "cwd": str(cwd),
            "stdout_tail": "",
            "stderr_tail": str(exc),
        }
    except subprocess.TimeoutExpired as exc:
        return {
            "ok": False,
            "returncode": 124,
            "command": resolved_command,
            "cwd": str(cwd),
            "stdout_tail": (exc.stdout or "")[-4000:] if isinstance(exc.stdout, str) else "",
            "stderr_tail": f"Command timed out after {timeout} seconds.",
        }


def _step(step_id: str, label: str, status: str, detail: str = "", payload: dict | None = None) -> dict:
    return {
        "id": step_id,
        "label": label,
        "status": status,
        "detail": detail,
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


def _readiness_summary(project_root: Path) -> dict:
    path = _latest_named_report(project_root / "logs" / "production-release-readiness", "production-release-readiness-*.json")
    # _latest_named_report matches literal filenames, so glob explicitly here.
    candidates = sorted((project_root / "logs" / "production-release-readiness").glob("production-release-readiness-*.json"))
    path = candidates[-1] if candidates else path
    report = _load_json_dict(path)
    summary = report.get("summary") if isinstance(report.get("summary"), dict) else {}
    return {
        "path": str(path or ""),
        "ready": bool(report.get("ready")),
        "issue_count": len(report.get("issues") or []),
        "warning_count": len(report.get("warnings") or []),
        "phase_delivery_pass": int(summary.get("phase_delivery_pass") or 0),
        "phase_delivery_external_required": int(summary.get("phase_delivery_external_required") or 0),
        "postgresql_runtime_smoke_ok": bool(summary.get("postgresql_runtime_smoke_ok")),
        "field_resource_closure_ready": bool(summary.get("field_resource_closure_ready")),
        "field_enhanced_acceptance_ready": bool(summary.get("field_enhanced_acceptance_ready")),
    }


def _field_closure_summary(project_root: Path) -> dict:
    path = project_root / "logs" / "field-resource-closure" / "field-resource-closure-manifest.json"
    report = _load_json_dict(path)
    summary = report.get("summary") if isinstance(report.get("summary"), dict) else {}
    return {
        "path": str(path),
        "ready": bool(report.get("ready")),
        "pass": int(summary.get("pass") or 0),
        "warn": int(summary.get("warn") or 0),
        "fail": int(summary.get("fail") or 0),
        "external_required": int(summary.get("external_required") or 0),
    }


def run_release_regression(args: argparse.Namespace) -> dict:
    project_root = Path(args.project_root).resolve()
    output_dir = Path(args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    python_executable = str(args.python_executable or sys.executable)
    steps: list[dict] = []

    if args.skip_pytest:
        steps.append(_step("pytest", "Python regression suite", "skipped"))
    else:
        targets = list(args.pytest_target or DEFAULT_PYTEST_TARGETS)
        result = _run_command([python_executable, "-m", "pytest", *targets, "-q"], cwd=project_root, timeout=int(args.pytest_timeout))
        steps.append(_step("pytest", "Python regression suite", "pass" if result["ok"] else "fail", payload=result))

    frontend_root = project_root / "frontend"
    if args.skip_frontend_lint:
        steps.append(_step("frontend_lint", "Frontend lint", "skipped"))
    else:
        result = _run_command(["npm", "run", "lint"], cwd=frontend_root, timeout=int(args.frontend_timeout))
        steps.append(_step("frontend_lint", "Frontend lint", "pass" if result["ok"] else "fail", payload=result))

    if args.skip_frontend_build:
        steps.append(_step("frontend_build", "Frontend production build", "skipped"))
    else:
        result = _run_command(["npm", "run", "build"], cwd=frontend_root, timeout=int(args.frontend_timeout))
        steps.append(_step("frontend_build", "Frontend production build", "pass" if result["ok"] else "fail", payload=result))

    closure_result = _run_command(
        [python_executable, str(project_root / "scripts" / "field_resource_closure_manifest.py")],
        cwd=project_root,
        timeout=int(args.gate_timeout),
    )
    field_closure = _field_closure_summary(project_root)
    closure_pass = closure_result["ok"] and field_closure["ready"] and field_closure["external_required"] == 0
    steps.append(
        _step(
            "field_resource_closure",
            "Field resource closure",
            "pass" if closure_pass else "fail",
            payload={"command": closure_result, "summary": field_closure},
        )
    )

    readiness_result = _run_command(
        [
            python_executable,
            str(project_root / "scripts" / "verify_production_release.py"),
            "--require-alarm-evidence",
            "--evidence-pack-dir",
            str(project_root / args.evidence_pack_dir),
        ],
        cwd=project_root,
        timeout=int(args.gate_timeout),
    )
    readiness = _readiness_summary(project_root)
    readiness_pass = (
        readiness_result["ok"]
        and readiness["ready"]
        and readiness["issue_count"] == 0
        and (args.allow_warnings or readiness["warning_count"] == 0)
        and readiness["phase_delivery_external_required"] == 0
        and readiness["postgresql_runtime_smoke_ok"]
        and readiness["field_resource_closure_ready"]
        and readiness["field_enhanced_acceptance_ready"]
    )
    steps.append(
        _step(
            "production_release_readiness",
            "Production release readiness",
            "pass" if readiness_pass else "fail",
            payload={"command": readiness_result, "summary": readiness},
        )
    )

    counts = {"pass": 0, "fail": 0, "skipped": 0}
    for step in steps:
        status = str(step.get("status") or "")
        counts[status] = counts.get(status, 0) + 1
    payload = {
        "schema_version": "release-regression.v1",
        "checked_at": _utc_now(),
        "ready": counts.get("fail", 0) == 0,
        "summary": counts,
        "steps": steps,
        "project_root": str(project_root),
        "output_dir": str(output_dir),
    }
    artifacts = write_report(payload, output_dir)
    payload["artifacts"] = artifacts
    Path(artifacts["json_report_path"]).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload


def render_markdown_report(payload: dict) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), dict) else {}
    lines = [
        "# Release Regression",
        "",
        f"- Ready: `{payload.get('ready')}`",
        f"- Checked at: `{payload.get('checked_at', '')}`",
        f"- Summary: pass `{summary.get('pass', 0)}`, fail `{summary.get('fail', 0)}`, skipped `{summary.get('skipped', 0)}`",
        "",
        "## Steps",
        "",
    ]
    for step in list(payload.get("steps") or []):
        lines.append(f"- `{step.get('status', '')}` {step.get('label', '')}: {step.get('detail') or '-'}")
    lines.append("")
    return "\n".join(lines)


def write_report(payload: dict, output_dir: str | Path) -> dict:
    target = Path(output_dir).resolve()
    target.mkdir(parents=True, exist_ok=True)
    stem = f"release-regression-{_utc_timestamp()}"
    json_path = target / f"{stem}.json"
    markdown_path = target / f"{stem}.md"
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    markdown_path.write_text(render_markdown_report(payload), encoding="utf-8")
    latest_json = target / "release-regression-latest.json"
    latest_md = target / "release-regression-latest.md"
    latest_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    latest_md.write_text(render_markdown_report(payload), encoding="utf-8")
    return {
        "json_report_path": str(json_path),
        "markdown_report_path": str(markdown_path),
        "latest_json_report_path": str(latest_json),
        "latest_markdown_report_path": str(latest_md),
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run the post-Phase-5 release regression gate.")
    parser.add_argument("--project-root", default=str(PROJECT_ROOT))
    parser.add_argument("--python-executable", default=sys.executable)
    parser.add_argument("--output-dir", default=str(PROJECT_ROOT / "logs" / "release-regression"))
    parser.add_argument("--evidence-pack-dir", default="logs/production-release-evidence")
    parser.add_argument("--pytest-target", action="append", default=[])
    parser.add_argument("--pytest-timeout", type=int, default=240)
    parser.add_argument("--frontend-timeout", type=int, default=180)
    parser.add_argument("--gate-timeout", type=int, default=120)
    parser.add_argument("--skip-pytest", action="store_true")
    parser.add_argument("--skip-frontend-lint", action="store_true")
    parser.add_argument("--skip-frontend-build", action="store_true")
    parser.add_argument("--allow-warnings", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args(argv)
    payload = run_release_regression(args)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload.get("ready") else 1


if __name__ == "__main__":
    raise SystemExit(main())
