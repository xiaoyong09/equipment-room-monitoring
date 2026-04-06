import sys
from pathlib import Path

repo_root = Path(__file__).resolve().parents[1]
if str(repo_root) not in sys.path:
    sys.path.insert(0, str(repo_root))

from backend.core.meter_detector import map_angle_to_value


def test_angle_maps_to_value() -> None:
    assert map_angle_to_value(0, 0, 180, 0, 100) == 0
    assert map_angle_to_value(90, 0, 180, 0, 100) == 50
