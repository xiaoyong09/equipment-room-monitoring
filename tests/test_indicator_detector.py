import sys
from pathlib import Path

import cv2
import numpy as np

repo_root = Path(__file__).resolve().parents[1]
if str(repo_root) not in sys.path:
    sys.path.insert(0, str(repo_root))

from backend.core.indicator_detector import detect_indicator_state


def test_indicator_detects_red_on() -> None:
    frame = np.zeros((10, 10, 3), dtype=np.uint8)
    frame[:, :] = [0, 0, 255]
    state = detect_indicator_state(
        frame,
        hsv_range=((0, 70, 50), (10, 255, 255)),
        brightness_min=20,
    )
    assert state == "on"


def test_indicator_detects_high_hue_red_on_with_low_red_configuration() -> None:
    hsv = np.zeros((80, 80, 3), dtype=np.uint8)
    hsv[:, :, 0] = 175
    hsv[:, :, 1] = 240
    hsv[:, :, 2] = 255
    frame = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)

    state = detect_indicator_state(
        frame,
        hsv_range=((0, 80, 60), (10, 255, 255)),
        brightness_min=60,
    )

    assert state == "on"


def test_explicit_wrapped_hsv_range_covers_both_red_segments_only():
    for hue, expected in ((0, "on"), (179, "on"), (60, "off")):
        hsv = np.full((40, 40, 3), (hue, 240, 255), dtype=np.uint8)
        frame = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)
        assert detect_indicator_state(frame, ((175, 80, 60), (5, 255, 255)), 60) == expected


def test_indicator_default_full_hsv_does_not_mark_dark_roi_on() -> None:
    frame = np.zeros((20, 20, 3), dtype=np.uint8)

    state = detect_indicator_state(
        frame,
        hsv_range=((0, 0, 0), (179, 255, 255)),
        brightness_min=0,
    )

    assert state == "off"


def test_indicator_respects_calibrated_low_brightness_range() -> None:
    frame = np.zeros((20, 20, 3), dtype=np.uint8)
    frame[:, :] = [0, 0, 25]

    state = detect_indicator_state(
        frame,
        hsv_range=((0, 70, 20), (10, 255, 80)),
        brightness_min=20,
    )

    assert state == "on"


def test_indicator_does_not_treat_unlit_red_button_cap_as_on() -> None:
    frame = np.full((80, 80, 3), [140, 140, 140], dtype=np.uint8)
    yy, xx = np.ogrid[:80, :80]
    cap = (xx - 40) ** 2 + (yy - 40) ** 2 <= 24 ** 2
    frame[cap] = [20, 20, 150]

    state = detect_indicator_state(
        frame,
        hsv_range=((0, 40, 60), (15, 255, 255)),
        brightness_min=80,
    )

    assert state == "off"


def test_indicator_does_not_treat_unlit_green_lens_as_on() -> None:
    frame = np.full((80, 80, 3), [25, 25, 25], dtype=np.uint8)
    yy, xx = np.ogrid[:80, :80]
    lens = (xx - 40) ** 2 + (yy - 40) ** 2 <= 25 ** 2
    frame[lens] = [50, 190, 50]

    state = detect_indicator_state(
        frame,
        hsv_range=((35, 45, 60), (90, 255, 255)),
        brightness_min=90,
    )

    assert state == "off"


def test_indicator_treats_colored_lamp_with_white_bright_core_as_on() -> None:
    frame = np.full((80, 80, 3), [35, 35, 35], dtype=np.uint8)
    yy, xx = np.ogrid[:80, :80]
    lens = (xx - 40) ** 2 + (yy - 40) ** 2 <= 26 ** 2
    core = (xx - 40) ** 2 + (yy - 40) ** 2 <= 14 ** 2
    frame[lens] = [25, 185, 185]
    frame[core] = [245, 245, 245]

    state = detect_indicator_state(
        frame,
        hsv_range=((18, 45, 60), (42, 255, 255)),
        brightness_min=90,
    )

    assert state == "on"


def test_indicator_treats_unlit_green_lens_with_white_glare_as_off() -> None:
    frame = np.full((100, 100, 3), [40, 40, 40], dtype=np.uint8)
    yy, xx = np.ogrid[:100, :100]
    lens = (xx - 50) ** 2 + (yy - 50) ** 2 <= 28 ** 2
    glare = (xx - 60) ** 2 + (yy - 40) ** 2 <= 10 ** 2
    frame[lens] = [60, 155, 60]
    frame[glare] = [255, 255, 255]

    state = detect_indicator_state(
        frame,
        hsv_range=((35, 45, 60), (90, 255, 255)),
        brightness_min=90,
    )

    assert state == "off"


def test_indicator_treats_centered_white_glare_on_unlit_green_lens_as_off() -> None:
    frame = np.full((120, 120, 3), [42, 42, 42], dtype=np.uint8)
    yy, xx = np.ogrid[:120, :120]
    lens = (xx - 60) ** 2 + (yy - 60) ** 2 <= 34 ** 2
    center_glare = (xx - 60) ** 2 + (yy - 60) ** 2 <= 14 ** 2
    frame[lens] = [68, 150, 68]
    frame[center_glare] = [255, 255, 255]

    state = detect_indicator_state(
        frame,
        hsv_range=((35, 45, 60), (90, 255, 255)),
        brightness_min=90,
    )

    assert state == "off"


def test_indicator_treats_neighbor_light_spill_on_edge_as_off() -> None:
    frame = np.full((120, 120, 3), [18, 18, 18], dtype=np.uint8)
    yy, xx = np.ogrid[:120, :120]
    lens = (xx - 60) ** 2 + (yy - 60) ** 2 <= 28 ** 2
    spill = ((xx - 83) ** 2 + (yy - 57) ** 2 <= 11 ** 2) & lens
    frame[lens] = [38, 118, 38]
    frame[spill] = [60, 240, 60]

    state = detect_indicator_state(
        frame,
        hsv_range=((35, 45, 60), (90, 255, 255)),
        brightness_min=90,
        ratio_threshold=0.01,
    )

    assert state == "off"


def test_indicator_treats_strong_colored_glare_core_as_on() -> None:
    frame = np.full((120, 120, 3), [20, 20, 20], dtype=np.uint8)
    yy, xx = np.ogrid[:120, :120]
    lens = (xx - 60) ** 2 + (yy - 60) ** 2 <= 34 ** 2
    colored_core = (xx - 60) ** 2 + (yy - 60) ** 2 <= 22 ** 2
    off_center_glare = (xx - 76) ** 2 + (yy - 48) ** 2 <= 20 ** 2
    frame[lens] = [35, 125, 35]
    frame[colored_core] = [40, 245, 40]
    frame[off_center_glare] = [255, 255, 255]

    state = detect_indicator_state(
        frame,
        hsv_range=((35, 45, 60), (95, 255, 255)),
        brightness_min=80,
        ratio_threshold=0.02,
    )

    assert state == "on"


def test_indicator_active_ellipse_ignores_edge_reflection() -> None:
    frame = np.zeros((80, 80, 3), dtype=np.uint8)
    frame[:, :12] = [0, 0, 255]

    state = detect_indicator_state(
        frame,
        hsv_range=((0, 80, 80), (15, 255, 255)),
        brightness_min=120,
        active_region_shape="ellipse",
        active_region_ratio=0.6,
    )

    assert state == "off"
