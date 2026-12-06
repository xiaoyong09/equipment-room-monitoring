import os
import tempfile

import cv2
import numpy as np
from fastapi.testclient import TestClient

import main as main_module
from backend.models.config import SystemConfig
from backend.services.alarm_service import AlarmService
from backend.services.camera_service import CameraService
from backend.services.database import DatabaseService


def test_indicator_config_endpoint_exists():
    with tempfile.TemporaryDirectory() as temp_dir:
        os.environ["MONITOR_CONFIG_PATH"] = os.path.join(temp_dir, "system.json")
        db_path = os.path.join(temp_dir, "monitor.db")
        db = DatabaseService(db_path)
        alarm_service = AlarmService(db)
        system_config = SystemConfig.load(os.environ["MONITOR_CONFIG_PATH"])
        main_module.db_service = db
        main_module.alarm_service = alarm_service
        main_module.camera_service = CameraService(db, alarm_service, system_config=system_config)
        main_module.config = system_config
        client = TestClient(main_module.app)
        created = client.post("/api/cameras", json={"name": "cam", "ip": "1.1.1.1"})
        assert created.status_code == 200
        camera_id = created.json()["id"]

        resp = client.post(f"/api/cameras/{camera_id}/indicators", json=[{
            "id": "i1",
            "name": "ROI 1",
            "x": 1,
            "y": 2,
            "width": 3,
            "height": 4,
            "hsv_lower": [15, 80, 70],
            "hsv_upper": [40, 255, 255],
            "calibration_version": "field-color:yellow",
            "threshold_min": 0,
            "threshold_max": 1
        }])
        assert resp.status_code == 200

        fetched = client.get(f"/api/cameras/{camera_id}")
        assert fetched.status_code == 200
        body = fetched.json()
        assert len(body.get("indicators", [])) == 1
        indicator_roi = next(item for item in body.get("rois", []) if item["type"] == "indicator")
        assert indicator_roi["config"]["hsv_lower"] == [15, 80, 70]
        assert indicator_roi["config"]["calibration_version"] == "field-color:yellow"


def test_switch_config_endpoint_and_roi_preview_include_switches():
    with tempfile.TemporaryDirectory() as temp_dir:
        os.environ["MONITOR_CONFIG_PATH"] = os.path.join(temp_dir, "system.json")
        db_path = os.path.join(temp_dir, "monitor.db")
        db = DatabaseService(db_path)
        alarm_service = AlarmService(db)
        system_config = SystemConfig.load(os.environ["MONITOR_CONFIG_PATH"])
        main_module.db_service = db
        main_module.alarm_service = alarm_service
        main_module.camera_service = CameraService(db, alarm_service, system_config=system_config)
        main_module.config = system_config
        client = TestClient(main_module.app)
        created = client.post("/api/cameras", json={"name": "cam", "ip": "1.1.1.1"})
        assert created.status_code == 200
        camera_id = created.json()["id"]

        updated = client.put(
            f"/api/cameras/{camera_id}",
            json={
                "config": {
                    "scene_name": "A01进线柜",
                    "cabinet_name": "1号低压进线柜",
                    "primary_task": "cabinet-status",
                    "cabinet_template_category": "pump_control",
                    "scene_notes": "聚焦转换开关",
                }
            },
        )
        assert updated.status_code == 200

        resp = client.post(
            f"/api/cameras/{camera_id}/switches",
            json=[
                {
                    "id": "s1",
                    "name": "转换开关",
                    "x": 11,
                    "y": 12,
                    "width": 13,
                    "height": 14,
                    "switch_type": "selector",
                    "detect_mode": "angle",
                    "states": [
                        {"code": "auto", "label": "自动", "angle": 90.0},
                        {"code": "manual", "label": "手动", "angle": 270.0},
                    ],
                    "normal_state": "auto",
                    "label_hint": "自动/手动",
                }
            ],
        )
        assert resp.status_code == 200

        fetched = client.get(f"/api/cameras/{camera_id}")
        assert fetched.status_code == 200
        body = fetched.json()
        assert body["config"]["scene_name"] == "A01进线柜"
        assert body["config"]["cabinet_template_category"] == "pump_control"
        assert len(body.get("switches", [])) == 1
        assert body["switches"][0]["switch_type"] == "selector"

        preview = client.post(
            f"/api/cameras/{camera_id}/roi-preview",
            json={
                "indicators": [],
                "meters": [],
                "switches": [
                    {
                        "id": "draft-switch-1",
                        "name": "草稿开关",
                        "x": 21,
                        "y": 22,
                        "width": 23,
                        "height": 24,
                        "switch_type": "breaker",
                        "detect_mode": "endpoint",
                        "states": [
                            {"code": "on", "label": "合", "y": 0.1},
                            {"code": "off", "label": "分", "y": 0.9},
                        ],
                    }
                ],
            },
        )
        assert preview.status_code == 200
        assert preview.json()["switches"][0]["detect_mode"] == "endpoint"


