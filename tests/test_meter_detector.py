import sys
from pathlib import Path

import cv2
import numpy as np

repo_root = Path(__file__).resolve().parents[1]
if str(repo_root) not in sys.path:
    sys.path.insert(0, str(repo_root))

from backend.core.meter_detector import detect_meter_value_stub, map_angle_to_value


def test_angle_maps_to_value() -> None:
    assert map_angle_to_value(0, 0, 180, 0, 100) == 0
    assert map_angle_to_value(90, 0, 180, 0, 100) == 50


def build_analog_meter_image(angle_degrees: float) -> np.ndarray:
    size = 220
    center = (size // 2, size // 2)
    radius = 85
    frame = np.full((size, size, 3), 255, dtype=np.uint8)
    cv2.circle(frame, center, radius, (40, 40, 40), 3)
    cv2.circle(frame, center, 5, (40, 40, 40), -1)

    radians = np.deg2rad(angle_degrees)
    end_point = (
        int(center[0] + np.cos(radians) * (radius - 12)),
        int(center[1] - np.sin(radians) * (radius - 12)),
    )
    cv2.line(frame, center, end_point, (0, 0, 255), 4)
    return frame


def test_detect_meter_value_returns_scaled_value_for_analog_needle() -> None:
    frame = build_analog_meter_image(45)

    value = detect_meter_value_stub(
        frame,
        "analog",
        {
            "scale_min": 0.0,
            "scale_max": 100.0,
            "angle_min": 0.0,
            "angle_max": 90.0,
        },
    )

    assert value is not None
    assert 45.0 <= value <= 55.0


def test_detect_meter_value_returns_none_when_no_needle_is_detected() -> None:
    frame = np.full((220, 220, 3), 255, dtype=np.uint8)
    cv2.circle(frame, (110, 110), 85, (40, 40, 40), 3)

    value = detect_meter_value_stub(
        frame,
        "analog",
        {
            "scale_min": 0.0,
            "scale_max": 100.0,
            "angle_min": 0.0,
            "angle_max": 90.0,
        },
    )

    assert value is None
