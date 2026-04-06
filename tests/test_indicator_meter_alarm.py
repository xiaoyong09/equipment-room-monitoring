import numpy as np

from backend.core.video_processor import AIEngine, ProcessorConfig, VideoProcessor
from backend.models.alarm import AlarmType
from backend.services.camera_service import CameraService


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


def test_process_frame_emits_normalized_roi_results_and_abnormal_detections_only(monkeypatch):
    config = ProcessorConfig(
        camera_id="cam-1",
        indicators=[
            {
                "id": "indicator-1",
                "name": "Status Light",
                "type": "indicator",
                "x": 0,
                "y": 0,
                "width": 4,
                "height": 4,
                "threshold_min": 0,
                "threshold_max": 1,
                "hsv_lower": (0, 0, 0),
                "hsv_upper": (179, 255, 255),
                "brightness_min": 0,
            }
        ],
        meters=[
            {
                "id": "meter-1",
                "name": "Main Meter",
                "type": "meter",
                "x": 0,
                "y": 0,
                "width": 4,
                "height": 4,
                "threshold_min": 10,
                "threshold_max": 20,
                "meter_type": "analog",
            }
        ],
    )
    processor = VideoProcessor(config)
    monkeypatch.setattr(
        "backend.core.video_processor.detect_indicator_state",
        lambda *args, **kwargs: "off",
    )
    monkeypatch.setattr(
        "backend.core.video_processor.detect_meter_value_stub",
        lambda *args, **kwargs: 21.0,
    )
    monkeypatch.setattr(processor.motion_detector, "detect", lambda frame: (False, 0.0))

    frame = np.zeros((10, 10, 3), dtype=np.uint8)
    result = processor.process_frame(frame)

    assert len(result.detections) == 1
    assert result.detections[0]["roi_id"] == "meter-1"
    assert result.detections[0]["is_abnormal"] is True

    assert len(result.roi_results) == 2

    indicator_result = next(item for item in result.roi_results if item["roi_id"] == "indicator-1")
    meter_result = next(item for item in result.roi_results if item["roi_id"] == "meter-1")

    assert indicator_result == {
        "roi_id": "indicator-1",
        "roi_name": "Status Light",
        "roi_type": "indicator",
        "value": 0.0,
        "threshold_min": 0.0,
        "threshold_max": 1.0,
        "is_abnormal": False,
        "severity": "normal",
        "state": "off",
    }
    assert meter_result == {
        "roi_id": "meter-1",
        "roi_name": "Main Meter",
        "roi_type": "meter",
        "value": 21.0,
        "threshold_min": 10.0,
        "threshold_max": 20.0,
        "is_abnormal": True,
        "severity": "warning",
        "state": "high",
    }
    assert isinstance(indicator_result["value"], float)
    assert isinstance(indicator_result["threshold_min"], float)
    assert isinstance(indicator_result["threshold_max"], float)
    assert isinstance(meter_result["value"], float)
    assert isinstance(meter_result["threshold_min"], float)
    assert isinstance(meter_result["threshold_max"], float)


def test_add_camera_propagates_indicator_and_meter_roi_config(monkeypatch):
    engine = AIEngine()
    config = {
        "indicators": [
            {
                "id": "indicator-1",
                "name": "Status Light",
                "x": 1,
                "y": 2,
                "width": 3,
                "height": 4,
            }
        ],
        "meters": [
            {
                "id": "meter-1",
                "name": "Main Meter",
                "x": 5,
                "y": 6,
                "width": 7,
                "height": 8,
            }
        ],
    }

    monkeypatch.setattr(VideoProcessor, "load_model", lambda self, model_path="yolov8n.pt": True)
    monkeypatch.setattr(VideoProcessor, "probe_stream", lambda self, attempts=2, delay=0.2: True)
    monkeypatch.setattr(VideoProcessor, "start", lambda self: None)

    assert engine.add_camera("cam-1", "rtsp://example", config) is True

    processor = engine.get_processor("cam-1")
    assert processor is not None
    assert processor.config.indicators == config["indicators"]
    assert processor.config.meters == config["meters"]


