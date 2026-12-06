import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace


SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "run_release_regression.py"


def _load_script_module():
    spec = importlib.util.spec_from_file_location("run_release_regression", SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _args(tmp_path, **overrides):
    values = {
        "project_root": str(tmp_path),
        "python_executable": "python",
        "output_dir": str(tmp_path / "logs" / "release-regression"),
        "evidence_pack_dir": "logs/production-release-evidence",
        "pytest_target": [],
        "pytest_timeout": 30,
        "frontend_timeout": 30,
        "gate_timeout": 30,
        "skip_pytest": False,
        "skip_frontend_lint": False,
        "skip_frontend_build": False,
        "allow_warnings": False,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def _write_ready_reports(project_root: Path, *, ready=True, phase_pass=5, phase_external=0, warnings=None):
    closure_dir = project_root / "logs" / "field-resource-closure"
    closure_dir.mkdir(parents=True)
    (closure_dir / "field-resource-closure-manifest.json").write_text(
        json.dumps({"ready": ready, "summary": {"pass": 4 if ready else 3, "warn": 0, "fail": 0 if ready else 1, "external_required": 0}}),
        encoding="utf-8",
    )
    readiness_dir = project_root / "logs" / "production-release-readiness"
    readiness_dir.mkdir(parents=True)
    (readiness_dir / "production-release-readiness-20260713-000000Z.json").write_text(
        json.dumps(
            {
                "ready": ready,
                "issues": [] if ready else [{"check": "x"}],
                "warnings": warnings or [],
                "summary": {
                    "phase_delivery_pass": phase_pass,
                    "phase_delivery_external_required": phase_external,
                    "postgresql_runtime_smoke_ok": ready,
                    "field_resource_closure_ready": ready,
                    "field_enhanced_acceptance_ready": ready,
                },
            }
        ),
        encoding="utf-8",
    )


def test_release_regression_passes_when_all_gates_pass(tmp_path, monkeypatch):
    module = _load_script_module()
    (tmp_path / "frontend").mkdir()
    _write_ready_reports(tmp_path)
    monkeypatch.setattr(module, "_run_command", lambda command, cwd, timeout: {"ok": True, "returncode": 0, "command": command})

    payload = module.run_release_regression(_args(tmp_path))

    assert payload["ready"] is True
    assert payload["summary"]["fail"] == 0
    assert Path(payload["artifacts"]["latest_json_report_path"]).exists()


def test_release_regression_fails_when_phase_delivery_not_closed(tmp_path, monkeypatch):
    module = _load_script_module()
    (tmp_path / "frontend").mkdir()
    _write_ready_reports(tmp_path, ready=True, phase_pass=4, phase_external=1)
    monkeypatch.setattr(module, "_run_command", lambda command, cwd, timeout: {"ok": True, "returncode": 0, "command": command})

    payload = module.run_release_regression(_args(tmp_path))

    assert payload["ready"] is False
    statuses = {step["id"]: step["status"] for step in payload["steps"]}
    assert statuses["production_release_readiness"] == "fail"


def test_release_regression_accepts_non_blocking_phase_warning_when_readiness_is_green(tmp_path, monkeypatch):
    module = _load_script_module()
    (tmp_path / "frontend").mkdir()
    _write_ready_reports(tmp_path, ready=True, phase_pass=4, phase_external=0)
    monkeypatch.setattr(module, "_run_command", lambda command, cwd, timeout: {"ok": True, "returncode": 0, "command": command})

    payload = module.run_release_regression(_args(tmp_path))

    assert payload["ready"] is True
    statuses = {step["id"]: step["status"] for step in payload["steps"]}
    assert statuses["production_release_readiness"] == "pass"


def test_release_regression_can_skip_optional_command_steps(tmp_path, monkeypatch):
    module = _load_script_module()
    (tmp_path / "frontend").mkdir()
    _write_ready_reports(tmp_path)
    calls = []
    monkeypatch.setattr(module, "_run_command", lambda command, cwd, timeout: calls.append(command) or {"ok": True, "returncode": 0, "command": command})

    payload = module.run_release_regression(
        _args(tmp_path, skip_pytest=True, skip_frontend_lint=True, skip_frontend_build=True)
    )

    assert payload["ready"] is True
    assert [step["status"] for step in payload["steps"][:3]] == ["skipped", "skipped", "skipped"]
    assert len(calls) == 2


def test_run_command_reports_missing_executable(tmp_path, monkeypatch):
    module = _load_script_module()
    monkeypatch.setattr(module.shutil, "which", lambda name: None)

    result = module._run_command(["definitely-missing-command"], cwd=tmp_path, timeout=1)

    assert result["ok"] is False
    assert result["returncode"] == 127
