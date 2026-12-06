import numpy as np

from backend.core.switch_detector import detect_switch_state


def test_detect_switch_state_returns_normalized_state_for_angle_mode():
    frame = np.zeros((100, 100, 3), dtype=np.uint8)
    frame[10:50, 48:52] = 255

    result = detect_switch_state(
        frame,
        {
            "detect_mode": "angle",
            "center_x": 50.0,
            "center_y": 50.0,
            "states": [
                {"code": "auto", "label": "自动", "angle": 90.0},
                {"code": "manual", "label": "手动", "angle": 270.0},
            ],
        },
    )

    assert result is not None
    assert result["state"] == "auto"
    assert result["state_label"] == "自动"
    assert result["confidence"] > 0.7
    assert 80.0 <= result["angle"] <= 100.0


def test_detect_switch_state_uses_colored_selector_handle_not_bright_panel_corner():
    frame = np.full((120, 120, 3), 235, dtype=np.uint8)
    frame[4:116, 4:8] = [0, 0, 200]
    frame[4:116, 112:116] = [0, 0, 200]
    frame[4:8, 4:116] = [0, 0, 200]
    frame[112:116, 4:116] = [0, 0, 200]
    frame[20:64, 52:68] = [0, 0, 220]
    yy, xx = np.ogrid[:120, :120]
    knob = (xx - 60) ** 2 + (yy - 62) ** 2 <= 28 ** 2
    frame[knob] = [0, 0, 190]

    result = detect_switch_state(
        frame,
        {
            "detect_mode": "angle",
            "center_x": 60.0,
            "center_y": 60.0,
            "states": [
                {"code": "upper", "label": "上方", "angle": 90.0},
                {"code": "left", "label": "左侧", "angle": 180.0},
                {"code": "lower", "label": "下方", "angle": 270.0},
            ],
        },
    )

    assert result is not None
    assert result["state"] == "upper"
    assert 75.0 <= result["angle"] <= 115.0


def test_detect_switch_state_uses_bright_slot_on_black_knob_not_panel_corner():
    frame = np.full((100, 100, 3), 220, dtype=np.uint8)
    yy, xx = np.ogrid[:100, :100]
    knob = (xx - 50) ** 2 + (yy - 50) ** 2 <= 30 ** 2
    frame[knob] = [25, 25, 25]
    for offset in range(-2, 3):
        for t in np.linspace(0, 1, 50):
            x = int(50 + (70 - 50) * t)
            y = int(50 + (30 - 50) * t) + offset
            if 0 <= x < 100 and 0 <= y < 100:
                frame[y, x] = [240, 240, 240]

    result = detect_switch_state(
        frame,
        {
            "detect_mode": "angle",
            "center_x": 50.0,
            "center_y": 50.0,
            "states": [
                {"code": "off", "label": "关", "angle": 135.0},
                {"code": "on", "label": "开", "angle": 45.0},
            ],
        },
    )

    assert result is not None
    assert result["state"] == "on"
    assert result["angle"] < 60.0
