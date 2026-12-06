"""
Switch state detection utilities for fixed-camera ROI analysis.
"""

from __future__ import annotations

from typing import Dict, List, Optional

import cv2
import numpy as np


def _circular_distance(first: float, second: float) -> float:
    delta = abs(first - second) % 360.0
    return min(delta, 360.0 - delta)


def _angle_in_range(angle: float, minimum: float, maximum: float) -> bool:
    angle = angle % 360.0
    minimum = minimum % 360.0
    maximum = maximum % 360.0
    return minimum <= angle <= maximum if minimum <= maximum else angle >= minimum or angle <= maximum


def _state_angle_distance(angle: float, state: Dict) -> tuple[float, bool]:
    """Score an allowed angular interval, with legacy single-angle compatibility."""
    minimum = state.get("angle_min", state.get("min_angle"))
    maximum = state.get("angle_max", state.get("max_angle"))
    if minimum is not None and maximum is not None:
        try:
            lower = float(minimum)
            upper = float(maximum)
        except (TypeError, ValueError):
            return 180.0, False
        if _angle_in_range(angle, lower, upper):
            return 0.0, True
        return min(_circular_distance(angle, lower), _circular_distance(angle, upper)), False
    try:
        return _circular_distance(angle, float(state.get("angle", 0.0))), False
    except (TypeError, ValueError):
        return 180.0, False


def _resolve_center(frame: np.ndarray, config: Dict) -> tuple[float, float]:
    return (
        float(config.get("center_x", frame.shape[1] / 2.0)),
        float(config.get("center_y", frame.shape[0] / 2.0)),
    )


def _extract_switch_points(frame: np.ndarray) -> np.ndarray:
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    height, width = frame.shape[:2]
    center_x = width / 2.0
    center_y = height / 2.0
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    dark = gray < 90
    dark_points = np.column_stack(np.where(dark))
    if len(dark_points) >= max(24, int(width * height * 0.01)):
        distance = np.hypot(
            dark_points[:, 1].astype(float) - center_x,
            dark_points[:, 0].astype(float) - center_y,
        )
        central_radius = min(width, height) * 0.48
        central_dark = dark_points[distance <= central_radius]
        if len(central_dark) >= max(18, int(width * height * 0.006)):
            ys = central_dark[:, 0]
            xs = central_dark[:, 1]
            knob_radius = float(np.percentile(distance[distance <= central_radius], 95))
            knob_mask = np.zeros((height, width), dtype=np.uint8)
            knob_mask[ys, xs] = 255
            kernel = np.ones((5, 5), dtype=np.uint8)
            knob_mask = cv2.dilate(knob_mask, kernel, iterations=1)
            bright_slot = (gray > 145) & (knob_mask > 0)
            slot_points = np.column_stack(np.where(bright_slot))
            if len(slot_points) >= max(8, int(width * height * 0.001)):
                slot_distance = np.hypot(
                    slot_points[:, 1].astype(float) - center_x,
                    slot_points[:, 0].astype(float) - center_y,
                )
                return slot_points[slot_distance <= knob_radius * 0.96]

    saturation = hsv[:, :, 1]
    value = hsv[:, :, 2]
    colored = (saturation > 55) & (value > 40)
    yy, xx = np.where(colored)
    if len(xx) >= max(24, int(width * height * 0.01)):
        distance = np.hypot(xx.astype(float) - center_x, yy.astype(float) - center_y)
        central_radius = min(width, height) * 0.46
        keep = distance <= central_radius
        if int(np.count_nonzero(keep)) >= max(18, int(width * height * 0.006)):
            return np.column_stack((yy[keep], xx[keep]))

    _, binary = cv2.threshold(gray, 80, 255, cv2.THRESH_BINARY)
    points = np.column_stack(np.where(binary > 0))
    if len(points) > 0:
        return points

    edges = cv2.Canny(gray, 50, 150)
    return np.column_stack(np.where(edges > 0))


