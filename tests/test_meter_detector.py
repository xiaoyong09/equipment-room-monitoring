import sys
from pathlib import Path

import cv2
import numpy as np

repo_root = Path(__file__).resolve().parents[1]
if str(repo_root) not in sys.path:
    sys.path.insert(0, str(repo_root))

from backend.core import meter_detector
from backend.core import video_processor
from backend.core.meter_detector import detect_meter_value_stub, map_angle_to_value


def test_angle_maps_to_value() -> None:
    assert map_angle_to_value(0, 0, 180, 0, 100) == 0
    assert map_angle_to_value(90, 0, 180, 0, 100) == 50


def build_analog_meter_image(angle_degrees: float, needle_color: tuple[int, int, int] = (0, 0, 255)) -> np.ndarray:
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
    cv2.line(frame, center, end_point, needle_color, 4)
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


def test_detect_meter_value_is_the_public_meter_detection_api() -> None:
    frame = build_analog_meter_image(45)

    assert hasattr(meter_detector, "detect_meter_value")
    assert meter_detector.detect_meter_value_stub is meter_detector.detect_meter_value

    value = meter_detector.detect_meter_value(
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


def test_detect_meter_value_uses_configured_needle_hsv_range() -> None:
    frame = build_analog_meter_image(45, needle_color=(255, 0, 0))

    value = meter_detector.detect_meter_value(
        frame,
        "analog",
        {
            "scale_min": 0.0,
            "scale_max": 100.0,
            "angle_min": 0.0,
            "angle_max": 90.0,
            "needle_hsv_lower": [100, 80, 80],
            "needle_hsv_upper": [130, 255, 255],
        },
    )

    assert value is not None
    assert 45.0 <= value <= 55.0


def test_detect_meter_value_treats_empty_needle_hsv_range_as_default_red() -> None:
    frame = build_analog_meter_image(45)

    value = meter_detector.detect_meter_value(
        frame,
        "analog",
        {
            "scale_min": 0.0,
            "scale_max": 100.0,
            "angle_min": 0.0,
            "angle_max": 90.0,
            "needle_hsv_lower": [],
            "needle_hsv_upper": [],
        },
    )

    assert value is not None
    assert 45.0 <= value <= 55.0


def test_video_processor_uses_public_meter_detection_api() -> None:
    assert video_processor.detect_meter_value is meter_detector.detect_meter_value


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
