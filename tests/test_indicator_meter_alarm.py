import numpy as np
import pickle

from backend.core.video_processor import AIEngine, ProcessorConfig, VideoProcessor
from backend.models.alarm import AlarmType, create_ai_alarm
from backend.services.alarm_service import AlarmService
from backend.services.camera_service import CameraService
from backend.services.database import DatabaseService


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
        "current_value": 42.5,
        "threshold": {
            "min": 10,
            "max": 80,
        },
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


def test_process_frame_emits_roi_update_callback_with_normalized_results(monkeypatch):
    roi_updates = []
    config = ProcessorConfig(
        camera_id="cam-roi-update",
        meters=[
            {
                "id": "meter-update",
                "name": "Update Meter",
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
    processor = VideoProcessor(
        config,
        roi_update_callback=lambda camera_id, results: roi_updates.append((camera_id, results)),
    )
    monkeypatch.setattr(
        "backend.core.video_processor.detect_meter_value_stub",
        lambda *args, **kwargs: 21.0,
    )
    monkeypatch.setattr(processor.motion_detector, "detect", lambda frame: (False, 0.0))

    processor.process_frame(np.zeros((10, 10, 3), dtype=np.uint8))

    assert roi_updates == [
        (
            "cam-roi-update",
            [
                {
                    "roi_id": "meter-update",
                    "roi_name": "Update Meter",
                    "roi_type": "meter",
                    "value": 21.0,
                    "threshold_min": 10.0,
                    "threshold_max": 20.0,
                    "is_abnormal": True,
                    "severity": "warning",
                    "state": "high",
                }
            ],
        )
    ]


def test_roi_results_include_confirmation_and_quality_metadata(monkeypatch):
    config = ProcessorConfig(
        camera_id="cam-diag",
        critical_mode=True,
        indicator_confirmation_frames=3,
        enable_roi_diagnostics=True,
        indicators=[
            {
                "id": "indicator-diag",
                "name": "Status Light",
                "type": "indicator",
                "x": 0,
                "y": 0,
                "width": 4,
                "height": 4,
                "threshold_min": 1,
                "threshold_max": 1,
                "hsv_lower": (0, 0, 0),
                "hsv_upper": (179, 255, 255),
                "brightness_min": 0,
            }
        ],
    )
    processor = VideoProcessor(config)
    monkeypatch.setattr(
        "backend.core.video_processor.detect_indicator_state",
        lambda *args, **kwargs: "off",
    )
    monkeypatch.setattr(processor.motion_detector, "detect", lambda frame: (False, 0.0))

    result = processor.process_frame(np.full((10, 10, 3), 40, dtype=np.uint8))
    roi_result = result.roi_results[0]

    assert roi_result["quality_ok"] is True
    assert roi_result["quality_status"] == "normal"
    assert roi_result["confirmed"] is False
    assert roi_result["confirmation_count"] == 1
    assert roi_result["required_confirmation_count"] == 3
    assert roi_result["diagnostic_message"] == ""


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


def test_create_ai_alarm_includes_stable_roi_payload():
    detections = [
        {
            "label": "meter",
            "confidence": 0.91,
            "roi_id": "roi-7",
        }
    ]
    roi_payload = {
        "camera_id": "cam-7",
        "roi_id": "roi-7",
        "roi_name": "Line Meter",
        "roi_type": "meter",
        "current_value": 88.4,
        "threshold": {
            "min": 10.0,
            "max": 80.0,
        },
        "severity": "error",
    }

    alarm = create_ai_alarm(
        "cam-7",
        "Camera 7",
        AlarmType.ABNORMAL,
        detections,
        roi_payload=roi_payload,
    )

    assert alarm.data["detections"] == detections
    assert alarm.data["roi"] == roi_payload
    assert alarm.trigger_value == 88.4
    assert alarm.description == "ROI Line Meter current value 88.4 is outside threshold range [10.0, 80.0] (severity: error)"


def test_load_model_retries_when_torch_weights_only_compat_breaks(tmp_path, monkeypatch):
    import backend.core.video_processor as video_processor_module

    model_path = tmp_path / "model.pt"
    model_path.write_bytes(b"placeholder")
    load_calls = []

    class FakeTorch:
        def load(self, path, **kwargs):
            load_calls.append(kwargs)
            if kwargs.get("weights_only") is False:
                return {"loaded": True}
            raise pickle.UnpicklingError("Weights only load failed. Please retry with weights_only disabled.")

    def fake_yolo(path):
        video_processor_module.torch.load(path)
        return {"model_path": str(path)}

    monkeypatch.setattr(video_processor_module, "YOLO_AVAILABLE", True)
    monkeypatch.setattr(video_processor_module, "YOLO", fake_yolo)
    monkeypatch.setattr(video_processor_module, "torch", FakeTorch(), raising=False)

    processor = VideoProcessor(ProcessorConfig(camera_id="cam-weights"))

    assert processor.load_model(str(model_path)) is True
    assert processor.model == {"model_path": str(model_path)}
    assert load_calls == [{}, {"weights_only": False}]


def test_probe_stream_sets_open_and_read_timeouts(monkeypatch):
    import backend.core.video_processor as video_processor_module

    set_calls = []

    class FakeCapture:
        def open(self, url):
            self.url = url
            return True

        def set(self, prop, value):
            set_calls.append((prop, value))
            return True

        def isOpened(self):
            return True

        def read(self):
            return True, np.zeros((2, 2, 3), dtype=np.uint8)

        def release(self):
            return None

    monkeypatch.setattr(video_processor_module.cv2, "VideoCapture", lambda *args, **kwargs: FakeCapture())

    processor = VideoProcessor(ProcessorConfig(camera_id="cam-probe", stream_url="rtsp://example"))

    assert processor.probe_stream() is True
    assert (video_processor_module.cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 1500) in set_calls
    assert (video_processor_module.cv2.CAP_PROP_READ_TIMEOUT_MSEC, 1500) in set_calls


def test_probe_stream_returns_false_when_capture_hangs(monkeypatch):
    import backend.core.video_processor as video_processor_module

    class HangingCapture:
        def open(self, url):
            import time
            time.sleep(0.2)
            return True

        def set(self, prop, value):
            return True

        def isOpened(self):
            return True

        def read(self):
            return True, np.zeros((2, 2, 3), dtype=np.uint8)

        def release(self):
            return None

    monkeypatch.setattr(video_processor_module.cv2, "VideoCapture", lambda *args, **kwargs: HangingCapture())

    processor = VideoProcessor(ProcessorConfig(camera_id="cam-probe-timeout", stream_url="rtsp://example"))

    import time
    started_at = time.perf_counter()
    result = processor.probe_stream(timeout_seconds=0.05)
    elapsed = time.perf_counter() - started_at

    assert result is False
    assert elapsed < 0.18


def test_capture_snapshot_uses_latest_processed_frame_when_capture_read_fails(monkeypatch):
    processor = VideoProcessor(ProcessorConfig(camera_id="cam-snapshot"))
    frame = np.zeros((32, 32, 3), dtype=np.uint8)
    frame[8:24, 8:24] = (0, 0, 255)
    monkeypatch.setattr(processor.motion_detector, "detect", lambda image: (False, 0.0))

    processor.process_frame(frame)
    snapshot = processor.capture_snapshot()

    assert isinstance(snapshot, str)
    assert len(snapshot) > 0


def test_capture_loop_rewinds_local_file_stream_at_end_of_file(monkeypatch, tmp_path):
    import backend.core.video_processor as video_processor_module

    video_path = tmp_path / "demo.mp4"
    video_path.write_bytes(b"placeholder")
    frame = np.zeros((16, 16, 3), dtype=np.uint8)
    set_calls = []

    class FakeCapture:
        def __init__(self):
            self.read_calls = 0
            self.opened = True

        def isOpened(self):
            return self.opened

        def read(self):
            self.read_calls += 1
            if self.read_calls == 1:
                return False, None
            return True, frame

        def set(self, prop, value):
            set_calls.append((prop, value))
            return True

        def release(self):
            return None

    processor = VideoProcessor(ProcessorConfig(camera_id="cam-loop", stream_url=str(video_path)))
    processor.running = True
    processor._capture = FakeCapture()

    monkeypatch.setattr(video_processor_module.time, "sleep", lambda *_args, **_kwargs: None)

    def fake_process_frame(image):
      processor.running = False
      processor._latest_frame = image
      return None

    monkeypatch.setattr(processor, "process_frame", fake_process_frame)

    processor._capture_loop()

    assert (video_processor_module.cv2.CAP_PROP_POS_FRAMES, 0) in set_calls


def test_is_local_file_stream_accepts_common_video_extensions() -> None:
    processor = VideoProcessor(ProcessorConfig(camera_id="cam-local", stream_url="C:/demo/video.mp4"))
    assert processor._is_local_file_stream() is True


def test_alert_callback_enriches_roi_alarm_payload(tmp_path, monkeypatch):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    alarm_service = AlarmService(db)
    service = CameraService(db, alarm_service)
    camera = service.create_camera(name="Camera A", ip="192.0.2.10")

    created = []

    def capture_alarm(alarm, cooldown=60):
        created.append((alarm, cooldown))
        return True

    monkeypatch.setattr(alarm_service, "create_alarm", capture_alarm)

    service._alert_callback(
        camera.id,
        [
            {
                "label": "meter",
                "roi_id": "meter-1",
                "roi_name": "Line Meter",
                "roi_type": "meter",
                "value": 88.4,
                "threshold_min": 10.0,
                "threshold_max": 80.0,
                "severity": "error",
            }
        ],
    )

    assert len(created) == 1
    alarm, cooldown = created[0]
    assert cooldown == 60
    assert alarm.data["roi"] == {
        "camera_id": camera.id,
        "roi_id": "meter-1",
        "roi_name": "Line Meter",
        "roi_type": "meter",
        "current_value": 88.4,
        "threshold": {
            "min": 10.0,
            "max": 80.0,
        },
        "severity": "error",
    }
    assert alarm.trigger_value == 88.4
    assert alarm.threshold_value == 80.0


def test_alarm_cooldown_is_scoped_by_roi_id(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    alarm_service = AlarmService(db)

    roi_alarm_a = create_ai_alarm(
        "cam-1",
        "Camera A",
        AlarmType.ABNORMAL,
        [{"label": "meter", "roi_id": "roi-a"}],
        roi_payload={
            "camera_id": "cam-1",
            "roi_id": "roi-a",
            "roi_name": "ROI A",
            "roi_type": "meter",
            "current_value": 91.0,
            "threshold": {"min": 10.0, "max": 80.0},
            "severity": "error",
        },
    )
    roi_alarm_b = create_ai_alarm(
        "cam-1",
        "Camera A",
        AlarmType.ABNORMAL,
        [{"label": "meter", "roi_id": "roi-b"}],
        roi_payload={
            "camera_id": "cam-1",
            "roi_id": "roi-b",
            "roi_name": "ROI B",
            "roi_type": "meter",
            "current_value": 92.0,
            "threshold": {"min": 10.0, "max": 80.0},
            "severity": "error",
        },
    )

    assert alarm_service.create_alarm(roi_alarm_a, cooldown=60) is True
    assert alarm_service.create_alarm(roi_alarm_b, cooldown=60) is True
    assert alarm_service.create_alarm(roi_alarm_a, cooldown=60) is False


def test_create_ai_alarm_generates_distinct_ids_for_different_roi_ids(monkeypatch):
    import backend.models.alarm as alarm_module

    class FixedDatetime:
        @staticmethod
        def now():
            from datetime import datetime
            return datetime(2026, 4, 8, 8, 30, 0, 123000)

    monkeypatch.setattr(alarm_module, "datetime", FixedDatetime)

    alarm_a = create_ai_alarm(
        "cam-1",
        "Camera A",
        AlarmType.ABNORMAL,
        [{"label": "meter", "roi_id": "roi-a"}],
        roi_payload={
            "camera_id": "cam-1",
            "roi_id": "roi-a",
            "roi_name": "ROI A",
            "roi_type": "meter",
            "current_value": 91.0,
            "threshold": {"min": 10.0, "max": 80.0},
            "severity": "error",
        },
    )
    alarm_b = create_ai_alarm(
        "cam-1",
        "Camera A",
        AlarmType.ABNORMAL,
        [{"label": "meter", "roi_id": "roi-b"}],
        roi_payload={
            "camera_id": "cam-1",
            "roi_id": "roi-b",
            "roi_name": "ROI B",
            "roi_type": "meter",
            "current_value": 92.0,
            "threshold": {"min": 10.0, "max": 80.0},
            "severity": "error",
        },
    )

    assert alarm_a.id != alarm_b.id
    assert "roi-a" in alarm_a.id
    assert "roi-b" in alarm_b.id
