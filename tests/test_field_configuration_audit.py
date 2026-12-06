import json
from datetime import datetime

from backend.models.audio import AudioSource
from backend.models.camera import Camera, CameraConfig, CameraIndicator, CameraMeter, CameraROI, CameraSwitch
from backend.models.config import SystemConfig
from backend.models.sensor import Sensor, SensorType
from backend.services.database import DatabaseService
from scripts.field_configuration_audit import collect_field_configuration_audit


REQUIRED_AUDIO_CONDITIONS = [
    "day",
    "night",
    "no_load",
    "full_load",
    "pump_start_stop",
    "fan_start_stop",
    "air_conditioner_start_stop",
    "normal_inspection",
]


def _touch(tmp_path, relative_path):
    target = tmp_path / "config" / relative_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(relative_path, encoding="utf-8")
    return relative_path


def _write_complete_evidence_manifest(tmp_path, *, omit_roi_coverage=None, omit_negative_category=None):
    roi_records = []
    for roi_type, roi_id in [
        ("indicator", "run"),
        ("meter", "meter"),
        ("switch", "switch"),
        ("water_leak", "drain"),
    ]:
        samples = []
        for coverage in ["normal", "abnormal", "glare_or_occlusion", "low_light"]:
            if omit_roi_coverage == (roi_type, roi_id, coverage):
                continue
            samples.append(
                {
                    "coverage_class": coverage,
                    "path": _touch(tmp_path, f"evidence/{roi_type}-{roi_id}-{coverage}.txt"),
                    "source": "field",
                }
            )
        record = {
            "camera_id": "cam-a01",
            "roi_type": roi_type,
            "roi_id": roi_id,
            "samples": samples,
            "replay_report_path": _touch(tmp_path, f"evidence/{roi_type}-{roi_id}-replay.json"),
            "approval": {
                "decision": "approved",
                "approved_by": "site-reviewer",
                "approved_at": "2026-07-25T00:00:00+08:00",
                "record_path": _touch(tmp_path, f"evidence/{roi_type}-{roi_id}-approval.json"),
            },
        }
        if roi_type == "meter":
            record["meter_acceptance"] = {
                "perspective_correction": True,
                "geometry_calibrated": True,
                "mad_stability_filter": True,
                "closeup_camera_recommendation": "not_required",
            }
        roi_records.append(record)
    negative_samples = []
    for category in ["reflection", "lighting", "steam", "passing_person", "compression_noise", "low_light"]:
        if omit_negative_category == category:
            continue
        negative_samples.append(
            {
                "category": category,
                "path": _touch(tmp_path, f"evidence/negative-{category}.txt"),
                "source": "field",
            }
        )
    manifest = {
        "schema_version": "field-evidence-manifest.v1",
        "roi_evidence": roi_records,
        "camera_negative_libraries": [{"camera_id": "cam-a01", "samples": negative_samples}],
    }
    manifest_path = tmp_path / "config" / "field-evidence-manifest.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    return manifest_path


def test_field_configuration_audit_reports_missing_site_calibration(tmp_path):
    config_path = tmp_path / "config" / "system.json"
    config_path.parent.mkdir(parents=True)
    SystemConfig(db_path="./data/monitor.db").save(str(config_path))
    db = DatabaseService(str(tmp_path / "data" / "monitor.db"))
    camera = Camera(
        id="cam-a01",
        name="A01 cabinet",
        ip="10.0.0.1",
        config=CameraConfig(detect_types=["fire", "smoke"]),
        indicators=[CameraIndicator(id="run", name="Run", x=0, y=0, width=10, height=10)],
        meters=[CameraMeter(id="meter", name="Meter", x=0, y=0, width=10, height=10, meter_type="analog")],
        switches=[CameraSwitch(id="switch", name="Auto", x=0, y=0, width=10, height=10)],
    )
    db.save_camera(camera)
    db.save_sensor(Sensor(id="temp", name="Temperature", sensor_type=SensorType.TEMPERATURE, device_serial="s-1"))
    db.save_audio_source(AudioSource(id="pump-audio", name="Pump audio"))

    result = collect_field_configuration_audit(config_path=config_path)

    assert result["ready"] is False
    items = {item["id"]: item for item in result["items"]}
    assert "fire_min_area_ratio" in items["camera:cam-a01:fire-smoke"]["missing"]
    assert "hsv_calibrated" in items["indicator:cam-a01:run"]["missing"]
    assert "at_least_two_angle_calibration_points" in items["meter:cam-a01:meter"]["missing"]
    assert "state_hold_seconds" in items["switch:cam-a01:switch"]["missing"]
    assert "calibration_version/calibrated_at" in items["sensor:temp"]["missing"]
    assert any(
        str(item).startswith("confirmed_normal_baseline_duration_seconds>=1800")
        for item in items["audio:pump-audio"]["missing"]
    )


