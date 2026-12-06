from types import SimpleNamespace
import numpy as np
import pytest

from backend.core.onnx_detection import OnnxDetector
from backend.core.video_processor import ProcessorConfig, VideoProcessor


class Session:
    def __init__(self, rows, names="{0: 'fire', 1: 'smoke'}"):
        self.rows, self.names = rows, names

    def get_inputs(self):
        return [SimpleNamespace(name="images", shape=[1, 3, 640, 640], type="tensor(float)")]

    def get_modelmeta(self):
        return SimpleNamespace(custom_metadata_map={"names": self.names} if self.names else {})

    def run(self, _, feed):
        self.tensor = feed["images"]
        return [np.array(self.rows, dtype=np.float32).T[None]]


def test_onnx_letterbox_rgb_coordinate_restore_and_class_aware_nms(tmp_path):
    session = Session([[320, 320, 320, 160, .9, .1], [322, 320, 320, 160, .8, .1],
                       [320, 320, 320, 160, .1, .85]])
    detector = OnnxDetector(session, tmp_path / "model.onnx")
    frame = np.full((100, 200, 3), (10, 20, 30), dtype=np.uint8)
    results = detector.predict(frame)
    assert len(results) == 2  # same class duplicate removed; smoke retained
    assert results[0]["bbox"] == pytest.approx([50, 25, 150, 75])
    assert session.tensor.shape == (1, 3, 640, 640)
    assert session.tensor[0, :, 320, 320] == pytest.approx(np.array([30, 20, 10]) / 255)


def test_onnx_rejects_unknown_metadata_and_unsupported_export(tmp_path):
    with pytest.raises(ValueError, match="labels"):
        OnnxDetector(Session([], names=""), tmp_path / "unknown.onnx")
    detector = OnnxDetector(Session([[1, 2, 3, 4, .5, .2, .1]]), tmp_path / "wrong.onnx")
    with pytest.raises(ValueError, match="output"):
        detector.predict(np.zeros((32, 32, 3), dtype=np.uint8))


def test_onnx_reuses_camera_threshold_area_and_exclusion_rules(tmp_path):
    detector = OnnxDetector(Session([[320, 320, 320, 160, .9, .1]]), tmp_path / "model.onnx")
    processor = VideoProcessor(ProcessorConfig(camera_id="onnx", detect_types=["fire"], fire_min_area_ratio=.3))
    processor.model = detector
    frame = np.zeros((100, 200, 3), dtype=np.uint8)
    assert processor._detect_with_onnx(frame) == []
    processor.config.fire_min_area_ratio = .1
    assert processor._detect_with_onnx(frame)[0]["label"] == "fire"
    processor.config.fire_smoke_exclusion_masks = [{"x": .4, "y": .4, "width": .2, "height": .2}]
    assert processor._detect_with_onnx(frame) == []


def test_low_camera_threshold_reaches_yolo_predictor():
    class Model:
        names = {0: "fire"}

        def predict(self, frame, **kwargs):
            self.confidence = kwargs["conf"]
            return [SimpleNamespace(boxes=[SimpleNamespace(cls=[0], conf=[.2], xyxy=[[1, 1, 9, 9]])])]
    processor = VideoProcessor(ProcessorConfig(confidence_threshold=.15, detect_types=["fire"]))
    model = Model()
    assert processor._detect_with_yolo_model(model, np.zeros((10, 10, 3), np.uint8))[0]["confidence"] == .2
    assert model.confidence == .15


def test_failed_inference_is_unavailable_and_does_not_advance_confirmation():
    processor = VideoProcessor(ProcessorConfig(camera_id="missing", detect_types=["fire"], analyze_interval=0))
    processor._detection_confirmation_counts["fire"] = 2
    result = processor.process_frame(np.full((20, 20, 3), 100, np.uint8))
    assert result.frame_quality["operational_status"] == "unavailable"
    assert result.frame_quality["unavailable_labels"] == ["fire"]
    assert processor.get_stats()["inference_failures"] == 1
    assert processor._detection_confirmation_counts["fire"] == 2
    assert result.detections == []


def test_failed_general_engine_does_not_disable_healthy_dedicated_fire(tmp_path):
    processor = VideoProcessor(ProcessorConfig(detect_types=["fire", "intrusion"], analyze_interval=0,
                                             fire_confirmation_frames=1))
    processor.fire_smoke_model = OnnxDetector(Session([[320, 320, 300, 200, .9, .1]]), tmp_path / "model.onnx")
    result = processor.process_frame(np.full((100, 200, 3), 100, np.uint8))
    assert result.frame_quality["unavailable_labels"] == ["intrusion"]
    assert result.detections[0]["label"] == "fire"
    assert result.detections[0]["confirmed"] is True


def test_unsupported_model_label_is_warning_not_inference_failure(monkeypatch):
    processor = VideoProcessor(ProcessorConfig(camera_id="unsupported", detect_types=["intrusion"], analyze_interval=0))
    processor.model = SimpleNamespace(names={0: "cat"})
    monkeypatch.setattr(processor, "_detect_with_onnx", lambda _frame: [])

    result = processor.process_frame(np.full((20, 20, 3), 100, np.uint8))
    stats = processor.get_stats()

    assert result.frame_quality["inference_errors"] == []
    assert result.frame_quality["inference_warnings"] == ["unsupported_labels:intrusion"]
    assert result.frame_quality["unavailable_labels"] == ["intrusion"]
    assert stats["inference_failures"] == 0
    assert stats["last_inference_warnings"] == ["unsupported_labels:intrusion"]
