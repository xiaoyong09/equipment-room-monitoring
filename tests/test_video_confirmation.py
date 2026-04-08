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