def test_field_configuration_audit_accepts_complete_calibrated_configuration(tmp_path):
    config_path = tmp_path / "config" / "system.json"
    config_path.parent.mkdir(parents=True)
    SystemConfig(db_path="./data/monitor.db").save(str(config_path))
    db = DatabaseService(str(tmp_path / "data" / "monitor.db"))
    camera = Camera(
        id="cam-a01",
        name="A01 cabinet",
        ip="10.0.0.1",
        config=CameraConfig(
            detect_types=["fire", "smoke"],
            enable_roi_diagnostics=True,
            fire_min_area_ratio=0.01,
            smoke_min_area_ratio=0.01,
            fire_smoke_day_night_profiles={"enabled": True, "day": {}, "night": {}},
        ),
        rois=[CameraROI(id="drain", name="Drain", type="water_leak", x=0, y=0, width=10, height=10)],
        indicators=[CameraIndicator(id="run", name="Run", x=0, y=0, width=10, height=10, hsv_calibrated=True, brightness_on_threshold=120, brightness_off_threshold=80, blink_enabled=True, blink_min_hz=0.5, blink_max_hz=3.0)],
        meters=[CameraMeter(id="meter", name="Meter", x=0, y=0, width=10, height=10, meter_type="analog", center_x=5, center_y=5, dial_radius=4, angle_min=-90, angle_max=90, angle_calibration_points=[{"angle": -90, "value": 0}, {"angle": 90, "value": 100}], needle_hsv_lower=[0, 50, 50], needle_hsv_upper=[10, 255, 255], pointer_min_confidence=0.7, meter_stability_window=5, meter_mad_multiplier=3.0, perspective_points=[{"x": 0, "y": 0}, {"x": 10, "y": 0}, {"x": 10, "y": 10}, {"x": 0, "y": 10}])],
        switches=[CameraSwitch(id="switch", name="Auto", x=0, y=0, width=10, height=10, center_x=5, center_y=5, states=[{"name": "auto", "angle_min": 80, "angle_max": 100}], min_confidence=0.7, min_confidence_margin=0.2, state_confirmation_window=5, state_confirmation_required=3, state_hold_seconds=2)],
    )
    db.save_camera(camera)
    db.save_sensor(Sensor(id="temp", name="Temperature", sensor_type=SensorType.TEMPERATURE, device_serial="s-1", physical_min_value=-20, physical_max_value=80, max_change_per_minute_override=10, calibration_version="2026-q3", calibrated_at=datetime.now(), register_mapping_quality="verified"))
    db.save_audio_source(AudioSource(id="pump-audio", name="Pump audio", baseline_status="ready", baseline_profile={"operating_profiles": {condition: {"capture_duration_seconds": 1800, "confirmed_normal": True} for condition in REQUIRED_AUDIO_CONDITIONS}}, warning_threshold=2.0, critical_threshold=3.0))
    _write_complete_evidence_manifest(tmp_path)

    result = collect_field_configuration_audit(config_path=config_path)

    assert result["ready"] is True
    assert result["summary"] == {"pass": 7, "external_required": 0, "total": 7}


