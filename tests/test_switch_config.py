import sys
from pathlib import Path

repo_root = Path(__file__).resolve().parents[1]
if str(repo_root) not in sys.path:
    sys.path.insert(0, str(repo_root))

from backend.models.camera import Camera, CameraSwitch


def test_switch_config_roundtrip() -> None:
    camera = Camera(id="cam-1", name="Camera 1", ip="192.0.2.10")
    camera.switches = [
        CameraSwitch(
            id="switch-1",
            name="转换开关",
            x=10,
            y=20,
            width=30,
            height=40,
            switch_type="selector",
            detect_mode="angle",
            center_x=25.0,
            center_y=35.0,
            angle_min=45.0,
            angle_max=315.0,
            states=[
                {"code": "auto", "label": "自动", "angle": 90.0},
                {"code": "manual", "label": "手动", "angle": 270.0},
            ],
            normal_state="auto",
            alarm_severity="warning",
            label_hint="自动/手动",
        )
    ]

    restored = Camera.from_dict(camera.to_dict())

    assert len(restored.switches) == 1
    assert restored.switches[0].switch_type == "selector"
    assert restored.switches[0].detect_mode == "angle"
    assert restored.switches[0].states[1]["code"] == "manual"
    assert restored.switches[0].normal_state == "auto"
