"""
Meter detection utilities.
"""

import re
import math
from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np

from .analog_pointer import detect_analog_pointer
from .digital_ocr import detect_digital_meter_ocr
from .digital_meter_fields import validate_digital_meter_fields, display_name


DIGITAL_DIGIT_SEGMENTS = {
    "0": frozenset("abcdef"),
    "1": frozenset("bc"),
    "2": frozenset("abged"),
    "3": frozenset("abgcd"),
    "4": frozenset("fgbc"),
    "5": frozenset("afgcd"),
    "6": frozenset("afgecd"),
    "7": frozenset("abc"),
    "8": frozenset("abcdefg"),
    "9": frozenset("abfgcd"),
}


def _build_needle_mask(hsv_frame: np.ndarray, config: dict) -> np.ndarray:
    lower = config.get("needle_hsv_lower")
    upper = config.get("needle_hsv_upper")
    if isinstance(lower, (list, tuple)) and isinstance(upper, (list, tuple)) and len(lower) == 3 and len(upper) == 3:
        return cv2.inRange(
            hsv_frame,
            np.array(lower, dtype=np.uint8),
            np.array(upper, dtype=np.uint8),
        )

    lower_red_1 = np.array([0, 80, 80], dtype=np.uint8)
    upper_red_1 = np.array([10, 255, 255], dtype=np.uint8)
    lower_red_2 = np.array([170, 80, 80], dtype=np.uint8)
    upper_red_2 = np.array([179, 255, 255], dtype=np.uint8)
    return cv2.inRange(hsv_frame, lower_red_1, upper_red_1) | cv2.inRange(hsv_frame, lower_red_2, upper_red_2)


def map_angle_to_value(
    angle: float,
    min_angle: float,
    max_angle: float,
    min_value: float,
    max_value: float,
) -> float:
    if max_angle == min_angle:
        return min_value
    normalized_angle = float(angle) % 360.0
    normalized_min = float(min_angle) % 360.0
    normalized_max = float(max_angle) % 360.0
    span = (normalized_max - normalized_min) % 360.0
    if span == 0:
        span = 360.0
    position = (normalized_angle - normalized_min) % 360.0
    clamped_position = max(0.0, min(span, position))
    ratio = clamped_position / span
    return min_value + ratio * (max_value - min_value)


def _parse_angle_calibration_points(config: dict) -> List[Tuple[float, float]]:
    raw_points = config.get("angle_calibration_points") or config.get("calibration_points") or []
    points: List[Tuple[float, float]] = []
    if not isinstance(raw_points, list):
        return points
    for item in raw_points:
        if isinstance(item, dict):
            raw_angle = item.get("angle")
            raw_value = item.get("value")
        elif isinstance(item, (list, tuple)) and len(item) >= 2:
            raw_angle, raw_value = item[0], item[1]
        else:
            continue
        try:
            points.append((float(raw_angle), float(raw_value)))
        except (TypeError, ValueError):
            continue
    return sorted(points, key=lambda point: point[0])


def _map_angle_to_value_from_config(angle: float, config: dict) -> Tuple[Optional[float], str]:
    points = _parse_angle_calibration_points(config)
    if len(points) >= 2:
        origin = config.get("angle_calibration_origin")
        if origin is not None:
            origin = float(origin)
            angle = origin + ((float(angle) - origin) % 360.0)
        if config.get("angle_calibration_outside_policy") == "unavailable" and not points[0][0] <= angle <= points[-1][0]:
            return None, "outside_calibration_range"
        if angle <= points[0][0]:
            return points[0][1], "calibration_points"
        if angle >= points[-1][0]:
            return points[-1][1], "calibration_points"
        for (left_angle, left_value), (right_angle, right_value) in zip(points, points[1:]):
            if left_angle <= angle <= right_angle:
                if right_angle == left_angle:
                    return left_value, "calibration_points"
                ratio = (angle - left_angle) / (right_angle - left_angle)
                return left_value + ratio * (right_value - left_value), "calibration_points"

    angle_min = _coerce_float(config.get("angle_min"), 0.0)
    angle_max = _coerce_float(config.get("angle_max"), 180.0)
    scale_min = _coerce_float(config.get("scale_min"), 0.0)
    scale_max = _coerce_float(config.get("scale_max"), 100.0)
    return float(map_angle_to_value(angle, angle_min, angle_max, scale_min, scale_max)), "linear"


