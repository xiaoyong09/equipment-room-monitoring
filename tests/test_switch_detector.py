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
