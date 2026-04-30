import tempfile

import cv2
import numpy as np

from backend.core.video_processor import ProcessorConfig, VideoProcessor


def test_intrusion_requires_multiple_hits_in_critical_mode(monkeypatch):
    config = ProcessorConfig(
        camera_id="cam-intrusion",
        critical_mode=True,
        intrusion_confirmation_frames=2,
        analyze_interval=0.0,
        detect_types=["intrusion"],
    )
    processor = VideoProcessor(config)
    processor.model = object()

    monkeypatch.setattr("backend.core.video_processor.ONNX_AVAILABLE", True)
    monkeypatch.setattr(
        processor,
        "_detect_with_onnx",
        lambda frame: [{"label": "intrusion", "confidence": 0.9}],
    )
    monkeypatch.setattr(processor.motion_detector, "detect", lambda frame: (False, 0.0))

    first = processor.process_frame(np.zeros((10, 10, 3), dtype=np.uint8))
    second = processor.process_frame(np.zeros((10, 10, 3), dtype=np.uint8))

    assert first.detections == []
    assert second.detections[0]["label"] == "intrusion"
    assert second.detections[0]["confirmed"] is True


def test_fire_requires_multiple_hits_in_critical_mode(monkeypatch):
    import backend.core.video_processor as video_processor_module

    class FakeBox:
        def __init__(self, cls_id, confidence, bbox):
            self.cls = np.array([cls_id])
            self.conf = np.array([confidence])
            self.xyxy = np.array([bbox])

    class FakeResult:
        def __init__(self, boxes):
            self.boxes = boxes

    class FakeYOLO:
        def __init__(self, names, boxes):
            self.names = names
            self._boxes = boxes

        def __call__(self, frame, verbose=False):
            return [FakeResult(self._boxes)]

    monkeypatch.setattr(video_processor_module, "YOLO_AVAILABLE", True)
    monkeypatch.setattr(video_processor_module, "YOLO", FakeYOLO)

    config = ProcessorConfig(
        camera_id="cam-fire",
        critical_mode=True,
        fire_confirmation_frames=2,
        analyze_interval=0.0,
        detect_types=["fire"],
    )
    processor = VideoProcessor(config)
    processor.motion_detector.detect = lambda frame: (False, 0.0)
    processor.fire_smoke_model = FakeYOLO({0: "fire"}, [FakeBox(0, 0.95, [0, 0, 8, 8])])

    first = processor.process_frame(np.zeros((10, 10, 3), dtype=np.uint8))
    second = processor.process_frame(np.zeros((10, 10, 3), dtype=np.uint8))

    assert first.detections == []
    assert second.detections[0]["label"] == "fire"
    assert second.detections[0]["confirmed"] is True


def test_smoke_detection_respects_min_area_ratio(monkeypatch):
    import backend.core.video_processor as video_processor_module

    class FakeBox:
        def __init__(self, cls_id, confidence, bbox):
            self.cls = np.array([cls_id])
            self.conf = np.array([confidence])
            self.xyxy = np.array([bbox])

    class FakeResult:
        def __init__(self, boxes):
            self.boxes = boxes

    class FakeYOLO:
        def __init__(self, names, boxes):
            self.names = names
            self._boxes = boxes

        def __call__(self, frame, verbose=False):
            return [FakeResult(self._boxes)]

    monkeypatch.setattr(video_processor_module, "YOLO_AVAILABLE", True)
    monkeypatch.setattr(video_processor_module, "YOLO", FakeYOLO)

    config = ProcessorConfig(
        camera_id="cam-smoke-area",
        analyze_interval=0.0,
        detect_types=["smoke"],
        smoke_min_area_ratio=0.2,
    )
    processor = VideoProcessor(config)
    processor.motion_detector.detect = lambda frame: (False, 0.0)
    processor.fire_smoke_model = FakeYOLO({0: "smoke"}, [FakeBox(0, 0.93, [0, 0, 3, 3])])

    result = processor.process_frame(np.zeros((10, 10, 3), dtype=np.uint8))

    assert result.detections == []


def test_water_leak_uses_roi_path_and_confirmation_without_general_detector(monkeypatch):
    config = ProcessorConfig(
        camera_id="cam-water-roi",
        critical_mode=True,
        water_confirmation_frames=2,
        analyze_interval=0.0,
        detect_types=["water_leak"],
        water_leak_rois=[
            {
                "id": "water-roi-1",
                "name": "Floor Drain",
                "x": 0,
                "y": 0,
                "width": 10,
                "height": 10,
                "enabled": True,
                "diff_threshold": 15,
                "change_ratio_threshold": 0.2,
                "alarm_severity": "warning",
            }
        ],
    )
    processor = VideoProcessor(config)
    processor.model = object()
    monkeypatch.setattr(processor.motion_detector, "detect", lambda frame: (False, 0.0))

    def fail_general_detector(_frame):
        raise AssertionError("general detector should not run for water leak ROI cameras")

    monkeypatch.setattr(processor, "_detect_with_onnx", fail_general_detector)

    dry_frame = np.zeros((10, 10, 3), dtype=np.uint8)
    wet_frame = np.full((10, 10, 3), 255, dtype=np.uint8)

    first = processor.process_frame(dry_frame)
    second = processor.process_frame(wet_frame)
    third = processor.process_frame(wet_frame)

    assert first.detections == []
    assert second.detections == []
    assert third.detections[0]["label"] == "water_leak"
    assert third.detections[0]["confirmed"] is True

    roi_result = next(item for item in third.roi_results if item["roi_id"] == "water-roi-1")
    assert roi_result["state"] == "wet"
    assert roi_result["confirmed"] is True


