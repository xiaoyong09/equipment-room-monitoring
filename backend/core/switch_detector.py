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


def _resolve_center(frame: np.ndarray, config: Dict) -> tuple[float, float]:
    return (
        float(config.get("center_x", frame.shape[1] / 2.0)),
        float(config.get("center_y", frame.shape[0] / 2.0)),
    )


def _extract_switch_points(frame: np.ndarray) -> np.ndarray:
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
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

    return {
        "point": farthest_point,
        "distance": farthest_distance,
        "angle": angle,
        "point_x_norm": farthest_point[0] / max(float(frame.shape[1]), 1.0),
        "point_y_norm": farthest_point[1] / max(float(frame.shape[0]), 1.0),
    }


def _detect_by_angle(frame: np.ndarray, config: Dict, states: List[Dict]) -> Optional[Dict]:
    endpoint = _locate_endpoint(frame, config)
    if endpoint is None:
        return None

    candidates = [state for state in states if state.get("angle") is not None]
    if not candidates:
        return None

    selected = min(
        candidates,
        key=lambda state: _circular_distance(endpoint["angle"], float(state.get("angle", 0.0))),
    )
    distance = _circular_distance(endpoint["angle"], float(selected.get("angle", 0.0)))
    confidence = max(0.0, 1.0 - distance / 180.0)
    return {
        "state": str(selected.get("code", "")).strip(),
        "state_label": str(selected.get("label") or selected.get("code") or "").strip(),
        "confidence": round(confidence, 3),
        "angle": round(endpoint["angle"], 3),
        "geometry": endpoint,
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

    selected = min(candidates, key=endpoint_distance)
    distance = endpoint_distance(selected)
    confidence = max(0.0, 1.0 - min(distance, 1.0))
    return {
        "state": str(selected.get("code", "")).strip(),
        "state_label": str(selected.get("label") or selected.get("code") or "").strip(),
        "confidence": round(confidence, 3),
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
