import importlib.util
import json
import subprocess
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = PROJECT_ROOT / "scripts" / "run_pilot_scene_delivery.py"


def _load_script_module():
    spec = importlib.util.spec_from_file_location("run_pilot_scene_delivery", SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_delivery_script_writes_all_step_artifacts_to_one_archive(tmp_path):
    module = _load_script_module()
    archive_dir = tmp_path / "delivery-archive"
    summary = {
        "ok": True,
        "camera_id": "cam-1",
        "archive_dir": str(archive_dir),
        "steps": {
            "template_validation": {"ok": True, "template_version": "pilot-a01-v1"},
            "dry_run": {"ok": True, "dry_run": True},
            "apply": {"ok": True, "backup": {"path": "backup.json"}},
            "roi_preview": {"ok": True, "status_code": 200},
            "browser_smoke": {"ok": True, "report_paths": {"json": "browser.json", "markdown": "browser.md"}},
        },
    }

    paths = module.write_delivery_archive(summary, archive_dir)

    assert Path(paths["summary_json"]).exists()
    assert Path(paths["summary_markdown"]).exists()
    assert (archive_dir / "template-validation.json").exists()
    assert (archive_dir / "template-dry-run.json").exists()
    assert (archive_dir / "template-apply.json").exists()
    assert (archive_dir / "roi-preview-status.json").exists()
    assert json.loads((archive_dir / "pilot-scene-delivery-summary.json").read_text(encoding="utf-8"))["ok"] is True
    assert "试点模板交付归档" in (archive_dir / "pilot-scene-delivery-summary.md").read_text(encoding="utf-8")


def test_delivery_script_parse_args_supports_archive_and_skip_browser():
    module = _load_script_module()

    args = module.parse_args(
        [
            "--base-url",
            "http://127.0.0.1:8018",
            "--camera-id",
            "cam-1",
            "--password",
            "secret",
            "--archive-dir",
            "logs/site-a",
            "--skip-browser-smoke",
        ]
    )

    assert args.archive_dir == "logs/site-a"
    assert args.skip_browser_smoke is True


def test_delivery_script_help_runs_from_project_root():
    result = subprocess.run(
        [sys.executable, "scripts/run_pilot_scene_delivery.py", "--help"],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        timeout=30,
    )

    assert result.returncode == 0
    assert "--skip-browser-smoke" in result.stdout
