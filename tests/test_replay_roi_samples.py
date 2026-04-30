import importlib.util
import json
import subprocess
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
MANIFEST_PATH = PROJECT_ROOT / "samples" / "field-roi" / "manifest.json"
SCRIPT_PATH = PROJECT_ROOT / "scripts" / "replay_roi_samples.py"


def _load_script_module():
    spec = importlib.util.spec_from_file_location("replay_roi_samples", SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_field_roi_manifest_covers_required_sample_states():
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    coverage = {
        (sample["roi_type"], sample["expected"]["state"])
        for sample in manifest["samples"]
    }

    assert manifest["schema_version"] == 1
    assert ("indicator", "on") in coverage
    assert ("indicator", "off") in coverage
    assert ("indicator", "blink") in coverage
    assert ("meter", "low") in coverage
    assert ("meter", "normal") in coverage
    assert ("meter", "high") in coverage
    assert ("switch", "auto") in coverage
    assert ("switch", "manual") in coverage
    assert ("water_leak", "dry") in coverage
    assert ("water_leak", "wet") in coverage


def test_replay_field_roi_samples_returns_meter_error_report():
    module = _load_script_module()

    report = module.run_replay(MANIFEST_PATH)

    assert report["ok"] is True
    assert report["summary"]["total"] >= 10
    assert report["summary"]["failed"] == 0
    assert report["meter_error_report"]["count"] == 3
    assert report["meter_error_report"]["max_absolute_error"] <= 2.0
    assert report["meter_error_report"]["max_full_scale_error_percent"] <= 2.0
    assert all("failure_reason" in item for item in report["meter_error_report"]["items"])


def test_replay_roi_samples_cli_writes_json_and_markdown_report(tmp_path):
    output_dir = tmp_path / "roi-replay"
    result = subprocess.run(
        [
            sys.executable,
            "scripts/replay_roi_samples.py",
            "--manifest",
            str(MANIFEST_PATH),
            "--output-dir",
            str(output_dir),
        ],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        timeout=30,
    )

    assert result.returncode == 0, result.stdout + "\n" + result.stderr
    assert (output_dir / "roi-sample-replay-report.json").exists()
    assert (output_dir / "roi-sample-replay-report.md").exists()
    assert "仪表误差报告" in (output_dir / "roi-sample-replay-report.md").read_text(encoding="utf-8")
