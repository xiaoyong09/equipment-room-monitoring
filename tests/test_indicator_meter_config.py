import sys
from pathlib import Path

repo_root = Path(__file__).resolve().parents[1]
if str(repo_root) not in sys.path:
    sys.path.insert(0, str(repo_root))

from backend.models.camera import Camera, CameraIndicator, CameraMeter


def test_indicator_meter_config_roundtrip() -> None:
    cam = Camera(id="1", name="t", ip="1.1.1.1")
    cam.config.scene_name = "A01进线柜"
    cam.config.cabinet_name = "1号低压进线柜"
    cam.config.primary_task = "cabinet-status"
    cam.config.scene_notes = "聚焦运行灯、主电流表和转换开关"
    cam.indicators = [
        CameraIndicator(
            id="i1",
            name="L1",
            x=1,
            y=2,
            width=3,
            height=4,
            on_meaning="运行",
            off_meaning="停止",
            blink_meaning="告警",
            normal_state="on",
            alarm_severity="warning",
        )
    ]
    cam.meters = [
        CameraMeter(
            id="m1",
            name="M1",
            x=5,
            y=6,
            width=7,
            height=8,
            meter_type="analog",
            unit="A",
            center_x=42.5,
            center_y=43.5,
            dial_radius=38.0,
            angle_min=30.0,
            angle_max=330.0,
            normal_min=10.0,
            normal_max=80.0,
            warning_min=5.0,
            warning_max=90.0,
            needle_hsv_lower=[100, 80, 80],
            needle_hsv_upper=[130, 255, 255],
            pointer_backend="line_pointer",
            pointer_min_confidence=0.65,
            panel_detection_profile="upper_vertical",
            scale_calibration_enabled=True,
            scale_major_divisions=5,
            scale_minor_per_major=5,
            scale_value_per_major=0.5,
            angle_calibration_points=[
                {"angle": 180.0, "value": 0.0},
                {"angle": 120.0, "value": 300.0},
                {"angle": 90.0, "value": 450.0},
            ],
            display_precision=1,
            digital_min_digits=3,
            digital_max_digits=4,
            digital_value_min=360.0,
            digital_value_max=430.0,
            digital_require_decimal_point=False,
            digital_forbid_decimal_point=True,
            digital_forbidden_patterns=[r"\\.\\."],
            digital_display_crop_required=True,
            digital_display_crop_x=0.1,
            digital_display_crop_y=0.2,
            digital_display_crop_width=0.7,
            digital_display_crop_height=0.5,
            meter_max_delta=20.0,
            meter_max_change_ratio=0.1,
            meter_stability_window=7,
            meter_hold_last_good_frames=4,
            min_roi_width_px=120,
            min_roi_height_px=90,
            closeup_required=True,
            dedicated_closeup_camera_id="cam-close-1",
            ocr_enabled=True,
            ocr_backend="external_command",
            ocr_min_confidence=0.7,
            ocr_command=["python", "scripts/digital_meter_ocr.py", "{image}"],
            ocr_timeout_seconds=9.0,
        )
    ]
    data = cam.to_dict()
    restored = Camera.from_dict(data)
    assert restored.config.scene_name == "A01进线柜"
    assert restored.config.cabinet_name == "1号低压进线柜"
    assert restored.config.primary_task == "cabinet-status"
    assert restored.config.scene_notes == "聚焦运行灯、主电流表和转换开关"
    assert restored.indicators[0].name == "L1"
    assert restored.indicators[0].on_meaning == "运行"
    assert restored.indicators[0].normal_state == "on"
    assert restored.meters[0].meter_type == "analog"
    assert restored.meters[0].unit == "A"
    assert restored.meters[0].center_x == 42.5
    assert restored.meters[0].dial_radius == 38.0
    assert restored.meters[0].warning_max == 90.0
    assert restored.meters[0].needle_hsv_lower == [100, 80, 80]
    assert restored.meters[0].needle_hsv_upper == [130, 255, 255]
    assert restored.meters[0].pointer_backend == "line_pointer"
    assert restored.meters[0].pointer_min_confidence == 0.65
    assert restored.meters[0].panel_detection_profile == "upper_vertical"
    assert restored.meters[0].scale_calibration_enabled is True
    assert restored.meters[0].scale_major_divisions == 5
    assert restored.meters[0].scale_minor_per_major == 5
    assert restored.meters[0].scale_value_per_major == 0.5
    assert restored.meters[0].angle_calibration_points == [
        {"angle": 180.0, "value": 0.0},
        {"angle": 120.0, "value": 300.0},
        {"angle": 90.0, "value": 450.0},
    ]
    assert restored.meters[0].digital_min_digits == 3
    assert restored.meters[0].digital_max_digits == 4
    assert restored.meters[0].digital_value_min == 360.0
    assert restored.meters[0].digital_value_max == 430.0
    assert restored.meters[0].digital_require_decimal_point is False
    assert restored.meters[0].digital_forbid_decimal_point is True
    assert restored.meters[0].digital_forbidden_patterns == [r"\\.\\."]
    assert restored.meters[0].digital_display_crop_required is True
    assert restored.meters[0].digital_display_crop_x == 0.1
    assert restored.meters[0].digital_display_crop_y == 0.2
    assert restored.meters[0].digital_display_crop_width == 0.7
    assert restored.meters[0].digital_display_crop_height == 0.5
    assert restored.meters[0].meter_max_delta == 20.0
    assert restored.meters[0].meter_max_change_ratio == 0.1
    assert restored.meters[0].meter_stability_window == 7
    assert restored.meters[0].meter_hold_last_good_frames == 4
    assert restored.meters[0].min_roi_width_px == 120
    assert restored.meters[0].min_roi_height_px == 90
    assert restored.meters[0].closeup_required is True
    assert restored.meters[0].dedicated_closeup_camera_id == "cam-close-1"
    assert restored.meters[0].ocr_enabled is True
    assert restored.meters[0].ocr_backend == "external_command"
    assert restored.meters[0].ocr_min_confidence == 0.7
    assert restored.meters[0].ocr_command == ["python", "scripts/digital_meter_ocr.py", "{image}"]
    assert restored.meters[0].ocr_timeout_seconds == 9.0
