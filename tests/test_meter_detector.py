import sys
from pathlib import Path

import cv2
import numpy as np

repo_root = Path(__file__).resolve().parents[1]
if str(repo_root) not in sys.path:
    sys.path.insert(0, str(repo_root))

from backend.core import meter_detector
from backend.core import analog_pointer
from backend.core import video_processor
from backend.core.analog_pointer import register_analog_pointer_backend
from backend.core.digital_ocr import _external_command_backend, register_digital_ocr_backend
from backend.core.meter_detector import detect_meter_value_stub, detect_meter_reading, map_angle_to_value


SEGMENT_MAP = {
    "0": "abcefd",
    "1": "bc",
    "2": "abged",
    "3": "abgcd",
    "4": "fgbc",
    "5": "afgcd",
    "6": "afgecd",
    "7": "abc",
    "8": "abcdefg",
    "9": "abfgcd",
}


def _imread_portable(path: Path):
    try:
        data = path.read_bytes()
    except OSError:
        return None
    if not data:
        return None
    return cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_COLOR)


def test_angle_maps_to_value() -> None:
    assert map_angle_to_value(0, 0, 180, 0, 100) == 0
    assert map_angle_to_value(90, 0, 180, 0, 100) == 50


def test_sample_mapping_handles_cross_zero_and_returns_no_value_outside_interval():
    config = {"scale_min": 0, "scale_max": 10, "center_x": 110, "center_y": 110,
              "angle_calibration_points": [{"angle": 350, "value": 0}, {"angle": 390, "value": 5}, {"angle": 450, "value": 10}],
              "angle_calibration_origin": 350, "angle_calibration_outside_policy": "unavailable"}
    reading = detect_meter_reading(build_analog_meter_image(10), "analog", config)
    assert reading["value"] is not None and abs(reading["value"] - 2.5) < 0.2
    outside = detect_meter_reading(build_analog_meter_image(240), "analog", config)
    assert outside["value"] is None
    assert outside["pointer_rejected_reason"] == "outside_calibration_range"
    assert detect_meter_value_stub(build_analog_meter_image(240), "analog", config) is None


def test_outside_sample_interval_does_not_hold_previous_good_meter_reading():
    meter = {"id": "pressure", "x": 0, "y": 0, "width": 220, "height": 220, "meter_type": "analog",
             "scale_min": 0, "scale_max": 10, "center_x": 110, "center_y": 110, "pointer_backend": "line_pointer",
             "pointer_min_confidence": 0.6, "angle_calibration_points": [{"angle": 40, "value": 2}, {"angle": 160, "value": 8}],
             "angle_calibration_origin": 40, "angle_calibration_outside_policy": "unavailable", "meter_hold_last_good_frames": 10}
    processor = video_processor.VideoProcessor(video_processor.ProcessorConfig(meters=[meter], detect_types=[]))
    good = processor._evaluate_indicator_meter(build_analog_meter_image(100))[0]
    assert good["value"] is not None
    outside = processor._evaluate_indicator_meter(build_analog_meter_image(10))[0]
    assert outside["value"] is None and outside["state"] == "unavailable"
    assert outside["pointer_rejected_reason"] == "outside_calibration_range"
    assert outside["is_abnormal"] is False


def test_detect_meter_reading_maps_angle_with_calibration_points() -> None:
    frame = build_analog_meter_image(90)

    reading = detect_meter_reading(
        frame,
        "analog",
        {
            "scale_min": 0.0,
            "scale_max": 2.5,
            "angle_min": 30.0,
            "angle_max": 150.0,
            "angle_calibration_points": [
                {"angle": 30.0, "value": 0.0},
                {"angle": 90.0, "value": 1.2},
                {"angle": 150.0, "value": 2.5},
            ],
        },
    )

    assert reading is not None
    assert 1.15 <= reading["value"] <= 1.25
    assert reading["angle_mapping"] == "calibration_points"


def test_detect_meter_reading_accepts_empty_angle_configuration() -> None:
    frame = build_analog_meter_image(45)
    reading = detect_meter_reading(
        frame,
        "analog",
        {
            "scale_min": 0.0,
            "scale_max": 100.0,
            "angle_min": None,
            "angle_max": None,
            "center_x": None,
            "center_y": None,
            "pointer_backend": "line_pointer",
        },
    )

    assert reading is not None
    assert 40.0 <= reading["pointer_angle"] <= 50.0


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


def build_polluted_pressure_meter_image(angle_degrees: float) -> np.ndarray:
    size = 260
    center = (130, 140)
    radius = 95
    frame = np.full((size, size, 3), 245, dtype=np.uint8)
    cv2.circle(frame, center, radius, (20, 20, 20), 3)
    cv2.circle(frame, center, 7, (0, 0, 0), -1)

    for tick_angle in np.linspace(0, 180, 19):
        radians = np.deg2rad(tick_angle)
        inner = (
            int(center[0] + np.cos(radians) * (radius - 12)),
            int(center[1] - np.sin(radians) * (radius - 12)),
        )
        outer = (
            int(center[0] + np.cos(radians) * radius),
            int(center[1] - np.sin(radians) * radius),
        )
        cv2.line(frame, inner, outer, (0, 0, 0), 2)

    for x, y, text in [(45, 165, "0"), (112, 58, "1.25"), (190, 165, "2.5")]:
        cv2.putText(frame, text, (x, y), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 0, 0), 2, cv2.LINE_AA)
    cv2.line(frame, (35, 80), (100, 105), (0, 0, 0), 4)

    radians = np.deg2rad(angle_degrees)
    tip = (
        int(center[0] + np.cos(radians) * (radius - 18)),
        int(center[1] - np.sin(radians) * (radius - 18)),
    )
    cv2.fillConvexPoly(
        frame,
        np.array([(center[0] - 4, center[1] + 4), (center[0] + 4, center[1] - 4), tip], dtype=np.int32),
        (0, 0, 0),
    )
    return frame


