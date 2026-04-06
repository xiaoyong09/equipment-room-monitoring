from backend.services.camera_service import CameraService
from backend.models.alarm import AlarmType


def test_indicator_alarm_triggered():
    service = CameraService(db=None, alarm_service=None)
    alarm_type = service._map_alarm_type("indicator")
    assert alarm_type == AlarmType.ABNORMAL


def test_build_roi_alarm_payload():
    roi_result = {
        "roi_id": "roi-1",
        "roi_name": "Main Meter",
        "roi_type": "meter",
        "value": 42.5,
        "threshold_min": 10,
        "threshold_max": 80,
        "severity": "warning",
    }
    payload = CameraService._build_roi_alarm_payload("cam-1", roi_result)

    assert payload == {
        "camera_id": "cam-1",
        "roi_id": "roi-1",
        "roi_name": "Main Meter",
        "roi_type": "meter",
        "value": 42.5,
        "threshold_min": 10,
        "threshold_max": 80,
        "severity": "warning",
    }
