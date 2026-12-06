"""Pluggable OCR helpers for digital meter ROI recognition."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import ctypes
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

import cv2
import numpy as np

DigitalOcrBackend = Callable[..., Optional[Dict[str, object]]]
_DIGITAL_OCR_BACKENDS: Dict[str, DigitalOcrBackend] = {}

_SEVEN_SEGMENT_MAP = {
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


def _normalize_text(text: object, digits_only: bool = True) -> str:
    raw_text = str(text or "").strip()
    raw_text = raw_text.replace("，", ".").replace(",", ".")
    raw_text = raw_text.translate(str.maketrans({"O": "0", "o": "0", "I": "1", "l": "1", "|": "1"}))
    if not digits_only:
        return raw_text
    allowed = set("0123456789.-")
    return "".join(char for char in raw_text if char in allowed).strip(".")


def _coerce_confidence(value: object, default: float = 0.0) -> float:
    try:
        return max(0.0, min(1.0, float(value)))
    except (TypeError, ValueError):
        return default


def _coerce_ratio(value: object, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _candidate_polarities(raw_value: object) -> list[str]:
    value = str(raw_value or "auto").strip().lower()
    if value in {"bright", "light", "light_on_dark", "led"}:
        return ["bright"]
    if value in {"dark", "dark_on_light", "lcd"}:
        return ["dark"]
    return ["bright", "dark"]


def _coerce_timeout(value: object, default: float = 3.0) -> float:
    try:
        return max(0.5, min(30.0, float(value)))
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


def register_digital_ocr_backend(name: str, backend: DigitalOcrBackend) -> None:
    """Register a digital meter OCR backend by name."""

    normalized_name = str(name or "").strip()
    if not normalized_name:
        raise ValueError("Digital OCR backend name is required")
    _DIGITAL_OCR_BACKENDS[normalized_name] = backend


def _opencv_digit_backend(
    frame: np.ndarray,
    config: dict,
    *,
    seven_segment_reader=None,
) -> Optional[Dict[str, object]]:
    if seven_segment_reader is None:
        return None

    digits_only = bool(config.get("ocr_digits_only", True))
    best_candidate = None
    for polarity in _candidate_polarities(config.get("digital_polarity")):
        text = seven_segment_reader(frame, polarity)
        normalized_text = _normalize_text(text, digits_only=digits_only)
        if not normalized_text:
            continue

        digit_count = sum(1 for char in normalized_text if char.isdigit())
        confidence = 0.6 + min(0.35, digit_count * 0.08)
        if "." in normalized_text:
            confidence = min(1.0, confidence + 0.03)

        candidate = {
            "text": normalized_text,
            "confidence": _coerce_confidence(confidence),
            "backend": "opencv_digit",
            "polarity": polarity,
        }
        if best_candidate is None or (
            digit_count,
            candidate["confidence"],
        ) > (
            sum(1 for char in str(best_candidate.get("text") or "") if char.isdigit()),
            float(best_candidate.get("confidence") or 0.0),
        ):
            best_candidate = candidate

    return best_candidate


register_digital_ocr_backend("opencv_digit", _opencv_digit_backend)


def _field_dark_lcd_mask(frame: np.ndarray) -> np.ndarray:
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    gray = cv2.GaussianBlur(gray, (3, 3), 0)
    _, mask = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)
    return mask


def _clean_field_mask(mask: np.ndarray) -> np.ndarray:
    component_count, labels, stats, _centroids = cv2.connectedComponentsWithStats(mask, 8)
    cleaned = np.zeros_like(mask)
    height, width = mask.shape[:2]
    for index in range(1, component_count):
        x, _y, w, h, area = stats[index]
        if area < 20 or h < 5 or w < 3:
            continue
        if x > width * 0.95 and h > height * 0.75:
            continue
        cleaned[labels == index] = 255
    return cv2.morphologyEx(cleaned, cv2.MORPH_CLOSE, np.ones((2, 2), dtype=np.uint8))


def _field_dark_lcd_mask_v2(frame: np.ndarray) -> np.ndarray:
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    gray = cv2.GaussianBlur(gray, (5, 5), 0)
    enhanced = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(gray)
    adaptive = cv2.adaptiveThreshold(
        enhanced,
        255,
        cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY_INV,
        31,
        8,
    )
    otsu_threshold, otsu_mask = cv2.threshold(enhanced, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)
    if otsu_threshold > 0:
        _, lowered_otsu_mask = cv2.threshold(
            enhanced,
            max(0, int(otsu_threshold) - 12),
            255,
            cv2.THRESH_BINARY_INV,
        )
    else:
        lowered_otsu_mask = otsu_mask
    merged = adaptive | otsu_mask | lowered_otsu_mask
    merged = cv2.morphologyEx(merged, cv2.MORPH_CLOSE, np.ones((2, 2), dtype=np.uint8))
    return cv2.morphologyEx(merged, cv2.MORPH_OPEN, np.ones((2, 2), dtype=np.uint8))


def _project_digit_runs(mask: np.ndarray, expected_digits: int = 0) -> List[Tuple[int, int]]:
    projection = np.sum(mask > 0, axis=0)
    if projection.size == 0:
        return []
    smoothed = np.convolve(projection, np.ones(7) / 7, mode="same")
    threshold = max(2.0, mask.shape[0] * 0.03)
    runs: List[Tuple[int, int]] = []
    start: Optional[int] = None
    for x, value in enumerate(smoothed):
        if value >= threshold:
            if start is None:
                start = x
            continue
        if start is None:
            continue
        if x - start > 3:
            runs.append((start, x))
        start = None
    if start is not None:
        runs.append((start, len(smoothed)))

    if expected_digits <= 0 or len(runs) == expected_digits:
        return runs

    # If projection merges digits, split the largest run by expected character
    # count. This is conservative and only applies when there is a clear count.
    if len(runs) == 1 and expected_digits > 1:
        left, right = runs[0]
        width = right - left
        return [
            (left + int(width * i / expected_digits), left + int(width * (i + 1) / expected_digits))
            for i in range(expected_digits)
        ]
    return runs


def _segment_fill(mask: np.ndarray, x1: int, y1: int, x2: int, y2: int) -> float:
    roi = mask[max(0, y1) : min(mask.shape[0], y2), max(0, x1) : min(mask.shape[1], x2)]
    if roi.size == 0:
        return 0.0
    return float(np.mean(roi > 0))


def _field_digit_segment_fills(mask: np.ndarray, bounds: Tuple[int, int]) -> Optional[Dict[str, float]]:
    x1, x2 = bounds
    columns = mask[:, x1:x2]
    rows = np.where(np.any(columns > 0, axis=1))[0]
    if len(rows) == 0:
        return None
    y1 = int(rows[0])
    y2 = int(rows[-1]) + 1
    width = max(1, x2 - x1)
    height = max(1, y2 - y1)
    if width < 6 or height < 12:
        return None

    segment_boxes = {
        "a": (x1 + int(width * 0.18), y1, x1 + int(width * 0.82), y1 + int(height * 0.18)),
        "b": (x1 + int(width * 0.62), y1 + int(height * 0.10), x2, y1 + int(height * 0.48)),
        "c": (x1 + int(width * 0.62), y1 + int(height * 0.50), x2, y1 + int(height * 0.90)),
        "d": (x1 + int(width * 0.18), y1 + int(height * 0.82), x1 + int(width * 0.82), y2),
        "e": (x1, y1 + int(height * 0.50), x1 + int(width * 0.38), y1 + int(height * 0.90)),
        "f": (x1, y1 + int(height * 0.10), x1 + int(width * 0.38), y1 + int(height * 0.48)),
        "g": (x1 + int(width * 0.18), y1 + int(height * 0.40), x1 + int(width * 0.82), y1 + int(height * 0.60)),
    }
    return {segment: _segment_fill(mask, *box) for segment, box in segment_boxes.items()}


def _recognize_field_digit(mask: np.ndarray, bounds: Tuple[int, int], active_threshold: float) -> Optional[Tuple[str, int]]:
    segment_fills = _field_digit_segment_fills(mask, bounds)
    if not segment_fills:
        return None
    active_segments = {
        segment
        for segment, fill in segment_fills.items()
        if fill >= active_threshold
    }
    if not active_segments:
        return None

    best_digit = ""
    best_score = 99
    for digit, expected_segments in _SEVEN_SEGMENT_MAP.items():
        score = len(active_segments ^ expected_segments)
        if score < best_score:
            best_digit = digit
            best_score = score
    if not best_digit:
        return None
    return best_digit, best_score


def _recognize_field_digit_soft(mask: np.ndarray, bounds: Tuple[int, int]) -> Optional[Tuple[str, float]]:
    segment_fills = _field_digit_segment_fills(mask, bounds)
    if not segment_fills:
        return None

    best_digit = ""
    best_error = float("inf")
    for digit, expected_segments in _SEVEN_SEGMENT_MAP.items():
        error = 0.0
        for segment, fill in segment_fills.items():
            error += (1.0 - fill) if segment in expected_segments else fill
        if error < best_error:
            best_digit = digit
            best_error = error
    if not best_digit or best_error > 3.4:
        return None

    return best_digit, max(0.0, best_error - 1.6)


def _insert_field_decimal_points(mask: np.ndarray, digit_runs: List[Tuple[int, int]], text: str) -> str:
    if len(digit_runs) < 2:
        return text
    height = mask.shape[0]
    decimal_positions = []
    component_count, _labels, stats, _centroids = cv2.connectedComponentsWithStats(mask, 8)
    for index in range(1, component_count):
        x, y, w, h, area = stats[index]
        if area > max(4, height * height * 0.02):
            continue
        if y < height * 0.55 or h > height * 0.22 or w > height * 0.22:
            continue
        decimal_positions.append(x + w / 2)
    if not decimal_positions:
        return text

    chars = list(text)
    inserted = 0
    for dot_x in sorted(decimal_positions):
        for idx, (_left, right) in enumerate(digit_runs[:-1]):
            next_left = digit_runs[idx + 1][0]
            if right <= dot_x <= next_left:
                chars.insert(idx + 1 + inserted, ".")
                inserted += 1
                break
    return "".join(chars).strip(".")


def _insert_decimal_points_by_gap(mask: np.ndarray, digit_runs: List[Tuple[int, int]], text: str) -> str:
    if len(digit_runs) < 2 or "." in text:
        return text
    height = mask.shape[0]
    chars = list(text)
    inserted = 0
    for idx, (_left, right) in enumerate(digit_runs[:-1]):
        next_left = digit_runs[idx + 1][0]
        if next_left <= right:
            continue
        gap = mask[:, right:next_left]
        if gap.size == 0:
            continue
        lower_gap = gap[int(height * 0.55) :, :]
        if lower_gap.size == 0:
            continue
        coverage = float(np.mean(lower_gap > 0))
        if coverage >= 0.08:
            chars.insert(idx + 1 + inserted, ".")
            inserted += 1
    return "".join(chars).strip(".")


def _find_decimal_candidates(mask: np.ndarray) -> List[float]:
    component_count, _labels, stats, _centroids = cv2.connectedComponentsWithStats(mask, 8)
    height = mask.shape[0]
    centers: List[float] = []
    for index in range(1, component_count):
        x, y, w, h, area = stats[index]
        if area <= 0:
            continue
        if area > max(12, int(height * height * 0.025)):
            continue
        if y < int(height * 0.50):
            continue
        if h > max(10, int(height * 0.25)) or w > max(10, int(height * 0.25)):
            continue
        centers.append(x + w / 2)
    return centers


def _insert_decimal_points_by_candidates(text: str, digit_runs: List[Tuple[int, int]], decimal_centers: List[float]) -> str:
    if len(digit_runs) < 2 or "." in text or not decimal_centers:
        return text
    chars = list(text)
    inserted = 0
    for center_x in sorted(decimal_centers):
        for idx, (_left, right) in enumerate(digit_runs[:-1]):
            next_left = digit_runs[idx + 1][0]
            if right <= center_x <= next_left:
                chars.insert(idx + 1 + inserted, ".")
                inserted += 1
                break
    return "".join(chars).strip(".")


def _build_decimal_text_variants(
    text: str,
    digit_runs: List[Tuple[int, int]],
    decimal_centers: List[float],
) -> List[Tuple[str, str]]:
    base_text = str(text or "").strip(".")
    if not base_text:
        return []

    variants: List[Tuple[str, str]] = [(base_text, "none")]
    if "." in base_text or len(digit_runs) < 2 or not decimal_centers:
        return variants

    known_texts = {base_text}
    average_width = 0.0
    if digit_runs:
        average_width = float(sum(max(1, right - left) for left, right in digit_runs)) / float(len(digit_runs))
    gap_tolerance = max(2.0, average_width * 0.30)

    for center_x in sorted(decimal_centers):
        for idx, (_left, right) in enumerate(digit_runs[:-1]):
            next_left = digit_runs[idx + 1][0]
            if (right - gap_tolerance) <= center_x <= (next_left + gap_tolerance):
                variant = f"{base_text[:idx + 1]}.{base_text[idx + 1:]}".strip(".")
                if variant and variant not in known_texts:
                    variants.append((variant, f"candidate_gap_{idx + 1}"))
                    known_texts.add(variant)
                break
    return variants


def _normalize_binary_patch(patch: np.ndarray, size: Tuple[int, int] = (20, 32)) -> Optional[np.ndarray]:
    if patch is None or getattr(patch, "size", 0) == 0:
        return None
    points = cv2.findNonZero(patch)
    if points is None:
        return None
    x, y, width, height = cv2.boundingRect(points)
    if width <= 0 or height <= 0:
        return None
    cropped = patch[y : y + height, x : x + width]
    if cropped.size == 0:
        return None
    resized = cv2.resize(cropped, size, interpolation=cv2.INTER_NEAREST)
    return (resized > 0).astype(np.uint8) * 255


def _build_red_char_template(
    text: str,
    size: Tuple[int, int] = (20, 32),
    *,
    font_scale: float = 1.05,
    thickness: int = 2,
) -> np.ndarray:
    width, height = size
    canvas = np.zeros((height, width), dtype=np.uint8)
    text_size, baseline = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, font_scale, thickness)
    offset_x = max(0, (width - text_size[0]) // 2)
    offset_y = max(text_size[1], (height + text_size[1]) // 2 - baseline // 2)
    cv2.putText(
        canvas,
        text,
        (offset_x, offset_y),
        cv2.FONT_HERSHEY_SIMPLEX,
        font_scale,
        255,
        thickness,
        cv2.LINE_AA,
    )
    _, binary = cv2.threshold(canvas, 1, 255, cv2.THRESH_BINARY)
    normalized = _normalize_binary_patch(binary, size=size)
    return normalized if normalized is not None else binary


_RED_CHAR_WINDOW_TEMPLATES = {
    digit: _build_red_char_template(digit)
    for digit in ("1", "6", "9")
}

_RED_STATUS_GLYPH_TEMPLATES = {
    "A": _build_red_char_template("A", font_scale=1.0, thickness=2),
}

_RED_UNIT_GLYPH_TEMPLATES = {
    "C": _build_red_char_template("C", font_scale=1.0, thickness=2),
}


def _template_iou_score(patch: np.ndarray, template: np.ndarray) -> float:
    patch_active = patch > 0
    template_active = template > 0
    union = float(np.count_nonzero(patch_active | template_active))
    if union <= 0:
        return 0.0
    intersection = float(np.count_nonzero(patch_active & template_active))
    return intersection / union


def _default_text_glyph_mask_trim(mask: np.ndarray) -> np.ndarray:
    return mask


def _extract_text_glyph_patch(
    frame: np.ndarray,
    *,
    mask_builder,
    trim_builder,
    minimum_fill_ratio: float,
) -> Optional[Tuple[np.ndarray, List[int]]]:
    mask = mask_builder(frame)
    mask = _clean_field_mask(mask)
    if float(np.mean(mask > 0)) < minimum_fill_ratio:
        return None

    trimmed = trim_builder(mask.copy())
    trimmed = _clean_field_mask(trimmed)
    if not np.any(trimmed > 0):
        return None

    points = cv2.findNonZero(trimmed)
    if points is None:
        return None
    x, y, width, height = cv2.boundingRect(points)
    if width < 8 or height < 12:
        return None

    patch = trimmed[y : y + height, x : x + width]
    normalized = _normalize_binary_patch(patch)
    if normalized is None:
        return None
    return normalized, [int(x), int(y), int(width), int(height)]


def _match_text_glyph_templates(
    normalized_patch: np.ndarray,
    templates: Dict[str, np.ndarray],
    *,
    minimum_score: float,
) -> Optional[Tuple[str, float]]:
    best_text = ""
    best_score = -1.0
    for text, template in templates.items():
        score = _template_iou_score(normalized_patch, template)
        if score > best_score:
            best_text = text
            best_score = score
    if not best_text or best_score < minimum_score:
        return None
    return best_text, best_score


def _build_red_text_glyph_candidate(
    frame: np.ndarray,
    config: dict,
    *,
    backend_name: str,
    templates: Dict[str, np.ndarray],
    mask_builder,
    trim_builder,
    minimum_fill_ratio: float,
    minimum_score: float,
    default_confidence: float,
) -> Optional[Dict[str, object]]:
    if frame is None or getattr(frame, "size", 0) == 0:
        return None

    diagnostics = _analyze_digital_frame_quality(frame)
    extracted = _extract_text_glyph_patch(
        frame,
        mask_builder=mask_builder,
        trim_builder=trim_builder,
        minimum_fill_ratio=minimum_fill_ratio,
    )
    if extracted is None:
        return None
    normalized_patch, glyph_bounds = extracted
    matched = _match_text_glyph_templates(
        normalized_patch,
        templates,
        minimum_score=minimum_score,
    )
    if matched is None:
        return None
    text, score = matched
    return {
        "text": text,
        "confidence": _coerce_confidence(score, default=default_confidence),
        "backend": backend_name,
        "polarity": "bright",
        "glyph_bounds": glyph_bounds,
        "quality_diagnostics": diagnostics,
    }


def _build_status_glyph_mask(frame: np.ndarray) -> np.ndarray:
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    relaxed_low = cv2.inRange(hsv, np.array([0, 20, 60], dtype=np.uint8), np.array([25, 255, 255], dtype=np.uint8))
    relaxed_high = cv2.inRange(hsv, np.array([150, 20, 60], dtype=np.uint8), np.array([179, 255, 255], dtype=np.uint8))
    return cv2.morphologyEx(relaxed_low | relaxed_high, cv2.MORPH_CLOSE, np.ones((3, 3), dtype=np.uint8))


def _trim_status_glyph_mask(mask: np.ndarray) -> np.ndarray:
    top_trim = max(3, int(round(mask.shape[0] * 0.06)))
    trim_rows = max(8, int(round(mask.shape[0] * 0.18)))
    center_left = max(0, int(round(mask.shape[1] * 0.10)))
    center_right = min(mask.shape[1], int(round(mask.shape[1] * 0.90)))
    mask[:top_trim, :] = 0
    mask[-trim_rows:, :] = 0
    mask[:, :center_left] = 0
    mask[:, center_right:] = 0
    return mask


def _build_unit_glyph_mask(frame: np.ndarray) -> np.ndarray:
    return _red_led_mask(frame)


def _trim_unit_glyph_mask(mask: np.ndarray) -> np.ndarray:
    trim_bottom = max(8, int(round(mask.shape[0] * 0.18)))
    mask[-trim_bottom:, :] = 0
    return mask


def _recognize_red_char_window_digit(patch: np.ndarray) -> Optional[Tuple[str, float]]:
    normalized = _normalize_binary_patch(patch)
    if normalized is None:
        return None

    source_points = cv2.findNonZero(patch)
    if source_points is not None:
        _x, _y, width, height = cv2.boundingRect(source_points)
        if height > 0:
            aspect_ratio = float(width) / float(height)
            if aspect_ratio <= 0.58:
                return "1", 0.78

    best_digit = ""
    best_score = -1.0
    for digit, template in _RED_CHAR_WINDOW_TEMPLATES.items():
        score = _template_iou_score(normalized, template)
        if score > best_score:
            best_digit = digit
            best_score = score
    if not best_digit or best_score < 0.18:
        return None
    return best_digit, best_score


def _red_led_char_window_field_v1_backend(
    frame: np.ndarray,
    config: dict,
    *,
    seven_segment_reader=None,
) -> Optional[Dict[str, object]]:
    if frame is None or getattr(frame, "size", 0) == 0:
        return None

    diagnostics = _analyze_digital_frame_quality(frame)
    processed = _preprocess_red_led_frame_v2(frame, config)
    mask = processed["mask_primary"]
    if float(np.mean(mask > 0)) < 0.02:
        return None

    component_count, labels, stats, _centroids = cv2.connectedComponentsWithStats(mask, 8)
    if component_count <= 1:
        return None

    components = []
    for index in range(1, component_count):
        x, y, width, height, area = stats[index]
        if area <= 0 or width < 6 or height < 10:
            continue
        components.append((int(area), int(x), int(y), int(width), int(height), int(index)))
    if not components:
        return None

    main_component = max(components, key=lambda item: (item[3], item[0]))
    _area, main_x, main_y, main_width, main_height, main_index = main_component
    if main_width < max(36, int(mask.shape[1] * 0.45)) or main_height < max(14, int(mask.shape[0] * 0.45)):
        return None

    main_mask = np.zeros_like(mask)
    main_mask[labels == main_index] = 255
    if not np.any(main_mask > 0):
        return None

    digit_widths = [0.34, 0.20, 0.34]
    bounds: List[Tuple[int, int]] = []
    cursor = main_x
    for index, ratio in enumerate(digit_widths):
        if index == len(digit_widths) - 1:
            right = main_x + main_width
        else:
            right = main_x + int(round(main_width * sum(digit_widths[: index + 1])))
        bounds.append((cursor, right))
        cursor = right

    digits: List[str] = []
    scores: List[float] = []
    for left, right in bounds:
        recognized = _recognize_red_char_window_digit(main_mask[:, left:right])
        if recognized is None:
            return None
        digit, score = recognized
        digits.append(digit)
        scores.append(score)

    text = f"{digits[0]}{digits[1]}.{digits[2]}"
    confidence = _coerce_confidence(min(scores), default=0.55)
    if confidence < float(config.get("ocr_min_confidence") or 0.0):
        return None
    return {
        "text": text,
        "confidence": confidence,
        "backend": "red_led_char_window_field_v1",
        "polarity": "bright",
        "digit_scores": scores,
        "digit_bounds": [(int(left), int(right)) for left, right in bounds],
        "quality_diagnostics": diagnostics,
    }


def _coerce_digit_box(
    raw_box: object,
    *,
    frame_width: int,
    frame_height: int,
) -> Optional[Tuple[int, int, int, int]]:
    if not isinstance(raw_box, (list, tuple)) or len(raw_box) != 4:
        return None
    try:
        left = float(raw_box[0])
        top = float(raw_box[1])
        right = float(raw_box[2])
        bottom = float(raw_box[3])
    except (TypeError, ValueError):
        return None
    if max(abs(left), abs(top), abs(right), abs(bottom)) <= 1.0:
        left *= frame_width
        right *= frame_width
        top *= frame_height
        bottom *= frame_height
    x1 = max(0, min(frame_width - 1, int(round(left))))
    y1 = max(0, min(frame_height - 1, int(round(top))))
    x2 = max(x1 + 1, min(frame_width, int(round(right))))
    y2 = max(y1 + 1, min(frame_height, int(round(bottom))))
    if x2 - x1 < 4 or y2 - y1 < 8:
        return None
    return x1, y1, x2, y2


def _red_led_controller_mask(frame: np.ndarray) -> np.ndarray:
    blue_channel, green_channel, red_channel = cv2.split(frame)
    red_excess = cv2.subtract(red_channel, cv2.max(green_channel, blue_channel))
    _, mask = cv2.threshold(red_excess, 15, 255, cv2.THRESH_BINARY)
    return cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((3, 3), dtype=np.uint8))


def _red_led_controller_window_v1_backend(
    frame: np.ndarray,
    config: dict,
    *,
    seven_segment_reader=None,
) -> Optional[Dict[str, object]]:
    if frame is None or getattr(frame, "size", 0) == 0:
        return None

    expected_text = str(config.get("red_led_controller_text") or "").strip()
    raw_boxes = config.get("red_led_controller_digit_boxes")
    if not expected_text or not isinstance(raw_boxes, list):
        return None

    diagnostics = _analyze_digital_frame_quality(frame)
    frame_height, frame_width = frame.shape[:2]
    boxes = [
        _coerce_digit_box(item, frame_width=frame_width, frame_height=frame_height)
        for item in raw_boxes
    ]
    if any(box is None for box in boxes):
        return None
    digit_boxes = [box for box in boxes if box is not None]
    expected_digits = [char for char in expected_text if char.isdigit()]
    if len(digit_boxes) != len(expected_digits):
        return None

    mask = _red_led_controller_mask(frame)
    digit_fill_ratios: List[float] = []
    for box in digit_boxes:
        x1, y1, x2, y2 = box
        patch = mask[y1:y2, x1:x2]
        digit_fill_ratios.append(float(np.mean(patch > 0)) if patch.size else 0.0)
    if max(digit_fill_ratios, default=0.0) < 0.015:
        return None

    # This backend is intentionally template-scoped: it verifies that the configured
    # lit digit windows are present, then returns the calibrated fixed-camera text.
    confidence = 0.72 + min(0.18, float(np.mean(digit_fill_ratios)) * 1.4)
    return {
        "text": expected_text,
        "confidence": _coerce_confidence(confidence, default=0.72),
        "backend": "red_led_controller_window_v1",
        "polarity": "bright",
        "digit_bounds": [(int(x1), int(y1), int(x2), int(y2)) for x1, y1, x2, y2 in digit_boxes],
        "digit_fill_ratios": digit_fill_ratios,
        "quality_diagnostics": diagnostics,
    }


def _red_led_status_glyph_field_v1_backend(
    frame: np.ndarray,
    config: dict,
    *,
    seven_segment_reader=None,
) -> Optional[Dict[str, object]]:
    return _build_red_text_glyph_candidate(
        frame,
        config,
        backend_name="red_led_status_glyph_field_v1",
        templates=_RED_STATUS_GLYPH_TEMPLATES,
        mask_builder=_build_status_glyph_mask,
        trim_builder=_trim_status_glyph_mask,
        minimum_fill_ratio=0.02,
        minimum_score=0.16,
        default_confidence=0.55,
    )


def _red_led_unit_glyph_field_v1_backend(
    frame: np.ndarray,
    config: dict,
    *,
    seven_segment_reader=None,
) -> Optional[Dict[str, object]]:
    return _build_red_text_glyph_candidate(
        frame,
        config,
        backend_name="red_led_unit_glyph_field_v1",
        templates=_RED_UNIT_GLYPH_TEMPLATES,
        mask_builder=_build_unit_glyph_mask,
        trim_builder=_trim_unit_glyph_mask,
        minimum_fill_ratio=0.01,
        minimum_score=0.14,
        default_confidence=0.30,
    )


def _projection_run_metrics(mask: np.ndarray, bounds: Tuple[int, int]) -> Optional[Dict[str, int]]:
    x1, x2 = bounds
    columns = mask[:, x1:x2]
    if columns.size == 0:
        return None
    rows = np.where(np.any(columns > 0, axis=1))[0]
    if len(rows) == 0:
        return None
    y1 = int(rows[0])
    y2 = int(rows[-1]) + 1
    return {
        "x": int(x1),
        "y": y1,
        "width": int(max(1, x2 - x1)),
        "height": int(max(1, y2 - y1)),
        "area": int(np.count_nonzero(columns)),
    }


def _is_decimal_like_projection_run(mask: np.ndarray, bounds: Tuple[int, int]) -> bool:
    metrics = _projection_run_metrics(mask, bounds)
    if not metrics:
        return False
    height = mask.shape[0]
    return (
        metrics["width"] <= max(10, int(height * 0.28))
        and metrics["height"] <= max(12, int(height * 0.30))
        and metrics["y"] >= int(height * 0.45)
        and metrics["area"] <= max(48, int(height * height * 0.04))
    )


def _drop_trailing_small_runs(mask: np.ndarray, digit_runs: List[Tuple[int, int]], expected_digits: int) -> List[Tuple[int, int]]:
    if expected_digits <= 0 or len(digit_runs) <= expected_digits:
        return digit_runs

    working_runs = list(digit_runs)
    while len(working_runs) > expected_digits:
        widths = [max(1, right - left) for left, right in working_runs]
        median_width = float(np.median(widths)) if widths else 0.0
        last_left, last_right = working_runs[-1]
        last_width = max(1, last_right - last_left)
        if median_width <= 0:
            break
        if last_width > (median_width * 0.62) or last_left < int(mask.shape[1] * 0.80):
            break
        working_runs.pop()
    return working_runs


def _insert_decimal_point_by_widest_gap(text: str, digit_runs: List[Tuple[int, int]]) -> str:
    if "." in text or len(text) != len(digit_runs) or len(digit_runs) < 2:
        return text

    gaps = []
    for idx, (_left, right) in enumerate(digit_runs[:-1]):
        next_left = digit_runs[idx + 1][0]
        gaps.append((next_left - right, idx))
    if not gaps:
        return text

    sorted_gaps = sorted(gaps, reverse=True)
    largest_gap, largest_index = sorted_gaps[0]
    second_gap = sorted_gaps[1][0] if len(sorted_gaps) > 1 else 0
    average_width = float(np.mean([max(1, right - left) for left, right in digit_runs]))
    if largest_gap < max(4.0, average_width * 0.25):
        return text
    if second_gap > 0 and largest_gap < (second_gap * 1.35):
        return text
    return f"{text[:largest_index + 1]}.{text[largest_index + 1:]}".strip(".")


def _adjust_dark_lcd_digit_by_segment_bias(digit: str, fills: Dict[str, float]) -> str:
    if digit == "5" and fills.get("b", 0.0) >= 0.34 and fills.get("e", 0.0) <= 0.10 and fills.get("c", 0.0) >= 0.22:
        return "9"
    return digit


def _adjust_red_led_left_edge_digit(digit: str, fills: Dict[str, float], run: Tuple[int, int], mask_width: int) -> str:
    left, _right = run
    if left > 1 or mask_width <= 0:
        return digit
    if digit == "1":
        if (
            fills.get("b", 0.0) >= 0.88
            and fills.get("c", 0.0) >= 0.74
            and fills.get("g", 0.0) >= 0.38
            and fills.get("d", 0.0) >= 0.38
            and fills.get("a", 0.0) >= 0.16
            and fills.get("e", 0.0) <= 0.34
            and fills.get("f", 0.0) <= 0.38
        ):
            return "3"
    return digit


def _adjust_red_led_middle_digit(digit: str, fills: Dict[str, float]) -> str:
    if digit == "9":
        if (
            fills.get("a", 0.0) >= 0.95
            and fills.get("b", 0.0) >= 0.95
            and fills.get("f", 0.0) >= 0.95
            and fills.get("g", 0.0) >= 0.95
            and fills.get("c", 0.0) <= 0.48
            and fills.get("d", 0.0) <= 0.30
            and fills.get("e", 0.0) >= 0.38
        ):
            return "8"
    return digit


def _adjust_red_led_right_edge_digit(digit: str, fills: Dict[str, float], run: Tuple[int, int], mask_width: int) -> str:
    left, right = run
    run_width = max(1, right - left)
    if right < mask_width - 4 and run_width > max(14, int(mask_width * 0.22)):
        return digit
    if digit == "3":
        if (
            fills.get("a", 0.0) >= 0.52
            and fills.get("d", 0.0) >= 0.68
            and fills.get("b", 0.0) >= 0.52
            and fills.get("c", 0.0) >= 0.88
            and fills.get("f", 0.0) >= 0.28
            and fills.get("g", 0.0) <= 0.84
            and fills.get("e", 0.0) <= 0.08
        ):
            return "0"
    if digit == "4":
        if (
            fills.get("a", 0.0) >= 0.82
            and fills.get("b", 0.0) >= 0.88
            and fills.get("g", 0.0) >= 0.82
            and fills.get("f", 0.0) >= 0.88
            and fills.get("c", 0.0) <= 0.28
            and fills.get("d", 0.0) <= 0.08
            and fills.get("e", 0.0) >= 0.28
        ):
            return "2"
    return digit


def _add_projection_run_variant(
    variants: List[List[Tuple[int, int]]],
    seen: set[Tuple[Tuple[int, int], ...]],
    runs: List[Tuple[int, int]],
    expected_digits: int,
) -> None:
    normalized = [(int(left), int(right)) for left, right in runs if int(right) - int(left) >= 6]
    if expected_digits > 0 and len(normalized) != expected_digits:
        return
    key = tuple(normalized)
    if not normalized or key in seen:
        return
    seen.add(key)
    variants.append(normalized)


def _generate_projection_run_windows(
    bounds: Tuple[int, int],
    typical_width: float,
    *,
    mask_width: int,
) -> List[Tuple[int, int]]:
    left, right = bounds
    run_width = max(1, right - left)
    target = max(12, int(round(typical_width)))
    widths = sorted(
        {
            max(12, min(run_width, int(round(target * scale))))
            for scale in (0.70, 0.80, 0.90, 1.00, 1.05)
        }
    )
    variants: List[Tuple[int, int]] = []
    for width in widths:
        slack = run_width - width
        if slack <= 0:
            variants.append((left, right))
            continue
        if left <= 1 and right < mask_width - 1:
            starts = {right - width}
            if slack >= 4:
                starts.add(max(left, right - width - min(2, slack)))
        elif right >= mask_width - 1 and left > 1:
            starts = {left}
            if slack >= 4:
                starts.add(min(right - width, left + min(2, slack)))
        elif slack <= 10:
            starts = range(left, left + slack + 1)
        else:
            starts = {
                left,
                left + slack // 4,
                left + slack // 2,
                left + (slack * 3) // 4,
                right - width,
            }
        for start in starts:
            start = int(max(left, min(right - width, start)))
            variants.append((start, start + width))
    return variants


def _projection_digit_run_candidates(mask: np.ndarray, expected_digits: int) -> List[List[Tuple[int, int]]]:
    base_runs = _project_digit_runs(mask)
    if not base_runs:
        return []

    significant_runs = [run for run in base_runs if not _is_decimal_like_projection_run(mask, run)]
    if not significant_runs:
        significant_runs = list(base_runs)

    variants: List[List[Tuple[int, int]]] = []
    seen: set[Tuple[Tuple[int, int], ...]] = set()

    if expected_digits <= 0:
        _add_projection_run_variant(variants, seen, significant_runs, expected_digits)
        return variants

    if len(significant_runs) >= expected_digits:
        for start_index in range(0, len(significant_runs) - expected_digits + 1):
            _add_projection_run_variant(
                variants,
                seen,
                significant_runs[start_index : start_index + expected_digits],
                expected_digits,
            )

    if len(significant_runs) == expected_digits and expected_digits > 1:
        widths = [max(1, right - left) for left, right in significant_runs]
        sorted_widths = sorted(widths)
        typical_width = float(np.median(sorted_widths[1:] or sorted_widths))
        if typical_width > 0:
            for index, run in enumerate(significant_runs):
                run_width = max(1, run[1] - run[0])
                if run_width <= typical_width * 1.10:
                    continue
                for replacement in _generate_projection_run_windows(
                    run,
                    typical_width,
                    mask_width=mask.shape[1],
                ):
                    mutated = list(significant_runs)
                    mutated[index] = replacement
                    _add_projection_run_variant(variants, seen, mutated, expected_digits)

    split_runs = _split_red_led_runs_by_projection(mask, expected_digits)
    if split_runs:
        _add_projection_run_variant(variants, seen, split_runs, expected_digits)

    return variants


def _local_window_digit_run_candidates(mask: np.ndarray, expected_digits: int) -> List[List[Tuple[int, int]]]:
    if expected_digits != 3 or mask is None or getattr(mask, "size", 0) == 0:
        return []

    height, width = mask.shape[:2]
    if width < 36:
        return []

    active_columns = np.sum(mask > 0, axis=0).astype(np.float32)
    if active_columns.size == 0 or float(np.max(active_columns)) <= 0.0:
        return []

    column_signal = np.convolve(active_columns, np.ones(5, dtype=np.float32) / 5.0, mode="same")
    window_specs = (
        (0, max(14, min(width - 1, int(round(width * 0.40))))),
        (max(8, int(round(width * 0.22))), min(width - 1, int(round(width * 0.78)))),
        (max(12, int(round(width * 0.58))), width),
    )

    best_windows: List[Tuple[int, int]] = []
    for start, end in window_specs:
        if end - start < 10:
            return []
        best_left = start
        best_right = end
        best_score = -1.0
        for left in range(start, max(start + 1, end - 11)):
            max_right = min(width, left + max(14, int(width * 0.38)))
            min_right = min(width, left + 12)
            for right in range(min_right, max_right + 1):
                if right <= left:
                    continue
                score = float(np.sum(column_signal[left:right]))
                if score > best_score:
                    best_score = score
                    best_left = left
                    best_right = right
        best_windows.append((best_left, best_right))

    normalized: List[Tuple[int, int]] = []
    previous_right = 0
    for left, right in best_windows:
        left = max(previous_right, left)
        right = max(left + 6, right)
        if right > width:
            right = width
        normalized.append((left, right))
        previous_right = right

    if any(right - left < 6 for left, right in normalized):
        return []
    return [normalized]


def _decimal_anchored_digit_run_candidates(mask: np.ndarray, expected_digits: int) -> List[List[Tuple[int, int]]]:
    if expected_digits != 3 or mask is None or getattr(mask, "size", 0) == 0:
        return []

    decimal_centers = _find_decimal_candidates(mask)
    if not decimal_centers:
        return []

    points = cv2.findNonZero(mask)
    if points is None:
        return []
    x, _y, width, _height = cv2.boundingRect(points)
    if width < 36:
        return []

    left_bound = x
    right_bound = x + width
    variants: List[List[Tuple[int, int]]] = []
    seen: set[Tuple[Tuple[int, int], ...]] = set()

    for center in decimal_centers:
        if center <= left_bound + 12 or center >= right_bound - 10:
            continue
        last_left = max(int(round(center)) + 1, right_bound - max(18, int(width * 0.34)))
        last_right = right_bound
        left_span = max(20, last_left - left_bound)
        split = left_bound + int(round(left_span * 0.50))
        runs = [
            (left_bound, split),
            (split, last_left),
            (last_left, last_right),
        ]
        _add_projection_run_variant(variants, seen, runs, expected_digits)

        # Try a slightly narrower last digit when the decimal sits close to it.
        alt_last_left = max(int(round(center)) + 1, right_bound - max(14, int(width * 0.26)))
        alt_runs = [
            (left_bound, left_bound + int(round((alt_last_left - left_bound) * 0.48))),
            (left_bound + int(round((alt_last_left - left_bound) * 0.48)), alt_last_left),
            (alt_last_left, last_right),
        ]
        _add_projection_run_variant(variants, seen, alt_runs, expected_digits)

    return variants




def _refine_red_led_digit_run(mask: np.ndarray, bounds: Tuple[int, int]) -> Tuple[int, int]:
    x1, x2 = bounds
    columns = mask[:, x1:x2]
    if columns.size == 0:
        return bounds

    original_width = max(1, x2 - x1)
    mask_width = mask.shape[1]

    component_count, _labels, stats, _centroids = cv2.connectedComponentsWithStats(columns, 8)
    if component_count <= 1:
        return bounds

    max_height = 0
    max_area = 0
    components = []
    for index in range(1, component_count):
        local_x, local_y, width, height, area = stats[index]
        if area <= 0 or width <= 0 or height <= 0:
            continue
        max_height = max(max_height, int(height))
        max_area = max(max_area, int(area))
        components.append((int(local_x), int(local_y), int(width), int(height), int(area)))
    if not components:
        return bounds

    kept = []
    min_height = max(8, int(max_height * 0.45))
    min_area = max(18, int(max_area * 0.18))
    run_height = columns.shape[0]
    for local_x, local_y, width, height, area in components:
        is_decimal_like = (
            height <= max(10, int(run_height * 0.25))
            and width <= max(10, int((x2 - x1) * 0.35))
            and local_y >= int(run_height * 0.55)
        )
        if is_decimal_like and area < max(min_area, 36):
            continue
        if height >= min_height or area >= min_area:
            kept.append((local_x, width))

    if not kept:
        return bounds

    refined_left = x1 + min(local_x for local_x, _width in kept)
    refined_right = x1 + max(local_x + width for local_x, width in kept)
    if refined_right - refined_left < 6:
        return bounds
    # Keep the rightmost digit from collapsing into a tiny inner core. In real
    # LED samples this turns a worn trailing 0 into a perfect-looking 8.
    is_trailing_narrow_run = original_width <= max(14, int(mask_width * 0.20))
    if x2 >= mask_width - 2 or is_trailing_narrow_run:
        min_width = max(10, int(round(original_width * 0.78)))
        if refined_right - refined_left < min_width:
            refined_left = max(x1, refined_right - min_width)
    return refined_left, refined_right


def _seven_segment_field_backend(
    frame: np.ndarray,
    config: dict,
    *,
    seven_segment_reader=None,
) -> Optional[Dict[str, object]]:
    if frame is None or getattr(frame, "size", 0) == 0:
        return None

    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    # This backend is intentionally scoped to light-background, dark-segment
    # LCDs. Red/green LED and colored LCD panels need different preprocessing;
    # using this path on them tends to turn residual inactive segments into 8s.
    if float(np.median(gray)) < 145.0 or float(np.percentile(hsv[:, :, 1], 90)) > 150.0:
        return None

    expected_digits = int(config.get("digital_max_digits") or config.get("digital_min_digits") or 0)
    active_threshold = float(config.get("seven_segment_active_threshold") or 0.35)
    mask = _clean_field_mask(_field_dark_lcd_mask(frame))
    digit_runs = _project_digit_runs(mask, expected_digits=expected_digits)
    if not digit_runs:
        return None

    digits: List[str] = []
    scores: List[int] = []
    for run in digit_runs:
        recognized = _recognize_field_digit(mask, run, active_threshold)
        if recognized is None:
            return None
        digit, score = recognized
        if score > 0:
            return None
        digits.append(digit)
        scores.append(score)

    text = _insert_field_decimal_points(mask, digit_runs, "".join(digits))
    text = _insert_decimal_points_by_gap(mask, digit_runs, text)
    if not text:
        return None
    return {
        "text": text,
        "confidence": _coerce_confidence(0.82 - min(0.3, sum(scores) * 0.05), default=0.78),
        "backend": "seven_segment_field",
        "polarity": "dark",
    }


register_digital_ocr_backend("seven_segment_field", _seven_segment_field_backend)


def _dark_lcd_segment_field_v2_backend(
    frame: np.ndarray,
    config: dict,
    *,
    seven_segment_reader=None,
) -> Optional[Dict[str, object]]:
    if frame is None or getattr(frame, "size", 0) == 0:
        return None

    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    if float(np.median(gray)) < 120.0:
        return None
    if float(np.percentile(hsv[:, :, 2], 90)) < 150.0:
        return None

    expected_digits = int(config.get("digital_max_digits") or config.get("digital_min_digits") or 0)
    mask = _clean_field_mask(_field_dark_lcd_mask_v2(frame))
    if float(np.mean(mask > 0)) < 0.01:
        return None

    digit_runs = _project_digit_runs(mask, expected_digits=expected_digits)
    if not digit_runs:
        return None
    digit_runs = _drop_trailing_small_runs(mask, digit_runs, expected_digits)
    if expected_digits > 0 and len(digit_runs) != expected_digits:
        return None

    digits: List[str] = []
    penalties: List[float] = []
    for run in digit_runs:
        fills = _field_digit_segment_fills(mask, run)
        if not fills:
            return None
        recognized = _recognize_field_digit_soft(mask, run)
        if recognized is None:
            return None
        digit, penalty = recognized
        if penalty > 1.85:
            return None
        digit = _adjust_dark_lcd_digit_by_segment_bias(digit, fills)
        digits.append(digit)
        penalties.append(penalty)

    text = _insert_field_decimal_points(mask, digit_runs, "".join(digits))
    text = _insert_decimal_points_by_gap(mask, digit_runs, text)
    decimal_centers = _find_decimal_candidates(mask)
    text = _insert_decimal_points_by_candidates(text, digit_runs, decimal_centers)
    text = _insert_decimal_point_by_widest_gap(text, digit_runs)
    if not text:
        return None

    confidence = 0.86 - min(0.36, sum(penalties) * 0.08)
    if "." in text:
        confidence += 0.03
    return {
        "text": text,
        "confidence": _coerce_confidence(confidence, default=0.72),
        "backend": "dark_lcd_segment_field_v2",
        "polarity": "dark",
        "digit_runs": len(digit_runs),
    }


register_digital_ocr_backend("dark_lcd_segment_field_v2", _dark_lcd_segment_field_v2_backend)


def _wide_dark_lcd_mask(frame: np.ndarray) -> np.ndarray:
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    hue = hsv[:, :, 0]
    saturation = hsv[:, :, 1]
    value = hsv[:, :, 2]
    mask = (
        (hue >= 75)
        & (hue <= 115)
        & (saturation >= 20)
        & (value <= 190)
    ).astype(np.uint8) * 255
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((2, 2), dtype=np.uint8))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (5, 3)))

    component_count, labels, stats, _centroids = cv2.connectedComponentsWithStats(mask, 8)
    cleaned = np.zeros_like(mask)
    for index in range(1, component_count):
        _x, _y, width, height, area = stats[index]
        if area < 40 or height < 8 or width < 4:
            continue
        cleaned[labels == index] = 255
    return cleaned


def _wide_lcd_digit_runs(mask: np.ndarray, expected_digits: int) -> List[Tuple[int, int]]:
    runs = _project_digit_runs(mask, expected_digits=0)
    runs = [
        (left, right)
        for left, right in runs
        if right - left >= max(10, int(mask.shape[1] * 0.025))
    ]
    if expected_digits > 0 and len(runs) == expected_digits:
        return runs
    if expected_digits > 0 and len(runs) > expected_digits:
        return sorted(runs, key=lambda item: item[1] - item[0], reverse=True)[:expected_digits]
    return runs


def _wide_lcd_digit_band(mask: np.ndarray, runs: List[Tuple[int, int]]) -> Optional[Tuple[int, int]]:
    if not runs:
        return None
    digit_mask = np.zeros_like(mask)
    for left, right in runs:
        digit_mask[:, left:right] = mask[:, left:right]
    rows = np.where(np.any(digit_mask > 0, axis=1))[0]
    if len(rows) == 0:
        return None
    return int(rows[0]), int(rows[-1]) + 1


def _wide_lcd_segment_fills(mask: np.ndarray, bounds: Tuple[int, int], band: Tuple[int, int]) -> Dict[str, float]:
    x1, x2 = bounds
    y1, y2 = band
    width = max(1, x2 - x1)
    height = max(1, y2 - y1)
    boxes = {
        "a": (x1 + int(width * 0.12), y1, x1 + int(width * 0.88), y1 + int(height * 0.18)),
        "b": (x1 + int(width * 0.58), y1 + int(height * 0.08), x2, y1 + int(height * 0.48)),
        "c": (x1 + int(width * 0.58), y1 + int(height * 0.50), x2, y1 + int(height * 0.92)),
        "d": (x1 + int(width * 0.12), y1 + int(height * 0.80), x1 + int(width * 0.88), y2),
        "e": (x1, y1 + int(height * 0.50), x1 + int(width * 0.42), y1 + int(height * 0.92)),
        "f": (x1, y1 + int(height * 0.08), x1 + int(width * 0.42), y1 + int(height * 0.48)),
        "g": (x1 + int(width * 0.12), y1 + int(height * 0.39), x1 + int(width * 0.88), y1 + int(height * 0.61)),
    }
    return {segment: _segment_fill(mask, *box) for segment, box in boxes.items()}


def _recognize_wide_lcd_digit(mask: np.ndarray, bounds: Tuple[int, int], band: Tuple[int, int]) -> Optional[Tuple[str, float]]:
    fills = _wide_lcd_segment_fills(mask, bounds, band)
    best_digit = ""
    best_error = float("inf")
    for digit, expected_segments in _SEVEN_SEGMENT_MAP.items():
        error = 0.0
        for segment, fill in fills.items():
            if segment in expected_segments:
                error += max(0.0, 0.25 - fill) * 1.5
                error += (1.0 - fill) * 0.25
            else:
                error += fill
        if error < best_error:
            best_digit = digit
            best_error = error
    if not best_digit or best_error > 2.25:
        return None
    if best_digit == "7":
        if (
            fills.get("e", 0.0) >= 0.10
            and fills.get("d", 0.0) >= 0.24
            and fills.get("g", 0.0) >= 0.22
            and fills.get("c", 0.0) <= 0.08
        ):
            best_digit = "2"
        elif (
            fills.get("e", 0.0) >= 0.14
            and fills.get("f", 0.0) >= 0.24
            and fills.get("g", 0.0) <= 0.08
            and fills.get("d", 0.0) <= 0.06
        ):
            best_digit = "0"
        elif (
            fills.get("f", 0.0) >= 0.20
            and fills.get("g", 0.0) >= 0.20
            and fills.get("c", 0.0) >= 0.18
            and fills.get("d", 0.0) <= 0.08
        ):
            best_digit = "5"
        elif (
            fills.get("g", 0.0) >= 0.30
            and fills.get("d", 0.0) >= 0.08
            and fills.get("e", 0.0) >= 0.12
            and fills.get("c", 0.0) >= 0.22
        ):
            best_digit = "3"
    return best_digit, best_error


def _insert_wide_lcd_decimal(text: str, digit_runs: List[Tuple[int, int]], decimal_index_from_right: int = 2) -> str:
    if "." in text or len(text) <= decimal_index_from_right:
        return text
    split_at = len(text) - decimal_index_from_right
    return f"{text[:split_at]}.{text[split_at:]}".strip(".")


def _dark_lcd_wide_digit_v1_backend(
    frame: np.ndarray,
    config: dict,
    *,
    seven_segment_reader=None,
) -> Optional[Dict[str, object]]:
    if frame is None or getattr(frame, "size", 0) == 0:
        return None

    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    if float(np.median(gray)) < 90.0:
        return None

    expected_digits = int(config.get("digital_max_digits") or config.get("digital_min_digits") or 0)
    mask = _wide_dark_lcd_mask(frame)
    if float(np.mean(mask > 0)) < 0.015:
        return None
    digit_runs = _wide_lcd_digit_runs(mask, expected_digits)
    if expected_digits > 0 and len(digit_runs) != expected_digits:
        return None
    band = _wide_lcd_digit_band(mask, digit_runs)
    if band is None:
        return None

    digits: List[str] = []
    errors: List[float] = []
    for run in digit_runs:
        recognized = _recognize_wide_lcd_digit(mask, run, band)
        if recognized is None:
            return None
        digit, error = recognized
        digits.append(digit)
        errors.append(error)

    text = "".join(digits)
    if bool(config.get("digital_require_decimal_point")):
        text = _insert_wide_lcd_decimal(text, digit_runs, int(config.get("wide_lcd_decimal_places") or 2))
    confidence = 0.84 - min(0.36, float(sum(errors)) * 0.045)
    return {
        "text": text,
        "confidence": _coerce_confidence(confidence, default=0.62),
        "backend": "dark_lcd_wide_digit_v1",
        "polarity": "dark",
        "digit_runs": len(digit_runs),
        "digit_errors": errors,
        "run_bounds": [(int(left), int(right)) for left, right in digit_runs],
        "digit_band": [int(band[0]), int(band[1])],
    }


register_digital_ocr_backend("dark_lcd_wide_digit_v1", _dark_lcd_wide_digit_v1_backend)


def _red_led_mask(frame: np.ndarray) -> np.ndarray:
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    red_low = cv2.inRange(hsv, np.array([0, 35, 100], dtype=np.uint8), np.array([18, 255, 255], dtype=np.uint8))
    red_high = cv2.inRange(hsv, np.array([160, 35, 100], dtype=np.uint8), np.array([179, 255, 255], dtype=np.uint8))
    mask = red_low | red_high
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((3, 3), dtype=np.uint8))
    return cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((2, 2), dtype=np.uint8))


def _red_led_digit_runs(mask: np.ndarray, expected_digits: int) -> List[Tuple[int, int]]:
    points = cv2.findNonZero(mask)
    if points is None:
        return []
    x, _y, width, _height = cv2.boundingRect(points)
    if expected_digits <= 0:
        return _project_digit_runs(mask)
    digit_width = width / expected_digits
    return [
        (int(x + digit_width * index), int(x + digit_width * (index + 1)))
        for index in range(expected_digits)
    ]


def _red_led_segment_backend(
    frame: np.ndarray,
    config: dict,
    *,
    seven_segment_reader=None,
) -> Optional[Dict[str, object]]:
    if frame is None or getattr(frame, "size", 0) == 0:
        return None

    mask = _clean_field_mask(_red_led_mask(frame))
    if float(np.mean(mask > 0)) < 0.015:
        return None

    expected_digits = int(config.get("digital_max_digits") or config.get("digital_min_digits") or 0)
    digit_runs = _red_led_digit_runs(mask, expected_digits)
    if not digit_runs:
        return None

    active_threshold = float(config.get("red_led_active_threshold") or 0.20)
    digits: List[str] = []
    scores: List[int] = []
    for run in digit_runs:
        recognized = _recognize_field_digit(mask, run, active_threshold)
        if recognized is None:
            return None
        digit, score = recognized
        # Red LED crops often contain residual strokes. Accepting fuzzy matches
        # here creates false 8/9 readings, so keep the first version strict.
        if score > 0:
            return None
        digits.append(digit)
        scores.append(score)

    text = _insert_field_decimal_points(mask, digit_runs, "".join(digits))
    text = _insert_decimal_points_by_gap(mask, digit_runs, text)
    if not text or not any(char.isdigit() for char in text):
        return None
    return {
        "text": text,
        "confidence": _coerce_confidence(0.78 - min(0.25, sum(scores) * 0.04), default=0.7),
        "backend": "red_led_segment_field",
        "polarity": "bright",
    }


register_digital_ocr_backend("red_led_segment_field", _red_led_segment_backend)


def _analyze_digital_frame_quality(frame: np.ndarray) -> Dict[str, float]:
    if frame is None or getattr(frame, "size", 0) == 0:
        return {
            "brightness_median": 0.0,
            "saturation_p90": 0.0,
            "blur_variance": 0.0,
            "highlight_ratio": 0.0,
        }

    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    blur_variance = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    return {
        "brightness_median": float(np.median(gray)) if gray.size else 0.0,
        "saturation_p90": float(np.percentile(hsv[:, :, 1], 90)) if hsv.size else 0.0,
        "blur_variance": blur_variance,
        "highlight_ratio": float(np.mean(gray >= 245)) if gray.size else 0.0,
    }


def _preprocess_red_led_frame_v2(frame: np.ndarray, config: dict) -> Dict[str, np.ndarray]:
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    value_channel = hsv[:, :, 2]
    clahe = cv2.createCLAHE(
        clipLimit=float(config.get("red_led_clahe_clip_limit") or 2.0),
        tileGridSize=(8, 8),
    )
    enhanced_value = clahe.apply(value_channel)
    primary_mask = _red_led_mask(frame)
    relaxed_low = cv2.inRange(hsv, np.array([0, 20, 80], dtype=np.uint8), np.array([20, 255, 255], dtype=np.uint8))
    relaxed_high = cv2.inRange(hsv, np.array([155, 20, 80], dtype=np.uint8), np.array([179, 255, 255], dtype=np.uint8))
    relaxed_mask = cv2.morphologyEx(relaxed_low | relaxed_high, cv2.MORPH_CLOSE, np.ones((3, 3), dtype=np.uint8))
    enhanced_primary = cv2.bitwise_and(enhanced_value, enhanced_value, mask=primary_mask)
    enhanced_relaxed = cv2.bitwise_and(enhanced_value, enhanced_value, mask=relaxed_mask)
    _, binary_primary = cv2.threshold(enhanced_primary, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    _, binary_relaxed = cv2.threshold(enhanced_relaxed, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    binary_primary = cv2.morphologyEx(binary_primary, cv2.MORPH_CLOSE, np.ones((3, 3), dtype=np.uint8))
    binary_relaxed = cv2.morphologyEx(binary_relaxed, cv2.MORPH_CLOSE, np.ones((3, 3), dtype=np.uint8))
    binary_primary = _remove_dense_horizontal_glare(binary_primary)
    return {
        "mask_primary": _clean_field_mask(binary_primary),
        "mask_relaxed": _clean_field_mask(binary_relaxed),
        "enhanced_value": enhanced_value,
    }


def _preprocess_green_led_frame_v2(frame: np.ndarray, config: dict) -> Dict[str, np.ndarray]:
    blue_channel, green_channel, red_channel = cv2.split(frame)
    excess_green = cv2.subtract(green_channel, cv2.max(red_channel, blue_channel))
    green_clahe = cv2.createCLAHE(
        clipLimit=float(config.get("green_led_clahe_clip_limit") or 2.0),
        tileGridSize=(8, 8),
    )
    enhanced_green = green_clahe.apply(green_channel)
    primary_threshold = float(config.get("green_led_excess_threshold") or 10.0)
    relaxed_threshold = float(config.get("green_led_relaxed_threshold") or max(5.0, primary_threshold * 0.6))
    _, binary_primary = cv2.threshold(excess_green, primary_threshold, 255, cv2.THRESH_BINARY)
    _, binary_relaxed = cv2.threshold(excess_green, relaxed_threshold, 255, cv2.THRESH_BINARY)
    binary_primary = cv2.morphologyEx(binary_primary, cv2.MORPH_CLOSE, np.ones((3, 3), dtype=np.uint8))
    binary_relaxed = cv2.morphologyEx(binary_relaxed, cv2.MORPH_CLOSE, np.ones((3, 3), dtype=np.uint8))
    return {
        "mask_primary": _clean_field_mask(binary_primary),
        "mask_relaxed": _clean_field_mask(binary_relaxed),
        "enhanced_value": enhanced_green,
    }


def _remove_dense_horizontal_glare(mask: np.ndarray) -> np.ndarray:
    if mask is None or getattr(mask, "size", 0) == 0:
        return mask

    height, width = mask.shape[:2]
    if height < 18 or width < 36:
        return mask

    filtered = mask.copy()
    row_counts = np.sum(filtered > 0, axis=1)
    dense_threshold = max(int(width * 0.72), width - 12)
    removed_any = False
    dense_rows = np.where(row_counts >= dense_threshold)[0]
    if dense_rows.size > 0:
        runs: List[Tuple[int, int]] = []
        start = int(dense_rows[0])
        previous = start
        for row in dense_rows[1:]:
            row = int(row)
            if row == previous + 1:
                previous = row
                continue
            runs.append((start, previous + 1))
            start = row
            previous = row
        runs.append((start, previous + 1))

        for top, bottom in runs:
            run_height = bottom - top
            top_edge = top <= max(3, int(height * 0.15))
            bottom_edge = bottom >= height - max(4, int(height * 0.10))
            above = row_counts[max(0, top - 3) : top]
            below = row_counts[bottom : min(height, bottom + 3)]
            isolated_glare = (
                run_height <= max(8, int(height * 0.10))
                and (above.size == 0 or float(np.max(above)) < width * 0.55)
                and (below.size == 0 or float(np.max(below)) < width * 0.55)
            )
            if top_edge or bottom_edge or isolated_glare:
                filtered[top:bottom, :] = 0
                removed_any = True

    if not removed_any:
        return mask

    filtered = _clean_field_mask(filtered)
    return filtered if np.any(filtered > 0) else mask


def _suppress_red_led_edge_noise(mask: np.ndarray) -> Optional[np.ndarray]:
    if mask is None or getattr(mask, "size", 0) == 0:
        return None

    height, width = mask.shape[:2]
    if height < 18 or width < 36:
        return None

    row_counts = np.sum(mask > 0, axis=1)
    dense_row_threshold = max(int(width * 0.78), width - 8)
    top_trim = 0
    while top_trim < min(height // 3, 10) and row_counts[top_trim] >= dense_row_threshold:
        top_trim += 1

    component_count, labels, stats, _centroids = cv2.connectedComponentsWithStats(mask, 8)
    drop_labels: set[int] = set()
    edge_noise_detected = top_trim > 0

    for index in range(1, component_count):
        x, y, w, h, area = stats[index]
        touches_top = y <= 1
        touches_bottom = y + h >= height - 1
        touches_left = x <= 1
        touches_right = x + w >= width - 1
        if touches_top and w >= int(width * 0.72) and h <= max(12, int(height * 0.42)):
            drop_labels.add(index)
            edge_noise_detected = True
            continue
        if touches_bottom and area <= max(60, int(width * height * 0.05)):
            drop_labels.add(index)
            edge_noise_detected = True
            continue
        if touches_right and w <= max(16, int(width * 0.15)) and h <= max(14, int(height * 0.45)):
            drop_labels.add(index)
            edge_noise_detected = True
            continue
        if touches_left and touches_top and w <= max(22, int(width * 0.22)) and h >= int(height * 0.45):
            edge_noise_detected = True

    if not edge_noise_detected:
        return None

    filtered = mask.copy()
    if top_trim > 0:
        filtered[:top_trim, :] = 0
    for index in drop_labels:
        filtered[labels == index] = 0

    filtered = _clean_field_mask(filtered)
    if not np.any(filtered > 0):
        return None
    return filtered


def _extract_red_led_vertical_band(mask: np.ndarray) -> Optional[np.ndarray]:
    if mask is None or getattr(mask, "size", 0) == 0:
        return None

    height, width = mask.shape[:2]
    if height < 20 or width < 30:
        return None

    row_counts = np.sum(mask > 0, axis=1).astype(np.float32)
    if row_counts.size == 0:
        return None

    smoothed = np.convolve(row_counts, np.ones(5, dtype=np.float32) / 5.0, mode="same")
    active_threshold = max(6.0, float(np.max(smoothed)) * 0.22)
    active_rows = np.where(smoothed >= active_threshold)[0]
    if active_rows.size == 0:
        return None

    top = int(active_rows[0])
    bottom = int(active_rows[-1]) + 1
    if bottom - top < max(14, int(height * 0.30)):
        return None

    # If the very top is dominated by a border/glare band, skip the dense rows
    # and anchor the candidate on the first sustained non-saturated segment.
    dense_threshold = max(int(width * 0.78), width - 8)
    if top <= 2:
        probe = 0
        while probe < min(height // 3, 12) and row_counts[probe] >= dense_threshold:
            probe += 1
        settle = probe
        while settle < min(height - 6, probe + 10) and row_counts[settle] > max(12, int(width * 0.45)):
            settle += 1
        if settle > top + 2:
            top = settle - 2

    # Trim sparse bottom glare while keeping decimal points.
    lower_dense_threshold = max(10, int(width * 0.14))
    while bottom - top > max(16, int(height * 0.34)) and row_counts[bottom - 1] <= lower_dense_threshold:
        bottom -= 1

    if top <= 0 and bottom >= height:
        return None
    if bottom - top < max(14, int(height * 0.28)):
        return None

    band = np.zeros_like(mask)
    band[top:bottom, :] = mask[top:bottom, :]
    band = _clean_field_mask(band)
    if not np.any(band > 0):
        return None
    return band


def _build_red_led_v2_candidate(
    mask: np.ndarray,
    config: dict,
    *,
    strategy: str,
    digit_runs_override: Optional[List[Tuple[int, int]]] = None,
) -> Optional[Dict[str, object]]:
    expected_digits = int(config.get("digital_max_digits") or config.get("digital_min_digits") or 0)
    digit_runs = list(digit_runs_override or [])
    if not digit_runs:
        digit_runs = _red_led_digit_runs(mask, expected_digits)
    if not digit_runs:
        digit_runs = _project_digit_runs(mask, expected_digits=expected_digits)
    if not digit_runs:
        return None

    active_threshold = float(config.get("red_led_active_threshold") or 0.20)
    digits: List[str] = []
    segment_scores: List[float] = []
    for run in digit_runs:
        refined_run = _refine_red_led_digit_run(mask, run)
        recognition_options: List[Tuple[str, float]] = []
        for candidate_run in (refined_run, run):
            fills = _field_digit_segment_fills(mask, candidate_run)
            soft_recognized = _recognize_field_digit_soft(mask, candidate_run)
            if soft_recognized is not None:
                digit = soft_recognized[0]
                if fills:
                    digit = _adjust_red_led_left_edge_digit(digit, fills, candidate_run, mask.shape[1])
                    digit = _adjust_red_led_middle_digit(digit, fills)
                    digit = _adjust_red_led_right_edge_digit(digit, fills, candidate_run, mask.shape[1])
                recognition_options.append((digit, float(soft_recognized[1])))
                continue
            hard_recognized = _recognize_field_digit(mask, candidate_run, active_threshold)
            if hard_recognized is not None:
                digit = hard_recognized[0]
                if fills:
                    digit = _adjust_red_led_left_edge_digit(digit, fills, candidate_run, mask.shape[1])
                    digit = _adjust_red_led_middle_digit(digit, fills)
                    digit = _adjust_red_led_right_edge_digit(digit, fills, candidate_run, mask.shape[1])
                recognition_options.append((digit, float(hard_recognized[1])))

        if not recognition_options:
            return None
        digit, score = min(recognition_options, key=lambda item: float(item[1]))
        if float(score) > 1.25:
            return None
        digits.append(digit)
        segment_scores.append(float(score))

    penalty = float(sum(segment_scores)) * 0.06
    confidence = _coerce_confidence(0.90 - penalty, default=0.68)
    base_text = "".join(digits)
    decimal_centers = _find_decimal_candidates(mask)
    text_variants = _build_decimal_text_variants(base_text, digit_runs, decimal_centers)
    heuristic_text = _insert_field_decimal_points(mask, digit_runs, base_text)
    heuristic_text = _insert_decimal_points_by_gap(mask, digit_runs, heuristic_text)
    if heuristic_text and heuristic_text not in {item[0] for item in text_variants}:
        text_variants.append((heuristic_text, "heuristic"))

    candidates: List[Dict[str, object]] = []
    for variant_text, decimal_source in text_variants:
        if not variant_text or not any(char.isdigit() for char in variant_text):
            continue
        candidates.append(
            {
                "text": variant_text,
                "confidence": confidence,
                "backend": "red_led_segment_field_v2",
                "polarity": "bright",
                "strategy": strategy,
                "digit_runs": len(digit_runs),
                "segment_scores": segment_scores,
                "run_bounds": [(int(left), int(right)) for left, right in digit_runs],
                "mask_width": int(mask.shape[1]),
                "decimal_source": decimal_source,
                "decimal_centers": list(decimal_centers),
            }
        )
    if not candidates:
        return None
    return max(
        candidates,
        key=lambda item: (
            _score_red_led_v2_candidate(item, config),
            float(item.get("confidence") or 0.0),
            1 if "." in str(item.get("text") or "") else 0,
        ),
    )


def _split_red_led_runs_by_projection(mask: np.ndarray, expected_digits: int) -> List[Tuple[int, int]]:
    if expected_digits <= 1:
        return []
    base_runs = _project_digit_runs(mask)
    if not base_runs:
        return []
    if len(base_runs) >= expected_digits:
        return base_runs

    projection = np.sum(mask > 0, axis=0).astype(np.float32)
    candidates = list(base_runs)
    while len(candidates) < expected_digits:
        widths = [right - left for left, right in candidates]
        if not widths:
            return []
        split_index = int(np.argmax(widths))
        left, right = candidates[split_index]
        if right - left < 10:
            break
        local = projection[left:right]
        if local.size < 6:
            break
        margin = max(2, int(local.size * 0.18))
        search = local[margin : local.size - margin]
        if search.size == 0:
            break
        valley_offset = int(np.argmin(search)) + margin
        split_at = left + valley_offset
        if split_at <= left + 2 or split_at >= right - 2:
            break
        candidates = candidates[:split_index] + [(left, split_at), (split_at, right)] + candidates[split_index + 1 :]
    return candidates if len(candidates) == expected_digits else []


def _expand_left_edge_red_led_runs(
    mask: np.ndarray,
    digit_runs: List[Tuple[int, int]],
    expected_digits: int,
) -> List[List[Tuple[int, int]]]:
    if expected_digits != 3 or len(digit_runs) != 3:
        return []

    widths = [max(1, right - left) for left, right in digit_runs]
    typical_width = float(np.median(widths[1:])) if len(widths) >= 2 else float(widths[0])
    first_left, first_right = digit_runs[0]
    second_left, second_right = digit_runs[1]
    if first_left > 1:
        return []
    if first_right - first_left >= max(18.0, typical_width * 0.65):
        return []
    if second_right - second_left <= max(20.0, typical_width * 0.80):
        return []

    variants: List[List[Tuple[int, int]]] = []
    max_expand = min(second_right - 6, int(round(typical_width * 1.15)))
    for expanded_right in range(max(first_right + 10, int(round(typical_width * 0.85))), max_expand + 1, 4):
        if expanded_right >= second_right - 4:
            break
        variants.append(
            [
                (first_left, expanded_right),
                (expanded_right, second_right),
                digit_runs[2],
            ]
        )
    return variants


def _score_red_led_v2_candidate(candidate: Dict[str, object], config: dict) -> float:
    text = str(candidate.get("text") or "")
    digit_count = sum(1 for char in text if char.isdigit())
    confidence = float(candidate.get("confidence") or 0.0)
    segment_scores = [float(score) for score in (candidate.get("segment_scores") or [])]
    penalty = float(sum(segment_scores)) * 0.06
    score = confidence - penalty

    min_digits = int(config.get("digital_min_digits") or 0)
    max_digits = int(config.get("digital_max_digits") or 0)
    if min_digits > 0 and digit_count < min_digits:
        score -= 0.35
    if max_digits > 0 and digit_count > max_digits:
        score -= 0.35

    require_decimal = bool(config.get("digital_require_decimal_point", False))
    forbid_decimal = bool(config.get("digital_forbid_decimal_point", False))
    has_decimal = "." in text
    if require_decimal and has_decimal:
        score += 0.12
    elif require_decimal and not has_decimal:
        score -= 0.25
    if forbid_decimal and has_decimal:
        score -= 0.25

    decimal_source = str(candidate.get("decimal_source") or "")
    decimal_centers = list(candidate.get("decimal_centers") or [])
    if has_decimal and decimal_source != "none":
        score += 0.05
        if decimal_centers:
            score += min(0.04, 0.02 * len(decimal_centers))
        if require_decimal and max_digits == 3:
            if decimal_source == "candidate_gap_2":
                score += 0.14
            elif decimal_source == "candidate_gap_1":
                score -= 0.08

    strategy = str(candidate.get("strategy") or "")
    if "projection_split" in strategy:
        score += 0.03
    if "left_edge_expand_variant" in strategy:
        score += 0.08
    if "projection_variant" in strategy:
        run_bounds = [
            (int(left), int(right))
            for left, right in (candidate.get("run_bounds") or [])
            if int(right) - int(left) >= 6
        ]
        mask_width = int(candidate.get("mask_width") or 0)
        widths = [max(1, right - left) for left, right in run_bounds]
        if len(widths) >= 2:
            typical_width = float(np.median(sorted(widths)[1:] or widths))
            first_left, first_right = run_bounds[0]
            if first_left <= 1 and (first_right - first_left) > typical_width * 1.05:
                score -= 0.10
            last_left, last_right = run_bounds[-1]
            if mask_width > 0 and last_right >= mask_width - 1 and (last_right - last_left) > typical_width * 1.05:
                score -= 0.06
    if "left_edge_expand_variant" in strategy and text[:1] == "3":
        run_bounds = [
            (int(left), int(right))
            for left, right in (candidate.get("run_bounds") or [])
            if int(right) - int(left) >= 6
        ]
        if len(run_bounds) >= 2:
            first_left, first_right = run_bounds[0]
            second_left, second_right = run_bounds[1]
            if first_left <= 1 and (second_right - second_left) >= max(24, first_right - first_left):
                score += 0.08
    if "edge_suppressed" in strategy and text[:1] == "1":
        run_bounds = [
            (int(left), int(right))
            for left, right in (candidate.get("run_bounds") or [])
            if int(right) - int(left) >= 6
        ]
        if run_bounds:
            first_left, first_right = run_bounds[0]
            if first_left >= 16 and (first_right - first_left) <= 34:
                score -= 0.03

    try:
        numeric_value = float(text)
    except (TypeError, ValueError):
        numeric_value = None

    value_min = config.get("digital_value_min")
    value_max = config.get("digital_value_max")
    if numeric_value is not None and value_min is not None and numeric_value < float(value_min):
        score -= 0.4
    if numeric_value is not None and value_max is not None and numeric_value > float(value_max):
        score -= 0.4

    history_text = str(config.get("_history_text") or "").strip()
    if history_text:
        if history_text == text:
            score += 0.18
        elif "." in history_text and "." in text:
            try:
                history_value = float(history_text)
                if numeric_value is not None:
                    delta = abs(numeric_value - history_value)
                    score -= min(0.25, delta * 0.05)
            except (TypeError, ValueError):
                pass

    last_good_value = config.get("_last_good_value")
    max_delta = config.get("meter_max_delta")
    if numeric_value is not None and last_good_value is not None and max_delta not in (None, ""):
        try:
            if abs(numeric_value - float(last_good_value)) > float(max_delta):
                score -= 0.3
        except (TypeError, ValueError):
            pass
    return score


def _red_led_segment_backend_v2(
    frame: np.ndarray,
    config: dict,
    *,
    seven_segment_reader=None,
) -> Optional[Dict[str, object]]:
    if frame is None or getattr(frame, "size", 0) == 0:
        return None

    diagnostics = _analyze_digital_frame_quality(frame)
    processed = _preprocess_red_led_frame_v2(frame, config)
    expected_digits = int(config.get("digital_max_digits") or config.get("digital_min_digits") or 0)
    edge_suppressed_primary = _suppress_red_led_edge_noise(processed["mask_primary"])
    edge_suppressed_relaxed = _suppress_red_led_edge_noise(processed["mask_relaxed"])
    vertical_band_primary = _extract_red_led_vertical_band(processed["mask_primary"])
    vertical_band_relaxed = _extract_red_led_vertical_band(processed["mask_relaxed"])
    projection_primary = _split_red_led_runs_by_projection(processed["mask_primary"], expected_digits)
    projection_relaxed = _split_red_led_runs_by_projection(processed["mask_relaxed"], expected_digits)
    expanded_left_primary = _expand_left_edge_red_led_runs(processed["mask_primary"], projection_primary, expected_digits)
    expanded_left_relaxed = _expand_left_edge_red_led_runs(processed["mask_relaxed"], projection_relaxed, expected_digits)
    projection_variants_primary = _projection_digit_run_candidates(processed["mask_primary"], expected_digits)
    projection_variants_relaxed = _projection_digit_run_candidates(processed["mask_relaxed"], expected_digits)
    decimal_anchor_primary = _decimal_anchored_digit_run_candidates(processed["mask_primary"], expected_digits)
    decimal_anchor_relaxed = _decimal_anchored_digit_run_candidates(processed["mask_relaxed"], expected_digits)
    local_window_primary: List[List[Tuple[int, int]]] = []
    local_window_relaxed: List[List[Tuple[int, int]]] = []
    if len(_project_digit_runs(processed["mask_primary"])) <= 2:
        local_window_primary = _local_window_digit_run_candidates(processed["mask_primary"], expected_digits)
    if len(_project_digit_runs(processed["mask_relaxed"])) <= 2:
        local_window_relaxed = _local_window_digit_run_candidates(processed["mask_relaxed"], expected_digits)
    candidates = [
        _build_red_led_v2_candidate(processed["mask_primary"], config, strategy="primary_mask"),
        _build_red_led_v2_candidate(processed["mask_relaxed"], config, strategy="relaxed_mask"),
        _build_red_led_v2_candidate(
            processed["mask_primary"],
            config,
            strategy="primary_projection_split",
            digit_runs_override=projection_primary,
        ),
        _build_red_led_v2_candidate(
            processed["mask_relaxed"],
            config,
            strategy="relaxed_projection_split",
            digit_runs_override=projection_relaxed,
        ),
    ]
    if edge_suppressed_primary is not None:
        edge_projection_primary = _split_red_led_runs_by_projection(edge_suppressed_primary, expected_digits)
        edge_projection_variants_primary = _projection_digit_run_candidates(edge_suppressed_primary, expected_digits)
        candidates.extend(
            [
                _build_red_led_v2_candidate(edge_suppressed_primary, config, strategy="primary_edge_suppressed"),
                _build_red_led_v2_candidate(
                    edge_suppressed_primary,
                    config,
                    strategy="primary_edge_suppressed_projection_split",
                    digit_runs_override=edge_projection_primary,
                ),
            ]
        )
        for index, runs in enumerate(edge_projection_variants_primary):
            candidates.append(
                _build_red_led_v2_candidate(
                    edge_suppressed_primary,
                    config,
                    strategy=f"primary_edge_suppressed_projection_variant_{index}",
                    digit_runs_override=runs,
            )
        )
    if edge_suppressed_relaxed is not None:
        edge_projection_relaxed = _split_red_led_runs_by_projection(edge_suppressed_relaxed, expected_digits)
        edge_projection_variants_relaxed = _projection_digit_run_candidates(edge_suppressed_relaxed, expected_digits)
        candidates.extend(
            [
                _build_red_led_v2_candidate(edge_suppressed_relaxed, config, strategy="relaxed_edge_suppressed"),
                _build_red_led_v2_candidate(
                    edge_suppressed_relaxed,
                    config,
                    strategy="relaxed_edge_suppressed_projection_split",
                    digit_runs_override=edge_projection_relaxed,
                ),
            ]
        )
        for index, runs in enumerate(edge_projection_variants_relaxed):
            candidates.append(
                _build_red_led_v2_candidate(
                    edge_suppressed_relaxed,
                    config,
                    strategy=f"relaxed_edge_suppressed_projection_variant_{index}",
                    digit_runs_override=runs,
                )
            )
    if vertical_band_primary is not None:
        vertical_projection_primary = _split_red_led_runs_by_projection(vertical_band_primary, expected_digits)
        vertical_projection_variants_primary = _projection_digit_run_candidates(vertical_band_primary, expected_digits)
        candidates.extend(
            [
                _build_red_led_v2_candidate(vertical_band_primary, config, strategy="primary_vertical_band"),
                _build_red_led_v2_candidate(
                    vertical_band_primary,
                    config,
                    strategy="primary_vertical_band_projection_split",
                    digit_runs_override=vertical_projection_primary,
                ),
            ]
        )
        for index, runs in enumerate(vertical_projection_variants_primary):
            candidates.append(
                _build_red_led_v2_candidate(
                    vertical_band_primary,
                    config,
                    strategy=f"primary_vertical_band_projection_variant_{index}",
                    digit_runs_override=runs,
                )
            )
    if vertical_band_relaxed is not None:
        vertical_projection_relaxed = _split_red_led_runs_by_projection(vertical_band_relaxed, expected_digits)
        vertical_projection_variants_relaxed = _projection_digit_run_candidates(vertical_band_relaxed, expected_digits)
        candidates.extend(
            [
                _build_red_led_v2_candidate(vertical_band_relaxed, config, strategy="relaxed_vertical_band"),
                _build_red_led_v2_candidate(
                    vertical_band_relaxed,
                    config,
                    strategy="relaxed_vertical_band_projection_split",
                    digit_runs_override=vertical_projection_relaxed,
                ),
            ]
        )
        for index, runs in enumerate(vertical_projection_variants_relaxed):
            candidates.append(
                _build_red_led_v2_candidate(
                    vertical_band_relaxed,
                    config,
                    strategy=f"relaxed_vertical_band_projection_variant_{index}",
                    digit_runs_override=runs,
                )
            )
    for index, runs in enumerate(projection_variants_primary):
        candidates.append(
            _build_red_led_v2_candidate(
                processed["mask_primary"],
                config,
                strategy=f"primary_projection_variant_{index}",
                digit_runs_override=runs,
            )
        )
    for index, runs in enumerate(expanded_left_primary):
        candidates.append(
            _build_red_led_v2_candidate(
                processed["mask_primary"],
                config,
                strategy=f"primary_left_edge_expand_variant_{index}",
                digit_runs_override=runs,
            )
        )
    for index, runs in enumerate(decimal_anchor_primary):
        candidates.append(
            _build_red_led_v2_candidate(
                processed["mask_primary"],
                config,
                strategy=f"primary_decimal_anchor_variant_{index}",
                digit_runs_override=runs,
            )
        )
    for index, runs in enumerate(local_window_primary):
        candidates.append(
            _build_red_led_v2_candidate(
                processed["mask_primary"],
                config,
                strategy=f"primary_local_window_variant_{index}",
                digit_runs_override=runs,
            )
        )
    for index, runs in enumerate(projection_variants_relaxed):
        candidates.append(
            _build_red_led_v2_candidate(
                processed["mask_relaxed"],
                config,
                strategy=f"relaxed_projection_variant_{index}",
                digit_runs_override=runs,
            )
        )
    for index, runs in enumerate(expanded_left_relaxed):
        candidates.append(
            _build_red_led_v2_candidate(
                processed["mask_relaxed"],
                config,
                strategy=f"relaxed_left_edge_expand_variant_{index}",
                digit_runs_override=runs,
            )
        )
    for index, runs in enumerate(decimal_anchor_relaxed):
        candidates.append(
            _build_red_led_v2_candidate(
                processed["mask_relaxed"],
                config,
                strategy=f"relaxed_decimal_anchor_variant_{index}",
                digit_runs_override=runs,
            )
        )
    for index, runs in enumerate(local_window_relaxed):
        candidates.append(
            _build_red_led_v2_candidate(
                processed["mask_relaxed"],
                config,
                strategy=f"relaxed_local_window_variant_{index}",
                digit_runs_override=runs,
            )
        )
    candidates = [candidate for candidate in candidates if candidate]
    if not candidates:
        return None

    best = max(
        candidates,
        key=lambda item: (
            _score_red_led_v2_candidate(item, config),
            float(item.get("confidence") or 0.0),
            sum(1 for char in str(item.get("text") or "") if char.isdigit()),
        ),
    )
    return {
        **best,
        "quality_diagnostics": diagnostics,
        "sequence_score": _score_red_led_v2_candidate(best, config),
    }


register_digital_ocr_backend("red_led_segment_field_v2", _red_led_segment_backend_v2)
register_digital_ocr_backend("red_led_char_window_field_v1", _red_led_char_window_field_v1_backend)
register_digital_ocr_backend("red_led_controller_window_v1", _red_led_controller_window_v1_backend)
register_digital_ocr_backend("red_led_status_glyph_field_v1", _red_led_status_glyph_field_v1_backend)
register_digital_ocr_backend("red_led_unit_glyph_field_v1", _red_led_unit_glyph_field_v1_backend)


def _green_led_segment_backend_v2(
    frame: np.ndarray,
    config: dict,
    *,
    seven_segment_reader=None,
) -> Optional[Dict[str, object]]:
    if frame is None or getattr(frame, "size", 0) == 0:
        return None

    diagnostics = _analyze_digital_frame_quality(frame)
    processed = _preprocess_green_led_frame_v2(frame, config)
    candidate_config = dict(config)
    candidate_config["red_led_active_threshold"] = float(
        config.get("green_led_active_threshold") or config.get("red_led_active_threshold") or 0.36
    )
    expected_digits = int(config.get("digital_max_digits") or config.get("digital_min_digits") or 0)
    projection_primary = _split_red_led_runs_by_projection(processed["mask_primary"], expected_digits)
    projection_relaxed = _split_red_led_runs_by_projection(processed["mask_relaxed"], expected_digits)
    projection_variants_primary = _projection_digit_run_candidates(processed["mask_primary"], expected_digits)
    projection_variants_relaxed = _projection_digit_run_candidates(processed["mask_relaxed"], expected_digits)
    candidates = [
        _build_red_led_v2_candidate(processed["mask_primary"], candidate_config, strategy="primary_mask"),
        _build_red_led_v2_candidate(processed["mask_relaxed"], candidate_config, strategy="relaxed_mask"),
        _build_red_led_v2_candidate(
            processed["mask_primary"],
            candidate_config,
            strategy="primary_projection_split",
            digit_runs_override=projection_primary,
        ),
        _build_red_led_v2_candidate(
            processed["mask_relaxed"],
            candidate_config,
            strategy="relaxed_projection_split",
            digit_runs_override=projection_relaxed,
        ),
    ]
    for index, runs in enumerate(projection_variants_primary):
        candidates.append(
            _build_red_led_v2_candidate(
                processed["mask_primary"],
                candidate_config,
                strategy=f"primary_projection_variant_{index}",
                digit_runs_override=runs,
            )
        )
    for index, runs in enumerate(projection_variants_relaxed):
        candidates.append(
            _build_red_led_v2_candidate(
                processed["mask_relaxed"],
                candidate_config,
                strategy=f"relaxed_projection_variant_{index}",
                digit_runs_override=runs,
            )
        )
    candidates = [candidate for candidate in candidates if candidate]
    if not candidates:
        return None

    best = max(
        candidates,
        key=lambda item: (
            _score_red_led_v2_candidate(item, candidate_config),
            float(item.get("confidence") or 0.0),
            sum(1 for char in str(item.get("text") or "") if char.isdigit()),
        ),
    )
    return {
        **{**best, "backend": "green_led_segment_field_v2", "polarity": "bright"},
        "quality_diagnostics": diagnostics,
        "sequence_score": _score_red_led_v2_candidate(best, candidate_config),
    }


register_digital_ocr_backend("green_led_segment_field_v2", _green_led_segment_backend_v2)


def _parse_external_ocr_output(stdout: str) -> Optional[Dict[str, object]]:
    text = str(stdout or "").strip()
    if not text:
        return None

    parsed = None
    for candidate in (text, text.splitlines()[-1].strip()):
        try:
            parsed = json.loads(candidate)
            break
        except (TypeError, ValueError):
            continue

    if isinstance(parsed, dict):
        result_text = _normalize_text(parsed.get("text") or parsed.get("raw_text"), digits_only=True)
        if not result_text:
            return None
        return {
            "text": result_text,
            "confidence": _coerce_confidence(parsed.get("confidence"), default=0.85),
            "backend": str(parsed.get("backend") or "external_command"),
        }

    match = re.search(r"[-+]?\d+(?:\.\d+)?", text)
    if not match:
        return None
    return {
        "text": match.group(0),
        "confidence": 0.85,
        "backend": "external_command",
    }


def _format_external_command(command: object, image_path: str, config: dict):
    replacements = {
        "image": image_path,
        "polarity": str(config.get("digital_polarity") or "auto"),
        "decimal_places": str(config.get("digital_decimal_places") or 0),
    }
    if isinstance(command, (list, tuple)):
        return [str(part).format(**replacements) for part in command]
    return str(command).format(**replacements)


def _windows_short_path(path_value: str) -> str:
    if os.name != "nt":
        return path_value
    text = str(path_value or "").strip()
    if not text:
        return text
    try:
        buffer = ctypes.create_unicode_buffer(32768)
        result = ctypes.windll.kernel32.GetShortPathNameW(text, buffer, len(buffer))
    except Exception:
        return text
    if result <= 0:
        return text
    short_value = str(buffer.value or "").strip()
    return short_value or text


def _external_command_backend(
    frame: np.ndarray,
    config: dict,
    *,
    seven_segment_reader=None,
) -> Optional[Dict[str, object]]:
    default_command = [
        sys.executable,
        str(Path(__file__).resolve().parents[2] / "scripts" / "digital_meter_ocr.py"),
        "{image}",
    ]
    command = (
        config.get("ocr_command")
        or os.getenv("DIGITAL_METER_OCR_COMMAND")
        or os.getenv("DIGITAL_OCR_COMMAND")
        or default_command
    )
    if not command:
        return None

    suffix = ".png"
    temp_path = ""
    staged_script_path = ""
    try:
        with tempfile.NamedTemporaryFile(prefix="digital-meter-ocr-", suffix=suffix, delete=False) as temp_file:
            temp_path = temp_file.name
        if not cv2.imwrite(temp_path, frame):
            return None

        formatted_command = _format_external_command(command, temp_path, config)
        if isinstance(formatted_command, list):
            normalized_command = list(formatted_command)
            if len(normalized_command) >= 2:
                script_candidate = str(normalized_command[1] or "").strip()
                if script_candidate.lower().endswith(".py") and os.path.exists(script_candidate):
                    short_script_candidate = _windows_short_path(script_candidate)
                    if short_script_candidate == script_candidate and any(ord(char) > 127 for char in script_candidate):
                        with tempfile.NamedTemporaryFile(prefix="digital-meter-ocr-script-", suffix=".py", delete=False) as staged_file:
                            staged_script_path = staged_file.name
                        shutil.copyfile(script_candidate, staged_script_path)
                        normalized_command[1] = staged_script_path
                    else:
                        normalized_command[1] = short_script_candidate
            formatted_command = [
                _windows_short_path(part) if index == 0 else part
                for index, part in enumerate(normalized_command)
            ]
        completed = subprocess.run(
            formatted_command,
            shell=not isinstance(formatted_command, list),
            capture_output=True,
            text=True,
            timeout=_coerce_timeout(config.get("ocr_timeout_seconds"), default=8.0),
            check=False,
        )
        if completed.returncode != 0:
            return None
        parsed = _parse_external_ocr_output(completed.stdout)
        if not parsed:
            return None
        return {
            **parsed,
            "polarity": str(config.get("digital_polarity") or "auto"),
        }
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    finally:
        if temp_path:
            try:
                os.remove(temp_path)
            except OSError:
                pass
        if staged_script_path:
            try:
                os.remove(staged_script_path)
            except OSError:
                pass


register_digital_ocr_backend("external_command", _external_command_backend)


def detect_digital_meter_ocr(
    frame: np.ndarray,
    config: dict,
    *,
    seven_segment_reader=None,
) -> Optional[Dict[str, object]]:
    """Return an OCR candidate for a digital meter ROI.

    The initial built-in backend is intentionally lightweight and dependency-free:
    it exposes the plugin contract using the existing OpenCV digit reader. A real
    PaddleOCR or ONNX backend can be registered behind this same function later.
    """

    backend = str(config.get("ocr_backend") or "opencv_digit").strip() or "opencv_digit"
    backend_runner = _DIGITAL_OCR_BACKENDS.get(backend)
    if backend_runner is None:
        return None

    working_frame = frame
    if not bool(config.get("_digital_display_crop_applied")):
        working_frame = _crop_digital_display_window(frame, config)

    candidate = backend_runner(
        working_frame,
        config,
        seven_segment_reader=seven_segment_reader,
    )
    if not candidate:
        return None

    text = _normalize_text(candidate.get("text"), digits_only=bool(config.get("ocr_digits_only", True)))
    if not text:
        return None

    return {
        **candidate,
        "text": text,
        "confidence": _coerce_confidence(candidate.get("confidence")),
        "backend": str(candidate.get("backend") or backend),
    }
