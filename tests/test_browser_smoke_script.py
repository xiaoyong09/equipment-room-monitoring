import importlib.util
import json
import subprocess
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = PROJECT_ROOT / "scripts" / "browser_smoke_camera_scene_template.py"


def _load_script_module():
    spec = importlib.util.spec_from_file_location("browser_smoke_camera_scene_template", SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_browser_smoke_script_builds_camera_detail_url():
    module = _load_script_module()

    assert (
        module.build_camera_detail_url("http://127.0.0.1:8000/", "cam-1")
        == "http://127.0.0.1:8000/cameras/cam-1"
    )


def test_browser_smoke_script_tracks_hsv_accessibility_labels():
    module = _load_script_module()

    assert module.expected_hsv_labels() == [
        "Needle HSV Low H",
        "Needle HSV Low S",
        "Needle HSV Low V",
        "Needle HSV High H",
        "Needle HSV High S",
        "Needle HSV High V",
    ]


def test_browser_smoke_parse_args_supports_create_and_apply_flow():
    module = _load_script_module()

    args = module.parse_args(
        [
            "--base-url",
            "http://127.0.0.1:8018",
            "--username",
            "admin",
            "--password",
            "secret",
            "--create-camera",
            "--apply-template",
            "--output-report",
            "reports",
        ]
    )

    assert args.base_url == "http://127.0.0.1:8018"
    assert args.create_camera is True
    assert args.apply_template is True
    assert args.output_report == "reports"


def test_browser_smoke_writes_json_and_markdown_report(tmp_path):
    module = _load_script_module()
    report_dir = tmp_path / "browser-smoke"

    paths = module.write_report(
        {
            "ok": True,
            "camera_id": "cam-1",
            "detail_url": "http://127.0.0.1:8000/cameras/cam-1",
            "missing_hsv_labels": [],
            "console_errors": [],
        },
        report_dir,
    )

    json_path = Path(paths["json"])
    markdown_path = Path(paths["markdown"])
    assert json_path.exists()
    assert markdown_path.exists()
    assert json.loads(json_path.read_text(encoding="utf-8"))["camera_id"] == "cam-1"
    assert "浏览器冒烟报告" in markdown_path.read_text(encoding="utf-8")


def test_browser_smoke_script_help_runs_from_project_root():
    result = subprocess.run(
        [sys.executable, "scripts/browser_smoke_camera_scene_template.py", "--help"],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        timeout=30,
    )

    assert result.returncode == 0
    assert "--create-camera" in result.stdout
