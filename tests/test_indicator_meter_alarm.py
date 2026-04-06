from backend.services.camera_service import CameraService
from backend.models.alarm import AlarmType


def test_indicator_alarm_triggered():
    # Provide a minimal stub to call the alarm mapping
    service = CameraService(db=None, alarm_service=None)
    alarm_type = service._map_alarm_type("indicator")
    assert alarm_type == AlarmType.ABNORMAL
