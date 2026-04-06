"""
Indicator light detection utilities.
"""

from typing import Tuple

import cv2
import numpy as np


def detect_indicator_state(
    frame: np.ndarray,
    hsv_range: Tuple[Tuple[int, int, int], Tuple[int, int, int]],
    brightness_min: float,
    ratio_threshold: float = 0.01,
) -> str:
    if frame is None or getattr(frame, "size", 0) == 0:
        return "off"

    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    lower = np.array(hsv_range[0], dtype=np.uint8)
    upper = np.array(hsv_range[1], dtype=np.uint8)
    mask = cv2.inRange(hsv, lower, upper)

    hit_ratio = float(np.count_nonzero(mask)) / float(mask.size)
    brightness = float(np.mean(hsv[:, :, 2]))

    if hit_ratio >= ratio_threshold and brightness >= brightness_min:
        return "on"
    return "off"
