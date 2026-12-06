"""Pluggable analog pointer meter recognition helpers."""

from __future__ import annotations

from typing import Callable, Dict, Optional

import cv2
import numpy as np

AnalogPointerBackend = Callable[..., Optional[Dict[str, object]]]
_ANALOG_POINTER_BACKENDS: Dict[str, AnalogPointerBackend] = {}


def register_analog_pointer_backend(name: str, backend: AnalogPointerBackend) -> None:
    """Register an analog pointer recognition backend by name."""

    normalized_name = str(name or "").strip()
    if not normalized_name:
        raise ValueError("Analog pointer backend name is required")
    _ANALOG_POINTER_BACKENDS[normalized_name] = backend


def _coerce_confidence(value: object, default: float = 0.0) -> float:
    try:
        return max(0.0, min(1.0, float(value)))
    except (TypeError, ValueError):
        return default


def _coerce_float(value: object, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _configured_dial_radius(config: dict, *, maximum: float) -> Optional[float]:
    radius = _coerce_float(config.get("dial_radius"), 0.0)
    if radius <= 0.0:
        return None
    return min(float(radius), maximum)


def _pointer_confidence_components(candidate: Dict[str, object], config: dict, frame: np.ndarray) -> Dict[str, float]:
    """Expose auditable evidence for color, radial continuity, length, and pivot fit."""
    min_dimension = max(1.0, float(min(frame.shape[:2])))
    hsv_configured = (
        isinstance(config.get("needle_hsv_lower"), (list, tuple))
        and isinstance(config.get("needle_hsv_upper"), (list, tuple))
        and len(config.get("needle_hsv_lower")) == 3
        and len(config.get("needle_hsv_upper")) == 3
    )
    color_score = 1.0 if hsv_configured and not candidate.get("needle_hsv_range_too_broad") else 0.55
    continuity = _coerce_confidence(candidate.get("radial_activity", candidate.get("darkness_activity", 0.65)), 0.65)
    length = _coerce_float(candidate.get("radial_contiguous_length", candidate.get("line_length", candidate.get("tip_distance", 0.0))), 0.0)
    length_score = _coerce_confidence(length / max(1.0, min_dimension * 0.42))
    center_distance = _coerce_float(candidate.get("center_distance"), 0.0)
    center_score = _coerce_confidence(1.0 - center_distance / max(1.0, min_dimension * 0.18))
    return {
        "color": round(color_score, 4),
        "radial_continuity": round(continuity, 4),
        "line_length": round(length_score, 4),
        "center_consistency": round(center_score, 4),
    }


def _point_to_segment_distance(px: float, py: float, x1: float, y1: float, x2: float, y2: float) -> float:
    dx = x2 - x1
    dy = y2 - y1
    if dx == 0 and dy == 0:
        return float(np.hypot(px - x1, py - y1))
    ratio = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / (dx * dx + dy * dy)))
    closest_x = x1 + ratio * dx
    closest_y = y1 + ratio * dy
    return float(np.hypot(px - closest_x, py - closest_y))


def _angle_from_center(center_x: float, center_y: float, tip_x: float, tip_y: float) -> float:
    dx = tip_x - center_x
    dy = center_y - tip_y
    angle = float(np.degrees(np.arctan2(dy, dx)))
    if angle < 0:
        angle += 360.0
    return angle


def _angle_within_configured_range(angle: float, config: dict, *, tolerance: float = 8.0) -> bool:
    angle_min = _coerce_float(config.get("angle_min"), 0.0) % 360.0
    angle_max = _coerce_float(config.get("angle_max"), 180.0) % 360.0
    normalized = angle % 360.0
    if angle_min <= angle_max:
        return (angle_min - tolerance) <= normalized <= (angle_max + tolerance)
    return normalized >= (angle_min - tolerance) or normalized <= (angle_max + tolerance)


def _normalize_panel_angle(angle: float) -> float:
    normalized = angle % 360.0
    if normalized > 180.0:
        normalized -= 180.0
    return normalized


def _panel_angle_within_configured_range(angle: float, config: dict, *, tolerance: float = 8.0) -> bool:
    raw_min = _coerce_float(config.get("angle_min"), 0.0)
    raw_max = _coerce_float(config.get("angle_max"), 180.0)
    normalized = _normalize_panel_angle(angle)
    angle_min = _normalize_panel_angle(raw_min)
    angle_max = _normalize_panel_angle(raw_max)
    lower = min(angle_min, angle_max) - tolerance
    upper = max(angle_min, angle_max) + tolerance
    if lower <= normalized <= upper:
        return True
    return _angle_within_configured_range(angle, config, tolerance=tolerance)


def _panel_detection_profile(config: dict) -> str:
    return str(config.get("panel_detection_profile") or "generic").strip().lower() or "generic"


def _configured_hsv_range_is_broad(config: dict) -> bool:
    lower = config.get("needle_hsv_lower")
    upper = config.get("needle_hsv_upper")
    if not (
        isinstance(lower, (list, tuple))
        and isinstance(upper, (list, tuple))
        and len(lower) == 3
        and len(upper) == 3
    ):
        return False
    try:
        lower_h, lower_s, lower_v = (float(value) for value in lower)
        upper_h, upper_s, upper_v = (float(value) for value in upper)
    except (TypeError, ValueError):
        return False
    return (upper_h - lower_h) >= 170 and (upper_s - lower_s) >= 150 and (upper_v - lower_v) >= 150


def _iter_configured_angles(config: dict) -> np.ndarray:
    angle_min = _coerce_float(config.get("angle_min"), 0.0) % 360.0
    angle_max = _coerce_float(config.get("angle_max"), 180.0) % 360.0
    if angle_min <= angle_max:
        return np.arange(angle_min, angle_max + 0.5, 1.0, dtype=float)
    return np.concatenate(
        [
            np.arange(angle_min, 360.0, 1.0, dtype=float),
            np.arange(0.0, angle_max + 0.5, 1.0, dtype=float),
        ]
    )