def test_digital_meter_config_persists_and_hot_applies_runtime():
    with tempfile.TemporaryDirectory() as temp_dir:
        os.environ["MONITOR_CONFIG_PATH"] = os.path.join(temp_dir, "system.json")
        db_path = os.path.join(temp_dir, "monitor.db")
        db = DatabaseService(db_path)
        alarm_service = AlarmService(db)
        system_config = SystemConfig.load(os.environ["MONITOR_CONFIG_PATH"])
        main_module.db_service = db
        main_module.alarm_service = alarm_service
        main_module.camera_service = CameraService(db, alarm_service, system_config=system_config)
        main_module.config = system_config
        client = TestClient(main_module.app)

        created = client.post("/api/cameras", json={"name": "cam", "ip": "1.1.1.1"})
        assert created.status_code == 200
        camera_id = created.json()["id"]
        camera = main_module.camera_service.get_camera(camera_id)

        fake_processor = type(
            "FakeProcessor",
            (),
            {
                "config": type(
                    "Config",
                    (),
                    {
                        "stream_url": camera.get_stream_url(use_sub=True),
                        "use_sub_stream": True,
                    },
                )(),
                "model": object(),
                "fire_smoke_model": None,
                "updated": [],
                "update_config": lambda self, **kwargs: self.updated.append(kwargs),
            },
        )()
        main_module.camera_service._processors[camera_id] = fake_processor

        response = client.post(
            f"/api/cameras/{camera_id}/meters",
            json=[
                {
                    "id": "digital-1",
                    "name": "Digital Meter",
                    "x": 5,
                    "y": 6,
                    "width": 70,
                    "height": 24,
                    "meter_type": "digital",
                    "pointer_backend": "line_pointer",
                    "digital_decimal_places": 1,
                    "digital_scale": 0.1,
                    "digital_offset": 2.0,
                    "digital_polarity": "bright",
                    "digital_min_digits": 3,
                    "digital_max_digits": 4,
                    "digital_value_min": 360,
                    "digital_value_max": 430,
                    "digital_require_decimal_point": False,
                    "digital_forbid_decimal_point": True,
                    "digital_forbidden_patterns": ["double-dot"],
                    "digital_display_crop_required": True,
                    "digital_display_crop_x": 0.1,
                    "digital_display_crop_y": 0.2,
                    "digital_display_crop_width": 0.7,
                    "digital_display_crop_height": 0.5,
                    "meter_max_delta": 20,
                    "meter_max_change_ratio": 0.1,
                    "meter_mad_multiplier": 3.0,
                    "meter_mad_min_delta": 1.0,
                    "meter_stability_window": 7,
                    "meter_hold_last_good_frames": 4,
                    "perspective_points": [
                        {"x": 0.0, "y": 0.0},
                        {"x": 1.0, "y": 0.0},
                        {"x": 1.0, "y": 1.0},
                        {"x": 0.0, "y": 1.0},
                    ],
                    "min_roi_width_px": 120,
                    "min_roi_height_px": 60,
                    "closeup_required": True,
                    "dedicated_closeup_camera_id": "cam-close-1",
                    "ocr_enabled": True,
                    "ocr_backend": "external_command",
                    "ocr_min_confidence": 0.72,
                    "ocr_command": ["python", "scripts/digital_meter_ocr.py", "{image}"],
                    "ocr_timeout_seconds": 9.0,
                }
            ],
        )

        assert response.status_code == 200
        assert fake_processor.updated[-1]["meters"][0]["meter_type"] == "digital"
        assert fake_processor.updated[-1]["meters"][0]["pointer_backend"] == "line_pointer"
        assert fake_processor.updated[-1]["meters"][0]["digital_decimal_places"] == 1
        assert fake_processor.updated[-1]["meters"][0]["digital_scale"] == 0.1
        assert fake_processor.updated[-1]["meters"][0]["digital_offset"] == 2.0
        assert fake_processor.updated[-1]["meters"][0]["digital_polarity"] == "bright"
        assert fake_processor.updated[-1]["meters"][0]["digital_min_digits"] == 3
        assert fake_processor.updated[-1]["meters"][0]["digital_max_digits"] == 4
        assert fake_processor.updated[-1]["meters"][0]["digital_value_min"] == 360
        assert fake_processor.updated[-1]["meters"][0]["digital_value_max"] == 430
        assert fake_processor.updated[-1]["meters"][0]["digital_require_decimal_point"] is False
        assert fake_processor.updated[-1]["meters"][0]["digital_forbid_decimal_point"] is True
        assert fake_processor.updated[-1]["meters"][0]["digital_forbidden_patterns"] == ["double-dot"]
        assert fake_processor.updated[-1]["meters"][0]["digital_display_crop_required"] is True
        assert fake_processor.updated[-1]["meters"][0]["digital_display_crop_x"] == 0.1
        assert fake_processor.updated[-1]["meters"][0]["digital_display_crop_y"] == 0.2
        assert fake_processor.updated[-1]["meters"][0]["digital_display_crop_width"] == 0.7
        assert fake_processor.updated[-1]["meters"][0]["digital_display_crop_height"] == 0.5
        assert fake_processor.updated[-1]["meters"][0]["meter_max_delta"] == 20
        assert fake_processor.updated[-1]["meters"][0]["meter_max_change_ratio"] == 0.1
        assert fake_processor.updated[-1]["meters"][0]["meter_mad_multiplier"] == 3.0
        assert fake_processor.updated[-1]["meters"][0]["meter_mad_min_delta"] == 1.0
        assert fake_processor.updated[-1]["meters"][0]["meter_stability_window"] == 7
        assert fake_processor.updated[-1]["meters"][0]["meter_hold_last_good_frames"] == 4
        assert fake_processor.updated[-1]["meters"][0]["perspective_points"][0] == {"x": 0.0, "y": 0.0}
        assert fake_processor.updated[-1]["meters"][0]["min_roi_width_px"] == 120
        assert fake_processor.updated[-1]["meters"][0]["min_roi_height_px"] == 60
        assert fake_processor.updated[-1]["meters"][0]["closeup_required"] is True
        assert fake_processor.updated[-1]["meters"][0]["dedicated_closeup_camera_id"] == "cam-close-1"
        assert fake_processor.updated[-1]["meters"][0]["ocr_enabled"] is True
        assert fake_processor.updated[-1]["meters"][0]["ocr_backend"] == "external_command"
        assert fake_processor.updated[-1]["meters"][0]["ocr_min_confidence"] == 0.72
        assert fake_processor.updated[-1]["meters"][0]["ocr_command"] == ["python", "scripts/digital_meter_ocr.py", "{image}"]
        assert fake_processor.updated[-1]["meters"][0]["ocr_timeout_seconds"] == 9.0

        fetched = client.get(f"/api/cameras/{camera_id}")
        assert fetched.status_code == 200
        meter = fetched.json()["meters"][0]
        assert meter["meter_type"] == "digital"
        assert meter["pointer_backend"] == "line_pointer"
        assert meter["digital_decimal_places"] == 1
        assert meter["digital_scale"] == 0.1
        assert meter["digital_offset"] == 2.0
        assert meter["digital_polarity"] == "bright"
        assert meter["digital_min_digits"] == 3
        assert meter["digital_max_digits"] == 4
        assert meter["digital_value_min"] == 360
        assert meter["digital_value_max"] == 430
        assert meter["digital_require_decimal_point"] is False
        assert meter["digital_forbid_decimal_point"] is True
        assert meter["digital_forbidden_patterns"] == ["double-dot"]
        assert meter["digital_display_crop_required"] is True
        assert meter["digital_display_crop_x"] == 0.1
        assert meter["digital_display_crop_y"] == 0.2
        assert meter["digital_display_crop_width"] == 0.7
        assert meter["digital_display_crop_height"] == 0.5
        assert meter["meter_max_delta"] == 20
        assert meter["meter_max_change_ratio"] == 0.1
        assert meter["meter_mad_multiplier"] == 3.0
        assert meter["meter_mad_min_delta"] == 1.0
        assert meter["meter_stability_window"] == 7
        assert meter["meter_hold_last_good_frames"] == 4
        assert meter["perspective_points"][0] == {"x": 0.0, "y": 0.0}
        assert meter["min_roi_width_px"] == 120
        assert meter["min_roi_height_px"] == 60
        assert meter["closeup_required"] is True
        assert meter["dedicated_closeup_camera_id"] == "cam-close-1"
        assert meter["ocr_enabled"] is True
        assert meter["ocr_backend"] == "external_command"
        assert meter["ocr_min_confidence"] == 0.72
        assert meter["ocr_command"] == ["python", "scripts/digital_meter_ocr.py", "{image}"]
        assert meter["ocr_timeout_seconds"] == 9.0


