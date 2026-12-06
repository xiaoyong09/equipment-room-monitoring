import sys
from pathlib import Path

import cv2
import numpy as np

repo_root = Path(__file__).resolve().parents[1]
if str(repo_root) not in sys.path:
    sys.path.insert(0, str(repo_root))

from backend.core.digital_ocr import _projection_digit_run_candidates, _refine_red_led_digit_run, detect_digital_meter_ocr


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


def draw_red_led_segments(
    frame: np.ndarray,
    offset_x: int,
    segments: str,
    *,
    foreground=(0, 0, 255),
    margin: int = 12,
    digit_width: int = 34,
    digit_height: int = 62,
) -> None:
    rects = {
        "a": (offset_x + 6, margin + 0, offset_x + digit_width - 6, margin + 7),
        "b": (offset_x + digit_width - 7, margin + 4, offset_x + digit_width, margin + digit_height // 2 - 2),
        "c": (offset_x + digit_width - 7, margin + digit_height // 2 + 2, offset_x + digit_width, margin + digit_height - 4),
        "d": (offset_x + 6, margin + digit_height - 7, offset_x + digit_width - 6, margin + digit_height),
        "e": (offset_x, margin + digit_height // 2 + 2, offset_x + 7, margin + digit_height - 4),
        "f": (offset_x, margin + 4, offset_x + 7, margin + digit_height // 2 - 2),
        "g": (offset_x + 6, margin + digit_height // 2 - 4, offset_x + digit_width - 6, margin + digit_height // 2 + 4),
    }
    for segment in segments:
        x1, y1, x2, y2 = rects[segment]
        cv2.rectangle(frame, (x1, y1), (x2, y2), foreground, -1)


def build_red_led_meter_image(text: str, background=(10, 10, 10), foreground=(0, 0, 255)) -> np.ndarray:
    digit_width = 34
    digit_height = 62
    gap = 8
    margin = 12
    width = margin * 2 + sum(12 if char == "." else digit_width for char in text) + gap * (len(text) - 1)
    frame = np.full((digit_height + margin * 2, width, 3), background, dtype=np.uint8)
    x = margin

    for char in text:
        if char == ".":
            cv2.circle(frame, (x + 4, margin + digit_height - 6), 3, foreground, -1)
            x += 12 + gap
            continue
        draw_red_led_segments(
            frame,
            x,
            SEGMENT_MAP[char],
            foreground=foreground,
            margin=margin,
            digit_width=digit_width,
            digit_height=digit_height,
        )
        x += digit_width + gap

    return frame


def build_merged_red_led_meter_image(text: str) -> np.ndarray:
    frame = build_red_led_meter_image(text)
    overlay = frame.copy()
    cv2.rectangle(overlay, (42, 26), (54, 74), (0, 0, 255), -1)
    return cv2.addWeighted(frame, 1.0, overlay, 0.7, 0.0)


def build_red_led_meter_with_outer_noise(text: str) -> tuple[np.ndarray, np.ndarray]:
    inner = build_red_led_meter_image(text)
    frame = np.full((140, 240, 3), 225, dtype=np.uint8)
    start_x = 36
    start_y = 30
    frame[start_y:start_y + inner.shape[0], start_x:start_x + inner.shape[1]] = inner
    cv2.rectangle(frame, (8, 8), (232, 132), (0, 0, 255), 2)
    cv2.putText(frame, "A88", (10, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255), 2, cv2.LINE_AA)
    cv2.line(frame, (12, 118), (228, 118), (0, 0, 255), 3)
    return frame, inner


def build_red_led_meter_with_leading_status(text: str) -> np.ndarray:
    frame = build_red_led_meter_image(text)
    cv2.rectangle(frame, (2, 16), (9, 67), (0, 0, 255), -1)
    cv2.rectangle(frame, (16, 16), (22, 67), (0, 0, 255), -1)
    cv2.rectangle(frame, (2, 16), (22, 23), (0, 0, 255), -1)
    cv2.rectangle(frame, (2, 40), (22, 47), (0, 0, 255), -1)
    return frame


def build_red_led_meter_with_border_noise(text: str) -> np.ndarray:
    frame = build_red_led_meter_image(text)
    height, width = frame.shape[:2]
    cv2.rectangle(frame, (0, 0), (width - 1, 7), (0, 0, 255), -1)
    cv2.rectangle(frame, (0, height - 10), (18, height - 4), (0, 0, 255), -1)
    cv2.rectangle(frame, (width - 24, 18), (width - 12, 22), (0, 0, 255), -1)
    return frame




def test_red_led_v2_backend_reads_clean_sample() -> None:
    frame = build_red_led_meter_image("248")

    candidate = detect_digital_meter_ocr(
        frame,
        {
            "ocr_backend": "red_led_segment_field_v2",
            "digital_min_digits": 3,
            "digital_max_digits": 3,
        },
    )

    assert candidate is not None
    assert candidate["text"] == "248"
    assert candidate["backend"] == "red_led_segment_field_v2"
    assert candidate["confidence"] >= 0.6
    assert "quality_diagnostics" in candidate


def test_detect_digital_meter_ocr_applies_secondary_display_crop() -> None:
    from backend.core.digital_ocr import register_digital_ocr_backend

    frame, inner = build_red_led_meter_with_outer_noise("248")
    cropped_shape = inner.shape[:2]

    def crop_probe_backend(candidate_frame, _config, **_kwargs):
        height, width = candidate_frame.shape[:2]
        if (height, width) == cropped_shape:
            return {"text": "248", "confidence": 0.93, "backend": "crop_probe"}
        return {"text": "888", "confidence": 0.93, "backend": "crop_probe"}

    register_digital_ocr_backend("crop_probe", crop_probe_backend)

    candidate = detect_digital_meter_ocr(
        frame,
        {
            "ocr_backend": "crop_probe",
            "digital_display_crop_x": 36 / 240,
            "digital_display_crop_y": 30 / 140,
            "digital_display_crop_width": inner.shape[1] / 240,
            "digital_display_crop_height": inner.shape[0] / 140,
        },
    )

    assert candidate is not None
    assert candidate["text"] == "248"


def test_red_led_v2_backend_reads_decimal_sample() -> None:
    frame = build_red_led_meter_image("24.8")

    candidate = detect_digital_meter_ocr(
        frame,
        {
            "ocr_backend": "red_led_segment_field_v2",
            "digital_min_digits": 3,
            "digital_max_digits": 3,
            "digital_require_decimal_point": True,
        },
    )

    assert candidate is not None
    assert candidate["text"] == "24.8"
    assert candidate["sequence_score"] > 0
    assert candidate["decimal_source"] != "none"


def test_red_led_v2_backend_reads_decimal_sample_with_leading_four() -> None:
    frame = build_red_led_meter_image("48.2")

    candidate = detect_digital_meter_ocr(
        frame,
        {
            "ocr_backend": "red_led_segment_field_v2",
            "digital_min_digits": 3,
            "digital_max_digits": 3,
            "digital_require_decimal_point": True,
        },
    )

    assert candidate is not None
    assert candidate["text"] == "48.2"


def test_red_led_v2_backend_prefers_rightmost_digits_over_leading_status_glyph() -> None:
    frame = build_red_led_meter_with_leading_status("48.2")

    candidate = detect_digital_meter_ocr(
        frame,
        {
            "ocr_backend": "red_led_segment_field_v2",
            "digital_min_digits": 3,
            "digital_max_digits": 3,
            "digital_require_decimal_point": True,
        },
    )

    assert candidate is not None
    assert candidate["text"] == "48.2"


def test_red_led_v2_backend_ignores_border_noise_around_decimal_digits() -> None:
    frame = build_red_led_meter_with_border_noise("48.2")

    candidate = detect_digital_meter_ocr(
        frame,
        {
            "ocr_backend": "red_led_segment_field_v2",
            "digital_min_digits": 3,
            "digital_max_digits": 3,
            "digital_require_decimal_point": True,
        },
    )

    assert candidate is not None
    assert candidate["text"] == "48.2"


def test_red_led_v2_refine_keeps_edge_digit_width_when_bottom_strokes_are_sparse() -> None:
    frame = build_red_led_meter_image("48.2")
    mask = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    _, mask = cv2.threshold(mask, 1, 255, cv2.THRESH_BINARY)
    mask[44:, 13:24] = 0
    refined = _refine_red_led_digit_run(mask, (12, 46))

    assert refined[0] <= 14
    assert refined[1] >= 40


def test_red_led_v2_projection_candidates_can_split_local_windows_when_digits_are_separated() -> None:
    frame = build_red_led_meter_image("48.2")
    mask = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    _, mask = cv2.threshold(mask, 1, 255, cv2.THRESH_BINARY)
    cv2.rectangle(mask, (52, 12), (58, 70), 255, -1)

    candidates = _projection_digit_run_candidates(mask, 3)

    assert candidates
    assert any(len(candidate) == 3 for candidate in candidates)




def test_red_led_v2_backend_returns_none_for_empty_frame() -> None:
    frame = np.zeros((80, 160, 3), dtype=np.uint8)

    candidate = detect_digital_meter_ocr(
        frame,
        {
            "ocr_backend": "red_led_segment_field_v2",
            "digital_min_digits": 3,
            "digital_max_digits": 3,
        },
    )

    assert candidate is None


def test_red_led_v2_backend_supports_projection_split_candidate() -> None:
    frame = build_merged_red_led_meter_image("248")

    candidate = detect_digital_meter_ocr(
        frame,
        {
            "ocr_backend": "red_led_segment_field_v2",
            "digital_min_digits": 3,
            "digital_max_digits": 3,
        },
    )

    assert candidate is not None
    assert candidate["backend"] == "red_led_segment_field_v2"
    assert candidate["strategy"] in {
        "primary_mask",
        "relaxed_mask",
        "primary_projection_split",
        "relaxed_projection_split",
    }


def test_red_led_v2_backend_penalizes_decimal_missing_when_required() -> None:
    frame = build_red_led_meter_image("248")

    candidate = detect_digital_meter_ocr(
        frame,
        {
            "ocr_backend": "red_led_segment_field_v2",
            "digital_min_digits": 3,
            "digital_max_digits": 3,
            "digital_require_decimal_point": True,
        },
    )

    assert candidate is not None
    assert candidate["text"] == "248"
    assert candidate["sequence_score"] < float(candidate["confidence"])


def test_red_led_v2_backend_penalizes_value_outside_configured_range() -> None:
    frame = build_red_led_meter_image("248")

    candidate = detect_digital_meter_ocr(
        frame,
        {
            "ocr_backend": "red_led_segment_field_v2",
            "digital_min_digits": 3,
            "digital_max_digits": 3,
            "digital_value_min": 300,
            "digital_value_max": 400,
        },
    )

    assert candidate is not None
    assert candidate["text"] == "248"
    assert candidate["sequence_score"] < float(candidate["confidence"])


def test_red_led_v2_backend_rewards_matching_history_text() -> None:
    frame = build_red_led_meter_image("248")

    candidate = detect_digital_meter_ocr(
        frame,
        {
            "ocr_backend": "red_led_segment_field_v2",
            "digital_min_digits": 3,
            "digital_max_digits": 3,
            "_history_text": "248",
        },
    )

    assert candidate is not None
    assert candidate["text"] == "248"
    assert candidate["sequence_score"] > float(candidate["confidence"])
