import sys
from pathlib import Path

repo_root = Path(__file__).resolve().parents[1]
if str(repo_root) not in sys.path:
    sys.path.insert(0, str(repo_root))

from backend.models.camera import Camera, CameraIndicator, CameraMeter


def test_indicator_meter_config_roundtrip() -> None:
    cam = Camera(id="1", name="t", ip="1.1.1.1")
    cam.config.scene_name = "A01进线柜"
    cam.config.cabinet_name = "1号低压进线柜"
    cam.config.primary_task = "cabinet-status"
    cam.config.scene_notes = "聚焦运行灯、主电流表和转换开关"
    cam.indicators = [
        CameraIndicator(
            id="i1",
            name="L1",
            x=1,
            y=2,
            width=3,
            height=4,
            on_meaning="运行",
            off_meaning="停止",
            blink_meaning="告警",
            normal_state="on",
            alarm_severity="warning",
        )
    ]
    cam.meters = [
        CameraMeter(
            id="m1",
            name="M1",
            x=5,
            y=6,
            width=7,
            height=8,
            meter_type="analog",
            unit="A",
            center_x=42.5,
            center_y=43.5,
            angle_min=30.0,
            angle_max=330.0,
            normal_min=10.0,
            normal_max=80.0,
            warning_min=5.0,
            warning_max=90.0,
            needle_hsv_lower=[100, 80, 80],
            needle_hsv_upper=[130, 255, 255],
            display_precision=1,
        )
    ]
    data = cam.to_dict()
    restored = Camera.from_dict(data)
    assert restored.config.scene_name == "A01进线柜"
    assert restored.config.cabinet_name == "1号低压进线柜"
    assert restored.config.primary_task == "cabinet-status"
    assert restored.config.scene_notes == "聚焦运行灯、主电流表和转换开关"
    assert restored.indicators[0].name == "L1"
    assert restored.indicators[0].on_meaning == "运行"
    assert restored.indicators[0].normal_state == "on"
    assert restored.meters[0].meter_type == "analog"
    assert restored.meters[0].unit == "A"
    assert restored.meters[0].center_x == 42.5
    assert restored.meters[0].warning_max == 90.0
    assert restored.meters[0].needle_hsv_lower == [100, 80, 80]
    assert restored.meters[0].needle_hsv_upper == [130, 255, 255]
