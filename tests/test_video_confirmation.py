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
        water_required_duration_seconds=0,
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


def test_water_leak_motion_suppression_prevents_alarm_and_baseline_learning(monkeypatch):
    config = ProcessorConfig(
        camera_id="cam-water-motion-suppression",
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
                "motion_suppression_threshold": 0.05,
            }
        ],
    )
    processor = VideoProcessor(config)
    processor.model = object()
    monkeypatch.setattr(processor, "_detect_with_onnx", lambda frame: [])

    dry_frame = np.zeros((10, 10, 3), dtype=np.uint8)
    wet_frame = np.full((10, 10, 3), 255, dtype=np.uint8)
    monkeypatch.setattr(processor.motion_detector, "detect", lambda frame: (False, 0.0))
    processor.process_frame(dry_frame)
    baseline = processor._water_reference_frames["water-roi-1"].copy()

    monkeypatch.setattr(processor.motion_detector, "detect", lambda frame: (True, 0.2))
    suppressed = processor.process_frame(wet_frame)
    roi_result = next(item for item in suppressed.roi_results if item["roi_id"] == "water-roi-1")

    assert suppressed.detections == []
    assert roi_result["state"] == "suppressed"
    assert roi_result["is_abnormal"] is False
    assert roi_result["motion_suppression_threshold"] == 0.05
    assert np.array_equal(processor._water_reference_frames["water-roi-1"], baseline)


def test_water_leak_requires_confirmation_even_outside_critical_mode(monkeypatch):
    config = ProcessorConfig(
        camera_id="cam-water-default-confirmation",
        water_confirmation_frames=2,
        water_required_duration_seconds=0,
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
            }
        ],
    )
    processor = VideoProcessor(config)
    processor.model = object()
    monkeypatch.setattr(processor.motion_detector, "detect", lambda frame: (False, 0.0))
    monkeypatch.setattr(processor, "_detect_with_onnx", lambda frame: [])

    dry_frame = np.zeros((10, 10, 3), dtype=np.uint8)
    wet_frame = np.full((10, 10, 3), 255, dtype=np.uint8)

    first = processor.process_frame(dry_frame)
    second = processor.process_frame(wet_frame)
    third = processor.process_frame(wet_frame)

    assert first.detections == []
    assert second.detections == []
    second_roi_result = next(item for item in second.roi_results if item["roi_id"] == "water-roi-1")
    assert second_roi_result["state"] == "wet"
    assert second_roi_result["confirmed"] is False
    assert second_roi_result["confirmation_count"] == 1

    assert third.detections[0]["label"] == "water_leak"
    assert third.detections[0]["confirmed"] is True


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
            water_required_duration_seconds=0,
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

        assert result.detections == []
        roi_result = next(item for item in result.roi_results if item["roi_id"] == "water-roi-1")
        assert roi_result["state"] == "wet"
        assert roi_result["confirmed"] is False
        assert roi_result["confirmation_count"] == 1
        assert roi_result["required_confirmation_count"] == 2

        confirmed = processor.process_frame(wet_frame)

        assert confirmed.detections[0]["label"] == "water_leak"
        assert confirmed.detections[0]["confirmed"] is True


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


def test_fire_uses_three_of_five_window_outside_critical_mode():
    processor = VideoProcessor(
        ProcessorConfig(
            camera_id="cam-fire-window",
            critical_mode=False,
            fire_confirmation_frames=3,
            fire_confirmation_window=5,
        )
    )
    fire = {"label": "fire", "confidence": 0.95, "bbox": [0, 0, 10, 10], "area_ratio": 0.1}

    assert processor._filter_confirmed_ai_detections([fire]) == []
    assert processor._filter_confirmed_ai_detections([fire]) == []
    assert processor._filter_confirmed_ai_detections([]) == []
    confirmed = processor._filter_confirmed_ai_detections([fire])

    assert confirmed[0]["confirmed"] is True
    assert confirmed[0]["confirmation_count"] == 3
    assert confirmed[0]["confirmation_window"] == 5