def test_water_leak_roi_is_skipped_when_detect_type_not_enabled(monkeypatch):
    config = ProcessorConfig(
        camera_id="cam-water-disabled",
        analyze_interval=0.0,
        detect_types=["intrusion"],
        water_leak_rois=[
            {
                "id": "water-roi-1",
                "name": "Floor Drain",
                "x": 0,
                "y": 0,
                "width": 10,
                "height": 10,
                "enabled": True,
            }
        ],
    )
    processor = VideoProcessor(config)
    processor.model = object()
    monkeypatch.setattr(processor.motion_detector, "detect", lambda frame: (False, 0.0))
    monkeypatch.setattr(processor, "_detect_with_onnx", lambda frame: [])

    result = processor.process_frame(np.zeros((10, 10, 3), dtype=np.uint8))

    assert result.roi_results == []
    assert result.detections == []


def test_water_leak_uses_persisted_baseline_on_first_frame(monkeypatch):
    with tempfile.TemporaryDirectory() as temp_dir:
        baseline_path = f"{temp_dir}/water-baseline.png"
        assert cv2.imwrite(baseline_path, np.zeros((10, 10), dtype=np.uint8))

        config = ProcessorConfig(
            camera_id="cam-water-persisted",
            analyze_interval=0.0,
            detect_types=["water_leak"],
            water_leak_rois=[
                {
                    "id": "water-roi-1",
                    "name": "Floor Drain",
                    "x": 0,
                    "y": 0,
                    "width": 10,
                    "height": 10,
                    "enabled": True,
                    "diff_threshold": 15,
                    "change_ratio_threshold": 0.2,
                    "baseline_image_path": baseline_path,
                    "baseline_captured_at": "2026-04-29T10:00:00",
                }
            ],
        )
        processor = VideoProcessor(config)
        processor.model = object()
        monkeypatch.setattr(processor.motion_detector, "detect", lambda frame: (False, 0.0))
        monkeypatch.setattr(processor, "_detect_with_onnx", lambda frame: [])

        wet_frame = np.full((10, 10, 3), 255, dtype=np.uint8)
        result = processor.process_frame(wet_frame)

        assert result.detections[0]["label"] == "water_leak"
        roi_result = next(item for item in result.roi_results if item["roi_id"] == "water-roi-1")
        assert roi_result["state"] == "wet"


def test_water_leak_marks_missing_persisted_baseline(monkeypatch):
    config = ProcessorConfig(
        camera_id="cam-water-missing-baseline",
        analyze_interval=0.0,
        detect_types=["water_leak"],
        water_leak_rois=[
            {
                "id": "water-roi-1",
                "name": "Floor Drain",
                "x": 0,
                "y": 0,
                "width": 10,
                "height": 10,
                "enabled": True,
                "baseline_image_path": "Z:/missing/water-baseline.png",
            }
        ],
    )
    processor = VideoProcessor(config)
    processor.model = object()
    monkeypatch.setattr(processor.motion_detector, "detect", lambda frame: (False, 0.0))
    monkeypatch.setattr(processor, "_detect_with_onnx", lambda frame: [])

    result = processor.process_frame(np.zeros((10, 10, 3), dtype=np.uint8))

    roi_result = next(item for item in result.roi_results if item["roi_id"] == "water-roi-1")
    assert roi_result["state"] == "baseline_pending"
    assert roi_result["baseline_status"] == "missing"
    assert roi_result["baseline_message"]


def test_water_leak_marks_shape_mismatch_persisted_baseline(monkeypatch):
    with tempfile.TemporaryDirectory() as temp_dir:
        baseline_path = f"{temp_dir}/water-baseline.png"
        assert cv2.imwrite(baseline_path, np.zeros((8, 8), dtype=np.uint8))

        config = ProcessorConfig(
            camera_id="cam-water-shape-mismatch",
            analyze_interval=0.0,
            detect_types=["water_leak"],
            water_leak_rois=[
                {
                    "id": "water-roi-1",
                    "name": "Floor Drain",
                    "x": 0,
                    "y": 0,
                    "width": 10,
                    "height": 10,
                    "enabled": True,
                    "baseline_image_path": baseline_path,
                }
            ],
        )
        processor = VideoProcessor(config)
        processor.model = object()
        monkeypatch.setattr(processor.motion_detector, "detect", lambda frame: (False, 0.0))
        monkeypatch.setattr(processor, "_detect_with_onnx", lambda frame: [])

        result = processor.process_frame(np.zeros((10, 10, 3), dtype=np.uint8))

        roi_result = next(item for item in result.roi_results if item["roi_id"] == "water-roi-1")
        assert roi_result["state"] == "baseline_pending"
        assert roi_result["baseline_status"] == "shape_mismatch"
        assert roi_result["baseline_message"]