def test_analog_meter_scale_calibration_persists_and_hot_applies_runtime():
    with tempfile.TemporaryDirectory() as temp_dir:
        os.environ["MONITOR_CONFIG_PATH"] = os.path.join(temp_dir, "system.json")
        db_path = os.path.join(temp_dir, "monitor.db")
        db = DatabaseService(db_path)
        alarm_service = AlarmService(db)
        system_config = SystemConfig.load(os.environ["MONITOR_CONFIG_PATH"])
        main_module.db_service = db
        main_module.alarm_service = alarm_service
        main_module.camera_service = CameraService(db, alarm_service, system_config=system_config)
        main_module.config = system_config
        client = TestClient(main_module.app)

        created = client.post("/api/cameras", json={"name": "cam", "ip": "1.1.1.1"})
        assert created.status_code == 200
        camera_id = created.json()["id"]
        camera = main_module.camera_service.get_camera(camera_id)

        fake_processor = type(
            "FakeProcessor",
            (),
            {
                "config": type(
                    "Config",
                    (),
                    {
                        "stream_url": camera.get_stream_url(use_sub=True),
                        "use_sub_stream": True,
                    },
                )(),
                "model": object(),
                "fire_smoke_model": None,
                "updated": [],
                "update_config": lambda self, **kwargs: self.updated.append(kwargs),
            },
        )()
        main_module.camera_service._processors[camera_id] = fake_processor

        calibration_points = [
            {"angle": -135.0, "value": 0.0},
            {"angle": -67.5, "value": 125.0},
            {"angle": 0.0, "value": 250.0},
            {"angle": 67.5, "value": 375.0},
            {"angle": 135.0, "value": 500.0},
        ]
        response = client.post(
            f"/api/cameras/{camera_id}/meters",
            json=[
                {
                    "id": "square-voltage",
                    "name": "Square Voltage Meter",
                    "x": 5,
                    "y": 6,
                    "width": 70,
                    "height": 70,
                    "meter_type": "analog",
                    "pointer_backend": "panel_analog_pointer",
                    "panel_detection_profile": "square_voltage",
                    "scale_calibration_enabled": True,
                    "scale_calibration_mode": "minor",
                    "scale_major_divisions": 10,
                    "scale_minor_per_major": 5,
                    "scale_value_per_major": 50.0,
                    "angle_calibration_points": calibration_points,
                }
            ],
        )

        assert response.status_code == 200
        runtime_meter = fake_processor.updated[-1]["meters"][0]
        assert runtime_meter["panel_detection_profile"] == "square_voltage"
        assert runtime_meter["scale_calibration_enabled"] is True
        assert runtime_meter["scale_calibration_mode"] == "minor"
        assert runtime_meter["scale_major_divisions"] == 10
        assert runtime_meter["scale_minor_per_major"] == 5
        assert runtime_meter["scale_value_per_major"] == 50.0
        assert runtime_meter["angle_calibration_points"] == calibration_points

        fetched = client.get(f"/api/cameras/{camera_id}")
        assert fetched.status_code == 200
        meter = fetched.json()["meters"][0]
        assert meter["panel_detection_profile"] == "square_voltage"
        assert meter["scale_calibration_enabled"] is True
        assert meter["scale_calibration_mode"] == "minor"
        assert meter["scale_major_divisions"] == 10
        assert meter["scale_minor_per_major"] == 5
        assert meter["scale_value_per_major"] == 50.0
        assert meter["angle_calibration_points"] == calibration_points


def test_roi_alarm_rules_persist_and_hot_apply_runtime_config():
    with tempfile.TemporaryDirectory() as temp_dir:
        os.environ["MONITOR_CONFIG_PATH"] = os.path.join(temp_dir, "system.json")
        db_path = os.path.join(temp_dir, "monitor.db")
        db = DatabaseService(db_path)
        alarm_service = AlarmService(db)
        system_config = SystemConfig.load(os.environ["MONITOR_CONFIG_PATH"])
        main_module.db_service = db
        main_module.alarm_service = alarm_service
        main_module.camera_service = CameraService(db, alarm_service, system_config=system_config)
        main_module.config = system_config
        client = TestClient(main_module.app)

        created = client.post("/api/cameras", json={"name": "cam", "ip": "1.1.1.1"})
        assert created.status_code == 200
        camera_id = created.json()["id"]
        camera = main_module.camera_service.get_camera(camera_id)

        fake_processor = type(
            "FakeProcessor",
            (),
            {
                "config": type(
                    "Config",
                    (),
                    {
                        "stream_url": camera.get_stream_url(use_sub=True),
                        "use_sub_stream": True,
                    },
                )(),
                "model": object(),
                "fire_smoke_model": None,
                "updated": [],
                "update_config": lambda self, **kwargs: self.updated.append(kwargs),
            },
        )()
        main_module.camera_service._processors[camera_id] = fake_processor

        indicator_rules = [
            {
                "id": "indicator-fault-on",
                "name": "Fault light on",
                "condition": "state_is",
                "state": "on",
                "severity": "critical",
                "message": "Fault indicator is on.",
                "enabled": True,
            }
        ]
        meter_rules = [
            {
                "id": "meter-high-pressure",
                "name": "Pressure high",
                "condition": "value_gt",
                "threshold": 80,
                "severity": "error",
                "message": "Pressure is above limit.",
                "enabled": True,
            }
        ]
        switch_rules = [
            {
                "id": "switch-stop",
                "name": "Switch stopped",
                "condition": "state_is",
                "state": "stop",
                "severity": "critical",
                "message": "Selector is in stop.",
                "enabled": True,
            }
        ]

        indicator_response = client.post(
            f"/api/cameras/{camera_id}/indicators",
            json=[
                {
                    "id": "i1",
                    "name": "Fault Light",
                    "x": 1,
                    "y": 2,
                    "width": 3,
                    "height": 4,
                    "brightness_on_threshold": 150,
                    "brightness_off_threshold": 95,
                    "blink_window_frames": 16,
                    "abnormal_confirmation_frames": 3,
                    "active_region_shape": "ellipse",
                    "active_region_ratio": 0.72,
                    "alarm_rules": indicator_rules,
                }
            ],
        )
        assert indicator_response.status_code == 200
        assert fake_processor.updated[-1]["indicators"][0]["alarm_rules"] == indicator_rules
        runtime_indicator = fake_processor.updated[-1]["indicators"][0]
        assert runtime_indicator["brightness_on_threshold"] == 150
        assert runtime_indicator["brightness_off_threshold"] == 95
        assert runtime_indicator["blink_window_frames"] == 16
        assert runtime_indicator["abnormal_confirmation_frames"] == 3
        assert runtime_indicator["active_region_shape"] == "ellipse"
        assert runtime_indicator["active_region_ratio"] == 0.72

        meter_response = client.post(
            f"/api/cameras/{camera_id}/meters",
            json=[
                {
                    "id": "m1",
                    "name": "Pressure",
                    "x": 5,
                    "y": 6,
                    "width": 7,
                    "height": 8,
                    "meter_type": "analog",
                    "alarm_rules": meter_rules,
                }
            ],
        )
        assert meter_response.status_code == 200
        assert fake_processor.updated[-1]["meters"][0]["alarm_rules"] == meter_rules

        switch_response = client.post(
            f"/api/cameras/{camera_id}/switches",
            json=[
                {
                    "id": "s1",
                    "name": "Selector",
                    "x": 9,
                    "y": 10,
                    "width": 11,
                    "height": 12,
                    "states": [
                        {"code": "auto", "label": "Auto", "angle": 90.0},
                        {"code": "stop", "label": "Stop", "angle": 180.0},
                    ],
                    "normal_state": "auto",
                    "min_confidence_margin": 0.2,
                    "state_confirmation_window": 5,
                    "state_confirmation_required": 3,
                    "state_hold_seconds": 2.0,
                    "electrical_sensor_id": "aux-1",
                    "electrical_state_map": {"1": "auto", "0": "stop"},
                    "electrical_preferred": True,
                    "alarm_rules": switch_rules,
                }
            ],
        )
        assert switch_response.status_code == 200
        assert fake_processor.updated[-1]["switches"][0]["alarm_rules"] == switch_rules
        runtime_switch = fake_processor.updated[-1]["switches"][0]
        assert runtime_switch["min_confidence_margin"] == 0.2
        assert runtime_switch["state_confirmation_window"] == 5
        assert runtime_switch["state_confirmation_required"] == 3
        assert runtime_switch["state_hold_seconds"] == 2.0
        assert runtime_switch["electrical_sensor_id"] == "aux-1"
        assert runtime_switch["electrical_state_map"] == {"1": "auto", "0": "stop"}
        assert runtime_switch["electrical_preferred"] is True

        fetched = client.get(f"/api/cameras/{camera_id}")
        assert fetched.status_code == 200
        body = fetched.json()
        assert body["indicators"][0]["alarm_rules"] == indicator_rules
        assert body["meters"][0]["alarm_rules"] == meter_rules
        assert body["switches"][0]["alarm_rules"] == switch_rules
        assert body["indicators"][0]["brightness_on_threshold"] == 150
        assert body["indicators"][0]["brightness_off_threshold"] == 95
        assert body["indicators"][0]["blink_window_frames"] == 16
        assert body["indicators"][0]["abnormal_confirmation_frames"] == 3
        assert body["indicators"][0]["active_region_shape"] == "ellipse"
        assert body["indicators"][0]["active_region_ratio"] == 0.72
        assert body["switches"][0]["min_confidence_margin"] == 0.2
        assert body["switches"][0]["state_confirmation_window"] == 5
        assert body["switches"][0]["state_confirmation_required"] == 3
        assert body["switches"][0]["state_hold_seconds"] == 2.0
        assert body["switches"][0]["electrical_sensor_id"] == "aux-1"
        assert body["switches"][0]["electrical_state_map"] == {"1": "auto", "0": "stop"}
        assert body["switches"][0]["electrical_preferred"] is True