def test_field_configuration_audit_blocks_complete_configuration_without_field_evidence(tmp_path):
    config_path = tmp_path / "config" / "system.json"
    config_path.parent.mkdir(parents=True)
    SystemConfig(db_path="./data/monitor.db").save(str(config_path))
    db = DatabaseService(str(tmp_path / "data" / "monitor.db"))
    db.save_camera(
        Camera(
            id="cam-a01",
            name="A01 cabinet",
            ip="10.0.0.1",
            config=CameraConfig(detect_types=["fire"], enable_roi_diagnostics=True, fire_min_area_ratio=0.01),
            indicators=[CameraIndicator(id="run", name="Run", x=0, y=0, width=10, height=10, hsv_calibrated=True, brightness_on_threshold=120, brightness_off_threshold=80, blink_enabled=True, blink_min_hz=0.5, blink_max_hz=3.0)],
        )
    )

    result = collect_field_configuration_audit(config_path=config_path)
    items = {item["id"]: item for item in result["items"]}

    assert result["ready"] is False
    assert "field_evidence_manifest" in items["camera:cam-a01:fire-smoke"]["missing"]
    assert "field_evidence_manifest" in items["indicator:cam-a01:run"]["missing"]


def test_field_configuration_audit_blocks_missing_roi_sample_coverage(tmp_path):
    config_path = tmp_path / "config" / "system.json"
    config_path.parent.mkdir(parents=True)
    SystemConfig(db_path="./data/monitor.db").save(str(config_path))
    db = DatabaseService(str(tmp_path / "data" / "monitor.db"))
    db.save_camera(
        Camera(
            id="cam-a01",
            name="A01 cabinet",
            ip="10.0.0.1",
            config=CameraConfig(detect_types=[]),
            indicators=[CameraIndicator(id="run", name="Run", x=0, y=0, width=10, height=10, hsv_calibrated=True, brightness_on_threshold=120, brightness_off_threshold=80, blink_enabled=True, blink_min_hz=0.5, blink_max_hz=3.0)],
        )
    )
    _write_complete_evidence_manifest(tmp_path, omit_roi_coverage=("indicator", "run", "low_light"))

    result = collect_field_configuration_audit(config_path=config_path)
    item = next(item for item in result["items"] if item["id"] == "indicator:cam-a01:run")

    assert result["ready"] is False
    assert "sample_coverage:low_light" in item["missing"]


def test_field_configuration_audit_blocks_missing_fire_smoke_negative_category(tmp_path):
    config_path = tmp_path / "config" / "system.json"
    config_path.parent.mkdir(parents=True)
    SystemConfig(db_path="./data/monitor.db").save(str(config_path))
    db = DatabaseService(str(tmp_path / "data" / "monitor.db"))
    db.save_camera(
        Camera(
            id="cam-a01",
            name="A01 cabinet",
            ip="10.0.0.1",
            config=CameraConfig(detect_types=["fire"], enable_roi_diagnostics=True, fire_min_area_ratio=0.01),
        )
    )
    _write_complete_evidence_manifest(tmp_path, omit_negative_category="steam")

    result = collect_field_configuration_audit(config_path=config_path)
    item = next(item for item in result["items"] if item["id"] == "camera:cam-a01:fire-smoke")

    assert result["ready"] is False
    assert "fire_smoke_negative:steam" in item["missing"]


def test_field_configuration_audit_excludes_e2e_fixtures_from_field_gate(tmp_path):
    config_path = tmp_path / "config" / "system.json"
    config_path.parent.mkdir(parents=True)
    SystemConfig(db_path="./data/monitor.db").save(str(config_path))
    db = DatabaseService(str(tmp_path / "data" / "monitor.db"))
    db.save_camera(Camera(id="site-e2e-camera", name="site-e2e-camera", ip="10.0.0.2", config=CameraConfig(detect_types=["fire"])))

    result = collect_field_configuration_audit(config_path=config_path)

    assert result["ready"] is True
    assert result["summary"] == {"pass": 0, "external_required": 0, "excluded": 1, "total": 1}
    assert result["items"][0]["status"] == "excluded"
