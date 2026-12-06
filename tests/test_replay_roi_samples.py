import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest


PROJECT_ROOT = Path(__file__).resolve().parents[1]
MANIFEST_PATH = PROJECT_ROOT / "samples" / "field-roi" / "manifest.json"
SITE_FIELD5_MANIFEST_PATH = PROJECT_ROOT / "samples" / "field-roi" / "site-field5-20260601" / "manifest.json"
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
    assert all(isinstance(sample.get("challenge_tags"), list) and sample["challenge_tags"] for sample in manifest["samples"])


def test_field_roi_manifest_includes_digital_meter_samples():
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    digital_samples = [
        sample
        for sample in manifest["samples"]
        if sample["roi_type"] == "meter" and sample["roi"].get("meter_type") == "digital"
    ]

    assert {sample["id"] for sample in digital_samples} >= {
        "meter-digital-1234",
        "meter-digital-decimal-98-7",
        "meter-digital-field-thermo2-temp",
        "meter-digital-field-thermo2-humidity",
    }
    assert all("digital_display" in sample["challenge_tags"] for sample in digital_samples)
    assert {sample["expected"]["value"] for sample in digital_samples} >= {123.4, 98.7}
    assert any("field_sample" in sample["challenge_tags"] for sample in digital_samples)
    thermo_temp = next(sample for sample in digital_samples if sample["id"] == "meter-digital-field-thermo2-temp")
    thermo_humidity = next(sample for sample in digital_samples if sample["id"] == "meter-digital-field-thermo2-humidity")
    assert thermo_temp["image"].startswith("images/")
    assert thermo_humidity["image"].startswith("images/")


def test_field_roi_manifest_tracks_view_angle_and_cabinet_type_coverage():
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    all_tags = {
        tag
        for sample in manifest["samples"]
        for tag in sample.get("challenge_tags", [])
    }

    assert "view_angle" in all_tags
    assert "cabinet_type_power_distribution" in all_tags
    assert "cabinet_type_pump_control" in all_tags

    report = _load_script_module().build_coverage_summary(manifest["samples"])
    for roi_type in ("indicator", "meter", "switch", "water_leak"):
        assert "view_angle" not in report[roi_type]["missing_recommended_tags"]
    assert "cabinet_type_power_distribution" not in report["meter"]["missing_recommended_tags"]
    assert "cabinet_type_pump_control" not in report["switch"]["missing_recommended_tags"]