def _locate_endpoint(frame: np.ndarray, config: Dict) -> Optional[Dict]:
    points = _extract_switch_points(frame)
    if len(points) == 0:
        return None

    center_x, center_y = _resolve_center(frame, config)
    farthest_point = None
    farthest_distance = -1.0
    for y, x in points:
        distance = float(np.hypot(x - center_x, y - center_y))
        if distance > farthest_distance:
            farthest_distance = distance
            farthest_point = (float(x), float(y))

    if farthest_point is None or farthest_distance <= 0:
        return None

    dx = farthest_point[0] - center_x
    dy = center_y - farthest_point[1]
    angle = float(np.degrees(np.arctan2(dy, dx)))
    if angle < 0:
        angle += 360.0

    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    contours, _ = cv2.findContours(cv2.Canny(gray, 50, 150), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    contour_score = 0.7
    if contours:
        nearest = min(
            contours,
            key=lambda contour: np.hypot(
                cv2.moments(contour)["m10"] / max(cv2.moments(contour)["m00"], 1e-6) - center_x,
                cv2.moments(contour)["m01"] / max(cv2.moments(contour)["m00"], 1e-6) - center_y,
            ),
        )
        perimeter = cv2.arcLength(nearest, True)
        area = cv2.contourArea(nearest)
        circularity = 4.0 * np.pi * area / max(perimeter * perimeter, 1e-6)
        contour_score = max(0.0, min(1.0, float(circularity) * 2.5))
    circles = cv2.HoughCircles(
        cv2.medianBlur(gray, 5), cv2.HOUGH_GRADIENT, 1.2, max(12, min(frame.shape[:2]) // 4),
        param1=100, param2=20, minRadius=max(4, min(frame.shape[:2]) // 10), maxRadius=max(6, min(frame.shape[:2]) // 2),
    )
    center_circle_score = 0.7
    if circles is not None:
        center_circle_score = max(
            0.0,
            min(1.0, 1.0 - min(np.hypot(circle[0] - center_x, circle[1] - center_y) for circle in circles[0]) / max(1.0, min(frame.shape[:2]) * 0.35)),
        )
    direction_slot_score = max(0.0, min(1.0, farthest_distance / max(1.0, min(frame.shape[:2]) * 0.25)))

    return {
        "point": farthest_point,
        "distance": farthest_distance,
        "angle": angle,
        "point_x_norm": farthest_point[0] / max(float(frame.shape[1]), 1.0),
        "point_y_norm": farthest_point[1] / max(float(frame.shape[0]), 1.0),
        "knob_contour_score": round(contour_score, 3),
        "center_circle_score": round(center_circle_score, 3),
        "direction_slot_score": round(direction_slot_score, 3),
    }


def _detect_by_angle(frame: np.ndarray, config: Dict, states: List[Dict]) -> Optional[Dict]:
    endpoint = _locate_endpoint(frame, config)
    if endpoint is None:
        return None

    candidates = [state for state in states if state.get("angle") is not None]
    if not candidates:
        return None

    ranked = sorted(
        ((_state_angle_distance(endpoint["angle"], state)[0], state, _state_angle_distance(endpoint["angle"], state)[1]) for state in candidates),
        key=lambda item: item[0],
    )
    distance, selected, inside_selected_range = ranked[0]
    runner_up_distance = ranked[1][0] if len(ranked) > 1 else 180.0
    confidence_margin = max(0.0, min(1.0, (runner_up_distance - distance) / 180.0))
    visual_score = (
        float(endpoint["knob_contour_score"]) * 0.4
        + float(endpoint["center_circle_score"]) * 0.3
        + float(endpoint["direction_slot_score"]) * 0.3
    )
    confidence = max(0.0, 1.0 - distance / 180.0) * (0.75 + visual_score * 0.25)
    has_intervals = any(
        state.get("angle_min", state.get("min_angle")) is not None
        and state.get("angle_max", state.get("max_angle")) is not None
        for state in candidates
    )
    state_code = str(selected.get("code", "")).strip()
    is_outside_ranges = has_intervals and not inside_selected_range
    return {
        "state": "unknown" if is_outside_ranges else state_code,
        "state_label": "Unknown" if is_outside_ranges else str(selected.get("label") or state_code or "").strip(),
        "confidence": round(confidence, 3),
        "confidence_margin": round(confidence_margin, 3),
        "angle": round(endpoint["angle"], 3),
        "geometry": endpoint,
        "allowed_angle_range": bool(inside_selected_range),
        "diagnostic_message": (
            "Switch direction is outside every configured allowed angle range."
            if is_outside_ranges
            else ("Legacy single-angle targets are in use; configure per-state angle_min/angle_max ranges." if not has_intervals else "")
        ),
    }


def _detect_by_endpoint(frame: np.ndarray, config: Dict, states: List[Dict]) -> Optional[Dict]:
    endpoint = _locate_endpoint(frame, config)
    if endpoint is None:
        return None

    candidates = [
        state for state in states
        if state.get("x") is not None or state.get("y") is not None
    ]
    if not candidates:
        return None

    def endpoint_distance(state: Dict) -> float:
        target_x = float(state.get("x", endpoint["point_x_norm"]))
        target_y = float(state.get("y", endpoint["point_y_norm"]))
        return float(np.hypot(endpoint["point_x_norm"] - target_x, endpoint["point_y_norm"] - target_y))

    ranked = sorted(((endpoint_distance(state), state) for state in candidates), key=lambda item: item[0])
    distance, selected = ranked[0]
    runner_up_distance = ranked[1][0] if len(ranked) > 1 else 1.0
    confidence_margin = max(0.0, min(1.0, runner_up_distance - distance))
    confidence = max(0.0, 1.0 - min(distance, 1.0))
    return {
        "state": str(selected.get("code", "")).strip(),
        "state_label": str(selected.get("label") or selected.get("code") or "").strip(),
        "confidence": round(confidence, 3),
        "confidence_margin": round(confidence_margin, 3),
        "angle": round(endpoint["angle"], 3),
        "geometry": endpoint,
    }


def detect_switch_state(frame: np.ndarray, config: Dict) -> Optional[Dict]:
    if frame is None or getattr(frame, "size", 0) == 0:
        return None

    states = [dict(state) for state in (config.get("states") or []) if isinstance(state, dict)]
    if not states:
        return None

    detect_mode = str(config.get("detect_mode", "angle")).strip().lower()
    if detect_mode == "endpoint":
        return _detect_by_endpoint(frame, config, states)
    return _detect_by_angle(frame, config, states)