def _coerce_float(value, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _coerce_int(value, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _coerce_ratio(value, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _crop_digital_display_window(frame: np.ndarray, config: dict) -> np.ndarray:
    if frame is None or getattr(frame, "size", 0) == 0:
        return frame

    frame_height, frame_width = frame.shape[:2]
    crop_x = max(0.0, min(1.0, _coerce_ratio(config.get("digital_display_crop_x"), 0.0)))
    crop_y = max(0.0, min(1.0, _coerce_ratio(config.get("digital_display_crop_y"), 0.0)))
    crop_width = max(0.0, min(1.0, _coerce_ratio(config.get("digital_display_crop_width"), 1.0)))
    crop_height = max(0.0, min(1.0, _coerce_ratio(config.get("digital_display_crop_height"), 1.0)))

    if crop_x <= 0.0 and crop_y <= 0.0 and crop_width >= 1.0 and crop_height >= 1.0:
        return frame

    x1 = min(frame_width - 1, max(0, int(round(frame_width * crop_x))))
    y1 = min(frame_height - 1, max(0, int(round(frame_height * crop_y))))
    x2 = min(frame_width, max(x1 + 1, int(round(frame_width * (crop_x + crop_width)))))
    y2 = min(frame_height, max(y1 + 1, int(round(frame_height * (crop_y + crop_height)))))

    cropped = frame[y1:y2, x1:x2]
    return cropped if cropped.size > 0 else frame


def _digital_display_crop_is_configured(config: dict) -> bool:
    crop_x = max(0.0, min(1.0, _coerce_ratio(config.get("digital_display_crop_x"), 0.0)))
    crop_y = max(0.0, min(1.0, _coerce_ratio(config.get("digital_display_crop_y"), 0.0)))
    crop_width = max(0.0, min(1.0, _coerce_ratio(config.get("digital_display_crop_width"), 1.0)))
    crop_height = max(0.0, min(1.0, _coerce_ratio(config.get("digital_display_crop_height"), 1.0)))
    return not (crop_x <= 0.0 and crop_y <= 0.0 and crop_width >= 1.0 and crop_height >= 1.0)


def _crop_relative_window(frame: np.ndarray, config: dict) -> np.ndarray:
    if frame is None or getattr(frame, "size", 0) == 0:
        return frame

    frame_height, frame_width = frame.shape[:2]
    crop_x = max(0.0, min(1.0, _coerce_ratio(config.get("x"), 0.0)))
    crop_y = max(0.0, min(1.0, _coerce_ratio(config.get("y"), 0.0)))
    crop_width = max(0.0, min(1.0, _coerce_ratio(config.get("width"), 1.0)))
    crop_height = max(0.0, min(1.0, _coerce_ratio(config.get("height"), 1.0)))

    x1 = min(frame_width - 1, max(0, int(round(frame_width * crop_x))))
    y1 = min(frame_height - 1, max(0, int(round(frame_height * crop_y))))
    x2 = min(frame_width, max(x1 + 1, int(round(frame_width * (crop_x + crop_width)))))
    y2 = min(frame_height, max(y1 + 1, int(round(frame_height * (crop_y + crop_height)))))

    cropped = frame[y1:y2, x1:x2]
    return cropped if cropped.size > 0 else frame


def _merge_sub_display_config(parent_config: dict, sub_config: dict) -> dict:
    merged = dict(parent_config)
    merged.pop("sub_displays", None)
    # A sub-display rectangle already isolates its window. A parent's display
    # crop belongs to the whole instrument and must not crop each child again.
    for key in ("digital_display_crop_x", "digital_display_crop_y", "digital_display_crop_width", "digital_display_crop_height"):
        merged.pop(key, None)
    merged["digital_display_crop_required"] = False
    merged["field_text_only"] = False
    merged.update(sub_config)
    return merged


def _select_sub_display_name(sub_config: dict, index: int) -> str:
    for key in ("name", "field_name", "id", "key", "label"):
        value = str(sub_config.get(key) or "").strip()
        if value:
            return value
    return f"field_{index + 1}"


def _threshold_digital_frame(frame: np.ndarray, polarity: str) -> np.ndarray:
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    gray = cv2.GaussianBlur(gray, (3, 3), 0)
    threshold_type = cv2.THRESH_BINARY if polarity == "bright" else cv2.THRESH_BINARY_INV
    _, binary = cv2.threshold(gray, 0, 255, threshold_type | cv2.THRESH_OTSU)
    kernel = np.ones((2, 2), dtype=np.uint8)
    return cv2.morphologyEx(binary, cv2.MORPH_CLOSE, kernel)


def _iter_foreground_runs(binary: np.ndarray) -> List[Tuple[int, int, int, int]]:
    active = binary > 0
    height, width = active.shape[:2]
    projection = np.sum(active, axis=0)
    minimum_column_pixels = max(2, int(height * 0.08))
    runs: List[Tuple[int, int, int, int]] = []
    start: Optional[int] = None

    for x in range(width):
        if projection[x] >= minimum_column_pixels:
            if start is None:
                start = x
            continue
        if start is None:
            continue
        columns = active[:, start:x]
        rows = np.where(np.any(columns, axis=1))[0]
        if len(rows) > 0:
            runs.append((start, x, int(rows[0]), int(rows[-1]) + 1))
        start = None

    if start is not None:
        columns = active[:, start:width]
        rows = np.where(np.any(columns, axis=1))[0]
        if len(rows) > 0:
            runs.append((start, width, int(rows[0]), int(rows[-1]) + 1))

    return runs


def _is_decimal_point(bounds: Tuple[int, int, int, int], frame_height: int) -> bool:
    x1, x2, y1, y2 = bounds
    return (y2 - y1) <= max(5, int(frame_height * 0.22)) and y1 >= int(frame_height * 0.55) and (x2 - x1) <= int(frame_height * 0.25)


def _expand_digit_bounds(
    bounds: Tuple[int, int, int, int],
    frame_width: int,
    expected_width: int,
) -> Tuple[int, int, int, int]:
    x1, x2, y1, y2 = bounds
    width = x2 - x1
    if width >= max(6, int(expected_width * 0.45)):
        return bounds
    expanded_x1 = max(0, x2 - expected_width)
    return expanded_x1, min(frame_width, expanded_x1 + expected_width), y1, y2


def _segment_fill(binary: np.ndarray, x1: int, y1: int, x2: int, y2: int) -> float:
    if x2 <= x1 or y2 <= y1:
        return 0.0
    roi = binary[y1:y2, x1:x2]
    if roi.size == 0:
        return 0.0
    return float(np.mean(roi > 0))


def _recognize_digit(binary: np.ndarray, bounds: Tuple[int, int, int, int]) -> Optional[str]:
    x1, x2, y1, y2 = bounds
    width = max(1, x2 - x1)
    height = max(1, y2 - y1)

    segment_boxes = {
        "a": (x1 + int(width * 0.20), y1, x1 + int(width * 0.80), y1 + int(height * 0.18)),
        "b": (x1 + int(width * 0.68), y1 + int(height * 0.12), x2, y1 + int(height * 0.50)),
        "c": (x1 + int(width * 0.68), y1 + int(height * 0.50), x2, y1 + int(height * 0.88)),
        "d": (x1 + int(width * 0.20), y1 + int(height * 0.82), x1 + int(width * 0.80), y2),
        "e": (x1, y1 + int(height * 0.50), x1 + int(width * 0.32), y1 + int(height * 0.88)),
        "f": (x1, y1 + int(height * 0.12), x1 + int(width * 0.32), y1 + int(height * 0.50)),
        "g": (x1 + int(width * 0.20), y1 + int(height * 0.42), x1 + int(width * 0.80), y1 + int(height * 0.58)),
    }
    active_segments = {
        segment
        for segment, box in segment_boxes.items()
        if _segment_fill(binary, *box) >= 0.22
    }
    if not active_segments:
        return None

    best_digit = None
    best_score = 99
    for digit, expected_segments in DIGITAL_DIGIT_SEGMENTS.items():
        score = len(active_segments ^ expected_segments)
        if score < best_score:
            best_digit = digit
            best_score = score

    # Field photos often contain partial strokes, reflected icons, or non-numeric
    # LED words. Returning a nearby digit is worse than returning "unreadable",
    # because it can create a false alarm or hide a real one.
    return best_digit if best_score == 0 else None


def _read_digital_text_for_polarity(frame: np.ndarray, polarity: str) -> Optional[str]:
    binary = _threshold_digital_frame(frame, polarity)
    frame_height, frame_width = binary.shape[:2]
    runs = _iter_foreground_runs(binary)
    if not runs:
        return None

    digit_like = [bounds for bounds in runs if not _is_decimal_point(bounds, frame_height)]
    tall_runs = [bounds for bounds in digit_like if (bounds[3] - bounds[2]) >= int(frame_height * 0.45)]
    if not tall_runs:
        return None

    wide_widths = [bounds[1] - bounds[0] for bounds in tall_runs if (bounds[1] - bounds[0]) >= int(frame_height * 0.25)]
    expected_width = int(np.median(wide_widths)) if wide_widths else int(frame_height * 0.55)
    expected_width = max(8, expected_width)

    tokens: List[Tuple[int, str]] = []
    for bounds in runs:
        x1, x2, y1, y2 = bounds
        if _is_decimal_point(bounds, frame_height):
            tokens.append((x1, "."))
            continue
        if (y2 - y1) < int(frame_height * 0.45):
            continue
        digit_bounds = _expand_digit_bounds(bounds, frame_width, expected_width)
        digit = _recognize_digit(binary, digit_bounds)
        if digit is None:
            continue
        tokens.append((digit_bounds[0], digit))

    text = "".join(token for _, token in sorted(tokens, key=lambda item: item[0]))
    if not text or not any(char.isdigit() for char in text):
        return None
    if text.count(".") > 1:
        return None
    return text.strip(".")


def _normalize_digital_polarity(raw_value) -> str:
    value = str(raw_value or "auto").strip().lower()
    if value in {"bright", "light", "light_on_dark", "led"}:
        return "bright"
    if value in {"dark", "dark_on_light", "lcd"}:
        return "dark"
    return "auto"


def _candidate_digital_polarities(frame: np.ndarray, polarity: str) -> List[str]:
    if polarity != "auto":
        return [polarity]
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    median_brightness = float(np.median(gray)) if gray.size else 0.0
    if median_brightness >= 128.0:
        return ["dark", "bright"]
    return ["bright", "dark"]


def _build_digital_diagnostic(
    raw_text: str,
    raw_value: float,
    adjusted_value: float,
    decimal_places: int,
    scale: float,
    offset: float,
    polarity: str,
    recognition_source: str,
    display_precision: int = 0,
    decimal_precision_source: str = "",
    ocr_candidate: Optional[Dict[str, object]] = None,
    ocr_min_confidence: Optional[float] = None,
    ocr_accepted: Optional[bool] = None,
    ocr_rejected_reason: str = "",
    digit_count: int = 0,
    digit_expectation_note: str = "",
) -> str:
    source_label = "OCR" if recognition_source == "ocr" else "seven-segment"
    ocr_status = ""
    if ocr_candidate is not None:
        ocr_text = str(ocr_candidate.get("text") or "")
        ocr_confidence = _coerce_float(ocr_candidate.get("confidence"), 0.0)
        if ocr_accepted:
            ocr_status = f" OCR candidate {ocr_text} ({ocr_confidence:.2f}) was accepted."
        elif ocr_rejected_reason == "below_min_confidence" and ocr_min_confidence is not None:
            ocr_status = (
                f" OCR candidate {ocr_text} ({ocr_confidence:.2f}) was not used because it is "
                f"below OCR threshold {ocr_min_confidence:g}."
            )
        else:
            ocr_status = f" OCR candidate {ocr_text} ({ocr_confidence:.2f}) was not used."
    precision_note = ""
    if decimal_precision_source == "display_format_only":
        precision_note = (
            f" Raw display text has no decimal point; display_precision={display_precision} only pads the "
            "screen value with zeros, so extra decimal places are display formatting only unless the camera "
            "can see more digits or digital_decimal_places is configured from the meter semantics."
        )
    return (
        f"Digital meter recognized by {source_label}: raw_text="
        f"{raw_text}, raw_value={raw_value:g}, decimal_places={decimal_places}, "
        f"scale={scale:g}, offset={offset:g}, adjusted_value={adjusted_value:g}, polarity={polarity}, "
        f"digit_count={digit_count}. {digit_expectation_note}{ocr_status}{precision_note} "
        "OCR only reads the raw display text; decimal places, scale, and offset still control "
        "the final field value. If the field value is 10x off, keep the same scale/decimal "
        "settings that worked without OCR."
    )


def _coerce_bool(value, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().lower()
    if text in {"1", "true", "yes", "on", "enabled"}:
        return True
    if text in {"0", "false", "no", "off", "disabled"}:
        return False
    return default


def _count_digits(text: str) -> int:
    return sum(1 for char in str(text or "") if char.isdigit())


def _validate_digital_reading_constraints(
    *,
    text: str,
    adjusted_value: float,
    config: dict,
) -> Tuple[bool, str]:
    for raw_pattern in config.get("digital_forbidden_patterns") or []:
        pattern = str(raw_pattern or "").strip()
        if not pattern:
            continue
        try:
            if re.search(pattern, str(text or "")):
                return False, f"forbidden_pattern:{pattern}"
        except re.error:
            # A malformed rule must fail closed instead of silently disabling validation.
            return False, f"invalid_forbidden_pattern:{pattern}"
    has_decimal_point = "." in str(text or "")
    if _coerce_bool(config.get("digital_require_decimal_point"), False) and not has_decimal_point:
        return False, "decimal_point_required"
    if _coerce_bool(config.get("digital_forbid_decimal_point"), False) and has_decimal_point:
        return False, "decimal_point_forbidden"

    digit_count = _count_digits(text)
    min_digits = _coerce_int(config.get("digital_min_digits"), 0)
    max_digits = _coerce_int(config.get("digital_max_digits"), 0)
    if min_digits > 0 and digit_count < min_digits:
        return False, "digit_count_below_min"
    if max_digits > 0 and digit_count > max_digits:
        return False, "digit_count_above_max"

    value_min = config.get("digital_value_min")
    value_max = config.get("digital_value_max")
    if value_min is None:
        value_min = config.get("value_min")
    if value_max is None:
        value_max = config.get("value_max")

    if value_min is not None and adjusted_value < _coerce_float(value_min, adjusted_value):
        return False, "value_below_min"
    if value_max is not None and adjusted_value > _coerce_float(value_max, adjusted_value):
        return False, "value_above_max"

    return True, ""


def _build_digital_reading_from_text(
    text: str,
    config: dict,
    *,
    polarity: str,
    recognition_source: str,
    ocr_candidate: Optional[Dict[str, object]] = None,
    ocr_min_confidence: Optional[float] = None,
    ocr_accepted: Optional[bool] = None,
    ocr_rejected_reason: str = "",
) -> Optional[Dict[str, object]]:
    try:
        value = float(text)
    except ValueError:
        return None

    digit_count = _count_digits(text)
    min_digits = _coerce_int(config.get("digital_min_digits"), 0)
    max_digits = _coerce_int(config.get("digital_max_digits"), 0)
    digit_expectation_note = ""
    if min_digits > 0 or max_digits > 0:
        if min_digits > 0 and max_digits > 0:
            if min_digits == max_digits:
                expected = str(min_digits)
            else:
                expected = f"{min_digits}~{max_digits}"
        elif min_digits > 0:
            expected = f">={min_digits}"
        else:
            expected = f"<={max_digits}"
        digit_expectation_note = f"Expected digit_count={expected}. "

    decimal_places = 0
    if "." not in text:
        decimal_places = max(0, _coerce_int(config.get("digital_decimal_places"), 0))
        if decimal_places > 0:
            value = value / (10 ** decimal_places)

    scale = _coerce_float(config.get("digital_scale"), 1.0)
    offset = _coerce_float(config.get("digital_offset"), 0.0)
    adjusted_value = float(value * scale + offset)
    is_valid, _rejected_reason = _validate_digital_reading_constraints(
        text=text,
        adjusted_value=adjusted_value,
        config=config,
    )
    if not is_valid:
        return None

    display_precision = max(0, _coerce_int(config.get("display_precision"), 0))
    decimal_precision_source = "raw_text"
    if "." not in text and decimal_places == 0 and display_precision > 0:
        decimal_precision_source = "display_format_only"
    reading = {
        "value": adjusted_value,
        "adjusted_value": adjusted_value,
        "raw_text": text,
        "raw_value": float(value),
        "decimal_places": decimal_places,
        "display_precision": display_precision,
        "decimal_precision_source": decimal_precision_source,
        "scale": float(scale),
        "offset": float(offset),
        "polarity": polarity,
        "recognition_source": recognition_source,
        "diagnostic_message": _build_digital_diagnostic(
            text,
            float(value),
            adjusted_value,
            decimal_places,
            float(scale),
            float(offset),
            polarity,
            recognition_source,
            display_precision=display_precision,
            decimal_precision_source=decimal_precision_source,
            ocr_candidate=ocr_candidate,
            ocr_min_confidence=ocr_min_confidence,
            ocr_accepted=ocr_accepted,
            ocr_rejected_reason=ocr_rejected_reason,
            digit_count=digit_count,
            digit_expectation_note=digit_expectation_note,
        ),
        "digit_count": digit_count,
    }
    if ocr_candidate is not None:
        reading.update(
            {
                "ocr_text": str(ocr_candidate.get("text") or ""),
                "ocr_confidence": _coerce_float(ocr_candidate.get("confidence"), 0.0),
                "ocr_backend": str(ocr_candidate.get("backend") or config.get("ocr_backend") or ""),
                "ocr_accepted": bool(ocr_accepted),
                "ocr_min_confidence": float(ocr_min_confidence if ocr_min_confidence is not None else 0.0),
                "ocr_rejected_reason": "" if ocr_accepted else str(ocr_rejected_reason or "not_used"),
            }
        )
    return reading


def _build_text_only_field_reading(
    text: str,
    config: dict,
    *,
    polarity: str,
    ocr_candidate: Optional[Dict[str, object]] = None,
    ocr_min_confidence: Optional[float] = None,
) -> Optional[Dict[str, object]]:
    normalized = str(text or "").strip()
    if not normalized:
        return None
    reading = {
        "value": normalized,
        "adjusted_value": normalized,
        "raw_text": normalized,
        "raw_value": normalized,
        "decimal_places": 0,
        "display_precision": 0,
        "decimal_precision_source": "text_only",
        "scale": 1.0,
        "offset": 0.0,
        "polarity": polarity,
        "recognition_source": "ocr_text",
        "diagnostic_message": (
            f"Text-only field recognized by OCR: raw_text={normalized}, polarity={polarity}. "
            "This field is configured as field_text_only, so OCR text is preserved directly "
            "instead of being parsed as a numeric meter value."
        ),
    }
    if ocr_candidate is not None:
        reading.update(
            {
                "ocr_text": str(ocr_candidate.get("text") or normalized),
                "ocr_confidence": _coerce_float(ocr_candidate.get("confidence"), 0.0),
                "ocr_backend": str(ocr_candidate.get("backend") or config.get("ocr_backend") or ""),
                "ocr_accepted": True,
                "ocr_min_confidence": float(ocr_min_confidence if ocr_min_confidence is not None else 0.0),
                "ocr_rejected_reason": "",
            }
        )
    return reading


def _auto_profile_backends(config: dict) -> List[str]:
    explicit = config.get("ocr_auto_backends")
    if isinstance(explicit, list):
        backends = [str(item).strip() for item in explicit if str(item).strip()]
        if backends:
            return backends

    polarity = _normalize_digital_polarity(config.get("digital_polarity"))
    if polarity == "bright":
        return [
            "red_led_segment_field_v2",
            "green_led_segment_field_v2",
            "red_led_char_window_field_v1",
        ]
    return [
        "seven_segment_field",
        "dark_lcd_wide_digit_v1",
        "dark_lcd_segment_field_v2",
        "opencv_digit",
    ]


def _score_auto_ocr_reading(reading: Dict[str, object], config: dict) -> float:
    confidence = _coerce_float(reading.get("ocr_confidence"), 0.0)
    text = str(reading.get("raw_text") or "")
    score = confidence
    if "." in text and _coerce_bool(config.get("digital_require_decimal_point"), False):
        score += 0.18
    if "." not in text and _coerce_bool(config.get("digital_forbid_decimal_point"), False):
        score += 0.08

    digit_count = _count_digits(text)
    min_digits = _coerce_int(config.get("digital_min_digits"), 0)
    max_digits = _coerce_int(config.get("digital_max_digits"), 0)
    if min_digits > 0 and digit_count == min_digits:
        score += 0.08
    if max_digits > 0 and digit_count == max_digits:
        score += 0.08

    value = reading.get("value")
    if isinstance(value, (int, float)):
        value_min = config.get("digital_value_min", config.get("value_min"))
        value_max = config.get("digital_value_max", config.get("value_max"))
        if value_min is not None and float(value) >= _coerce_float(value_min, float(value)):
            score += 0.04
        if value_max is not None and float(value) <= _coerce_float(value_max, float(value)):
            score += 0.04
    return score


def _detect_digital_meter_reading_auto_profile(frame: np.ndarray, config: dict, polarity: str) -> Optional[Dict[str, object]]:
    candidates: List[Dict[str, object]] = []
    min_confidence = _coerce_float(config.get("ocr_min_confidence"), 0.5)
    for backend in _auto_profile_backends(config):
        backend_config = dict(config)
        backend_config["ocr_backend"] = backend
        backend_config["_digital_display_crop_applied"] = True
        ocr_candidate = detect_digital_meter_ocr(
            frame,
            backend_config,
            seven_segment_reader=_read_digital_text_for_polarity,
        )
        if not ocr_candidate or not str(ocr_candidate.get("text") or "").strip():
            continue
        if _coerce_float(ocr_candidate.get("confidence"), 0.0) < min_confidence:
            continue
        reading = _build_digital_reading_from_text(
            str(ocr_candidate["text"]),
            config,
            polarity=str(ocr_candidate.get("polarity") or polarity),
            recognition_source="ocr",
            ocr_candidate=ocr_candidate,
            ocr_min_confidence=min_confidence,
            ocr_accepted=True,
        )
        if reading is None:
            continue
        reading["ocr_auto_profile"] = True
        reading["ocr_auto_score"] = round(_score_auto_ocr_reading(reading, config), 6)
        candidates.append(reading)

    if not candidates:
        return None
    return max(
        candidates,
        key=lambda item: (
            float(item.get("ocr_auto_score") or 0.0),
            _coerce_float(item.get("ocr_confidence"), 0.0),
        ),
    )


def _try_auto_profile_rescue(frame: np.ndarray, config: dict, polarity: str) -> Optional[Dict[str, object]]:
    rescue_config = dict(config)
    rescue_config["ocr_backend"] = "auto_profile"
    rescue_config["ocr_min_confidence"] = min(_coerce_float(config.get("ocr_min_confidence"), 0.5), 0.5)
    reading = _detect_digital_meter_reading_auto_profile(frame, rescue_config, polarity)
    if reading is None:
        return None
    reading["ocr_auto_profile_rescue"] = True
    diagnostic = str(reading.get("diagnostic_message") or "")
    rescue_note = "Auto-profile OCR rescue accepted after the selected backend did not return a usable field reading."
    reading["diagnostic_message"] = f"{rescue_note} {diagnostic}".strip()
    return reading


def _should_allow_auto_profile_rescue(config: dict) -> bool:
    configured_backend = str(config.get("ocr_backend") or "").strip()
    if not _uses_strict_field_ocr_backend(configured_backend):
        return False

    min_digits = _coerce_int(config.get("digital_min_digits"), 0)
    max_digits = _coerce_int(config.get("digital_max_digits"), 0)
    has_exact_digit_count = min_digits > 0 and min_digits == max_digits
    has_value_bounds = (
        config.get("digital_value_min") is not None
        or config.get("digital_value_max") is not None
        or config.get("value_min") is not None
        or config.get("value_max") is not None
    )
    has_decimal_rule = (
        _coerce_bool(config.get("digital_require_decimal_point"), False)
        or _coerce_bool(config.get("digital_forbid_decimal_point"), False)
    )
    return has_exact_digit_count or has_value_bounds or has_decimal_rule


def _uses_strict_field_ocr_backend(backend: str) -> bool:
    return str(backend or "").strip() in {
        "seven_segment_field",
        "red_led_segment_field",
        "red_led_segment_field_v2",
        "red_led_char_window_field_v1",
        "red_led_status_glyph_field_v1",
        "red_led_unit_glyph_field_v1",
        "green_led_segment_field_v2",
    }


def _detect_digital_meter_reading(frame: np.ndarray, config: dict) -> Optional[Dict[str, object]]:
    if _coerce_bool(config.get("digital_display_crop_required"), False) and not _digital_display_crop_is_configured(config):
        return None
    frame = _crop_digital_display_window(frame, config)
    polarity = _normalize_digital_polarity(config.get("digital_polarity"))
    polarities = _candidate_digital_polarities(frame, polarity)

    ocr_candidate = None
    min_confidence = None
    ocr_accepted = None
    ocr_rejected_reason = ""
    if _coerce_bool(config.get("ocr_enabled"), False):
        if str(config.get("ocr_backend") or "").strip() == "auto_profile":
            return _detect_digital_meter_reading_auto_profile(frame, config, polarity)

        ocr_config = dict(config)
        ocr_config["_digital_display_crop_applied"] = True
        ocr_candidate = detect_digital_meter_ocr(
            frame,
            ocr_config,
            seven_segment_reader=_read_digital_text_for_polarity,
        )
        min_confidence = _coerce_float(config.get("ocr_min_confidence"), 0.75)
        ocr_accepted = bool(
            ocr_candidate
            and str(ocr_candidate.get("text") or "").strip()
            and _coerce_float(ocr_candidate.get("confidence"), 0.0) >= min_confidence
        )
        if ocr_accepted:
            reading = None
            if _coerce_bool(config.get("field_text_only"), False):
                reading = _build_text_only_field_reading(
                    str(ocr_candidate["text"]),
                    config,
                    polarity=str(ocr_candidate.get("polarity") or polarity),
                    ocr_candidate=ocr_candidate,
                    ocr_min_confidence=min_confidence,
                )
            else:
                reading = _build_digital_reading_from_text(
                    str(ocr_candidate["text"]),
                    config,
                    polarity=str(ocr_candidate.get("polarity") or polarity),
                    recognition_source="ocr",
                    ocr_candidate=ocr_candidate,
                    ocr_min_confidence=min_confidence,
                    ocr_accepted=True,
                )
            if reading is not None:
                return reading
            ocr_rejected_reason = "field_constraints_failed"
        if ocr_candidate and str(ocr_candidate.get("text") or "").strip():
            ocr_rejected_reason = "below_min_confidence"
        if _should_allow_auto_profile_rescue(config):
            rescued = _try_auto_profile_rescue(frame, config, polarity)
            if rescued is not None:
                return rescued
            return None

    configured_backend = str(config.get("ocr_backend") or "").strip()
    if _coerce_bool(config.get("ocr_enabled"), False) and (
        configured_backend == "external_command" or _uses_strict_field_ocr_backend(configured_backend)
    ):
        return None

    text = None
    selected_polarity = None
    for candidate_polarity in polarities:
        text = _read_digital_text_for_polarity(frame, candidate_polarity)
        if text:
            selected_polarity = candidate_polarity
            break
    if not text:
        return None

    return _build_digital_reading_from_text(
        text,
        config,
        polarity=selected_polarity or polarity,
        recognition_source="seven_segment",
        ocr_candidate=ocr_candidate,
        ocr_min_confidence=min_confidence,
        ocr_accepted=ocr_accepted,
        ocr_rejected_reason=ocr_rejected_reason,
    )


def _detect_digital_meter_value(frame: np.ndarray, config: dict) -> Optional[float]:
    reading = detect_meter_reading(frame, "digital", config)
    if reading is None:
        return None
    value = reading.get("value")
    return float(value) if isinstance(value, (int, float)) else None


def _detect_multi_display_digital_reading(frame: np.ndarray, config: dict) -> Optional[Dict[str, object]]:
    raw_sub_displays = config.get("sub_displays")
    fields: Dict[str, Optional[Dict[str, object]]] = {}
    try:
        validate_digital_meter_fields(config)
    except ValueError as exc:
        return {"value": None, "reading_status": "unavailable", "diagnostic_message": str(exc),
                "recognition_source": "ocr_multi_display", "fields": {}, "primary_field": ""}
    if not raw_sub_displays:
        return None
    primary_field_name = next((display_name(field, index) for index, field in enumerate(raw_sub_displays) if field.get("is_primary")), "")
    if not primary_field_name:
        primary_field_name = next((display_name(field, index) for index, field in enumerate(raw_sub_displays) if not field.get("field_text_only")), "")

    for index, raw_sub_display in enumerate(raw_sub_displays):
        if not isinstance(raw_sub_display, dict):
            continue
        field_name = _select_sub_display_name(raw_sub_display, index)
        sub_frame = _crop_relative_window(frame, raw_sub_display)
        sub_config = _merge_sub_display_config(config, raw_sub_display)
        if field_name != primary_field_name:
            sub_config.pop("_history_text", None)
            sub_config.pop("_last_good_value", None)
        sub_reading = _detect_digital_meter_reading(sub_frame, sub_config)
        if sub_reading is not None:
            sub_reading = dict(sub_reading)
            for key in ("value", "adjusted_value", "raw_value", "ocr_confidence"):
                value = sub_reading.get(key)
                if isinstance(value, float) and not math.isfinite(value):
                    sub_reading[key] = None
        fields[field_name] = sub_reading
    primary_reading = fields.get(primary_field_name)
    primary_value = (primary_reading or {}).get("value")
    if (primary_reading or {}).get("reading_status") == "unavailable" or isinstance(primary_value, bool) or not isinstance(primary_value, (int, float)) or not math.isfinite(primary_value):
        return {"value": None, "reading_status": "unavailable", "recognition_source": "ocr_multi_display",
                "fields": fields, "primary_field": primary_field_name,
                "diagnostic_message": f"数值主读数 {primary_field_name or '未配置'} 不可判读；其他显示区仅供参考，不替代主读数。"}

    reading = dict(primary_reading)
    reading["recognition_source"] = "ocr_multi_display"
    reading["fields"] = fields
    reading["primary_field"] = primary_field_name
    return reading


def _build_analog_reading_from_angle(
    angle: float,
    config: dict,
    *,
    pointer_candidate: Optional[Dict[str, object]] = None,
) -> Dict[str, object]:
    value, angle_mapping = _map_angle_to_value_from_config(angle, config)
    center_x = _coerce_float(config.get("center_x"), 0.0)
    center_y = _coerce_float(config.get("center_y"), 0.0)
    coordinate_source = str(config.get("_center_coordinate_source") or "roi").strip() or "roi"
    reading = {
        "value": value,
        "adjusted_value": value,
        "pointer_angle": float(angle),
        "pointer_backend": "legacy_farthest_point",
        "angle_mapping": angle_mapping,
        "center_x": center_x,
        "center_y": center_y,
        "center_coordinate_source": coordinate_source,
        "calibration_point_count": len(_parse_angle_calibration_points(config)),
        "diagnostic_message": (
            f"Pointer angle={float(angle):.1f}, center=({center_x:.1f},{center_y:.1f}) "
            f"using {coordinate_source} coordinates. If the value is still off, verify "
            "angle_min/angle_max and scale_min/scale_max against the physical dial."
        ),
    }
    if angle_mapping == "outside_calibration_range":
        reading.update(reading_status="unavailable", pointer_rejected_reason="outside_calibration_range",
                       diagnostic_message="指针超出现场样本标定区间，当前不可判读；请补充相应工况样本。")
    if pointer_candidate is not None:
        reading.update(
            {
                "pointer_backend": str(pointer_candidate.get("backend") or "line_pointer"),
                "pointer_confidence": _coerce_float(pointer_candidate.get("confidence"), 0.0),
                "pointer_tip_x": pointer_candidate.get("tip_x"),
                "pointer_tip_y": pointer_candidate.get("tip_y"),
                "pointer_detection_method": str(pointer_candidate.get("detection_method") or ""),
                "needle_hsv_range_too_broad": bool(pointer_candidate.get("needle_hsv_range_too_broad", False)),
                "pointer_confidence_components": dict(pointer_candidate.get("confidence_components") or {}),
                "dial_radius": pointer_candidate.get("dial_radius"),
                "pointer_geometry_source": str(pointer_candidate.get("geometry_source") or ""),
            }
        )
        components = reading["pointer_confidence_components"]
        reading["pointer_color_score"] = components.get("color")
        reading["pointer_radial_continuity_score"] = components.get("radial_continuity")
        reading["pointer_length_score"] = components.get("line_length")
        reading["pointer_center_consistency_score"] = components.get("center_consistency")
        min_confidence = config.get("pointer_min_confidence")
        if min_confidence is not None:
            threshold = max(0.0, min(1.0, _coerce_float(min_confidence, 0.0)))
            reading["pointer_min_confidence"] = threshold
            if reading["pointer_confidence"] < threshold:
                reading.update(
                    {
                        "value": None,
                        "adjusted_value": None,
                        "reading_status": "unavailable",
                        "pointer_rejected_reason": "low_confidence",
                        "diagnostic_message": (
                            f"Pointer confidence {reading['pointer_confidence']:.2f} is below the configured "
                            f"minimum {threshold:.2f}; the meter is unavailable and will not raise an alarm."
                        ),
                    }
                )
        if pointer_candidate.get("needle_hsv_range_too_broad"):
            reading["diagnostic_message"] = (
                f"{reading['diagnostic_message']} needle_hsv_lower/upper range is very broad; "
                "radial scan fallback was used to reduce scale-mark interference."
            )
        if pointer_candidate.get("resolution_warning"):
            reading["diagnostic_message"] = (
                f"{reading['diagnostic_message']} ROI 尺寸偏小，系统已先放大后再识别；"
                "现场尽量提供更高清画面，并让 ROI 框完整表盘。"
            )
            reading["preprocess_upscale_factor"] = _coerce_float(pointer_candidate.get("upscale_factor"), 1.0)
        calibration_points = _parse_angle_calibration_points(config)
        if 0 < len(calibration_points) < 2:
            reading["angle_calibration_warning"] = "angle_calibration_points 至少需要两个有效点，当前仅有一个，已退回线性映射"
            reading["diagnostic_message"] = (
                f"{reading['diagnostic_message']} angle_calibration_points 少于两个有效点，"
                "当前读数使用 angle_min/angle_max 线性映射，请现场补充至少 3 个实际刻度标定点。"
            )
        elif len(calibration_points) == 0:
            reading["angle_calibration_warning"] = "未配置 angle_calibration_points，当前使用 angle_min/angle_max 线性映射"
            reading["diagnostic_message"] = (
                f"{reading['diagnostic_message']} 当前未配置 angle_calibration_points，"
                "建议现场按零点、中点、满量程补充实际刻度标定点。"
            )
    return reading


def _build_scaled_pointer_config(config: dict, scale_factor: float) -> dict:
    scaled = dict(config)
    for key in ("center_x", "center_y", "dial_radius"):
        if key in scaled:
            scaled[key] = _coerce_float(scaled.get(key), 0.0) * scale_factor
    return scaled


def _rescale_pointer_candidate(pointer_candidate: Dict[str, object], scale_factor: float) -> Dict[str, object]:
    scaled = dict(pointer_candidate)
    for key in ("tip_x", "tip_y", "center_x", "center_y"):
        if key in scaled and scaled[key] is not None:
            scaled[key] = _coerce_float(scaled[key], 0.0) / scale_factor
    scaled["resolution_warning"] = True
    scaled["upscale_factor"] = float(scale_factor)
    detection_method = str(scaled.get("detection_method") or "").strip()
    if detection_method:
        scaled["detection_method"] = f"{detection_method}_upsampled"
    return scaled


def _detect_analog_meter_reading(frame: np.ndarray, config: dict) -> Optional[Dict[str, object]]:
    pointer_candidate = detect_analog_pointer(
        frame,
        config,
        needle_mask_builder=_build_needle_mask,
    )
    pointer_backend = str(config.get("pointer_backend") or "").strip().lower()
    min_dimension = min(frame.shape[:2])
    if pointer_candidate is None and pointer_backend == "panel_pointer" and min_dimension < 96:
        upscale_factor = min(3.0, max(1.5, 120.0 / max(1.0, float(min_dimension))))
        enlarged_frame = cv2.resize(frame, None, fx=upscale_factor, fy=upscale_factor, interpolation=cv2.INTER_CUBIC)
        enlarged_config = _build_scaled_pointer_config(config, upscale_factor)
        enlarged_candidate = detect_analog_pointer(
            enlarged_frame,
            enlarged_config,
            needle_mask_builder=_build_needle_mask,
        )
        if enlarged_candidate is not None:
            pointer_candidate = _rescale_pointer_candidate(enlarged_candidate, upscale_factor)
    if pointer_candidate is not None:
        return _build_analog_reading_from_angle(
            float(pointer_candidate["angle"]),
            config,
            pointer_candidate=pointer_candidate,
        )

    # Explicit modern backends must fail closed. Falling back to the legacy
    # farthest-pixel rule turns scale marks, borders, and glare into readings.
    # Keep the legacy fallback only for old configurations that explicitly use it.
    if pointer_backend in {
        "line_pointer",
        "panel_pointer",
        "round_pressure",
        "round_pressure_4mpa",
        "round_vacuum",
        "square_panel_voltage",
        "square_panel_current",
        "panel_analog_pointer",
    }:
        return None

    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    mask = _build_needle_mask(hsv, config)

    points = np.column_stack(np.where(mask > 0))
    if len(points) == 0:
        return None

    center_x = _coerce_float(config.get("center_x"), frame.shape[1] / 2.0)
    center_y = _coerce_float(config.get("center_y"), frame.shape[0] / 2.0)

    mask_ratio = float(np.count_nonzero(mask)) / float(max(1, mask.size))
    if mask_ratio > 0.35:
        return None
    dial_radius = _coerce_float(config.get("dial_radius"), 0.0)
    if dial_radius <= 0:
        dial_radius = min(frame.shape[:2]) * 0.48

    farthest_point = None
    farthest_distance = -1.0
    for y, x in points:
        distance = float(np.hypot(x - center_x, y - center_y))
        if distance > dial_radius:
            continue
        if distance > farthest_distance:
            farthest_distance = distance
            farthest_point = (float(x), float(y))

    if farthest_point is None or farthest_distance <= 0:
        return None

    dx = farthest_point[0] - center_x
    dy = center_y - farthest_point[1]
    angle = np.degrees(np.arctan2(dy, dx))
    if angle < 0:
        angle += 360.0

    return _build_analog_reading_from_angle(float(angle), config)


def detect_meter_reading(
    frame: np.ndarray,
    meter_type: str,
    config: dict,
) -> Optional[Dict[str, object]]:
    if frame is None or getattr(frame, "size", 0) == 0:
        return None

    normalized_meter_type = str(meter_type or "analog").strip().lower()
    if normalized_meter_type == "digital":
        if config.get("sub_displays"):
            return _detect_multi_display_digital_reading(frame, config)
        reading = _detect_digital_meter_reading(frame, config)
        if config.get("field_text_only"):
            return {**(reading or {}), "value": None, "reading_status": "unavailable",
                    "text_value": (reading or {}).get("raw_text", ""),
                    "diagnostic_message": "该点位为文字辅助显示，不作为数值读数；请为需要监测的数值区域建立仪表点位。"}
        return reading
    if normalized_meter_type == "analog":
        return _detect_analog_meter_reading(frame, config)

    value = detect_meter_value(frame, meter_type, config)
    if value is None:
        return None
    return {"value": float(value), "adjusted_value": float(value)}


def detect_meter_value(
    frame: np.ndarray,
    meter_type: str,
    config: dict,
) -> Optional[float]:
    if frame is None or getattr(frame, "size", 0) == 0:
        return None

    normalized_meter_type = str(meter_type or "analog").strip().lower()
    if normalized_meter_type == "digital":
        return _detect_digital_meter_value(frame, config)

    if normalized_meter_type != "analog":
        return None

    reading = _detect_analog_meter_reading(frame, config)
    if reading is None or reading.get("value") is None:
        return None
    return float(reading["value"])


detect_meter_value_stub = detect_meter_value