def test_replay_field_roi_samples_returns_meter_error_report():
    module = _load_script_module()

    report = module.run_replay(MANIFEST_PATH)
    stable_results = [
        item for item in report["results"]
        if "field_sample" not in next(
            sample.get("challenge_tags", [])
            for sample in json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))["samples"]
            if sample["id"] == item["sample_id"]
        )
    ]

    assert report["summary"]["total"] >= 24
    assert len(stable_results) >= 24
    assert all(item["passed"] for item in stable_results)
    assert report["summary"]["total"] >= 22
    assert report["summary"]["failed"] <= 3
    assert report["metrics"]["total"] == report["summary"]["total"]
    assert report["metrics"]["evaluated"] == report["summary"]["total"] - report["summary"]["skipped"]
    assert report["metrics"]["pass_rate"] == 1.0
    assert report["metrics"]["by_roi_type"]["indicator"]["pass_rate"] == 1.0
    assert report["metrics"]["by_roi_type"]["meter"]["pass_rate"] == 1.0
    assert report["gate"]["ok"] is True
    assert report["meter_error_report"]["count"] >= 8
    assert report["meter_error_report"]["max_absolute_error"] <= 4.0
    assert report["meter_error_report"]["max_full_scale_error_percent"] <= 4.0
    meter_items = {item["sample_id"]: item for item in report["meter_error_report"]["items"]}
    assert meter_items["meter-digital-1234"]["absolute_error"] <= 0.1
    assert meter_items["meter-digital-decimal-98-7"]["absolute_error"] <= 0.1
    assert report["state_accuracy_report"]["indicator"]["count"] == 6
    assert report["state_accuracy_report"]["indicator"]["state_classification_accuracy"] == 1.0
    assert report["state_accuracy_report"]["switch"]["count"] == 5
    assert report["state_accuracy_report"]["switch"]["state_classification_accuracy"] == 1.0
    assert report["state_accuracy_report"]["switch"]["confusion_matrix"] == {
        "auto": {"auto": 4},
        "manual": {"manual": 1},
    }
    assert report["state_accuracy_report"]["water_leak"]["count"] == 5
    assert report["state_accuracy_report"]["water_leak"]["state_classification_accuracy"] == 1.0
    assert report["coverage_summary"]["indicator"]["tagged_sample_count"] == 6
    assert "state_transition" in report["coverage_summary"]["indicator"]["present_tags"]
    assert "glare" not in report["coverage_summary"]["indicator"]["missing_recommended_tags"]
    assert "low_light" not in report["coverage_summary"]["indicator"]["missing_recommended_tags"]
    assert "occlusion" not in report["coverage_summary"]["indicator"]["missing_recommended_tags"]
    assert report["coverage_summary"]["meter"]["tagged_sample_count"] >= 8
    assert "analog_pointer" in report["coverage_summary"]["meter"]["present_tags"]
    assert "digital_display" in report["coverage_summary"]["meter"]["present_tags"]
    assert "digital_display" not in report["coverage_summary"]["meter"]["missing_recommended_tags"]
    assert "glare" not in report["coverage_summary"]["meter"]["missing_recommended_tags"]
    assert "low_light" not in report["coverage_summary"]["meter"]["missing_recommended_tags"]
    assert "blue_pointer" not in report["coverage_summary"]["meter"]["missing_recommended_tags"]
    assert report["coverage_summary"]["switch"]["tagged_sample_count"] == 5
    assert "selector_angle" in report["coverage_summary"]["switch"]["present_tags"]
    assert "occlusion" not in report["coverage_summary"]["switch"]["missing_recommended_tags"]
    assert "glare" not in report["coverage_summary"]["switch"]["missing_recommended_tags"]
    assert "label_nearby" not in report["coverage_summary"]["switch"]["missing_recommended_tags"]
    assert report["coverage_summary"]["water_leak"]["tagged_sample_count"] == 5
    assert "dry_floor" in report["coverage_summary"]["water_leak"]["present_tags"]
    assert "shadow_change" not in report["coverage_summary"]["water_leak"]["missing_recommended_tags"]
    assert "glare" not in report["coverage_summary"]["water_leak"]["missing_recommended_tags"]
    assert "low_light" not in report["coverage_summary"]["water_leak"]["missing_recommended_tags"]
    assert all("failure_reason" in item for item in report["meter_error_report"]["items"])


def test_replay_quality_gate_tracks_failures_and_threshold_violations():
    module = _load_script_module()
    results = [
        {
            "sample_id": "indicator-pass",
            "roi_type": "indicator",
            "expected": {"state": "on"},
            "actual": {"state": "on"},
            "passed": True,
            "skipped": False,
            "failure_reason": "",
        },
        {
            "sample_id": "indicator-fail",
            "roi_type": "indicator",
            "expected": {"state": "on"},
            "actual": {"state": "off"},
            "passed": False,
            "skipped": False,
            "failure_reason": "state_mismatch expected=on actual=off",
        },
        {
            "sample_id": "meter-skipped",
            "roi_type": "meter",
            "expected": {"state": "normal"},
            "actual": {"state": "skipped", "value": None},
            "passed": True,
            "skipped": True,
            "failure_reason": "",
            "skip_reason": "optional_asset_missing",
        },
    ]

    metrics = module.build_replay_metrics(results)
    gate = module.evaluate_quality_gate(
        metrics,
        min_pass_rate=0.75,
        min_pass_rate_by_type={"indicator": 0.75},
    )

    assert metrics["total"] == 3
    assert metrics["evaluated"] == 2
    assert metrics["passed"] == 1
    assert metrics["failed"] == 1
    assert metrics["skipped"] == 1
    assert metrics["pass_rate"] == 0.5
    assert metrics["by_roi_type"]["indicator"]["pass_rate"] == 0.5
    assert metrics["by_roi_type"]["meter"]["pass_rate"] is None
    assert metrics["failure_reasons"] == {"state_mismatch": 1}
    assert metrics["skip_reasons"] == {"optional_asset_missing": 1}
    assert gate["ok"] is False
    assert {item["scope"] for item in gate["violations"]} == {"global", "roi_type"}


