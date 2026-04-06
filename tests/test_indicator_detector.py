import sys
from pathlib import Path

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