def _radial_activity_at(mask: np.ndarray, x: float, y: float, angle: float, half_width: int) -> float:
    height, width = mask.shape[:2]
    radians = np.deg2rad(angle + 90.0)
    offsets = range(-half_width, half_width + 1)
    active = 0
    total = 0
    for offset in offsets:
        sample_x = int(round(x + np.cos(radians) * offset))
        sample_y = int(round(y - np.sin(radians) * offset))
        if 0 <= sample_x < width and 0 <= sample_y < height:
            total += 1
            if mask[sample_y, sample_x] > 0:
                active += 1
    return 0.0 if total == 0 else active / total


def _score_directional_support(
    mask: np.ndarray,
    *,
    center_x: float,
    center_y: float,
    angle: float,
    min_dimension: int,
    max_radius: float,
) -> Dict[str, float]:
    start_radius = max(6.0, min_dimension * 0.035)
    stop_radius = max(start_radius + 10.0, max_radius * 0.92)
    radii = np.arange(start_radius, stop_radius, 2.0, dtype=float)
    half_width = max(1, int(round(min_dimension * 0.006)))
    current_start = None
    current_end = None
    weighted_activity = 0.0
    count = 0
    best = {
        "support_start": 0.0,
        "support_end": 0.0,
        "support_length": 0.0,
        "support_activity": 0.0,
    }
    for radius in radii:
        x = center_x + np.cos(np.deg2rad(angle)) * radius
        y = center_y - np.sin(np.deg2rad(angle)) * radius
        activity = _radial_activity_at(mask, x, y, angle, half_width)
        if activity >= 0.34:
            if current_start is None:
                current_start = float(radius)
            current_end = float(radius)
            weighted_activity += activity
            count += 1
        elif current_start is not None:
            length = float((current_end or current_start) - current_start)
            if length > best["support_length"]:
                best = {
                    "support_start": float(current_start),
                    "support_end": float(current_end or current_start),
                    "support_length": length,
                    "support_activity": float(weighted_activity / max(1, count)),
                }
            current_start = None
            current_end = None
            weighted_activity = 0.0
            count = 0
    if current_start is not None:
        length = float((current_end or current_start) - current_start)
        if length > best["support_length"]:
            best = {
                "support_start": float(current_start),
                "support_end": float(current_end or current_start),
                "support_length": length,
                "support_activity": float(weighted_activity / max(1, count)),
            }
    return best


def _grayscale_radial_darkness_at(gray: np.ndarray, x: float, y: float, angle: float, half_width: int) -> float:
    height, width = gray.shape[:2]
    radians = np.deg2rad(angle + 90.0)
    total = 0.0
    count = 0
    for offset in range(-half_width, half_width + 1):
        sample_x = int(round(x + np.cos(radians) * offset))
        sample_y = int(round(y - np.sin(radians) * offset))
        if 0 <= sample_x < width and 0 <= sample_y < height:
            total += (255.0 - float(gray[sample_y, sample_x])) / 255.0
            count += 1
    if count == 0:
        return 0.0
    return total / count


def _detect_grayscale_radial_pointer(
    gray: np.ndarray,
    config: dict,
    *,
    center_x: float,
    center_y: float,
    radius_limit: Optional[float] = None,
) -> Optional[Dict[str, object]]:
    height, width = gray.shape[:2]
    min_dimension = min(height, width)
    max_radius = float(
        radius_limit
        if radius_limit is not None
        else min(center_x, center_y, float(width) - center_x - 1.0, float(height) - center_y - 1.0)
    )
    if max_radius < max(20.0, min_dimension * 0.18):
        return None

    start_radius = max(10.0, min_dimension * 0.05)
    stop_radius = max(start_radius + 12.0, max_radius * 0.9)
    radii = np.arange(start_radius, stop_radius, 2.0, dtype=float)
    if len(radii) < 8:
        return None

    half_width = max(1, int(round(min_dimension * 0.008)))
    threshold = 0.22
    min_contiguous = max(14.0, min_dimension * 0.12)
    best_candidate = None
    best_score = -1.0
    angle_scores = []

    for angle in _iter_configured_angles(config):
        activities = []
        for radius in radii:
            x = center_x + np.cos(np.deg2rad(angle)) * radius
            y = center_y - np.sin(np.deg2rad(angle)) * radius
            activities.append(_grayscale_radial_darkness_at(gray, x, y, float(angle), half_width))

        runs = []
        current_start = None
        current_end = None
        current_weight = 0.0
        current_count = 0
        for index, activity in enumerate(activities):
            radius = float(radii[index])
            if activity >= threshold:
                if current_start is None:
                    current_start = radius
                current_end = radius
                current_weight += activity * (1.0 + radius / max_radius)
                current_count += 1
            elif current_start is not None:
                runs.append((current_start, current_end or current_start, current_weight, current_count))
                current_start = None
                current_end = None
                current_weight = 0.0
                current_count = 0
        if current_start is not None:
            runs.append((current_start, current_end or current_start, current_weight, current_count))
        if not runs:
            continue

        run_start, run_end, weight, count = max(runs, key=lambda item: (item[1] - item[0], item[2]))
        contiguous_length = run_end - run_start
        if contiguous_length < min_contiguous:
            continue
        if run_start > start_radius + max(6.0, min_dimension * 0.04):
            continue

        run_start_index = int(max(0, np.searchsorted(radii, run_start, side="left")))
        run_end_index = int(min(len(activities), np.searchsorted(radii, run_end, side="right")))
        run_profile = activities[run_start_index:run_end_index]
        lead_score = _radial_lead_score(run_profile)
        tail_penalty = _radial_tail_penalty(run_profile)
        score = contiguous_length + weight * 6.0 + lead_score * 28.0 - tail_penalty * 12.0
        angle_scores.append(float(score))
        if score > best_score:
            best_score = score
            best_candidate = {
                "angle": float(angle),
                "tip_x": float(center_x + np.cos(np.deg2rad(angle)) * run_end),
                "tip_y": float(center_y - np.sin(np.deg2rad(angle)) * run_end),
                "tip_distance": float(run_end),
                "darkness_length": float(contiguous_length),
                # The radial weighting factor ranges from 1..2; normalize it
                # before exposing it as an activity/confidence component.
                "darkness_activity": float(min(1.0, weight / max(1, count) / 2.0)),
            }

    if best_candidate is None:
        return None

    # A uniformly dark ROI produces a strong radial run at every angle. It has
    # no directional evidence and must be rejected instead of becoming a fake
    # zero-degree pointer.
    if len(angle_scores) >= 8:
        median_score = float(np.median(np.asarray(angle_scores, dtype=float)))
        if best_score <= max(1.0, median_score * 1.08):
            return None

    confidence = min(
        1.0,
        0.35
        + min(0.4, float(best_candidate["darkness_length"]) / max_radius * 0.55)
        + min(0.25, float(best_candidate["darkness_activity"]) * 0.35),
    )
    return {
        **best_candidate,
        "confidence": _coerce_confidence(confidence),
        "detection_method": "grayscale_radial_scan",
    }