def test_replay_field_roi_samples_pass_explicit_quality_gate():
    module = _load_script_module()

    report = module.run_replay(
        MANIFEST_PATH,
        min_pass_rate=1.0,
        min_pass_rate_by_type={
            "indicator": 1.0,
            "meter": 1.0,
            "switch": 1.0,
            "water_leak": 1.0,
        },
    )

    assert report["ok"] is True
    assert report["gate"]["ok"] is True
    assert report["gate"]["thresholds"]["min_pass_rate"] == 1.0
    assert report["gate"]["thresholds"]["min_pass_rate_by_type"]["meter"] == 1.0
    assert report["gate"]["violations"] == []


def test_replay_digital_meter_sample_includes_ocr_diagnostics():
    module = _load_script_module()
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    sample = next(item for item in manifest["samples"] if item["id"] == "meter-digital-1234")

    result = module.replay_sample(MANIFEST_PATH, sample)

    actual = result["actual"]
    assert actual["value"] == 123.4
    assert actual["raw_text"]
    assert actual["recognition_source"] != ""


def test_replay_field_digital_meter_samples_use_manifest_roi_coordinates():
    module = _load_script_module()
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))

    for sample_id in ("meter-digital-field-thermo2-temp", "meter-digital-field-thermo2-humidity"):
        sample = next(item for item in manifest["samples"] if item["id"] == sample_id)
        result = module.replay_sample(MANIFEST_PATH, sample)

        assert result["passed"] is True
        assert result["actual"]["state"] == "normal"
        assert result["actual"]["value"] is not None


def test_site_field5_replay_keeps_known_field_baseline_visible():
    if not SITE_FIELD5_MANIFEST_PATH.parent.is_dir():
        pytest.skip(f"Local field replay dataset unavailable: {SITE_FIELD5_MANIFEST_PATH.parent}")
    module = _load_script_module()

    report = module.run_replay(SITE_FIELD5_MANIFEST_PATH)

    assert report["summary"]["total"] == 10
    assert report["summary"]["passed"] == 10
    failed_ids = {item["sample_id"] for item in report["results"] if not item["passed"]}
    assert failed_ids == set()
    results = {item["sample_id"]: item for item in report["results"]}
    assert results["site5-img1-lcd-voltage-396"]["actual"]["ocr_backend"] == "seven_segment_field"
    assert results["site5-img2-energy-lcd-2057-32"]["actual"]["ocr_backend"] == "dark_lcd_wide_digit_v1"
    assert results["site5-img3-voltmeter-450-high"]["actual"]["pointer_backend"] == "panel_pointer"
    assert results["site5-img4-temp-controller-24-3"]["actual"]["ocr_backend"] == "red_led_controller_window_v1"
    assert report["state_accuracy_report"]["indicator"]["state_classification_accuracy"] == 1.0
    assert report["state_accuracy_report"]["switch"]["state_classification_accuracy"] == 1.0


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
            "--min-pass-rate",
            "1.0",
            "--min-pass-rate-by-type",
            "indicator=1.0",
        ],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        timeout=30,
    )

    assert result.returncode == 0, result.stdout + "\n" + result.stderr
    assert (output_dir / "roi-sample-replay-report.json").exists()
    assert (output_dir / "roi-sample-replay-report.md").exists()
    payload = json.loads((output_dir / "roi-sample-replay-report.json").read_text(encoding="utf-8"))
    assert payload["metrics"]["pass_rate"] == 1.0
    assert payload["gate"]["ok"] is True
    assert "仪表误差报告" in (output_dir / "roi-sample-replay-report.md").read_text(encoding="utf-8")
    markdown = (output_dir / "roi-sample-replay-report.md").read_text(encoding="utf-8")
    assert "分类质量指标" in markdown
    assert "质量门" in markdown
    assert "状态准确率报告" in markdown
    assert "混淆矩阵" in markdown
    assert "覆盖摘要" in markdown
    assert "缺失推荐标签" in markdown
