import json
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_pilot_scene_templates_are_valid_json():
    for template_path in sorted((PROJECT_ROOT / "docs").glob("pilot-a01-*.json")):
        json.loads(template_path.read_text(encoding="utf-8"))


def test_pilot_meter_template_declares_needle_hsv_fields():
    meters_path = PROJECT_ROOT / "docs" / "pilot-a01-meters.json"
    meters = json.loads(meters_path.read_text(encoding="utf-8"))

    assert meters
    for meter in meters:
        assert "needle_hsv_lower" in meter
        assert "needle_hsv_upper" in meter
        assert isinstance(meter["needle_hsv_lower"], list)
        assert isinstance(meter["needle_hsv_upper"], list)


def test_blue_meter_template_documents_custom_needle_hsv_range():
    meters_path = PROJECT_ROOT / "docs" / "pilot-a01-meters-blue-pointer.example.json"
    meters = json.loads(meters_path.read_text(encoding="utf-8"))

    assert meters
    meter = meters[0]
    assert meter["needle_hsv_lower"] == [100, 80, 80]
    assert meter["needle_hsv_upper"] == [130, 255, 255]


def test_pointer_archetype_templates_document_expected_backends_and_profiles():
    round_pressure = json.loads(
        (PROJECT_ROOT / "docs" / "pilot-a01-meters-round-pressure-2_5mpa.example.json").read_text(encoding="utf-8")
    )[0]
    assert round_pressure["pointer_backend"] == "line_pointer"
    assert round_pressure["needle_hsv_upper"] == [179, 150, 170]
    assert round_pressure["angle_calibration_points"] == []

    vacuum = json.loads(
        (PROJECT_ROOT / "docs" / "pilot-a01-meters-round-vacuum.example.json").read_text(encoding="utf-8")
    )[0]
    assert vacuum["pointer_backend"] == "line_pointer"
    assert vacuum["needle_hsv_upper"] == [179, 150, 160]

    voltmeter = json.loads(
        (PROJECT_ROOT / "docs" / "pilot-a01-meters-panel-voltmeter.example.json").read_text(encoding="utf-8")
    )[0]
    assert voltmeter["pointer_backend"] == "panel_pointer"
    assert voltmeter["panel_detection_profile"] == "upper_vertical"
    assert len(voltmeter["angle_calibration_points"]) == 5

    ammeter = json.loads(
        (PROJECT_ROOT / "docs" / "pilot-a01-meters-panel-ammeter.example.json").read_text(encoding="utf-8")
    )[0]
    assert ammeter["pointer_backend"] == "panel_pointer"
    assert ammeter["panel_detection_profile"] == "low_horizontal"
    assert len(ammeter["angle_calibration_points"]) == 5


def test_runbook_documents_template_validation_and_browser_smoke_flow():
    runbook = (PROJECT_ROOT / "docs" / "pilot-camera-acceptance-runbook.md").read_text(encoding="utf-8")

    assert "--validate-only" in runbook
    assert "run_pilot_scene_delivery.py" in runbook
    assert "browser_smoke_camera_scene_template.py" in runbook
    assert "replay_roi_samples.py" in runbook
    assert "pilot-a01-meters-blue-pointer.example.json" in runbook
    assert "失败时如何回滚" in runbook
