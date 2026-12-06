from pathlib import Path

import cv2
import numpy as np
import pytest

from backend.core.meter_detector import detect_meter_reading


REPLAY_DIR = Path(__file__).resolve().parents[1] / "tmp" / "pointer_verify_20260531" / "crops"


def _load(name: str):
    path = REPLAY_DIR / name
    if not REPLAY_DIR.is_dir():
        pytest.skip(f"Local pointer replay dataset unavailable: {REPLAY_DIR}")
    frame = cv2.imdecode(np.frombuffer(path.read_bytes(), dtype=np.uint8), cv2.IMREAD_COLOR)
    assert frame is not None, f"missing replay asset: {name}"
    return frame


def test_field_replay_pressure_gauges_use_line_pointer_backend() -> None:
    cases = [
        (
            "pressure_2_5_close.png",
            {
                "scale_min": 0.0,
                "scale_max": 2.5,
                "angle_min": 45.0,
                "angle_max": 315.0,
                "center_x": 154,
                "center_y": 157,
                "pointer_backend": "line_pointer",
                "needle_hsv_lower": [0, 0, 0],
                "needle_hsv_upper": [179, 150, 170],
            },
        ),
        (
            "pressure_2_5_wide.png",
            {
                "scale_min": 0.0,
                "scale_max": 2.5,
                "angle_min": 45.0,
                "angle_max": 315.0,
                "center_x": 194,
                "center_y": 204,
                "pointer_backend": "line_pointer",
                "needle_hsv_lower": [0, 0, 0],
                "needle_hsv_upper": [179, 150, 170],
            },
        ),
        (
            "pressure_4_close.png",
            {
                "scale_min": 0.0,
                "scale_max": 4.0,
                "angle_min": 45.0,
                "angle_max": 315.0,
                "center_x": 172,
                "center_y": 181,
                "pointer_backend": "line_pointer",
                "needle_hsv_lower": [0, 0, 0],
                "needle_hsv_upper": [179, 150, 170],
            },
        ),
    ]

    for name, config in cases:
        reading = detect_meter_reading(_load(name), "analog", config)
        assert reading is not None, name
        assert reading["pointer_backend"] == "line_pointer", (name, reading)
        assert reading.get("pointer_detection_method") != "", (name, reading)
        assert 45.0 <= float(reading["pointer_angle"]) <= 315.0, (name, reading)


def test_field_replay_panel_voltmeters_do_not_fall_back_to_legacy_backend() -> None:
    cases = [
        (
            "prev_voltmeter_close.png",
            {
                "scale_min": 0.0,
                "scale_max": 450.0,
                    "angle_calibration_points": [
                        {"angle": 180.0, "value": 0.0},
                        {"angle": 150.0, "value": 150.0},
                        {"angle": 120.0, "value": 300.0},
                        {"angle": 100.0, "value": 420.0},
                        {"angle": 90.0, "value": 450.0},
                        ],
                    "pointer_backend": "panel_pointer",
                    "panel_detection_profile": "upper_vertical",
                    "needle_hsv_lower": [0, 0, 0],
                    "needle_hsv_upper": [179, 100, 150],
                },
                (410.0, 460.0),
        ),
            (
                "prev_voltmeter_switch.png",
            {
                "scale_min": 0.0,
                "scale_max": 450.0,
                "angle_calibration_points": [
                    {"angle": 180.0, "value": 0.0},
                    {"angle": 150.0, "value": 150.0},
                    {"angle": 120.0, "value": 300.0},
                    {"angle": 90.0, "value": 450.0},
                    ],
                    "pointer_backend": "panel_pointer",
                    "panel_detection_profile": "upper_vertical",
                    "needle_hsv_lower": [0, 0, 0],
                    "needle_hsv_upper": [179, 100, 150],
                },
                (420.0, 460.0),
            ),
    ]

    for name, config, expected_range in cases:
        reading = detect_meter_reading(_load(name), "analog", config)
        assert reading is not None, name
        assert reading["pointer_backend"] == "panel_pointer", (name, reading)
        assert str(reading.get("pointer_detection_method") or "").startswith("panel_line"), (name, reading)
        lower, upper = expected_range
        assert lower <= float(reading["value"]) <= upper, (name, reading)


def test_field_replay_square_ammeters_need_panel_strategy() -> None:
    cases = [
        (
            "ammeter_left.png",
            {
                "scale_min": 0.0,
                "scale_max": 400.0,
                "angle_calibration_points": [
                    {"angle": 180.0, "value": 0.0},
                    {"angle": 170.0, "value": 40.0},
                    {"angle": 150.0, "value": 120.0},
                    {"angle": 120.0, "value": 260.0},
                    {"angle": 90.0, "value": 400.0},
                    ],
                    "pointer_backend": "panel_pointer",
                    "panel_detection_profile": "low_horizontal",
                    "needle_hsv_lower": [0, 0, 0],
                    "needle_hsv_upper": [179, 120, 170],
                },
            (0.0, 60.0),
        ),
        (
            "ammeter_mid.png",
            {
                "scale_min": 0.0,
                "scale_max": 400.0,
                "angle_calibration_points": [
                    {"angle": 180.0, "value": 0.0},
                    {"angle": 170.0, "value": 40.0},
                    {"angle": 150.0, "value": 120.0},
                    {"angle": 120.0, "value": 260.0},
                    {"angle": 90.0, "value": 400.0},
                    ],
                    "pointer_backend": "panel_pointer",
                    "panel_detection_profile": "low_horizontal",
                    "needle_hsv_lower": [0, 0, 0],
                    "needle_hsv_upper": [179, 120, 170],
                },
            (0.0, 120.0),
        ),
        (
            "ammeter_right.png",
            {
                "scale_min": 0.0,
                "scale_max": 400.0,
                "angle_calibration_points": [
                    {"angle": 180.0, "value": 0.0},
                    {"angle": 170.0, "value": 40.0},
                    {"angle": 150.0, "value": 120.0},
                    {"angle": 120.0, "value": 260.0},
                    {"angle": 90.0, "value": 400.0},
                    ],
                    "pointer_backend": "panel_pointer",
                    "panel_detection_profile": "low_horizontal",
                    "needle_hsv_lower": [0, 0, 0],
                    "needle_hsv_upper": [179, 120, 170],
                },
            (0.0, 120.0),
        ),
    ]

    for name, config, expected_range in cases:
        reading = detect_meter_reading(_load(name), "analog", config)
        assert reading is not None, name
        assert reading["pointer_backend"] == "panel_pointer", (name, reading)
        lower, upper = expected_range
        assert lower <= float(reading["value"]) <= upper, (name, reading)
