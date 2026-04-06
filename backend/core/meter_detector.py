"""
Meter detection utilities.
"""

from typing import Optional

import numpy as np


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


def detect_meter_value_stub(
    frame: np.ndarray,
    meter_type: str,
    config: dict,
) -> Optional[float]:
    return None
