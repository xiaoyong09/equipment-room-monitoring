"""
Meter detection utilities.
"""

from typing import Optional

import cv2
import numpy as np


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
    clamped = max(min_angle, min(max_angle, angle))
    ratio = (clamped - min_angle) / (max_angle - min_angle)
    return min_value + ratio * (max_value - min_value)


def detect_meter_value(
    frame: np.ndarray,
    meter_type: str,
    config: dict,
) -> Optional[float]:
    if frame is None or getattr(frame, "size", 0) == 0:
        return None

    if meter_type != "analog":
        return None

    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    mask = _build_needle_mask(hsv, config)

    points = np.column_stack(np.where(mask > 0))
    if len(points) == 0:
        return None

    center_x = float(config.get("center_x", frame.shape[1] / 2.0))
    center_y = float(config.get("center_y", frame.shape[0] / 2.0))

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
    angle = np.degrees(np.arctan2(dy, dx))
    if angle < 0:
        angle += 360.0

    angle_min = float(config.get("angle_min", 0.0))
    angle_max = float(config.get("angle_max", 180.0))
    scale_min = float(config.get("scale_min", 0.0))
    scale_max = float(config.get("scale_max", 100.0))
    return float(map_angle_to_value(angle, angle_min, angle_max, scale_min, scale_max))


detect_meter_value_stub = detect_meter_value