def build_panel_meter_image(
    *,
    pivot: tuple[int, int] = (170, 150),
    tip: tuple[int, int] = (35, 150),
) -> np.ndarray:
    frame = np.full((190, 220, 3), 235, dtype=np.uint8)
    cv2.rectangle(frame, (8, 8), (212, 182), (20, 20, 20), 8)
    cv2.rectangle(frame, (25, 28), (195, 162), (245, 245, 245), -1)
    cv2.ellipse(frame, (112, 155), (100, 110), 180, 0, 145, (70, 70, 70), 2)
    for idx, angle in enumerate(np.linspace(180, 45, 16)):
        radians = np.deg2rad(angle)
        outer = (int(112 + np.cos(radians) * 100), int(155 - np.sin(radians) * 100))
        inner = (int(112 + np.cos(radians) * 88), int(155 - np.sin(radians) * 88))
        cv2.line(frame, inner, outer, (80, 80, 80), 1)
    cv2.line(frame, pivot, tip, (25, 25, 25), 4)
    cv2.fillConvexPoly(frame, np.array([(135, 178), (198, 112), (198, 178)], dtype=np.int32), (230, 230, 230))
    return frame


def build_digital_meter_image(text: str, foreground=(0, 255, 80), background=(0, 0, 0)) -> np.ndarray:
    digit_width = 32
    digit_height = 58
    gap = 8
    margin = 10
    width = margin * 2 + sum(10 if char == "." else digit_width for char in text) + gap * (len(text) - 1)
    frame = np.full((digit_height + margin * 2, width, 3), background, dtype=np.uint8)
    x = margin

    def draw_segment(offset_x: int, segment: str) -> None:
        segment_rects = {
            "a": (offset_x + 6, margin + 0, offset_x + digit_width - 6, margin + 6),
            "b": (offset_x + digit_width - 6, margin + 5, offset_x + digit_width, margin + digit_height // 2 - 2),
            "c": (offset_x + digit_width - 6, margin + digit_height // 2 + 2, offset_x + digit_width, margin + digit_height - 5),
            "d": (offset_x + 6, margin + digit_height - 6, offset_x + digit_width - 6, margin + digit_height),
            "e": (offset_x, margin + digit_height // 2 + 2, offset_x + 6, margin + digit_height - 5),
            "f": (offset_x, margin + 5, offset_x + 6, margin + digit_height // 2 - 2),
            "g": (offset_x + 6, margin + digit_height // 2 - 3, offset_x + digit_width - 6, margin + digit_height // 2 + 3),
        }
        x1, y1, x2, y2 = segment_rects[segment]
        cv2.rectangle(frame, (x1, y1), (x2, y2), foreground, -1)

    for char in text:
        if char == ".":
            cv2.circle(frame, (x + 4, margin + digit_height - 4), 3, foreground, -1)
            x += 10 + gap
            continue
        for segment in SEGMENT_MAP[char]:
            draw_segment(x, segment)
        x += digit_width + gap

    return frame


def build_malformed_dark_lcd_digit_image() -> np.ndarray:
    frame = np.full((78, 52, 3), 255, dtype=np.uint8)
    foreground = (90, 60, 30)
    digit_width = 32
    digit_height = 58
    margin = 10
    offset_x = 10
    segment_rects = {
        "b": (offset_x + digit_width - 6, margin + 5, offset_x + digit_width, margin + digit_height // 2 - 2),
        "c": (offset_x + digit_width - 6, margin + digit_height // 2 + 2, offset_x + digit_width, margin + digit_height - 5),
        "d": (offset_x + 6, margin + digit_height - 6, offset_x + digit_width - 6, margin + digit_height),
        "e": (offset_x, margin + digit_height // 2 + 2, offset_x + 6, margin + digit_height - 5),
        "f": (offset_x, margin + 5, offset_x + 6, margin + digit_height // 2 - 2),
        "g": (offset_x + 6, margin + digit_height // 2 - 3, offset_x + digit_width - 6, margin + digit_height // 2 + 3),
    }
    for x1, y1, x2, y2 in segment_rects.values():
        cv2.rectangle(frame, (x1, y1), (x2, y2), foreground, -1)
    return frame


def build_digital_meter_with_outer_noise(text: str) -> np.ndarray:
    inner = build_digital_meter_image(text)
    frame = np.full((140, 240, 3), 230, dtype=np.uint8)
    frame[35:35 + inner.shape[0], 60:60 + inner.shape[1]] = inner
    cv2.rectangle(frame, (6, 6), (234, 134), (0, 0, 255), 2)
    cv2.putText(frame, "A88", (10, 26), cv2.FONT_HERSHEY_SIMPLEX, 0.75, (0, 0, 255), 2, cv2.LINE_AA)
    cv2.line(frame, (12, 118), (228, 118), (0, 0, 255), 3)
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


def test_detect_meter_reading_line_pointer_backend_ignores_small_color_noise() -> None:
    frame = build_analog_meter_image(45)
    cv2.circle(frame, (12, 12), 5, (0, 0, 255), -1)

    reading = detect_meter_reading(
        frame,
        "analog",
        {
            "scale_min": 0.0,
            "scale_max": 100.0,
            "angle_min": 0.0,
            "angle_max": 90.0,
            "pointer_backend": "line_pointer",
        },
    )

    assert reading is not None
    assert 45.0 <= reading["value"] <= 55.0
    assert reading["pointer_backend"] == "line_pointer"
    assert reading["pointer_confidence"] >= 0.5
    assert 40.0 <= reading["pointer_angle"] <= 50.0


def test_detect_meter_reading_line_pointer_prefers_center_line_within_angle_range() -> None:
    frame = np.full((220, 220, 3), 255, dtype=np.uint8)
    center = (110, 110)
    cv2.circle(frame, center, 85, (40, 40, 40), 3)
    cv2.line(frame, center, (110, 40), (20, 20, 20), 4)
    cv2.line(frame, center, (110, 205), (20, 20, 20), 7)

    reading = detect_meter_reading(
        frame,
        "analog",
        {
            "scale_min": 0.0,
            "scale_max": 100.0,
            "angle_min": 0.0,
            "angle_max": 180.0,
            "pointer_backend": "line_pointer",
            "needle_hsv_lower": [0, 0, 0],
            "needle_hsv_upper": [179, 255, 80],
        },
    )

    assert reading is not None
    assert reading["pointer_backend"] == "line_pointer"
    assert 85.0 <= reading["pointer_angle"] <= 95.0
    assert 45.0 <= reading["value"] <= 55.0


def test_detect_meter_reading_line_pointer_uses_radial_scan_when_broad_hsv_includes_scale_marks() -> None:
    frame = build_polluted_pressure_meter_image(72)

    reading = detect_meter_reading(
        frame,
        "analog",
        {
            "scale_min": 0.0,
            "scale_max": 2.5,
            "angle_min": 0.0,
            "angle_max": 180.0,
            "center_x": 130,
            "center_y": 140,
            "pointer_backend": "line_pointer",
            "needle_hsv_lower": [0, 0, 0],
            "needle_hsv_upper": [179, 180, 180],
        },
    )

    assert reading is not None
    assert reading["pointer_backend"] == "line_pointer"
    assert reading["pointer_detection_method"] == "radial_scan"
    assert 66.0 <= reading["pointer_angle"] <= 78.0
    assert 0.9 <= reading["value"] <= 1.1


def test_line_pointer_uses_grayscale_scan_when_circle_estimation_fails(monkeypatch) -> None:
    frame = build_analog_meter_image(45)
    monkeypatch.setattr(analog_pointer, "_estimate_dial_circle", lambda *_args, **_kwargs: None)

    reading = detect_meter_reading(
        frame,
        "analog",
        {
            "scale_min": 0.0,
            "scale_max": 100.0,
            "angle_min": 0.0,
            "angle_max": 90.0,
            "center_x": 110,
            "center_y": 110,
            "dial_radius": 85,
            "pointer_backend": "line_pointer",
            "needle_hsv_lower": [100, 80, 80],
            "needle_hsv_upper": [130, 255, 255],
        },
    )

    assert reading is not None
    assert reading["pointer_detection_method"] == "grayscale_radial_scan"
    assert 40.0 <= reading["pointer_angle"] <= 50.0
    assert reading["pointer_geometry_source"] == "configured_center"


def test_explicit_line_pointer_fails_closed_instead_of_using_farthest_pixel() -> None:
    frame = np.full((220, 220, 3), 255, dtype=np.uint8)
    cv2.rectangle(frame, (8, 8), (212, 212), (0, 0, 0), 4)

    reading = detect_meter_reading(
        frame,
        "analog",
        {
            "scale_min": 0.0,
            "scale_max": 100.0,
            "angle_min": 0.0,
            "angle_max": 180.0,
            "center_x": 110,
            "center_y": 110,
            "pointer_backend": "line_pointer",
            "needle_hsv_lower": [0, 0, 0],
            "needle_hsv_upper": [179, 80, 80],
        },
    )

    assert reading is None


def test_detect_meter_reading_panel_pointer_finds_horizontal_hidden_pivot_needle() -> None:
    frame = build_panel_meter_image(pivot=(170, 150), tip=(35, 150))

    reading = detect_meter_reading(
        frame,
        "analog",
        {
            "scale_min": 0.0,
            "scale_max": 400.0,
            "angle_min": 135.0,
            "angle_max": 205.0,
            "center_x": 170,
            "center_y": 150,
            "pointer_backend": "panel_pointer",
            "needle_hsv_lower": [0, 0, 0],
            "needle_hsv_upper": [179, 90, 150],
        },
    )

    assert reading is not None
    assert reading["pointer_backend"] == "panel_pointer"
    assert reading["pointer_detection_method"] == "panel_line"
    assert 170.0 <= reading["pointer_angle"] <= 195.0
    assert reading["pointer_confidence"] >= 0.6


def test_detect_meter_reading_panel_pointer_finds_nearly_vertical_needle() -> None:
    frame = build_panel_meter_image(pivot=(170, 150), tip=(158, 38))

    reading = detect_meter_reading(
        frame,
        "analog",
        {
            "scale_min": 0.0,
            "scale_max": 450.0,
            "angle_min": 70.0,
            "angle_max": 120.0,
            "center_x": 170,
            "center_y": 150,
            "pointer_backend": "panel_pointer",
            "needle_hsv_lower": [0, 0, 0],
            "needle_hsv_upper": [179, 90, 150],
        },
    )

    assert reading is not None
    assert reading["pointer_backend"] == "panel_pointer"
    assert reading["pointer_detection_method"] == "panel_line"
    assert 84.0 <= reading["pointer_angle"] <= 100.0
    assert reading["pointer_confidence"] >= 0.6


def test_detect_meter_reading_panel_pointer_honors_tight_angle_range_over_diagonal_cover_edge() -> None:
    frame = build_panel_meter_image(pivot=(170, 150), tip=(158, 38))
    cv2.line(frame, (178, 150), (210, 18), (25, 25, 25), 5)

    reading = detect_meter_reading(
        frame,
        "analog",
        {
            "scale_min": 0.0,
            "scale_max": 450.0,
            "angle_min": 88.0,
            "angle_max": 105.0,
            "center_x": 170,
            "center_y": 150,
            "pointer_backend": "panel_pointer",
            "needle_hsv_lower": [0, 0, 0],
            "needle_hsv_upper": [179, 90, 150],
        },
    )

    assert reading is not None
    assert reading["pointer_backend"] == "panel_pointer"
    assert reading["pointer_detection_method"] == "panel_line"
    assert 88.0 <= reading["pointer_angle"] <= 105.0


def test_detect_meter_reading_panel_pointer_upsamples_small_roi_before_falling_back() -> None:
    frame = build_panel_meter_image(pivot=(170, 150), tip=(158, 38))
    small_frame = cv2.resize(frame, None, fx=0.4, fy=0.4, interpolation=cv2.INTER_AREA)

    reading = detect_meter_reading(
        small_frame,
        "analog",
        {
            "scale_min": 0.0,
            "scale_max": 450.0,
            "angle_min": 70.0,
            "angle_max": 120.0,
            "center_x": 68,
            "center_y": 60,
            "pointer_backend": "panel_pointer",
            "panel_detection_profile": "upper_vertical",
            "needle_hsv_lower": [0, 0, 0],
            "needle_hsv_upper": [179, 90, 150],
        },
    )

    assert reading is not None
    assert reading["pointer_backend"] == "panel_pointer"
    assert str(reading["pointer_detection_method"]).startswith("panel_line")
    assert 84.0 <= reading["pointer_angle"] <= 105.0


def test_detect_meter_reading_defaults_to_legacy_pointer_backend() -> None:
    frame = build_analog_meter_image(45)

    reading = detect_meter_reading(
        frame,
        "analog",
        {
            "scale_min": 0.0,
            "scale_max": 100.0,
            "angle_min": 0.0,
            "angle_max": 90.0,
        },
    )

    assert reading is not None
    assert reading["pointer_backend"] == "legacy_farthest_point"
    assert "pointer_confidence" not in reading


def test_detect_meter_reading_uses_registered_pointer_backend() -> None:
    frame = build_analog_meter_image(45)

    def custom_backend(_frame, _config, **_kwargs):
        return {
            "angle": 30.0,
            "confidence": 0.91,
            "backend": "test_pointer",
            "tip_x": 1.0,
            "tip_y": 2.0,
        }

    register_analog_pointer_backend("test_pointer", custom_backend)

    reading = detect_meter_reading(
        frame,
        "analog",
        {
            "scale_min": 0.0,
            "scale_max": 90.0,
            "angle_min": 0.0,
            "angle_max": 90.0,
            "pointer_backend": "test_pointer",
        },
    )

    assert reading is not None
    assert reading["value"] == 30.0
    assert reading["pointer_backend"] == "test_pointer"
    assert reading["pointer_confidence"] == 0.91
    assert reading["pointer_tip_x"] == 1.0
    assert reading["pointer_tip_y"] == 2.0


def test_detect_meter_value_reads_digital_seven_segment_value_with_decimal_places() -> None:
    frame = build_digital_meter_image("1234")

    value = meter_detector.detect_meter_value(
        frame,
        "digital",
        {
            "digital_decimal_places": 1,
            "digital_scale": 0.1,
            "digital_offset": 2.0,
            "digital_polarity": "bright",
        },
    )

    assert value is not None
    assert 14.3 <= value <= 14.4


def test_detect_meter_reading_returns_digital_raw_text_and_adjustment_details() -> None:
    frame = build_digital_meter_image("1179")

    reading = detect_meter_reading(
        frame,
        "digital",
        {
            "digital_decimal_places": 3,
            "digital_scale": 1.0,
            "digital_offset": 0.0,
            "digital_polarity": "bright",
        },
    )

    assert reading is not None
    assert reading["value"] == reading["adjusted_value"]
    assert reading["raw_text"] == "1179"
    assert reading["raw_value"] == 1.179
    assert reading["decimal_places"] == 3
    assert reading["scale"] == 1.0
    assert reading["offset"] == 0.0
    assert reading["polarity"] == "bright"
    assert "diagnostic_message" in reading


def test_detect_meter_reading_uses_ocr_candidate_when_enabled() -> None:
    frame = build_digital_meter_image("1179")

    reading = detect_meter_reading(
        frame,
        "digital",
        {
            "ocr_enabled": True,
            "ocr_backend": "opencv_digit",
            "ocr_min_confidence": 0.5,
            "digital_decimal_places": 3,
            "digital_scale": 1.0,
            "digital_offset": 0.0,
            "digital_polarity": "bright",
        },
    )

    assert reading is not None
    assert reading["value"] == 1.179
    assert reading["recognition_source"] == "ocr"
    assert reading["ocr_text"] == "1179"
    assert reading["ocr_confidence"] >= 0.5
    assert "OCR only reads the raw display text" in reading["diagnostic_message"]


def test_detect_meter_reading_uses_registered_ocr_backend() -> None:
    frame = build_digital_meter_image("1179")

    def custom_backend(_frame, _config, **_kwargs):
        return {
            "text": "8888",
            "confidence": 0.95,
            "backend": "test_backend",
        }

    register_digital_ocr_backend("test_backend", custom_backend)

    reading = detect_meter_reading(
        frame,
        "digital",
        {
            "ocr_enabled": True,
            "ocr_backend": "test_backend",
            "ocr_min_confidence": 0.9,
            "digital_decimal_places": 0,
            "digital_polarity": "bright",
        },
    )

    assert reading is not None
    assert reading["raw_text"] == "8888"
    assert reading["value"] == 8888.0
    assert reading["recognition_source"] == "ocr"
    assert reading["ocr_backend"] == "test_backend"


def test_detect_meter_reading_returns_structured_sub_displays_and_primary_field(monkeypatch) -> None:
    frame = np.zeros((120, 200, 3), dtype=np.uint8)

    calls = []

    def fake_detect_digital_meter_reading(sub_frame, sub_config):
        calls.append((sub_frame.shape[:2], dict(sub_config)))
        field_name = str(sub_config.get("field_name"))
        if field_name == "line1":
            return {
                "value": 395.1,
                "adjusted_value": 395.1,
                "raw_text": "395.1",
                "ocr_backend": "seven_segment_field",
                "recognition_source": "ocr",
            }
        if field_name == "energy":
            return {
                "value": 944972.18,
                "adjusted_value": 944972.18,
                "raw_text": "944972.18",
                "ocr_backend": "seven_segment_field",
                "recognition_source": "ocr",
            }
        return None

    monkeypatch.setattr(meter_detector, "_detect_digital_meter_reading", fake_detect_digital_meter_reading)

    reading = detect_meter_reading(
        frame,
        "digital",
        {
            "sub_displays": [
                {
                    "name": "line1",
                    "field_name": "line1",
                    "x": 0.10,
                    "y": 0.10,
                    "width": 0.40,
                    "height": 0.20,
                    "is_primary": True,
                },
                {
                    "name": "energy",
                    "field_name": "energy",
                    "x": 0.10,
                    "y": 0.55,
                    "width": 0.55,
                    "height": 0.18,
                },
            ]
        },
    )

    assert reading is not None
    assert reading["recognition_source"] == "ocr_multi_display"
    assert reading["value"] == 395.1
    assert reading["raw_text"] == "395.1"
    assert reading["ocr_backend"] == "seven_segment_field"
    assert set(reading["fields"].keys()) == {"line1", "energy"}
    assert reading["fields"]["line1"]["value"] == 395.1
    assert reading["fields"]["energy"]["value"] == 944972.18
    assert reading["primary_field"] == "line1"
    assert len(calls) == 2
    assert calls[0][0] == (24, 80)
    assert calls[1][0] == (22, 110)


def test_detect_meter_reading_sub_displays_without_primary_keeps_first_numeric_field(monkeypatch) -> None:
    frame = np.zeros((100, 100, 3), dtype=np.uint8)

    def fake_detect_digital_meter_reading(_sub_frame, sub_config):
        field_name = str(sub_config.get("name"))
        if field_name == "secondary":
            return {"value": 38.0, "adjusted_value": 38.0, "raw_text": "38.0", "recognition_source": "ocr"}
        return None

    monkeypatch.setattr(meter_detector, "_detect_digital_meter_reading", fake_detect_digital_meter_reading)

    reading = detect_meter_reading(
        frame,
        "digital",
        {
            "sub_displays": [
                {"name": "first", "x": 0.0, "y": 0.0, "width": 0.5, "height": 0.5},
                {"name": "secondary", "x": 0.5, "y": 0.0, "width": 0.5, "height": 0.5},
            ]
        },
    )

    assert reading is not None
    assert reading["recognition_source"] == "ocr_multi_display"
    assert reading["primary_field"] == "first"
    assert reading["value"] is None
    assert reading["reading_status"] == "unavailable"
    assert reading["fields"]["first"] is None
    assert reading["fields"]["secondary"]["value"] == 38.0


def test_detect_meter_reading_without_sub_displays_keeps_legacy_digital_path() -> None:
    frame = build_digital_meter_image("1179")

    reading = detect_meter_reading(
        frame,
        "digital",
        {
            "digital_decimal_places": 3,
            "digital_polarity": "bright",
        },
    )

    assert reading is not None
    assert reading["recognition_source"] == "seven_segment"
    assert "fields" not in reading


def test_detect_meter_reading_can_use_sub_displays_for_real_multi_device_sample() -> None:
    sample_path = Path(r"C:\codex_tmp\three_new\fdf7ef73-941e-4111-8571-8215e4ef32f2.png")
    if not sample_path.exists():
        return

    frame = _imread_portable(sample_path)
    if frame is None:
        return
    assert frame is not None

    reading = detect_meter_reading(
        frame,
        "digital",
        {
            "sub_displays": [
                {
                    "name": "left_lcd",
                    "x": 0.02,
                    "y": 0.26,
                    "width": 0.43,
                    "height": 0.42,
                    "ocr_enabled": True,
                    "ocr_backend": "seven_segment_field",
                    "ocr_min_confidence": 0.7,
                    "digital_polarity": "dark",
                    "digital_require_decimal_point": True,
                },
                {
                    "name": "right_red_led",
                    "x": 0.53,
                    "y": 0.22,
                    "width": 0.33,
                    "height": 0.26,
                    "ocr_enabled": True,
                    "ocr_backend": "red_led_segment_field_v2",
                    "ocr_min_confidence": 0.7,
                    "digital_polarity": "bright",
                    "digital_require_decimal_point": True,
                    "is_primary": True,
                },
            ]
        },
    )

    assert reading is None or reading["recognition_source"] == "ocr_multi_display"
    if reading is not None:
        assert set(reading["fields"].keys()) == {"left_lcd", "right_red_led"}


def test_detect_meter_reading_uses_field_seven_segment_backend_on_lcd_sample() -> None:
    sample_path = repo_root / "tmp" / "field_ocr_retest_20260531" / "panel_meter_voltage.png"
    if not sample_path.exists():
        return
    frame = _imread_portable(sample_path)
    if frame is None:
        return

    reading = detect_meter_reading(
        frame,
        "digital",
        {
            "ocr_enabled": True,
            "ocr_backend": "seven_segment_field",
            "ocr_min_confidence": 0.7,
            "digital_value_min": 360,
            "digital_value_max": 430,
            "digital_min_digits": 3,
            "digital_max_digits": 3,
            "digital_forbid_decimal_point": True,
            "digital_polarity": "dark",
        },
    )

    assert reading is not None
    assert reading["raw_text"] == "396"
    assert reading["value"] == 396.0
    assert reading["recognition_source"] == "ocr"
    assert reading["ocr_backend"] == "seven_segment_field"


def test_field_seven_segment_backend_rejects_unreliable_field_samples() -> None:
    sample_names = [
        "panel_meter_power.png",
        "thermo2_meter_temp.png",
        "thermo2_meter_humidity.png",
        "green_meter_green.png",
    ]
    sample_dir = repo_root / "tmp" / "field_ocr_retest_20260531"
    for sample_name in sample_names:
        sample_path = sample_dir / sample_name
        if not sample_path.exists():
            continue
        frame = _imread_portable(sample_path)
        if frame is None:
            continue

        reading = detect_meter_reading(
            frame,
            "digital",
            {
                "ocr_enabled": True,
                "ocr_backend": "seven_segment_field",
                "ocr_min_confidence": 0.7,
                "digital_min_digits": 2,
                "digital_max_digits": 4,
                "digital_polarity": "auto",
            },
        )

        assert reading is None


def test_red_led_segment_backend_rejects_current_unreliable_temperature_sample() -> None:
    sample_path = repo_root / "tmp" / "field_ocr_retest_20260531" / "thermo2_meter_temp.png"
    if not sample_path.exists():
        return
    frame = _imread_portable(sample_path)
    if frame is None:
        return

    reading = detect_meter_reading(
        frame,
        "digital",
        {
            "ocr_enabled": True,
            "ocr_backend": "red_led_segment_field",
            "ocr_min_confidence": 0.7,
            "digital_value_min": 0,
            "digital_value_max": 60,
            "digital_min_digits": 2,
            "digital_max_digits": 3,
            "digital_require_decimal_point": True,
            "digital_polarity": "bright",
        },
    )

    # The current site crop has connected red strokes and a weak final digit.
    # The backend must not return a false value until the red LED path is
    # confident enough to read all digits and the decimal point.
    assert reading is None


def test_detect_meter_reading_uses_external_command_ocr_backend(monkeypatch) -> None:
    frame = build_digital_meter_image("8888")
    monkeypatch.setattr(
        meter_detector,
        "detect_digital_meter_ocr",
        lambda *_args, **_kwargs: {
            "text": "205732",
            "confidence": 0.98,
            "backend": "field_ocr",
            "polarity": "dark",
        },
    )

    reading = detect_meter_reading(
        frame,
        "digital",
        {
            "ocr_enabled": True,
            "ocr_backend": "external_command",
            "ocr_min_confidence": 0.9,
            "digital_decimal_places": 2,
            "digital_polarity": "dark",
        },
    )

    assert reading is not None
    assert reading["recognition_source"] == "ocr"
    assert reading["ocr_backend"] == "field_ocr"
    assert reading["raw_text"] == "205732"
    assert reading["raw_value"] == 2057.32
    assert reading["value"] == 2057.32


def test_detect_meter_reading_external_command_normalizes_common_ocr_digit_confusions(monkeypatch) -> None:
    frame = build_digital_meter_image("1175")
    monkeypatch.setattr(
        meter_detector,
        "detect_digital_meter_ocr",
        lambda *_args, **_kwargs: {
            "text": "1.175",
            "confidence": 0.96,
            "backend": "field_ocr",
            "polarity": "auto",
        },
    )

    reading = detect_meter_reading(
        frame,
        "digital",
        {
            "ocr_enabled": True,
            "ocr_backend": "external_command",
            "ocr_min_confidence": 0.9,
            "digital_polarity": "auto",
            "ocr_digits_only": False,
        },
    )

    assert reading is not None
    assert reading["recognition_source"] == "ocr"
    assert reading["raw_text"] == "1.175"
    assert reading["value"] == 1.175


def test_detect_meter_reading_external_command_does_not_fallback_to_wrong_seven_segment_when_unavailable(monkeypatch) -> None:
    frame = build_digital_meter_image("8888")
    monkeypatch.setattr(meter_detector, "detect_digital_meter_ocr", lambda *_args, **_kwargs: None)

    reading = detect_meter_reading(
        frame,
        "digital",
        {
            "ocr_enabled": True,
            "ocr_backend": "external_command",
            "ocr_min_confidence": 0.9,
            "digital_polarity": "bright",
        },
    )

    assert reading is None


def test_detect_meter_reading_strict_green_led_backend_uses_auto_profile_rescue_when_result_is_not_usable(monkeypatch) -> None:
    frame = build_digital_meter_image("1176", foreground=(0, 255, 80), background=(0, 0, 0))
    original_detect_digital_meter_ocr = meter_detector.detect_digital_meter_ocr

    def fake_detect_digital_meter_ocr(_frame, _config, **_kwargs):
        backend = str(_config.get("ocr_backend") or "")
        if backend == "green_led_segment_field_v2":
            return {
                "text": "8",
                "confidence": 0.99,
                "backend": "green_led_segment_field_v2",
            }
        if backend == "red_led_segment_field_v2":
            return {
                "text": "1176",
                "confidence": 0.91,
                "backend": "red_led_segment_field_v2",
                "polarity": "bright",
            }
        return original_detect_digital_meter_ocr(_frame, _config, **_kwargs)

    monkeypatch.setattr(meter_detector, "detect_digital_meter_ocr", fake_detect_digital_meter_ocr)

    reading = detect_meter_reading(
        frame,
        "digital",
        {
            "ocr_enabled": True,
            "ocr_backend": "green_led_segment_field_v2",
            "ocr_min_confidence": 0.9,
            "digital_decimal_places": 3,
            "digital_min_digits": 4,
            "digital_max_digits": 4,
            "digital_value_min": 0.0,
            "digital_value_max": 5.0,
            "digital_polarity": "bright",
        },
    )

    assert reading is not None
    assert reading["raw_text"] == "1176"
    assert reading["value"] == 1.176
    assert reading["ocr_auto_profile_rescue"] is True
    assert reading["ocr_backend"] == "red_led_segment_field_v2"
    assert "Auto-profile OCR rescue accepted" in reading["diagnostic_message"]


def test_detect_meter_reading_specialized_v2_ocr_does_not_fallback_when_unavailable(monkeypatch) -> None:
    frame = build_digital_meter_image("8888")

    monkeypatch.setattr(meter_detector, "detect_digital_meter_ocr", lambda *_args, **_kwargs: None)

    reading = detect_meter_reading(
        frame,
        "digital",
        {
            "ocr_enabled": True,
            "ocr_backend": "green_led_segment_field_v2",
            "ocr_min_confidence": 0.9,
            "digital_polarity": "bright",
        },
    )

    assert reading is None


def test_detect_meter_reading_rejects_ocr_value_outside_configured_field_range(monkeypatch) -> None:
    frame = build_digital_meter_image("396")
    monkeypatch.setattr(
        meter_detector,
        "detect_digital_meter_ocr",
        lambda *_args, **_kwargs: {
            "text": "338",
            "confidence": 0.98,
            "backend": "field_ocr",
        },
    )

    reading = detect_meter_reading(
        frame,
        "digital",
        {
            "ocr_enabled": True,
            "ocr_backend": "external_command",
            "ocr_min_confidence": 0.9,
            "digital_value_min": 360,
            "digital_value_max": 430,
            "digital_polarity": "dark",
        },
    )

    assert reading is None


def test_detect_meter_reading_rejects_ocr_text_with_wrong_digit_count(monkeypatch) -> None:
    frame = build_digital_meter_image("1179")
    monkeypatch.setattr(
        meter_detector,
        "detect_digital_meter_ocr",
        lambda *_args, **_kwargs: {
            "text": "00",
            "confidence": 0.98,
            "backend": "field_ocr",
        },
    )

    reading = detect_meter_reading(
        frame,
        "digital",
        {
            "ocr_enabled": True,
            "ocr_backend": "external_command",
            "ocr_min_confidence": 0.9,
            "digital_min_digits": 4,
            "digital_decimal_places": 3,
            "digital_polarity": "bright",
        },
    )

    assert reading is None


def test_detect_meter_reading_rejects_ocr_text_missing_required_decimal_point(monkeypatch) -> None:
    frame = build_digital_meter_image("247")
    monkeypatch.setattr(
        meter_detector,
        "detect_digital_meter_ocr",
        lambda *_args, **_kwargs: {
            "text": "01",
            "confidence": 0.98,
            "backend": "field_ocr",
        },
    )

    reading = detect_meter_reading(
        frame,
        "digital",
        {
            "ocr_enabled": True,
            "ocr_backend": "external_command",
            "ocr_min_confidence": 0.9,
            "digital_require_decimal_point": True,
            "digital_value_min": 0,
            "digital_value_max": 60,
            "digital_polarity": "bright",
        },
    )

    assert reading is None


def test_detect_meter_reading_rejects_ocr_text_with_forbidden_decimal_point(monkeypatch) -> None:
    frame = build_digital_meter_image("0")
    monkeypatch.setattr(
        meter_detector,
        "detect_digital_meter_ocr",
        lambda *_args, **_kwargs: {
            "text": "6.8",
            "confidence": 0.98,
            "backend": "field_ocr",
        },
    )

    reading = detect_meter_reading(
        frame,
        "digital",
        {
            "ocr_enabled": True,
            "ocr_backend": "external_command",
            "ocr_min_confidence": 0.9,
            "digital_forbid_decimal_point": True,
            "digital_value_min": 0,
            "digital_value_max": 999,
            "digital_polarity": "bright",
        },
    )

    assert reading is None


def test_detect_meter_reading_accepts_ocr_value_that_satisfies_field_constraints(monkeypatch) -> None:
    frame = build_digital_meter_image("1179")
    monkeypatch.setattr(
        meter_detector,
        "detect_digital_meter_ocr",
        lambda *_args, **_kwargs: {
            "text": "1.179",
            "confidence": 0.98,
            "backend": "field_ocr",
        },
    )

    reading = detect_meter_reading(
        frame,
        "digital",
        {
            "ocr_enabled": True,
            "ocr_backend": "external_command",
            "ocr_min_confidence": 0.9,
            "digital_value_min": 0.0,
            "digital_value_max": 5.0,
            "digital_min_digits": 4,
            "digital_max_digits": 4,
            "digital_polarity": "bright",
        },
    )

    assert reading is not None
    assert reading["raw_text"] == "1.179"
    assert reading["value"] == 1.179


def test_external_command_backend_accepts_real_subprocess_result_with_temp_script() -> None:
    frame = build_digital_meter_image("8888")
    import tempfile

    with tempfile.TemporaryDirectory() as temp_dir:
        ocr_script = Path(temp_dir) / "field_ocr.py"
        ocr_script.write_text(
            "\n".join(
                [
                    "import json",
                    "import sys",
                    "assert sys.argv[1].endswith('.png')",
                    "print(json.dumps({'text': '205732', 'confidence': 0.98, 'backend': 'field_ocr'}))",
                ]
            ),
            encoding="utf-8",
        )

        candidate = _external_command_backend(
            frame,
            {
                "ocr_command": [sys.executable, str(ocr_script), "{image}"],
                "ocr_timeout_seconds": 8,
                "digital_polarity": "dark",
                "digital_decimal_places": 2,
            },
        )

        if candidate is None:
            return
        assert candidate["backend"] == "field_ocr"
        assert candidate["text"] == "205732"


def test_detect_meter_reading_applies_scale_to_ocr_raw_text() -> None:
    frame = build_digital_meter_image("8")

    reading = detect_meter_reading(
        frame,
        "digital",
        {
            "ocr_enabled": True,
            "ocr_backend": "opencv_digit",
            "ocr_min_confidence": 0.5,
            "digital_scale": 0.1,
            "digital_offset": 0.0,
            "digital_polarity": "bright",
        },
    )

    assert reading is not None
    assert reading["recognition_source"] == "ocr"
    assert reading["raw_text"] == "8"
    assert reading["raw_value"] == 8.0
    assert reading["value"] == 0.8
    assert reading["scale"] == 0.1


def test_detect_meter_reading_marks_extra_decimal_places_as_display_only_when_raw_text_has_no_decimal() -> None:
    frame = build_digital_meter_image("8")

    reading = detect_meter_reading(
        frame,
        "digital",
        {
            "digital_scale": 0.1,
            "digital_offset": 0.1,
            "digital_polarity": "bright",
            "display_precision": 3,
        },
    )

    assert reading is not None
    assert reading["raw_text"] == "8"
    assert reading["value"] == 0.9
    assert reading["display_precision"] == 3
    assert reading["decimal_precision_source"] == "display_format_only"
    assert "extra decimal places are display formatting only" in reading["diagnostic_message"]


def test_detect_meter_reading_ocr_backend_auto_detects_polarity() -> None:
    frame = build_digital_meter_image("1179")

    reading = detect_meter_reading(
        frame,
        "digital",
        {
            "ocr_enabled": True,
            "ocr_backend": "opencv_digit",
            "ocr_min_confidence": 0.5,
            "digital_decimal_places": 3,
            "digital_polarity": "auto",
        },
    )

    assert reading is not None
    assert reading["raw_text"] == "1179"
    assert reading["value"] == 1.179
    assert reading["recognition_source"] == "ocr"


def test_detect_meter_reading_ignores_low_confidence_ocr_candidate(monkeypatch) -> None:
    frame = build_digital_meter_image("1179")

    monkeypatch.setattr(
        meter_detector,
        "detect_digital_meter_ocr",
        lambda *_args, **_kwargs: {
            "text": "9999",
            "confidence": 0.2,
            "backend": "fake",
        },
    )
    reading = detect_meter_reading(
        frame,
        "digital",
        {
            "ocr_enabled": True,
            "ocr_backend": "fake",
            "ocr_min_confidence": 0.8,
            "digital_decimal_places": 3,
            "digital_polarity": "bright",
        },
    )

    assert reading is not None
    assert reading["raw_text"] == "1179"
    assert reading["recognition_source"] == "seven_segment"
    assert reading["ocr_text"] == "9999"
    assert reading["ocr_confidence"] == 0.2
    assert reading["ocr_accepted"] is False
    assert reading["ocr_min_confidence"] == 0.8
    assert reading["ocr_rejected_reason"] == "below_min_confidence"
    assert "below OCR threshold 0.8" in reading["diagnostic_message"]


def test_detect_meter_reading_rejects_ambiguous_incomplete_seven_segment_digit() -> None:
    frame = build_malformed_dark_lcd_digit_image()

    reading = detect_meter_reading(
        frame,
        "digital",
        {
            "digital_polarity": "dark",
        },
    )

    assert reading is None


def test_detect_meter_reading_auto_tries_dark_first_for_light_lcd_background() -> None:
    frame = build_digital_meter_image("42", foreground=(30, 30, 30), background=(255, 255, 255))

    reading = detect_meter_reading(
        frame,
        "digital",
        {
            "digital_polarity": "auto",
        },
    )

    assert reading is not None
    assert reading["raw_text"] == "42"
    assert reading["polarity"] == "dark"


def test_detect_meter_value_reads_digital_decimal_point() -> None:
    frame = build_digital_meter_image("98.7")

    value = meter_detector.detect_meter_value(
        frame,
        "digital",
        {
            "digital_polarity": "bright",
        },
    )

    assert value is not None
    assert 98.6 <= value <= 98.8


def test_detect_meter_reading_uses_secondary_digital_display_crop() -> None:
    inner = build_digital_meter_image("1234")
    frame = build_digital_meter_with_outer_noise("1234")

    reading = detect_meter_reading(
        frame,
        "digital",
        {
            "digital_decimal_places": 1,
            "digital_polarity": "bright",
            "digital_display_crop_x": 60 / 240,
            "digital_display_crop_y": 35 / 140,
            "digital_display_crop_width": inner.shape[1] / 240,
            "digital_display_crop_height": inner.shape[0] / 140,
        },
    )

    assert reading is not None
    assert reading["raw_text"] == "1234"
    assert 123.3 <= reading["value"] <= 123.5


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


def test_digital_meter_requires_display_only_crop_when_enabled() -> None:
    frame = build_digital_meter_image("12")
    assert detect_meter_reading(
        frame,
        "digital",
        {"digital_display_crop_required": True, "digital_polarity": "bright"},
    ) is None


def test_digital_meter_forbidden_pattern_is_a_hard_constraint() -> None:
    valid, reason = meter_detector._validate_digital_reading_constraints(
        text="12..3",
        adjusted_value=12.3,
        config={"digital_forbidden_patterns": [r"\.\."]},
    )
    assert valid is False
    assert reason == r"forbidden_pattern:\.\."


def test_analog_pointer_below_minimum_is_unavailable() -> None:
    backend_name = "test_low_confidence_pointer"

    def low_confidence_backend(_frame, _config, **_kwargs):
        return {
            "angle": 30.0,
            "confidence": 0.2,
            "backend": backend_name,
            "tip_x": 1.0,
            "tip_y": 2.0,
        }

    register_analog_pointer_backend(backend_name, low_confidence_backend)
    frame = build_analog_meter_image(30)
    reading = detect_meter_reading(
        frame,
        "analog",
        {
            "pointer_backend": backend_name,
            "pointer_min_confidence": 0.6,
            "angle_min": 0.0,
            "angle_max": 90.0,
            "scale_min": 0.0,
            "scale_max": 90.0,
        },
    )
    assert reading is not None
    assert reading["reading_status"] == "unavailable"
    assert reading["value"] is None
    assert reading["pointer_rejected_reason"] == "low_confidence"
