"""
Indicator light detection utilities.
"""

from typing import Tuple

import cv2
import numpy as np


def build_indicator_active_mask(height: int, width: int, shape="ellipse", ratio=0.8) -> np.ndarray:
    shape = str(shape or "ellipse").strip().lower()
    if shape not in {"circle", "ellipse"}:
        return np.ones((height, width), dtype=bool)
    ratio = max(0.1, min(1.0, float(ratio or 0.8)))
    yy, xx = np.ogrid[:height, :width]
    radius_x, radius_y = max(1.0, width * ratio / 2.0), max(1.0, height * ratio / 2.0)
    if shape == "circle":
        radius = min(radius_x, radius_y)
        return (xx - width / 2.0) ** 2 + (yy - height / 2.0) ** 2 <= radius ** 2
    return ((xx - (width - 1) / 2.0) / radius_x) ** 2 + ((yy - (height - 1) / 2.0) / radius_y) ** 2 <= 1.0


def detect_indicator_state(
    frame: np.ndarray,
    hsv_range: Tuple[Tuple[int, int, int], Tuple[int, int, int]],
    brightness_min: float,
    ratio_threshold: float = 0.01,
    active_region_shape: str = "ellipse",
    active_region_ratio: float = 0.8,
) -> str:
    if frame is None or getattr(frame, "size", 0) == 0:
        return "off"

    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    lower = np.array(hsv_range[0], dtype=np.uint8)
    upper = np.array(hsv_range[1], dtype=np.uint8)
    if int(lower[0]) > int(upper[0]):
        mask = cv2.inRange(hsv, np.array([0, lower[1], lower[2]], dtype=np.uint8), upper)
        mask |= cv2.inRange(hsv, lower, np.array([179, upper[1], upper[2]], dtype=np.uint8))
    else:
        mask = cv2.inRange(hsv, lower, upper)
    # Red wraps around OpenCV's hue axis. A configured low-red range must also
    # include the equivalent high-red segment or deep red lamps are missed.
    if int(lower[0]) <= 10 and int(upper[0]) <= 20 and int(lower[1]) >= 40:
        wrapped_lower = np.array([170, int(lower[1]), int(lower[2])], dtype=np.uint8)
        wrapped_upper = np.array([179, int(upper[1]), int(upper[2])], dtype=np.uint8)
        mask = cv2.bitwise_or(mask, cv2.inRange(hsv, wrapped_lower, wrapped_upper))
    height, width = mask.shape[:2]
    active_region = build_indicator_active_mask(height, width, active_region_shape, active_region_ratio)
    mask = cv2.bitwise_and(mask, mask, mask=active_region.astype(np.uint8) * 255)
    if not np.any(mask):
        return "off"

    hit_ratio = float(np.count_nonzero(mask)) / float(mask.size)
    matched_values = hsv[:, :, 2][mask > 0]
    matched_saturation = hsv[:, :, 1][mask > 0]
    brightness = float(np.percentile(matched_values, 95)) if matched_values.size else 0.0
    median_brightness = float(np.percentile(matched_values, 50)) if matched_values.size else 0.0
    bright_core_ratio = float(np.count_nonzero(hsv[:, :, 2] >= 230)) / float(mask.size)
    glare_mask = (hsv[:, :, 2] >= 245) & (hsv[:, :, 1] <= 35)
    glare_ratio = float(np.count_nonzero(glare_mask)) / float(mask.size)
    kernel = np.ones((3, 3), dtype=np.uint8)
    eroded_mask = cv2.erode(mask, kernel, iterations=1)
    eroded_pixels = float(np.count_nonzero(eroded_mask))
    center_ratio = eroded_pixels / float(mask.size)
    yy, xx = np.ogrid[:height, :width]
    center_radius = max(3.0, min(height, width) * 0.18)
    center_zone = ((xx - (width / 2.0)) ** 2 + (yy - (height / 2.0)) ** 2) <= center_radius ** 2
    center_bright_core_ratio = (
        float(np.count_nonzero(center_zone & (hsv[:, :, 2] >= 220))) / float(mask.size)
        if mask.size
        else 0.0
    )
    bright_core_mask = (hsv[:, :, 2] >= 220) & (hsv[:, :, 1] >= 80)
    bright_core_offset_ratio = 0.0
    if np.any(bright_core_mask):
        bright_points = np.column_stack(np.where(bright_core_mask))
        centroid_y = float(np.mean(bright_points[:, 0]))
        centroid_x = float(np.mean(bright_points[:, 1]))
        bright_core_offset_ratio = float(
            np.hypot(centroid_x - (width / 2.0), centroid_y - (height / 2.0))
            / max(1.0, float(min(height, width)))
        )
    color_core_ratio = (
        float(np.count_nonzero((mask > 0) & (hsv[:, :, 2] >= 200) & (hsv[:, :, 1] >= 80))) / float(mask.size)
        if mask.size
        else 0.0
    )
    saturated_hit_ratio = (
        float(np.count_nonzero(matched_saturation >= 80)) / float(matched_saturation.size)
        if matched_saturation.size
        else 0.0
    )
    # A full HSV range is an unsafe uncalibrated default: it matches dark/off
    # pixels as easily as a lit lamp. Keep calibrated low-light ranges usable.
    configured_brightness_min = float(brightness_min or 0.0)
    uses_full_default_hsv = tuple(hsv_range[0]) == (0, 0, 0) and tuple(hsv_range[1]) == (179, 255, 255)
    high_brightness_range = int(upper[2]) >= 180
    if uses_full_default_hsv:
        effective_brightness_min = max(configured_brightness_min, 30.0)
    elif high_brightness_range and configured_brightness_min >= 60.0:
        # Colored lens caps remain saturated when unlit; require a true bright
        # core/glow when the configured HSV range targets normal lit indicators.
        effective_brightness_min = max(configured_brightness_min, 220.0)
    else:
        effective_brightness_min = configured_brightness_min

    has_bright_core = high_brightness_range and bright_core_ratio >= max(0.006, ratio_threshold * 0.4)
    glare_dominates = (
        glare_ratio >= max(0.01, hit_ratio * 0.12)
        and color_core_ratio < max(0.004, ratio_threshold * 0.2)
        and brightness < 170.0
    )
    washed_out_center_glare = (
        glare_ratio >= max(0.02, hit_ratio * 0.18)
        and median_brightness < max(170.0, effective_brightness_min * 0.9)
        and color_core_ratio < max(0.01, ratio_threshold * 0.35)
        and bright_core_ratio < max(0.06, ratio_threshold * 4.0)
    )
    edge_dominant_spill = (
        hit_ratio >= ratio_threshold
        and center_ratio < max(0.002, ratio_threshold * 0.2)
        and bright_core_ratio < max(0.004, ratio_threshold * 0.2)
        and brightness < max(210.0, effective_brightness_min + 5.0)
    )
    off_center_bright_spill = (
        bright_core_ratio >= max(0.006, ratio_threshold * 0.4)
        and center_bright_core_ratio < max(0.002, bright_core_ratio * 0.25)
        and median_brightness < max(165.0, effective_brightness_min * 0.95)
    )
    displaced_bright_core_spill = (
        bright_core_ratio >= max(0.006, ratio_threshold * 0.4)
        and bright_core_offset_ratio >= 0.12
        and center_bright_core_ratio < bright_core_ratio * 0.75
        and median_brightness < max(185.0, effective_brightness_min * 1.05)
    )
    strong_colored_glare_core = (
        high_brightness_range
        and hit_ratio >= max(ratio_threshold * 4.0, 0.05)
        and brightness >= effective_brightness_min
        and bright_core_ratio >= max(0.06, ratio_threshold * 4.0)
        and color_core_ratio >= max(0.02, ratio_threshold * 1.5)
    )
    if glare_dominates or washed_out_center_glare:
        return "off"
    if strong_colored_glare_core:
        return "on"
    if edge_dominant_spill or off_center_bright_spill or displaced_bright_core_spill:
        return "off"
    if hit_ratio >= ratio_threshold and (brightness >= effective_brightness_min or has_bright_core):
        return "on"
    return "off"