def _sample_radial_profile(
    mask: np.ndarray,
    *,
    center_x: float,
    center_y: float,
    angle: float,
    radii: np.ndarray,
    half_width: int,
) -> list[float]:
    profile: list[float] = []
    radians = np.deg2rad(angle)
    for radius in radii:
        x = center_x + np.cos(radians) * radius
        y = center_y - np.sin(radians) * radius
        profile.append(_radial_activity_at(mask, x, y, angle, half_width))
    return profile


def _radial_tail_penalty(profile: list[float]) -> float:
    if len(profile) < 12:
        return 0.0
    tail = profile[-max(4, len(profile) // 6) :]
    if not tail:
        return 0.0
    return float(sum(tail) / len(tail))


def _radial_lead_score(profile: list[float]) -> float:
    if not profile:
        return 0.0
    head = profile[: max(4, len(profile) // 5)]
    mid = profile[max(0, len(profile) // 3) : max(len(profile) // 3 + 1, len(profile) * 2 // 3)]
    if not head or not mid:
        return 0.0
    return float(sum(head) / len(head) + sum(mid) / len(mid) * 0.5)


def _estimate_dial_circle(frame: np.ndarray, *, center_x: float, center_y: float) -> Optional[Dict[str, float]]:
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    gray = cv2.medianBlur(gray, 5)
    min_dimension = min(frame.shape[:2])
    circles = cv2.HoughCircles(
        gray,
        cv2.HOUGH_GRADIENT,
        1.2,
        max(60, int(min_dimension * 0.18)),
        param1=120,
        param2=34,
        minRadius=max(40, int(min_dimension * 0.22)),
        maxRadius=max(60, int(min_dimension * 0.78)),
    )
    if circles is None:
        return None

    image_center_x = frame.shape[1] / 2.0
    image_center_y = frame.shape[0] / 2.0
    best = None
    best_score = -1.0
    for raw_x, raw_y, raw_r in np.round(circles[0, :]).astype(int):
        distance_to_hint = float(np.hypot(raw_x - center_x, raw_y - center_y))
        distance_to_image_center = float(np.hypot(raw_x - image_center_x, raw_y - image_center_y))
        radius = float(raw_r)
        score = radius * 1.4 - distance_to_hint * 0.18 - distance_to_image_center * 0.35
        if score > best_score:
            best_score = score
            best = {"x": float(raw_x), "y": float(raw_y), "radius": radius}
    return best


def _mask_to_detected_dial(mask: np.ndarray, dial_circle: Optional[Dict[str, float]]) -> np.ndarray:
    if dial_circle is None:
        return mask
    clipped = np.zeros_like(mask)
    center = (int(round(dial_circle["x"])), int(round(dial_circle["y"])))
    radius = max(1, int(round(dial_circle["radius"] * 0.92)))
    cv2.circle(clipped, center, radius, 255, -1)
    return cv2.bitwise_and(mask, clipped)


def _suppress_large_dark_regions(mask: np.ndarray, *, min_dimension: int) -> np.ndarray:
    component_count, labels, stats, _ = cv2.connectedComponentsWithStats(mask)
    if component_count <= 1:
        return mask
    cleaned = np.zeros_like(mask)
    min_area = max(16, int(min_dimension * min_dimension * 0.00012))
    max_area = int(min_dimension * min_dimension * 0.045)
    for label in range(1, component_count):
        area = int(stats[label, cv2.CC_STAT_AREA])
        if area < min_area or area > max_area:
            continue
        width = int(stats[label, cv2.CC_STAT_WIDTH])
        height = int(stats[label, cv2.CC_STAT_HEIGHT])
        if width <= 1 or height <= 1:
            continue
        elongation = max(width, height) / max(1.0, min(width, height))
        fill_ratio = area / max(1.0, width * height)
        if elongation < 2.2 and fill_ratio > 0.42:
            continue
        cleaned[labels == label] = 255
    return cleaned


def _suppress_large_dark_regions_for_panel(mask: np.ndarray, *, min_dimension: int) -> np.ndarray:
    component_count, labels, stats, _ = cv2.connectedComponentsWithStats(mask)
    if component_count <= 1:
        return mask
    cleaned = np.zeros_like(mask)
    min_area = max(10, int(min_dimension * min_dimension * 0.00008))
    max_area = int(min_dimension * min_dimension * 0.20)
    for label in range(1, component_count):
        area = int(stats[label, cv2.CC_STAT_AREA])
        if area < min_area or area > max_area:
            continue
        width = int(stats[label, cv2.CC_STAT_WIDTH])
        height = int(stats[label, cv2.CC_STAT_HEIGHT])
        if width <= 1 or height <= 1:
            continue
        elongation = max(width, height) / max(1.0, min(width, height))
        fill_ratio = area / max(1.0, width * height)
        if elongation >= 3.0:
            cleaned[labels == label] = 255
            continue
        if elongation < 1.2 and fill_ratio > 0.82:
            continue
        cleaned[labels == label] = 255
    if int(np.count_nonzero(cleaned)) < max(48, int(np.count_nonzero(mask) * 0.08)):
        return mask
    return cleaned


def _detect_radial_scan_pointer(
    cleaned_mask: np.ndarray,
    config: dict,
    *,
    center_x: float,
    center_y: float,
) -> Optional[Dict[str, object]]:
    height, width = cleaned_mask.shape[:2]
    min_dimension = min(height, width)
    max_radius = max(
        1.0,
        min(center_x, center_y, float(width) - center_x - 1.0, float(height) - center_y - 1.0),
    )
    if max_radius < max(20.0, min_dimension * 0.18):
        return None

    start_radius = max(8.0, min_dimension * 0.04)
    stop_radius = max(start_radius + 8.0, max_radius * 0.9)
    radii = np.arange(start_radius, stop_radius, 2.0, dtype=float)
    if len(radii) < 8:
        return None

    half_width = max(1, int(round(min_dimension * 0.006)))
    min_contiguous = max(14.0, min_dimension * 0.12)
    best_candidate = None
    best_score = -1.0

    for angle in _iter_configured_angles(config):
        profile = _sample_radial_profile(
            cleaned_mask,
            center_x=center_x,
            center_y=center_y,
            angle=float(angle),
            radii=radii,
            half_width=half_width,
        )
        active_runs = []
        current_start = None
        current_end = None
        weighted_activity = 0.0
        activity_count = 0

        radians = np.deg2rad(angle)
        for index, activity in enumerate(profile):
            radius = float(radii[index])
            if activity >= 0.34:
                if current_start is None:
                    current_start = radius
                current_end = radius
                weighted_activity += activity * (radius / max_radius)
                activity_count += 1
            elif current_start is not None:
                active_runs.append((current_start, current_end or current_start, weighted_activity, activity_count))
                current_start = None
                current_end = None
                weighted_activity = 0.0
                activity_count = 0

        if current_start is not None:
            active_runs.append((current_start, current_end or current_start, weighted_activity, activity_count))

        if not active_runs:
            continue

        run_start, run_end, run_activity, run_count = max(
            active_runs,
            key=lambda item: (item[1] - item[0], item[2]),
        )
        contiguous_length = run_end - run_start
        if contiguous_length < min_contiguous:
            continue
        if run_start > start_radius + max(6.0, min_dimension * 0.04):
            continue

        run_start_index = int(max(0, np.searchsorted(radii, run_start, side="left")))
        run_end_index = int(min(len(profile), np.searchsorted(radii, run_end, side="right")))
        run_profile = profile[run_start_index:run_end_index]
        lead_score = _radial_lead_score(run_profile)
        tail_penalty = _radial_tail_penalty(run_profile)
        outward_bias = max(0.0, 1.0 - abs((run_end / max_radius) - 0.72))
        score = (
            contiguous_length
            + run_activity * 5.0
            + run_end * 0.08
            + lead_score * 22.0
            + outward_bias * 10.0
            - tail_penalty * 18.0
        )
        if score > best_score:
            tip_x = center_x + np.cos(radians) * run_end
            tip_y = center_y - np.sin(radians) * run_end
            best_score = score
            best_candidate = {
                "angle": float(angle),
                "tip_x": float(tip_x),
                "tip_y": float(tip_y),
                "tip_distance": float(run_end),
                "radial_contiguous_length": float(contiguous_length),
                "radial_activity": float(run_activity / max(1, run_count)),
                "radial_tail_penalty": float(tail_penalty),
                "radial_lead_score": float(lead_score),
            }

    if best_candidate is None:
        return None

    confidence = min(
        1.0,
        0.38
        + min(0.38, float(best_candidate["radial_contiguous_length"]) / max_radius * 0.5)
        + min(0.24, float(best_candidate["radial_activity"]) * 0.3),
    )
    return {
        **best_candidate,
        "confidence": _coerce_confidence(confidence),
        "detection_method": "radial_scan",
    }


def _line_is_near_frame_edge(
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    *,
    width: int,
    height: int,
    margin: float,
) -> bool:
    return (
        (x1 <= margin and x2 <= margin)
        or (x1 >= width - margin and x2 >= width - margin)
        or (y1 <= margin and y2 <= margin)
        or (y1 >= height - margin and y2 >= height - margin)
    )


def _line_endpoints_within_radius(
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    *,
    center_x: float,
    center_y: float,
    radius_limit: float,
) -> bool:
    d1 = float(np.hypot(x1 - center_x, y1 - center_y))
    d2 = float(np.hypot(x2 - center_x, y2 - center_y))
    return d1 <= radius_limit and d2 <= radius_limit


def _iter_hough_lines(lines: np.ndarray):
    if lines is None:
        return
    normalized = np.asarray(lines)
    if normalized.ndim == 3 and normalized.shape[1] == 1:
        normalized = normalized[:, 0, :]
    if normalized.ndim != 2 or normalized.shape[1] < 4:
        return
    for line in normalized:
        yield line[:4]


def _detect_panel_line_pointer(
    cleaned_mask: np.ndarray,
    config: dict,
    *,
    center_x: float,
    center_y: float,
) -> Optional[Dict[str, object]]:
    height, width = cleaned_mask.shape[:2]
    min_dimension = min(height, width)
    lines = cv2.HoughLinesP(
        cleaned_mask,
        1,
        np.pi / 180.0,
        threshold=max(14, int(min_dimension * 0.08)),
        minLineLength=max(24, int(min_dimension * 0.22)),
        maxLineGap=max(6, int(min_dimension * 0.05)),
    )
    if lines is None:
        return None

    max_center_distance = max(28.0, min_dimension * 0.18)
    edge_margin = max(8.0, min_dimension * 0.045)
    radius_limit = min_dimension * 0.78
    profile = _panel_detection_profile(config)
    best_candidate = None
    best_score = -1.0
    for line in _iter_hough_lines(lines):
        x1, y1, x2, y2 = (float(value) for value in line)
        length = float(np.hypot(x2 - x1, y2 - y1))
        if length < max(24.0, min_dimension * 0.2):
            continue
        if _line_is_near_frame_edge(x1, y1, x2, y2, width=width, height=height, margin=edge_margin):
            continue
        if not _line_endpoints_within_radius(
            x1,
            y1,
            x2,
            y2,
            center_x=center_x,
            center_y=center_y,
            radius_limit=radius_limit,
        ):
            continue

        center_distance = _point_to_segment_distance(center_x, center_y, x1, y1, x2, y2)
        if center_distance > max_center_distance:
            continue

        endpoint_candidates = (
            (x1, y1, float(np.hypot(x1 - center_x, y1 - center_y))),
            (x2, y2, float(np.hypot(x2 - center_x, y2 - center_y))),
        )
        for endpoint_x, endpoint_y, raw_tip_distance in endpoint_candidates:
            angle = _angle_from_center(center_x, center_y, endpoint_x, endpoint_y)
            if not _panel_angle_within_configured_range(angle, config, tolerance=6.0):
                continue
            normalized_angle = _normalize_panel_angle(angle)
            if profile == "low_horizontal":
                if normalized_angle < 150.0:
                    continue
                if not (endpoint_x < center_x and abs(endpoint_y - center_y) <= max(20.0, min_dimension * 0.10)):
                    continue
            elif profile == "upper_vertical":
                if abs(normalized_angle - 90.0) > 18.0:
                    continue
                if not (endpoint_y < center_y and abs(endpoint_x - center_x) <= max(26.0, min_dimension * 0.14)):
                    continue
                if endpoint_x < width * 0.60:
                    continue
            support = _score_directional_support(
                cleaned_mask,
                center_x=center_x,
                center_y=center_y,
                angle=angle,
                min_dimension=min_dimension,
                max_radius=radius_limit,
            )
            tip_distance = float(support["support_end"] or raw_tip_distance)
            if tip_distance < max(20.0, min_dimension * 0.18):
                continue

            score = (
                length
                + tip_distance * 0.5
                + float(support["support_length"]) * 0.8
                + float(support["support_activity"]) * 18.0
                - center_distance * 2.4
            )
            if score > best_score:
                best_score = score
                best_candidate = {
                    "angle": _normalize_panel_angle(angle),
                    "tip_x": float(center_x + np.cos(np.deg2rad(angle)) * tip_distance),
                    "tip_y": float(center_y - np.sin(np.deg2rad(angle)) * tip_distance),
                    "tip_distance": tip_distance,
                    "line_length": length,
                    "center_distance": center_distance,
                }

    if best_candidate is None:
        return None

    radius = max(1.0, min_dimension / 2.0)
    confidence = min(
        1.0,
        0.42
        + min(0.34, float(best_candidate["line_length"]) / max(1.0, min_dimension) * 0.45)
        + min(0.24, float(best_candidate["tip_distance"]) / radius * 0.22)
        - min(0.22, float(best_candidate["center_distance"]) / max_center_distance * 0.18),
    )
    return {
        **best_candidate,
        "confidence": _coerce_confidence(confidence),
        "detection_method": "panel_line",
    }


def _detect_panel_line_pointer_without_center(
    cleaned_mask: np.ndarray,
    config: dict,
) -> Optional[Dict[str, object]]:
    height, width = cleaned_mask.shape[:2]
    min_dimension = min(height, width)
    lines = cv2.HoughLinesP(
        cleaned_mask,
        1,
        np.pi / 180.0,
        threshold=max(6, int(min_dimension * 0.035)),
        minLineLength=max(12, int(min_dimension * 0.08)),
        maxLineGap=max(10, int(min_dimension * 0.07)),
    )
    if lines is None:
        return None

    best_candidate = None
    best_score = -1.0
    image_default_center_x = width * 0.73
    image_default_center_y = height * 0.82
    profile = _panel_detection_profile(config)
    for line in _iter_hough_lines(lines):
        x1, y1, x2, y2 = (float(value) for value in line)
        length = float(np.hypot(x2 - x1, y2 - y1))
        if length < max(12.0, min_dimension * 0.07):
            continue
        angle = float(np.degrees(np.arctan2(-(y2 - y1), x2 - x1)))
        normalized_a = angle % 360.0
        normalized_b = (normalized_a + 180.0) % 360.0
        candidate_angles = [normalized_a, normalized_b]
        matched_angle = None
        for candidate_angle in candidate_angles:
            if _panel_angle_within_configured_range(candidate_angle, config, tolerance=8.0):
                matched_angle = candidate_angle
                break
        if matched_angle is None:
            continue

        endpoint_score_a = y1 * 0.7 + x1 * 0.15
        endpoint_score_b = y2 * 0.7 + x2 * 0.15
        pivot_x, pivot_y, tip_x, tip_y = (x1, y1, x2, y2) if endpoint_score_a >= endpoint_score_b else (x2, y2, x1, y1)
        pivot_distance = float(np.hypot(pivot_x - image_default_center_x, pivot_y - image_default_center_y))
        normalized_angle = _normalize_panel_angle(matched_angle)

        if profile == "low_horizontal":
            if normalized_angle < 150.0:
                continue
            if not (tip_x < pivot_x and abs(tip_y - pivot_y) <= max(20.0, min_dimension * 0.10)):
                continue
        elif profile == "upper_vertical":
            if abs(normalized_angle - 90.0) > 18.0:
                continue
            if not (tip_y < pivot_y and abs(tip_x - pivot_x) <= max(26.0, min_dimension * 0.14)):
                continue
            if pivot_x < width * 0.60:
                continue

        near_horizontal_bonus = max(0.0, 1.0 - abs(normalized_angle - 180.0) / 22.0) * 36.0
        vertical_top_bonus = max(0.0, 1.0 - abs(normalized_angle - 90.0) / 18.0) * 34.0
        left_side_penalty = max(0.0, image_default_center_x - pivot_x) * 0.22
        top_side_penalty = max(0.0, pivot_y - image_default_center_y) * 0.08
        profile_bonus = 0.0
        if profile == "low_horizontal":
            profile_bonus += near_horizontal_bonus * 1.2
            profile_bonus -= left_side_penalty * 0.8
        elif profile == "upper_vertical":
            profile_bonus += vertical_top_bonus * 1.2
            profile_bonus -= top_side_penalty * 1.1
        score = (
            length
            + max(endpoint_score_a, endpoint_score_b) * 0.12
            - pivot_distance * 0.42
            + near_horizontal_bonus
            - left_side_penalty
            + profile_bonus
        )
        if score > best_score:
            best_score = score
            best_candidate = {
                "angle": _normalize_panel_angle(matched_angle),
                "tip_x": float(tip_x),
                "tip_y": float(tip_y),
                "tip_distance": length,
                "line_length": length,
                "center_distance": 0.0,
                "center_x": float(pivot_x),
                "center_y": float(pivot_y),
            }

    if best_candidate is None:
        return None

    confidence = min(1.0, 0.46 + min(0.38, float(best_candidate["line_length"]) / max(1.0, min_dimension) * 0.42))
    return {
        **best_candidate,
        "confidence": _coerce_confidence(confidence),
        "detection_method": "panel_line_free",
    }


def _detect_center_crossing_line(
    cleaned_mask: np.ndarray,
    config: dict,
    *,
    center_x: float,
    center_y: float,
) -> Optional[Dict[str, object]]:
    height, width = cleaned_mask.shape[:2]
    min_dimension = min(height, width)
    lines = cv2.HoughLinesP(
        cleaned_mask,
        1,
        np.pi / 180.0,
        threshold=max(12, int(min_dimension * 0.12)),
        minLineLength=max(18, int(min_dimension * 0.16)),
        maxLineGap=max(5, int(min_dimension * 0.06)),
    )
    if lines is None:
        return None

    max_center_distance = max(8.0, min_dimension * 0.08)
    min_tip_distance = max(18.0, min_dimension * 0.18)
    radius_limit = min_dimension * 0.78
    best_candidate = None
    best_score = -1.0
    for line in _iter_hough_lines(lines):
        x1, y1, x2, y2 = (float(value) for value in line)
        length = float(np.hypot(x2 - x1, y2 - y1))
        if not _line_endpoints_within_radius(
            x1,
            y1,
            x2,
            y2,
            center_x=center_x,
            center_y=center_y,
            radius_limit=radius_limit,
        ):
            continue
        center_distance = _point_to_segment_distance(center_x, center_y, x1, y1, x2, y2)
        if center_distance > max_center_distance:
            continue

        endpoint_candidates = (
            (x1, y1, float(np.hypot(x1 - center_x, y1 - center_y))),
            (x2, y2, float(np.hypot(x2 - center_x, y2 - center_y))),
        )
        for endpoint_x, endpoint_y, raw_tip_distance in endpoint_candidates:
            angle = _angle_from_center(center_x, center_y, endpoint_x, endpoint_y)
            if not _angle_within_configured_range(angle, config):
                continue
            support = _score_directional_support(
                cleaned_mask,
                center_x=center_x,
                center_y=center_y,
                angle=angle,
                min_dimension=min_dimension,
                max_radius=radius_limit,
            )
            tip_distance = float(support["support_end"] or raw_tip_distance)
            if tip_distance < min_tip_distance:
                continue

            score = (
                tip_distance
                + float(support["support_length"]) * 0.9
                + float(support["support_activity"]) * 18.0
                + length * 0.25
                - center_distance * 4.0
            )
            if score > best_score:
                best_score = score
                best_candidate = {
                    "angle": angle,
                    "tip_x": float(center_x + np.cos(np.deg2rad(angle)) * tip_distance),
                    "tip_y": float(center_y - np.sin(np.deg2rad(angle)) * tip_distance),
                    "tip_distance": tip_distance,
                    "line_length": length,
                    "center_distance": center_distance,
                }

    if best_candidate is None:
        return None

    radius = max(1.0, min_dimension / 2.0)
    confidence = min(
        1.0,
        0.45
        + min(0.35, float(best_candidate["tip_distance"]) / radius * 0.35)
        + min(0.2, float(best_candidate["line_length"]) / max(1.0, min_dimension) * 0.3),
    )
    return {
        **best_candidate,
        "confidence": _coerce_confidence(confidence),
        "detection_method": "center_crossing_line",
    }


def _line_pointer_backend(
    frame: np.ndarray,
    config: dict,
    *,
    needle_mask_builder=None,
) -> Optional[Dict[str, object]]:
    if needle_mask_builder is None:
        return None

    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    mask = needle_mask_builder(hsv, config)
    if mask is None or getattr(mask, "size", 0) == 0:
        return None

    center_x = _coerce_float(config.get("center_x"), frame.shape[1] / 2.0)
    center_y = _coerce_float(config.get("center_y"), frame.shape[0] / 2.0)
    dial_circle = _estimate_dial_circle(frame, center_x=center_x, center_y=center_y)
    configured_radius = _configured_dial_radius(
        config,
        maximum=min(center_x, center_y, frame.shape[1] - center_x - 1.0, frame.shape[0] - center_y - 1.0),
    )
    grayscale_candidate = None
    geometry_source = "configured_center"
    effective_gray_radius = configured_radius
    if dial_circle is not None:
        geometry_source = "hough_circle"
        center_x = float(dial_circle["x"])
        center_y = float(dial_circle["y"])
        mask = _mask_to_detected_dial(mask, dial_circle)
        effective_gray_radius = min(
            float(dial_circle["radius"]) * 0.92,
            configured_radius if configured_radius is not None else float(dial_circle["radius"]) * 0.92,
        )
        masked_gray = gray.copy()
        dial_mask = np.zeros_like(masked_gray)
        cv2.circle(
            dial_mask,
            (int(round(center_x)), int(round(center_y))),
            max(1, int(round(float(dial_circle["radius"]) * 0.92))),
            255,
            -1,
        )
        masked_gray = cv2.bitwise_and(masked_gray, masked_gray, mask=dial_mask)
        grayscale_candidate = _detect_grayscale_radial_pointer(
            masked_gray,
            config,
            center_x=center_x,
            center_y=center_y,
            radius_limit=effective_gray_radius,
        )
    else:
        # Circle detection can fail on low contrast, tilted, or partially occluded dials.
        # Still run a constrained grayscale scan around the configured/estimated pivot;
        # this is safer than falling back to the farthest dark pixel in the ROI.
        effective_gray_radius = configured_radius or max(
            1.0,
            min(center_x, center_y, frame.shape[1] - center_x - 1.0, frame.shape[0] - center_y - 1.0) * 0.92,
        )
        grayscale_candidate = _detect_grayscale_radial_pointer(
            gray,
            config,
            center_x=center_x,
            center_y=center_y,
            radius_limit=effective_gray_radius,
        )
    if configured_radius is not None:
        radius_mask = np.zeros_like(mask)
        cv2.circle(radius_mask, (int(round(center_x)), int(round(center_y))), max(1, int(round(configured_radius))), 255, -1)
        mask = cv2.bitwise_and(mask, radius_mask)
    mask = _suppress_large_dark_regions(mask, min_dimension=min(frame.shape[:2]))
    kernel = np.ones((3, 3), dtype=np.uint8)
    cleaned = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
    cleaned = cv2.morphologyEx(cleaned, cv2.MORPH_CLOSE, kernel)

    broad_hsv = _configured_hsv_range_is_broad(config)
    radial_candidate = None
    if broad_hsv:
        radial_candidate = _detect_radial_scan_pointer(
            cleaned,
            config,
            center_x=center_x,
            center_y=center_y,
        )

    line_candidate = None
    if not broad_hsv:
        line_candidate = _detect_center_crossing_line(
            cleaned,
            config,
            center_x=center_x,
            center_y=center_y,
        )
    if line_candidate is not None:
        return {
            **line_candidate,
            "angle": line_candidate["angle"],
            "confidence": line_candidate["confidence"],
            "backend": "line_pointer",
            "tip_x": line_candidate["tip_x"],
            "tip_y": line_candidate["tip_y"],
            "detection_method": line_candidate["detection_method"],
            "center_x": center_x,
            "center_y": center_y,
            "dial_radius": effective_gray_radius,
            "geometry_source": geometry_source,
        }

    if radial_candidate is not None:
        return {
            **radial_candidate,
            "angle": radial_candidate["angle"],
            "confidence": radial_candidate["confidence"],
            "backend": "line_pointer",
            "tip_x": radial_candidate["tip_x"],
            "tip_y": radial_candidate["tip_y"],
            "detection_method": radial_candidate["detection_method"],
            "needle_hsv_range_too_broad": True,
            "center_x": center_x,
            "center_y": center_y,
            "dial_radius": effective_gray_radius,
            "geometry_source": geometry_source,
        }

    if grayscale_candidate is not None:
        return {
            **grayscale_candidate,
            "angle": grayscale_candidate["angle"],
            "confidence": grayscale_candidate["confidence"],
            "backend": "line_pointer",
            "tip_x": grayscale_candidate["tip_x"],
            "tip_y": grayscale_candidate["tip_y"],
            "detection_method": grayscale_candidate["detection_method"],
            "center_x": center_x,
            "center_y": center_y,
            "dial_radius": effective_gray_radius,
            "geometry_source": geometry_source,
        }

    component_count, labels, stats, _centroids = cv2.connectedComponentsWithStats(cleaned)
    best_component = None
    best_score = -1.0
    best_distance = 0.0
    for label in range(1, component_count):
        area = int(stats[label, cv2.CC_STAT_AREA])
        if area < 12:
            continue

        ys, xs = np.where(labels == label)
        if len(xs) == 0:
            continue
        distances = np.hypot(xs.astype(float) - center_x, ys.astype(float) - center_y)
        min_distance = float(np.min(distances))
        max_distance = float(np.max(distances))
        if min_distance > max(14.0, min(frame.shape[:2]) * 0.18):
            continue

        x = stats[label, cv2.CC_STAT_LEFT]
        y = stats[label, cv2.CC_STAT_TOP]
        width = stats[label, cv2.CC_STAT_WIDTH]
        height = stats[label, cv2.CC_STAT_HEIGHT]
        elongation = max(width, height) / max(1.0, min(width, height))
        score = max_distance + min(30.0, area * 0.18) + min(25.0, elongation * 4.0) - min_distance * 0.9
        if score > best_score:
            best_score = score
            best_component = label
            best_distance = max_distance

    if best_component is None:
        return _detect_radial_scan_pointer(
            cleaned,
            config,
            center_x=center_x,
            center_y=center_y,
        )

    ys, xs = np.where(labels == best_component)
    distances = np.hypot(xs.astype(float) - center_x, ys.astype(float) - center_y)
    farthest_index = int(np.argmax(distances))
    tip_x = float(xs[farthest_index])
    tip_y = float(ys[farthest_index])
    dx = tip_x - center_x
    dy = center_y - tip_y
    angle = float(np.degrees(np.arctan2(dy, dx)))
    if angle < 0:
        angle += 360.0
    if not _angle_within_configured_range(angle, config):
        return _detect_radial_scan_pointer(
            cleaned,
            config,
            center_x=center_x,
            center_y=center_y,
        )

    radius = max(1.0, min(frame.shape[:2]) / 2.0)
    confidence = min(1.0, 0.35 + best_distance / radius * 0.45 + min(0.2, len(xs) / 220.0))
    return {
        "angle": angle,
        "confidence": _coerce_confidence(confidence),
        "backend": "line_pointer",
        "tip_x": tip_x,
        "tip_y": tip_y,
        "detection_method": "connected_component",
        "center_x": center_x,
        "center_y": center_y,
        "line_length": best_distance,
        "center_distance": 0.0,
        "dial_radius": effective_gray_radius,
        "geometry_source": geometry_source,
    }


def _panel_pointer_backend(
    frame: np.ndarray,
    config: dict,
    *,
    needle_mask_builder=None,
) -> Optional[Dict[str, object]]:
    if needle_mask_builder is None:
        return None

    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    mask = needle_mask_builder(hsv, config)
    if mask is None or getattr(mask, "size", 0) == 0:
        return None

    default_center_x = float(frame.shape[1] * 0.73)
    default_center_y = float(frame.shape[0] * 0.82)
    center_x = _coerce_float(config.get("center_x"), default_center_x)
    center_y = _coerce_float(config.get("center_y"), default_center_y)
    if float(np.hypot(center_x - default_center_x, center_y - default_center_y)) > max(28.0, min(frame.shape[:2]) * 0.22):
        center_x = default_center_x
        center_y = default_center_y
    mask = _suppress_large_dark_regions_for_panel(mask, min_dimension=min(frame.shape[:2]))
    kernel = np.ones((3, 3), dtype=np.uint8)
    cleaned = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
    cleaned = cv2.morphologyEx(cleaned, cv2.MORPH_CLOSE, kernel)
    border_margin = max(4, int(round(min(frame.shape[:2]) * 0.10)))
    if border_margin > 0:
        cleaned[:border_margin, :] = 0
        cleaned[-border_margin:, :] = 0
        cleaned[:, :border_margin] = 0
        cleaned[:, -border_margin:] = 0

    candidate = _detect_panel_line_pointer(
        cleaned,
        config,
        center_x=center_x,
        center_y=center_y,
    )
    if candidate is None:
        candidate = _detect_panel_line_pointer_without_center(cleaned, config)
        if candidate is None:
            return None
        center_x = float(candidate.get("center_x", center_x))
        center_y = float(candidate.get("center_y", center_y))
    return {
        **candidate,
        "angle": candidate["angle"],
        "confidence": candidate["confidence"],
        "backend": "panel_pointer",
        "tip_x": candidate["tip_x"],
        "tip_y": candidate["tip_y"],
        "detection_method": candidate["detection_method"],
        "center_x": center_x,
        "center_y": center_y,
    }


register_analog_pointer_backend("line_pointer", _line_pointer_backend)
register_analog_pointer_backend("panel_pointer", _panel_pointer_backend)


def detect_analog_pointer(
    frame: np.ndarray,
    config: dict,
    *,
    needle_mask_builder=None,
) -> Optional[Dict[str, object]]:
    backend = str(config.get("pointer_backend") or "legacy_farthest_point").strip().lower() or "legacy_farthest_point"
    backend = {
        "round_pressure": "line_pointer",
        "round_pressure_4mpa": "line_pointer",
        "round_vacuum": "line_pointer",
        "square_panel_voltage": "panel_pointer",
        "square_panel_current": "panel_pointer",
        "panel_analog_pointer": "panel_pointer",
    }.get(backend, backend)
    backend_runner = _ANALOG_POINTER_BACKENDS.get(backend)
    if backend_runner is None:
        return None

    candidate = backend_runner(
        frame,
        config,
        needle_mask_builder=needle_mask_builder,
    )
    if not candidate:
        return None

    try:
        angle = float(candidate.get("angle"))
    except (TypeError, ValueError):
        return None

    components = _pointer_confidence_components(candidate, config, frame)
    evidence_confidence = sum(components.values()) / len(components)
    raw_confidence = _coerce_confidence(candidate.get("confidence"))
    # Third-party backends own their confidence contract. Built-in candidates include
    # detection evidence and are strengthened by the four required visual checks.
    combined_confidence = (
        _coerce_confidence(raw_confidence * 0.45 + evidence_confidence * 0.55)
        if str(candidate.get("detection_method") or "").strip()
        else raw_confidence
    )
    return {
        **candidate,
        "angle": angle,
        "confidence": combined_confidence,
        "confidence_components": components,
        "backend": str(candidate.get("backend") or backend),
    }
