from backend.core.video_processor import VideoProcessor
from backend.models.camera import Camera, CameraConfig
from backend.models.camera import CameraType
from backend.models.config import SystemConfig
from backend.services.camera_service import CameraService


def test_camera_config_detect_types_are_normalized_to_canonical_labels():
    camera = Camera.from_dict(
        {
            "id": "cam-1",
            "name": "cam-1",
            "ip": "192.0.2.10",
            "camera_type": CameraType.HIKVISION.value,
            "config": {
                "detect_types": ["fire", "smoke", "water", "person", "intrusion", "water_leak", "cat"],
            },
        }
    )

    assert camera.config.detect_types == ["fire", "smoke", "water_leak", "intrusion"]
    assert camera.to_dict()["config"]["detect_types"] == ["fire", "smoke", "water_leak", "intrusion"]


def test_video_processor_normalizes_common_raw_labels_to_canonical_values():
    assert VideoProcessor._normalize_detection_label("fire") == "fire"
    assert VideoProcessor._normalize_detection_label("smoke") == "smoke"
    assert VideoProcessor._normalize_detection_label("water") == "water_leak"
    assert VideoProcessor._normalize_detection_label("water_leak") == "water_leak"
    assert VideoProcessor._normalize_detection_label("person") == "intrusion"


def test_alert_callback_ignores_unknown_detection_labels():
    class FakeDb:
        def get_camera(self, camera_id):
            return Camera(
                id=camera_id,
                name="demo-camera",
                ip="192.0.2.20",
                camera_type=CameraType.HIKVISION,
                config=CameraConfig(),
            )

    class FakeAlarmService:
        def __init__(self):
            self.created = []

        def create_alarm(self, alarm, cooldown=0, *, dedupe_open=False):
            self.created.append((alarm, cooldown, dedupe_open))
            return True

    alarms = FakeAlarmService()
    service = CameraService(FakeDb(), alarms)

    service._alert_callback("cam-unknown", [{"label": "cat", "confidence": 0.99}])
    service._alert_callback("cam-unknown", [{"label": "indicator", "confidence": 0.99, "roi_id": "roi-1"}])

    assert len(alarms.created) == 1
    assert alarms.created[0][0].alarm_type.value == "abnormal"


def test_system_config_round_trips_fire_smoke_model_path():
    config = SystemConfig.from_dict(
        {
            "model_path": "./assets/models/general.pt",
            "fire_smoke_model_path": "./assets/models/fire-smoke.pt",
        }
    )

    assert config.to_dict()["fire_smoke_model_path"] == "./assets/models/fire-smoke.pt"