def test_smoke_confirmation_requires_temporal_shape_change():
    processor = VideoProcessor(
        ProcessorConfig(
            camera_id="cam-smoke-shape",
            smoke_confirmation_frames=3,
            smoke_confirmation_window=5,
            smoke_temporal_change_ratio=0.05,
        )
    )
    static_smoke = {"label": "smoke", "confidence": 0.95, "bbox": [0, 0, 10, 10], "area_ratio": 0.1}

    for _ in range(3):
        assert processor._filter_confirmed_ai_detections([static_smoke]) == []

    changed_smoke = {"label": "smoke", "confidence": 0.95, "bbox": [0, 0, 12, 12], "area_ratio": 0.144}
    confirmed = processor._filter_confirmed_ai_detections([changed_smoke])

    assert confirmed[0]["confirmed"] is True
    assert confirmed[0]["shape_changing"] is True
    assert confirmed[0]["area_change_ratio"] > 0.05


def test_fire_and_smoke_use_category_specific_recovery_counts():
    processor = VideoProcessor(ProcessorConfig(camera_id="cam-recovery"))
    fire = {"label": "fire", "bbox": [0, 0, 10, 10], "area_ratio": 0.1}
    smoke = {"label": "smoke", "bbox": [0, 0, 10, 10], "area_ratio": 0.1}
    for _ in range(3):
        processor._filter_confirmed_ai_detections([fire, smoke])

    for _ in range(3):
        processor._filter_confirmed_ai_detections([])

    assert "fire" not in processor._detection_confirmation_histories
    assert "smoke" in processor._detection_confirmation_histories

    processor._filter_confirmed_ai_detections([])
    processor._filter_confirmed_ai_detections([])
    assert "smoke" not in processor._detection_confirmation_histories


def test_water_requires_default_five_second_duration(monkeypatch):
    processor = VideoProcessor(
        ProcessorConfig(
            camera_id="cam-water-duration",
            water_confirmation_frames=1,
            water_required_duration_seconds=5.0,
        )
    )
    moments = iter([100.0, 104.9, 105.1])
    monkeypatch.setattr("backend.core.video_processor.time.monotonic", lambda: next(moments))

    def wet_result():
        return {
            "roi_id": "water-1",
            "roi_type": "water_leak",
            "state": "wet",
            "severity": "warning",
            "is_abnormal": True,
        }

    first = processor._attach_roi_runtime_metadata(wet_result(), None)
    second = processor._attach_roi_runtime_metadata(wet_result(), None)
    third = processor._attach_roi_runtime_metadata(wet_result(), None)

    assert first["confirmed"] is False
    assert second["confirmed"] is False
    assert third["confirmed"] is True
    assert third["required_duration_seconds"] == 5.0


def test_bad_roi_quality_maps_to_quality_bad_without_alarm():
    processor = VideoProcessor(ProcessorConfig(camera_id="cam-quality-status"))
    result = processor._attach_roi_runtime_metadata(
        {
            "roi_id": "indicator-1",
            "roi_type": "indicator",
            "state": "on",
            "severity": "critical",
            "is_abnormal": True,
        },
        {
            "quality_ok": False,
            "quality_status": "too_bright",
            "quality_score": 0.1,
            "diagnostic_message": "overexposed",
        },
    )

    assert result["state"] == "unavailable"
    assert result["operational_status"] == "quality_bad"
    assert result["is_abnormal"] is False
    assert result["confirmed"] is False


def test_frame_quality_inspection_is_exposed_in_result_and_stats(monkeypatch):
    processor = VideoProcessor(
        ProcessorConfig(camera_id="cam-frame-quality", analyze_interval=0.0, detect_types=[])
    )
    monkeypatch.setattr(processor.motion_detector, "detect", lambda frame: (False, 0.0))

    result = processor.process_frame(np.full((20, 20, 3), 255, dtype=np.uint8))

    assert result.frame_quality["quality_ok"] is False
    assert result.frame_quality["quality_status"] == "too_bright"
    assert result.frame_quality["operational_status"] == "quality_bad"
    assert processor.get_stats()["last_frame_quality"]["inspected_at"]