def test_roi_alarm_rule_copy_applies_rules_only_and_preserves_target_calibration(client):
    source_created = client.post("/api/cameras", json={"name": "source-cabinet", "ip": "1.1.1.1"})
    target_created = client.post("/api/cameras", json={"name": "target-cabinet", "ip": "1.1.1.2"})
    assert source_created.status_code == 200
    assert target_created.status_code == 200
    source_id = source_created.json()["id"]
    target_id = target_created.json()["id"]

    source_indicator_rules = [
        {
            "id": "run-not-on",
            "name": "Run lamp not on",
            "condition": "state_not",
            "state": "on",
            "severity": "warning",
            "enabled": True,
        }
    ]
    source_meter_rules = [
        {
            "id": "current-high",
            "name": "Current high",
            "condition": "value_gt",
            "threshold": 90,
            "severity": "critical",
            "enabled": True,
        }
    ]
    source_switch_rules = [
        {
            "id": "mode-not-auto",
            "name": "Mode not auto",
            "condition": "state_not",
            "state": "auto",
            "severity": "warning",
            "enabled": True,
        }
    ]
    existing_target_rule = [
        {
            "id": "local-fault-rule",
            "name": "Local fault rule",
            "condition": "state_is",
            "state": "on",
            "severity": "critical",
            "enabled": True,
        }
    ]

    assert client.post(
        f"/api/cameras/{source_id}/indicators",
        json=[
            {
                "id": "run",
                "name": "Run Lamp",
                "x": 10,
                "y": 11,
                "width": 12,
                "height": 13,
                "alarm_rules": source_indicator_rules,
            },
            {
                "id": "fault",
                "name": "Fault Lamp",
                "x": 20,
                "y": 21,
                "width": 22,
                "height": 23,
                "alarm_rules": existing_target_rule,
            },
        ],
    ).status_code == 200
    assert client.post(
        f"/api/cameras/{source_id}/meters",
        json=[
            {
                "id": "current",
                "name": "Current Meter",
                "x": 30,
                "y": 31,
                "width": 32,
                "height": 33,
                "meter_type": "analog",
                "scale_min": 0,
                "scale_max": 100,
                "alarm_rules": source_meter_rules,
            }
        ],
    ).status_code == 200
    assert client.post(
        f"/api/cameras/{source_id}/switches",
        json=[
            {
                "id": "mode",
                "name": "Mode Switch",
                "x": 40,
                "y": 41,
                "width": 42,
                "height": 43,
                "center_x": 61,
                "center_y": 62,
                "states": [
                    {"code": "auto", "label": "Auto", "angle": 90},
                    {"code": "stop", "label": "Stop", "angle": 180},
                ],
                "normal_state": "auto",
                "alarm_rules": source_switch_rules,
            }
        ],
    ).status_code == 200

    assert client.post(
        f"/api/cameras/{target_id}/indicators",
        json=[
            {
                "id": "run",
                "name": "Run Lamp",
                "x": 110,
                "y": 111,
                "width": 112,
                "height": 113,
            },
            {
                "id": "fault-local",
                "name": "Fault Lamp",
                "x": 120,
                "y": 121,
                "width": 122,
                "height": 123,
                "alarm_rules": existing_target_rule,
            },
        ],
    ).status_code == 200
    assert client.post(
        f"/api/cameras/{target_id}/meters",
        json=[
            {
                "id": "current-local",
                "name": "Current Meter",
                "x": 130,
                "y": 131,
                "width": 132,
                "height": 133,
                "meter_type": "analog",
                "center_x": 188,
                "center_y": 189,
                "scale_min": 0,
                "scale_max": 200,
            }
        ],
    ).status_code == 200
    assert client.post(
        f"/api/cameras/{target_id}/switches",
        json=[
            {
                "id": "mode-local",
                "name": "Different Name",
                "x": 140,
                "y": 141,
                "width": 142,
                "height": 143,
                "center_x": 201,
                "center_y": 202,
                "states": [
                    {"code": "auto", "label": "Auto", "angle": 85},
                    {"code": "manual", "label": "Manual", "angle": 270},
                ],
                "normal_state": "auto",
            }
        ],
    ).status_code == 200

    response = client.post(
        f"/api/cameras/{source_id}/roi-alarm-rule-copy",
        json={"target_ids": [target_id]},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["copied"] == 1
    assert body["targets"][0]["camera_id"] == target_id
    assert body["targets"][0]["applied"] == 3
    assert body["targets"][0]["skipped_existing"] == 1
    assert body["targets"][0]["missing_match"] == 0

    fetched = client.get(f"/api/cameras/{target_id}")
    assert fetched.status_code == 200
    target = fetched.json()
    assert target["indicators"][0]["x"] == 110
    assert target["indicators"][0]["alarm_rules"] == source_indicator_rules
    assert target["indicators"][1]["alarm_rules"] == existing_target_rule
    assert target["meters"][0]["center_x"] == 188
    assert target["meters"][0]["scale_max"] == 200
    assert target["meters"][0]["alarm_rules"] == source_meter_rules
    assert target["switches"][0]["center_x"] == 201
    assert target["switches"][0]["states"][0]["angle"] == 85
    assert target["switches"][0]["alarm_rules"] == source_switch_rules


def test_roi_alarm_rule_copy_preview_reports_changes_without_persisting(client):
    source_created = client.post("/api/cameras", json={"name": "source-cabinet", "ip": "1.1.1.1"})
    target_created = client.post("/api/cameras", json={"name": "target-cabinet", "ip": "1.1.1.2"})
    assert source_created.status_code == 200
    assert target_created.status_code == 200
    source_id = source_created.json()["id"]
    target_id = target_created.json()["id"]

    source_rules = [
        {
            "id": "run-not-on",
            "name": "Run lamp not on",
            "condition": "state_not",
            "state": "on",
            "severity": "warning",
            "enabled": True,
        }
    ]
    assert client.post(
        f"/api/cameras/{source_id}/indicators",
        json=[
            {
                "id": "run",
                "name": "Run Lamp",
                "x": 10,
                "y": 11,
                "width": 12,
                "height": 13,
                "alarm_rules": source_rules,
            }
        ],
    ).status_code == 200
    assert client.post(
        f"/api/cameras/{target_id}/indicators",
        json=[
            {
                "id": "run",
                "name": "Run Lamp",
                "x": 110,
                "y": 111,
                "width": 112,
                "height": 113,
            }
        ],
    ).status_code == 200

    response = client.post(
        f"/api/cameras/{source_id}/roi-alarm-rule-copy-preview",
        json={"target_ids": [target_id]},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["dry_run"] is True
    assert body["copied"] == 1
    assert body["targets"][0]["status"] == "preview"
    assert body["targets"][0]["applied"] == 1
    assert body["targets"][0]["runtime_sync"] is None

    fetched = client.get(f"/api/cameras/{target_id}")
    assert fetched.status_code == 200
    target_indicator = fetched.json()["indicators"][0]
    assert target_indicator["x"] == 110
    assert target_indicator["alarm_rules"] == []


def test_roi_alarm_rule_copy_uses_manual_roi_mapping_for_unmatched_target(client):
    source_created = client.post("/api/cameras", json={"name": "source-cabinet", "ip": "1.1.1.1"})
    target_created = client.post("/api/cameras", json={"name": "target-cabinet", "ip": "1.1.1.2"})
    assert source_created.status_code == 200
    assert target_created.status_code == 200
    source_id = source_created.json()["id"]
    target_id = target_created.json()["id"]

    source_rules = [
        {
            "id": "run-not-on",
            "name": "Run lamp not on",
            "condition": "state_not",
            "state": "on",
            "severity": "warning",
            "enabled": True,
        }
    ]
    assert client.post(
        f"/api/cameras/{source_id}/indicators",
        json=[
            {
                "id": "unused-source",
                "name": "Unused Lamp",
                "x": 1,
                "y": 2,
                "width": 3,
                "height": 4,
            },
            {
                "id": "run-source",
                "name": "Run Lamp",
                "x": 10,
                "y": 11,
                "width": 12,
                "height": 13,
                "alarm_rules": source_rules,
            },
        ],
    ).status_code == 200
    assert client.post(
        f"/api/cameras/{target_id}/indicators",
        json=[
            {
                "id": "run-target",
                "name": "Running Local",
                "x": 110,
                "y": 111,
                "width": 112,
                "height": 113,
            }
        ],
    ).status_code == 200

    unmapped_preview = client.post(
        f"/api/cameras/{source_id}/roi-alarm-rule-copy-preview",
        json={"target_ids": [target_id]},
    )
    assert unmapped_preview.status_code == 200
    assert unmapped_preview.json()["targets"][0]["applied"] == 0
    assert unmapped_preview.json()["targets"][0]["missing_match"] == 1

    mapping_payload = {
        "target_ids": [target_id],
        "roi_mappings": {
            target_id: {
                "indicator": {
                    "run-source": "run-target"
                }
            }
        },
    }
    mapped_preview = client.post(
        f"/api/cameras/{source_id}/roi-alarm-rule-copy-preview",
        json=mapping_payload,
    )

    assert mapped_preview.status_code == 200
    preview_body = mapped_preview.json()
    assert preview_body["dry_run"] is True
    assert preview_body["copied"] == 1
    assert preview_body["targets"][0]["applied"] == 1
    assert preview_body["targets"][0]["missing_match"] == 0
    assert preview_body["targets"][0]["rows"][1]["match_source"] == "mapping"
    assert preview_body["targets"][0]["rows"][1]["source_roi_id"] == "run-source"
    assert preview_body["targets"][0]["rows"][1]["target_roi_id"] == "run-target"

    fetched_after_preview = client.get(f"/api/cameras/{target_id}")
    assert fetched_after_preview.status_code == 200
    assert fetched_after_preview.json()["indicators"][0]["alarm_rules"] == []

    copied = client.post(
        f"/api/cameras/{source_id}/roi-alarm-rule-copy",
        json=mapping_payload,
    )

    assert copied.status_code == 200
    copy_body = copied.json()
    assert copy_body["targets"][0]["applied"] == 1
    assert copy_body["targets"][0]["rows"][1]["match_source"] == "mapping"

    fetched = client.get(f"/api/cameras/{target_id}")
    assert fetched.status_code == 200
    target_indicator = fetched.json()["indicators"][0]
    assert target_indicator["x"] == 110
    assert target_indicator["width"] == 112
    assert target_indicator["alarm_rules"] == source_rules


def test_water_leak_roi_endpoint_persists_and_hot_applies_runtime():
    with tempfile.TemporaryDirectory() as temp_dir:
        os.environ["MONITOR_CONFIG_PATH"] = os.path.join(temp_dir, "system.json")
        db_path = os.path.join(temp_dir, "monitor.db")
        db = DatabaseService(db_path)
        alarm_service = AlarmService(db)
        system_config = SystemConfig.load(os.environ["MONITOR_CONFIG_PATH"])
        main_module.db_service = db
        main_module.alarm_service = alarm_service
        main_module.camera_service = CameraService(db, alarm_service, system_config=system_config)
        main_module.config = system_config
        client = TestClient(main_module.app)

        created = client.post("/api/cameras", json={"name": "cam", "ip": "1.1.1.1"})
        assert created.status_code == 200
        camera_id = created.json()["id"]
        camera = main_module.camera_service.get_camera(camera_id)

        fake_processor = type(
            "FakeProcessor",
            (),
            {
                "config": type(
                    "Config",
                    (),
                    {
                        "stream_url": camera.get_stream_url(use_sub=True),
                        "use_sub_stream": True,
                    },
                )(),
                "model": object(),
                "fire_smoke_model": None,
                "updated": [],
                "update_config": lambda self, **kwargs: self.updated.append(kwargs),
            },
        )()
        main_module.camera_service._processors[camera_id] = fake_processor

        response = client.post(
            f"/api/cameras/{camera_id}/water-leak-rois",
            json=[
                {
                    "id": "water-1",
                    "name": "Pump Floor",
                    "x": 10,
                    "y": 20,
                    "width": 30,
                    "height": 40,
                    "diff_threshold": 18,
                    "change_ratio_threshold": 0.25,
                    "alarm_severity": "critical",
                }
            ],
        )

        assert response.status_code == 200
        assert response.json()["runtime_sync"]["applied"] is True
        assert response.json()["runtime_sync"]["restart_required"] is False

        fetched = client.get(f"/api/cameras/{camera_id}")
        assert fetched.status_code == 200
        water_rois = [item for item in fetched.json().get("rois", []) if item.get("type") == "water_leak"]
        assert len(water_rois) == 1
        assert water_rois[0]["config"]["change_ratio_threshold"] == 0.25
        assert fake_processor.updated[-1]["water_leak_rois"][0]["diff_threshold"] == 18


def test_water_leak_roi_endpoint_uses_conservative_defaults(client):
    created = client.post("/api/cameras", json={"name": "cam", "ip": "1.1.1.1"})
    assert created.status_code == 200
    camera_id = created.json()["id"]

    response = client.post(
        f"/api/cameras/{camera_id}/water-leak-rois",
        json=[
            {
                "id": "water-1",
                "name": "Pump Floor",
                "x": 10,
                "y": 20,
                "width": 30,
                "height": 40,
            }
        ],
    )

    assert response.status_code == 200
    fetched = client.get(f"/api/cameras/{camera_id}")
    water_rois = [item for item in fetched.json().get("rois", []) if item.get("type") == "water_leak"]
    assert water_rois[0]["config"]["diff_threshold"] == 30
    assert water_rois[0]["config"]["change_ratio_threshold"] == 0.3


def test_water_leak_baseline_capture_persists_file_and_runtime_sync():
    with tempfile.TemporaryDirectory() as temp_dir:
        os.environ["MONITOR_CONFIG_PATH"] = os.path.join(temp_dir, "system.json")
        db_path = os.path.join(temp_dir, "monitor.db")
        db = DatabaseService(db_path)
        alarm_service = AlarmService(db)
        system_config = SystemConfig.load(os.environ["MONITOR_CONFIG_PATH"])
        system_config.backup_path = os.path.join(temp_dir, "backups")
        main_module.db_service = db
        main_module.alarm_service = alarm_service
        main_module.camera_service = CameraService(db, alarm_service, system_config=system_config)
        main_module.config = system_config
        client = TestClient(main_module.app)

        created = client.post("/api/cameras", json={"name": "cam", "ip": "1.1.1.1"})
        assert created.status_code == 200
        camera_id = created.json()["id"]
        camera = main_module.camera_service.get_camera(camera_id)

        fake_processor = type(
            "FakeProcessor",
            (),
            {
                "config": type(
                    "Config",
                    (),
                    {
                        "stream_url": camera.get_stream_url(use_sub=True),
                        "use_sub_stream": True,
                    },
                )(),
                "model": object(),
                "fire_smoke_model": None,
                "updated": [],
                "update_config": lambda self, **kwargs: self.updated.append(kwargs),
            },
        )()
        main_module.camera_service._processors[camera_id] = fake_processor

        setup_response = client.post(
            f"/api/cameras/{camera_id}/water-leak-rois",
            json=[
                {
                    "id": "water-1",
                    "name": "Pump Floor",
                    "x": 0,
                    "y": 0,
                    "width": 20,
                    "height": 20,
                    "diff_threshold": 18,
                    "change_ratio_threshold": 0.25,
                    "alarm_severity": "critical",
                }
            ],
        )
        assert setup_response.status_code == 200

        frame = np.zeros((20, 20, 3), dtype=np.uint8)
        ok, encoded = cv2.imencode(".jpg", frame)
        assert ok is True
        snapshot = encoded.tobytes()
        import base64

        main_module.camera_service.capture_snapshot = lambda _camera_id: base64.b64encode(snapshot).decode("ascii")

        response = client.post(f"/api/cameras/{camera_id}/water-leak-rois/water-1/baseline")

        assert response.status_code == 200
        assert response.json()["runtime_sync"]["applied"] is True
        assert response.json()["runtime_sync"]["restart_required"] is False

        fetched = client.get(f"/api/cameras/{camera_id}")
        assert fetched.status_code == 200
        water_roi = next(item for item in fetched.json().get("rois", []) if item.get("id") == "water-1")
        baseline_path = water_roi["config"]["baseline_image_path"]
        assert os.path.exists(baseline_path)
        assert water_roi["config"]["baseline_captured_at"]
        assert fake_processor.updated[-1]["water_leak_rois"][0]["baseline_image_path"] == baseline_path


def test_water_leak_roi_update_preserves_existing_baseline_metadata():
    with tempfile.TemporaryDirectory() as temp_dir:
        os.environ["MONITOR_CONFIG_PATH"] = os.path.join(temp_dir, "system.json")
        db_path = os.path.join(temp_dir, "monitor.db")
        db = DatabaseService(db_path)
        alarm_service = AlarmService(db)
        system_config = SystemConfig.load(os.environ["MONITOR_CONFIG_PATH"])
        main_module.db_service = db
        main_module.alarm_service = alarm_service
        main_module.camera_service = CameraService(db, alarm_service, system_config=system_config)
        main_module.config = system_config
        client = TestClient(main_module.app)

        created = client.post("/api/cameras", json={"name": "cam", "ip": "1.1.1.1"})
        assert created.status_code == 200
        camera_id = created.json()["id"]

        camera = main_module.camera_service.get_camera(camera_id)
        camera.rois = [
            main_module.CameraROI(
                id="water-1",
                name="Pump Floor",
                type="water_leak",
                x=10,
                y=20,
                width=30,
                height=40,
                enabled=True,
                config={
                    "diff_threshold": 18,
                    "change_ratio_threshold": 0.25,
                    "alarm_severity": "critical",
                    "baseline_image_path": os.path.join(temp_dir, "baseline.png"),
                    "baseline_captured_at": "2026-04-29T10:30:00",
                },
            )
        ]
        main_module.camera_service.update_camera(camera)

        response = client.post(
            f"/api/cameras/{camera_id}/water-leak-rois",
            json=[
                {
                    "id": "water-1",
                    "name": "Pump Floor",
                    "x": 10,
                    "y": 20,
                    "width": 30,
                    "height": 40,
                    "diff_threshold": 22,
                    "change_ratio_threshold": 0.35,
                    "alarm_severity": "warning",
                }
            ],
        )

        assert response.status_code == 200

        fetched = client.get(f"/api/cameras/{camera_id}")
        assert fetched.status_code == 200
        water_roi = next(item for item in fetched.json().get("rois", []) if item.get("id") == "water-1")
        assert water_roi["config"]["baseline_image_path"].endswith("baseline.png")
        assert water_roi["config"]["baseline_captured_at"] == "2026-04-29T10:30:00"
        assert water_roi["config"]["diff_threshold"] == 22


def test_water_leak_baseline_clear_removes_file_and_metadata():
    with tempfile.TemporaryDirectory() as temp_dir:
        os.environ["MONITOR_CONFIG_PATH"] = os.path.join(temp_dir, "system.json")
        db_path = os.path.join(temp_dir, "monitor.db")
        db = DatabaseService(db_path)
        alarm_service = AlarmService(db)
        system_config = SystemConfig.load(os.environ["MONITOR_CONFIG_PATH"])
        main_module.db_service = db
        main_module.alarm_service = alarm_service
        main_module.camera_service = CameraService(db, alarm_service, system_config=system_config)
        main_module.config = system_config
        client = TestClient(main_module.app)

        created = client.post("/api/cameras", json={"name": "cam", "ip": "1.1.1.1"})
        assert created.status_code == 200
        camera_id = created.json()["id"]
        camera = main_module.camera_service.get_camera(camera_id)

        baseline_path = os.path.join(temp_dir, "baseline.png")
        assert cv2.imwrite(baseline_path, np.zeros((10, 10), dtype=np.uint8))
        camera.rois = [
            main_module.CameraROI(
                id="water-1",
                name="Pump Floor",
                type="water_leak",
                x=10,
                y=20,
                width=30,
                height=40,
                enabled=True,
                config={
                    "diff_threshold": 18,
                    "change_ratio_threshold": 0.25,
                    "alarm_severity": "critical",
                    "baseline_image_path": baseline_path,
                    "baseline_captured_at": "2026-04-29T10:30:00",
                },
            )
        ]
        main_module.camera_service.update_camera(camera)

        fake_processor = type(
            "FakeProcessor",
            (),
            {
                "config": type(
                    "Config",
                    (),
                    {
                        "stream_url": camera.get_stream_url(use_sub=True),
                        "use_sub_stream": True,
                    },
                )(),
                "model": object(),
                "fire_smoke_model": None,
                "updated": [],
                "update_config": lambda self, **kwargs: self.updated.append(kwargs),
            },
        )()
        main_module.camera_service._processors[camera_id] = fake_processor

        response = client.delete(f"/api/cameras/{camera_id}/water-leak-rois/water-1/baseline")

        assert response.status_code == 200
        assert response.json()["runtime_sync"]["applied"] is True
        assert response.json()["runtime_sync"]["restart_required"] is False
        assert os.path.exists(baseline_path) is False

        fetched = client.get(f"/api/cameras/{camera_id}")
        assert fetched.status_code == 200
        water_roi = next(item for item in fetched.json().get("rois", []) if item.get("id") == "water-1")
        assert "baseline_image_path" not in water_roi["config"]
        assert "baseline_captured_at" not in water_roi["config"]
        assert fake_processor.updated[-1]["water_leak_rois"][0]["baseline_image_path"] == ""


def test_camera_roi_results_endpoint_returns_latest_processor_results_and_caches_them():
    with tempfile.TemporaryDirectory() as temp_dir:
        os.environ["MONITOR_CONFIG_PATH"] = os.path.join(temp_dir, "system.json")
        db_path = os.path.join(temp_dir, "monitor.db")
        db = DatabaseService(db_path)
        alarm_service = AlarmService(db)
        system_config = SystemConfig.load(os.environ["MONITOR_CONFIG_PATH"])
        main_module.db_service = db
        main_module.alarm_service = alarm_service
        main_module.camera_service = CameraService(db, alarm_service, system_config=system_config)
        main_module.config = system_config
        client = TestClient(main_module.app)

        created = client.post("/api/cameras", json={"name": "cam", "ip": "1.1.1.1"})
        assert created.status_code == 200
        camera_id = created.json()["id"]

        fake_processor = type(
            "FakeProcessor",
            (),
            {
                "get_latest_roi_results": lambda self: [
                    {
                        "roi_id": "roi-1",
                        "roi_name": "Indicator 1",
                        "roi_type": "indicator",
                        "value": 1.0,
                        "severity": "warning",
                    }
                ]
            },
        )()
        main_module.camera_service._processors[camera_id] = fake_processor

        resp = client.get(f"/api/cameras/{camera_id}/roi-results")
        assert resp.status_code == 200
        item = resp.json()["items"][0]
        assert item["roi_id"] == "roi-1" and item["value"] is None
        assert item["roi_freshness"] == "unverified" and item["state"] == "stale"

        main_module.camera_service._processors.pop(camera_id, None)
        cached = client.get(f"/api/cameras/{camera_id}/roi-results")
        assert cached.status_code == 200
        cached_item = cached.json()["items"][0]
        assert cached_item["roi_freshness"] == "inactive"
        assert cached_item["value"] is None and not cached_item["confirmed"]


def test_bulk_water_leak_baseline_capture_endpoint_captures_all_selected_cameras():
    with tempfile.TemporaryDirectory() as temp_dir:
        os.environ["MONITOR_CONFIG_PATH"] = os.path.join(temp_dir, "system.json")
        db_path = os.path.join(temp_dir, "monitor.db")
        db = DatabaseService(db_path)
        alarm_service = AlarmService(db)
        system_config = SystemConfig.load(os.environ["MONITOR_CONFIG_PATH"])
        system_config.backup_path = os.path.join(temp_dir, "backups")
        main_module.db_service = db
        main_module.alarm_service = alarm_service
        main_module.camera_service = CameraService(db, alarm_service, system_config=system_config)
        main_module.config = system_config
        client = TestClient(main_module.app)

        created_a = client.post("/api/cameras", json={"name": "cam-a", "ip": "1.1.1.1"})
        created_b = client.post("/api/cameras", json={"name": "cam-b", "ip": "1.1.1.2"})
        assert created_a.status_code == 200
        assert created_b.status_code == 200
        camera_a_id = created_a.json()["id"]
        camera_b_id = created_b.json()["id"]

        camera_a = main_module.camera_service.get_camera(camera_a_id)
        camera_a.rois = [
            main_module.CameraROI(
                id="water-1",
                name="Pump Floor A",
                type="water_leak",
                x=0,
                y=0,
                width=20,
                height=20,
                enabled=True,
                config={"diff_threshold": 18, "change_ratio_threshold": 0.25, "alarm_severity": "critical"},
            ),
            main_module.CameraROI(
                id="water-2",
                name="Pump Floor B",
                type="water_leak",
                x=5,
                y=5,
                width=20,
                height=20,
                enabled=True,
                config={"diff_threshold": 22, "change_ratio_threshold": 0.35, "alarm_severity": "warning"},
            ),
        ]
        main_module.camera_service.update_camera(camera_a)

        frame = np.zeros((40, 40, 3), dtype=np.uint8)
        ok, encoded = cv2.imencode(".jpg", frame)
        assert ok is True
        import base64

        snapshot = base64.b64encode(encoded.tobytes()).decode("ascii")
        main_module.camera_service.capture_snapshot = lambda _camera_id: snapshot

        response = client.post(
            "/api/cameras/bulk/water-leak-baselines/capture",
            json={"camera_ids": [camera_a_id, camera_b_id], "operator": "field-user"},
        )

        assert response.status_code == 200
        body = response.json()
        assert body["requested"] == 2
        assert body["processed"] == 1
        assert body["failed"] == 1
        assert body["items"][0]["captured"] == 2
        assert body["items"][0]["operator"] == "field-user"
        assert body["items"][1]["status"] == "failed"
        assert body["items"][1]["reason"] == "no water leak rois configured"

        fetched = client.get(f"/api/cameras/{camera_a_id}")
        assert fetched.status_code == 200
        water_rois = sorted(
            [item for item in fetched.json().get("rois", []) if item.get("type") == "water_leak"],
            key=lambda item: item["id"],
        )
        assert len(water_rois) == 2
        for item in water_rois:
            assert os.path.exists(item["config"]["baseline_image_path"])
            assert item["config"]["baseline_captured_at"]
            assert item["config"]["baseline_audit"][-1]["action"] == "capture"
            assert item["config"]["baseline_audit"][-1]["operator"] == "field-user"


def test_bulk_water_leak_baseline_clear_endpoint_clears_selected_cameras():
    with tempfile.TemporaryDirectory() as temp_dir:
        os.environ["MONITOR_CONFIG_PATH"] = os.path.join(temp_dir, "system.json")
        db_path = os.path.join(temp_dir, "monitor.db")
        db = DatabaseService(db_path)
        alarm_service = AlarmService(db)
        system_config = SystemConfig.load(os.environ["MONITOR_CONFIG_PATH"])
        main_module.db_service = db
        main_module.alarm_service = alarm_service
        main_module.camera_service = CameraService(db, alarm_service, system_config=system_config)
        main_module.config = system_config
        client = TestClient(main_module.app)

        created = client.post("/api/cameras", json={"name": "cam", "ip": "1.1.1.1"})
        assert created.status_code == 200
        camera_id = created.json()["id"]
        baseline_path = os.path.join(temp_dir, "baseline.png")
        assert cv2.imwrite(baseline_path, np.zeros((10, 10), dtype=np.uint8))

        camera = main_module.camera_service.get_camera(camera_id)
        camera.rois = [
            main_module.CameraROI(
                id="water-1",
                name="Pump Floor",
                type="water_leak",
                x=10,
                y=20,
                width=30,
                height=40,
                enabled=True,
                config={
                    "diff_threshold": 18,
                    "change_ratio_threshold": 0.25,
                    "alarm_severity": "critical",
                    "baseline_image_path": baseline_path,
                    "baseline_captured_at": "2026-04-29T10:30:00",
                    "baseline_audit": [
                        {"action": "capture", "at": "2026-04-29T10:30:00", "operator": "field-user", "status": "success"}
                    ],
                },
            )
        ]
        main_module.camera_service.update_camera(camera)

        response = client.post(
            "/api/cameras/bulk/water-leak-baselines/clear",
            json={"camera_ids": [camera_id, "missing-camera"], "operator": "ops-user"},
        )

        assert response.status_code == 200
        body = response.json()
        assert body["requested"] == 2
        assert body["processed"] == 1
        assert body["failed"] == 1
        assert body["items"][0]["cleared"] == 1
        assert body["items"][0]["operator"] == "ops-user"
        assert body["items"][1]["status"] == "failed"
        assert body["items"][1]["reason"] == "camera not found"
        assert os.path.exists(baseline_path) is False

        fetched = client.get(f"/api/cameras/{camera_id}")
        assert fetched.status_code == 200
        water_roi = next(item for item in fetched.json().get("rois", []) if item.get("id") == "water-1")
        assert "baseline_image_path" not in water_roi["config"]
        assert "baseline_captured_at" not in water_roi["config"]
        assert water_roi["config"]["baseline_audit"][-1]["action"] == "clear"
        assert water_roi["config"]["baseline_audit"][-1]["operator"] == "ops-user"


def test_bulk_water_leak_commissioning_summary_endpoint_returns_roi_statuses():
    with tempfile.TemporaryDirectory() as temp_dir:
        os.environ["MONITOR_CONFIG_PATH"] = os.path.join(temp_dir, "system.json")
        db_path = os.path.join(temp_dir, "monitor.db")
        db = DatabaseService(db_path)
        alarm_service = AlarmService(db)
        system_config = SystemConfig.load(os.environ["MONITOR_CONFIG_PATH"])
        main_module.db_service = db
        main_module.alarm_service = alarm_service
        main_module.camera_service = CameraService(db, alarm_service, system_config=system_config)
        main_module.config = system_config
        client = TestClient(main_module.app)

        created_ready = client.post("/api/cameras", json={"name": "ready-cam", "ip": "1.1.1.1", "room": "pump"})
        created_pending = client.post("/api/cameras", json={"name": "pending-cam", "ip": "1.1.1.2", "room": "pump"})
        assert created_ready.status_code == 200
        assert created_pending.status_code == 200
        ready_id = created_ready.json()["id"]
        pending_id = created_pending.json()["id"]

        ready_baseline = os.path.join(temp_dir, "ready-baseline.png")
        assert cv2.imwrite(ready_baseline, np.zeros((10, 10), dtype=np.uint8))

        ready_camera = main_module.camera_service.get_camera(ready_id)
        ready_camera.rois = [
            main_module.CameraROI(
                id="water-ready",
                name="Ready ROI",
                type="water_leak",
                x=10,
                y=20,
                width=30,
                height=40,
                enabled=True,
                config={
                    "diff_threshold": 18,
                    "change_ratio_threshold": 0.25,
                    "alarm_severity": "critical",
                    "baseline_image_path": ready_baseline,
                    "baseline_captured_at": "2026-04-29T10:30:00",
                    "baseline_audit": [
                        {"action": "capture", "at": "2026-04-29T10:30:00", "operator": "field-user", "status": "success"}
                    ],
                },
            )
        ]
        main_module.camera_service.update_camera(ready_camera)

        pending_camera = main_module.camera_service.get_camera(pending_id)
        pending_camera.rois = [
            main_module.CameraROI(
                id="water-pending",
                name="Pending ROI",
                type="water_leak",
                x=1,
                y=2,
                width=3,
                height=4,
                enabled=True,
                config={
                    "diff_threshold": 20,
                    "change_ratio_threshold": 0.12,
                    "alarm_severity": "warning",
                },
            )
        ]
        main_module.camera_service.update_camera(pending_camera)

        response = client.post(
            "/api/cameras/bulk/water-leak-commissioning-summary",
            json={"camera_ids": [ready_id, pending_id]},
        )

        assert response.status_code == 200
        body = response.json()
        assert body["requested"] == 2
        assert body["processed"] == 2
        assert body["failed"] == 0
        assert body["items"][0]["ready_roi_count"] == 1
        assert body["items"][0]["pending_roi_count"] == 0
        assert body["items"][0]["rois"][0]["baseline_status"] == "captured"
        assert body["items"][0]["rois"][0]["last_audit"]["action"] == "capture"
        assert body["items"][1]["ready_roi_count"] == 0
        assert body["items"][1]["pending_roi_count"] == 1
        assert body["items"][1]["rois"][0]["baseline_status"] == "missing"
