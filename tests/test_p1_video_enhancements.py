import cv2
import numpy as np

from backend.core.video_processor import ProcessorConfig, VideoProcessor


def test_fire_smoke_tracking_preserves_temporal_history_for_same_object():
    processor = VideoProcessor(ProcessorConfig(camera_id="tracking-camera"))
    first = [{"bbox": [10, 10, 30, 30], "area_ratio": 0.01}]
    second = [{"bbox": [12, 12, 34, 34], "area_ratio": 0.014}]

    first_evidence = processor._update_fire_smoke_temporal_evidence("fire", first)
    second_evidence = processor._update_fire_smoke_temporal_evidence("fire", second)

    assert first[0]["track_id"] == second[0]["track_id"]
    assert second[0]["track_length"] == 2
    assert second_evidence["track_iou"] > 0
    assert first_evidence["track_id"] == "fire-1"


def test_water_leak_dual_baseline_records_wet_reference_similarity(tmp_path, monkeypatch):
    dry_path = tmp_path / "dry.png"
    wet_path = tmp_path / "wet.png"
    cv2.imwrite(str(dry_path), np.zeros((8, 8), dtype=np.uint8))
    cv2.imwrite(str(wet_path), np.full((8, 8), 220, dtype=np.uint8))
    processor = VideoProcessor(
        ProcessorConfig(
            camera_id="water-camera",
            water_leak_rois=[
                {
                    "id": "water-1",
                    "name": "Water floor",
                    "x": 0,
                    "y": 0,
                    "width": 8,
                    "height": 8,
                    "baseline_image_path": str(dry_path),
                    "wet_baseline_image_path": str(wet_path),
                    "diff_threshold": 10,
                    "change_ratio_threshold": 0.2,
                }
            ],
        )
    )
    wet_frame = np.full((8, 8, 3), 220, dtype=np.uint8)
    monkeypatch.setattr(processor, "_crop_roi", lambda frame, roi: wet_frame)
    monkeypatch.setattr(processor, "_build_roi_quality_metadata", lambda frame, roi: None)

    result = processor._evaluate_water_leak_rois(wet_frame)[0]

    assert result["dual_baseline_ready"] is True
    assert result["wet_baseline_change_ratio"] == 0.0
    assert result["dual_baseline_classification"] == "matches_wet_reference"
    assert result["is_abnormal"] is True