def test_add_camera_allows_roi_only_startup_when_model_load_fails(monkeypatch):
    engine = AIEngine()
    config = {
        "indicators": [
            {
                "id": "indicator-1",
                "name": "Status Light",
                "x": 1,
                "y": 2,
                "width": 3,
                "height": 4,
            }
        ],
        "meters": [
            {
                "id": "meter-1",
                "name": "Main Meter",
                "x": 5,
                "y": 6,
                "width": 7,
                "height": 8,
            }
        ],
    }

    monkeypatch.setattr(VideoProcessor, "load_model", lambda self, model_path="yolov8n.pt": False)
    monkeypatch.setattr(VideoProcessor, "probe_stream", lambda self, attempts=2, delay=0.2: True)
    started = {"value": False}

    def fake_start(self):
        started["value"] = True

    monkeypatch.setattr(VideoProcessor, "start", fake_start)

    assert engine.add_camera("cam-roi-only", "rtsp://example", config) is True
    assert started["value"] is True
    processor = engine.get_processor("cam-roi-only")
    assert processor is not None
    assert processor.config.indicators == config["indicators"]
    assert processor.config.meters == config["meters"]


def test_process_frame_caches_latest_roi_results(monkeypatch):
    config = ProcessorConfig(
        camera_id="cam-cache",
        meters=[
            {
                "id": "meter-cache",
                "name": "Cache Meter",
                "x": 0,
                "y": 0,
                "width": 4,
                "height": 4,
                "threshold_min": 10,
                "threshold_max": 20,
                "meter_type": "analog",
            }
        ],
    )
    processor = VideoProcessor(config)
    monkeypatch.setattr(
        "backend.core.video_processor.detect_meter_value_stub",
        lambda *args, **kwargs: 21.0,
    )
    monkeypatch.setattr(processor.motion_detector, "detect", lambda frame: (False, 0.0))

    processor.process_frame(np.zeros((10, 10, 3), dtype=np.uint8))

    cached = processor.get_latest_roi_results()
    assert cached == [
        {
            "roi_id": "meter-cache",
            "roi_name": "Cache Meter",
            "roi_type": "meter",
            "value": 21.0,
            "threshold_min": 10.0,
            "threshold_max": 20.0,
            "is_abnormal": True,
            "severity": "warning",
            "state": "high",
        }
    ]
    assert isinstance(cached[0]["value"], float)
    assert isinstance(cached[0]["threshold_min"], float)
    assert isinstance(cached[0]["threshold_max"], float)


def test_meter_severity_scales_with_distance_outside_threshold(monkeypatch):
    config = ProcessorConfig(
        camera_id="cam-severity",
        meters=[
            {
                "id": "meter-warning",
                "name": "Warning Meter",
                "x": 0,
                "y": 0,
                "width": 4,
                "height": 4,
                "threshold_min": 10,
                "threshold_max": 20,
                "meter_type": "analog",
            },
            {
                "id": "meter-error",
                "name": "Error Meter",
                "x": 0,
                "y": 0,
                "width": 4,
                "height": 4,
                "threshold_min": 10,
                "threshold_max": 20,
                "meter_type": "analog",
            },
            {
                "id": "meter-critical",
                "name": "Critical Meter",
                "x": 0,
                "y": 0,
                "width": 4,
                "height": 4,
                "threshold_min": 10,
                "threshold_max": 20,
                "meter_type": "analog",
            },
        ],
    )
    processor = VideoProcessor(config)
    readings = {
        "meter-warning": 21.0,
        "meter-error": 22.0,
        "meter-critical": 30.0,
    }
    monkeypatch.setattr(
        "backend.core.video_processor.detect_meter_value_stub",
        lambda _roi_frame, _meter_type, meter: readings[meter["id"]],
    )
    monkeypatch.setattr(processor.motion_detector, "detect", lambda frame: (False, 0.0))

    result = processor.process_frame(np.zeros((10, 10, 3), dtype=np.uint8))
    roi_results = {item["roi_id"]: item for item in result.roi_results}

    assert roi_results["meter-warning"]["severity"] == "warning"
    assert roi_results["meter-error"]["severity"] == "error"
    assert roi_results["meter-critical"]["severity"] == "critical"
