from collections import deque

import numpy as np
import pickle
from types import SimpleNamespace

from backend.core.video_processor import AIEngine, ProcessorConfig, VideoProcessor


def test_indicator_resolution_gate_requires_closeup_for_small_roi():
    frame = np.zeros((12, 16, 3), dtype=np.uint8)

    diagnostic = VideoProcessor._indicator_resolution_diagnostic(
        {
            "min_roi_width_px": 24,
            "min_roi_height_px": 18,
            "closeup_required": True,
        },
        frame,
    )

    assert "below the configured minimum" in diagnostic
from tests.test_meter_detector import build_analog_meter_image, build_digital_meter_image, build_polluted_pressure_meter_image
from backend.models.alarm import AlarmType, create_ai_alarm
from backend.models.camera import CameraMeter
from backend.services.alarm_service import AlarmService
from backend.services.camera_service import CameraService
from backend.services.database import DatabaseService


def test_indicator_alarm_triggered():
    service = CameraService(db=None, alarm_service=None)
    alarm_type = service._map_alarm_type("indicator")
    assert alarm_type == AlarmType.ABNORMAL


def test_build_roi_alarm_payload():
    camera = SimpleNamespace(
        id="cam-1",
        name="Camera 1",
        config=SimpleNamespace(scene_name="A01进线柜", cabinet_name="1号低压进线柜"),
        indicators=[],
        meters=[
            SimpleNamespace(
                id="roi-1",
                name="Main Meter",
                unit="A",
                display_precision=1,
                normal_min=20.0,
                normal_max=70.0,
                warning_min=10.0,
                warning_max=80.0,
                threshold_min=10.0,
                threshold_max=80.0,
            )
        ],
        switches=[],
    )
    roi_result = {
        "roi_id": "roi-1",
        "roi_name": "Main Meter",
        "roi_type": "meter",
        "value": 42.5,
        "threshold_min": 10,
        "threshold_max": 80,
        "severity": "warning",
        "state": "high",
        "quality_status": "normal",
    }
    payload = CameraService._build_roi_alarm_payload(camera, roi_result)

    assert payload == {
        "camera_id": "cam-1",
        "camera_name": "Camera 1",
        "scene_name": "A01进线柜",
        "cabinet_name": "1号低压进线柜",
        "roi_id": "roi-1",
        "roi_name": "Main Meter",
        "roi_type": "meter",
        "current_value": 42.5,
        "display_value": "42.5 A",
        "unit": "A",
        "state": "high",
        "state_label": "偏高",
        "normal_state": "",
        "normal_state_label": "",
        "quality_status": "normal",
        "quality_ok": True,
        "threshold_min": 10.0,
        "threshold_max": 80.0,
        "threshold": {
            "min": 10.0,
            "max": 80.0,
        },
        "severity": "warning",
    }


def test_build_water_leak_roi_alarm_payload_uses_dry_as_normal_state():
    camera = SimpleNamespace(
        id="cam-water-1",
        name="Camera Water 1",
        config=SimpleNamespace(scene_name="A02地面积水点", cabinet_name=""),
        indicators=[],
        meters=[],
        switches=[],
        rois=[
            SimpleNamespace(
                id="water-floor-1",
                type="water_leak",
                name="地面积水点",
                config={
                    "diff_threshold": 20,
                    "change_ratio_threshold": 0.12,
                },
            )
        ],
    )
    roi_result = {
        "roi_id": "water-floor-1",
        "roi_name": "地面积水点",
        "roi_type": "water_leak",
        "value": 0.25,
        "threshold_max": 0.12,
        "severity": "error",
        "state": "wet",
        "quality_status": "normal",
    }

    payload = CameraService._build_roi_alarm_payload(camera, roi_result)

    assert payload["display_value"] == "积水（25.0%）"
    assert payload["normal_state"] == "dry"
    assert payload["normal_state_label"] == "干燥"
    assert payload["state_label"] == "积水"


def test_process_frame_emits_normalized_roi_results_and_abnormal_detections_only(monkeypatch):
    config = ProcessorConfig(
        camera_id="cam-1",
        indicator_confirmation_frames=1,
        meter_confirmation_frames=1,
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
                "hsv_lower": (0, 80, 80),
                "hsv_upper": (15, 255, 255),
                "brightness_min": 0,
                "hsv_calibrated": True,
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
        switches=[
            {
                "id": "switch-1",
                "name": "Selector Switch",
                "x": 0,
                "y": 0,
                "width": 4,
                "height": 4,
                    "normal_state": "auto",
                    "state_confirmation_required": 1,
                "states": [
                    {"code": "auto", "label": "自动", "angle": 90.0},
                    {"code": "manual", "label": "手动", "angle": 270.0},
                ],
            }
        ],
    )
    processor = VideoProcessor(config)
    monkeypatch.setattr(
        "backend.core.video_processor.detect_indicator_state",
        lambda *args, **kwargs: "off",
    )
    monkeypatch.setattr(
        "backend.core.video_processor.detect_meter_value",
        lambda *args, **kwargs: 21.0,
    )
    monkeypatch.setattr(
        "backend.core.video_processor.detect_switch_state",
        lambda *args, **kwargs: {
            "state": "manual",
            "state_label": "手动",
            "confidence": 0.95,
            "angle": 270.0,
        },
    )
    monkeypatch.setattr(processor.motion_detector, "detect", lambda frame: (False, 0.0))

    frame = np.zeros((10, 10, 3), dtype=np.uint8)
    result = processor.process_frame(frame)

    assert len(result.detections) == 2
    assert {item["roi_id"] for item in result.detections} == {"meter-1", "switch-1"}
    assert all(item["is_abnormal"] is True for item in result.detections)

    assert len(result.roi_results) == 3

    indicator_result = next(item for item in result.roi_results if item["roi_id"] == "indicator-1")
    meter_result = next(item for item in result.roi_results if item["roi_id"] == "meter-1")
    switch_result = next(item for item in result.roi_results if item["roi_id"] == "switch-1")

    assert {key: indicator_result[key] for key in (
        "roi_id", "roi_name", "roi_type", "value", "threshold_min", "threshold_max",
        "is_abnormal", "severity", "state",
    )} == {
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
    assert {key: meter_result[key] for key in (
        "roi_id", "roi_name", "roi_type", "value", "threshold_min", "threshold_max",
        "is_abnormal", "severity", "state", "meter_status", "state_machine_version",
    )} == {
        "roi_id": "meter-1",
        "roi_name": "Main Meter",
        "roi_type": "meter",
        "value": 21.0,
        "threshold_min": 10.0,
        "threshold_max": 20.0,
        "is_abnormal": True,
        "severity": "warning",
        "state": "high",
        "meter_status": "warning",
        "state_machine_version": "meter-status-v1",
    }
    assert {key: switch_result[key] for key in (
        "roi_id", "roi_name", "roi_type", "value", "threshold_min", "threshold_max",
        "is_abnormal", "severity", "state", "state_label", "normal_state", "confidence",
    )} == {
        "roi_id": "switch-1",
        "roi_name": "Selector Switch",
        "roi_type": "switch",
        "value": 270.0,
        "threshold_min": None,
        "threshold_max": None,
        "is_abnormal": True,
        "severity": "warning",
        "state": "manual",
        "state_label": "手动",
        "normal_state": "auto",
        "confidence": 0.95,
    }
    assert isinstance(indicator_result["value"], float)
    assert isinstance(indicator_result["threshold_min"], float)
    assert isinstance(indicator_result["threshold_max"], float)
    assert isinstance(meter_result["value"], float)
    assert isinstance(meter_result["threshold_min"], float)
    assert isinstance(meter_result["threshold_max"], float)


def test_process_frame_reports_meter_runtime_when_pointer_unavailable(monkeypatch):
    config = ProcessorConfig(
        camera_id="cam-meter-no-pointer",
        meters=[
            {
                "id": "meter-no-pointer",
                "name": "No Pointer Meter",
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
        "backend.core.video_processor.detect_meter_value",
        lambda *args, **kwargs: None,
    )
    monkeypatch.setattr(processor.motion_detector, "detect", lambda frame: (False, 0.0))

    result = processor.process_frame(np.zeros((10, 10, 3), dtype=np.uint8))

    assert result.detections == []
    assert len(result.roi_results) == 1
    meter_result = result.roi_results[0]
    assert meter_result["roi_id"] == "meter-no-pointer"
    assert meter_result["roi_type"] == "meter"
    assert meter_result["value"] is None
    assert meter_result["is_abnormal"] is False
    assert meter_result["severity"] == "info"
    assert meter_result["state"] == "unavailable"
    assert "needle_hsv_lower/upper" in meter_result["diagnostic_message"]


def test_process_frame_supports_digital_meter_alarm_rules(monkeypatch):
    config = ProcessorConfig(
        camera_id="cam-digital-meter",
        meter_confirmation_frames=1,
        meters=[
            {
                "id": "digital-meter-1",
                "name": "Digital Current",
                "type": "meter",
                "x": 0,
                "y": 0,
                "width": 180,
                "height": 80,
                "threshold_min": 0,
                "threshold_max": 100,
                "meter_type": "digital",
                "digital_decimal_places": 1,
                "digital_polarity": "bright",
                "alarm_rules": [
                    {
                        "id": "current-high",
                        "name": "Current high",
                        "condition": "value_gt",
                        "threshold": 100,
                        "severity": "critical",
                        "message": "Digital current is high.",
                    }
                ],
            }
        ],
    )
    processor = VideoProcessor(config)
    monkeypatch.setattr(processor.motion_detector, "detect", lambda frame: (False, 0.0))

    frame = build_digital_meter_image("1234")
    result = processor.process_frame(frame)

    assert len(result.roi_results) == 1
    meter_result = result.roi_results[0]
    assert meter_result["roi_id"] == "digital-meter-1"
    assert 123.3 <= meter_result["value"] <= 123.5
    assert meter_result["state"] == "high"
    assert meter_result["is_abnormal"] is True
    assert meter_result["severity"] == "critical"
    assert meter_result["rule_id"] == "current-high"
    assert result.detections[0]["roi_id"] == "digital-meter-1"


def test_process_frame_includes_digital_meter_diagnostics() -> None:
    config = ProcessorConfig(
        camera_id="cam-digital-meter-diagnostics",
        meters=[
            {
                "id": "digital-pressure",
                "name": "Digital Pressure",
                "type": "meter",
                "x": 0,
                "y": 0,
                "width": 168,
                "height": 78,
                "threshold_min": 0,
                "threshold_max": 2,
                "meter_type": "digital",
                "digital_decimal_places": 3,
                "digital_scale": 1,
                "digital_offset": 0,
                "digital_polarity": "bright",
                "display_precision": 3,
            }
        ],
    )
    processor = VideoProcessor(config)
    frame = build_digital_meter_image("1179")
    result = processor.process_frame(frame)

    meter_result = result.roi_results[0]
    assert meter_result["roi_id"] == "digital-pressure"
    assert meter_result["value"] == 1.179
    assert meter_result["display_value"] == "1.179"
    assert meter_result["raw_text"] == "1179"
    assert meter_result["raw_value"] == 1.179
    assert meter_result["digital_decimal_places"] == 3
    assert meter_result["digital_scale"] == 1.0
    assert meter_result["digital_offset"] == 0.0
    assert meter_result["diagnostic_message"]


def test_process_frame_includes_digital_meter_ocr_diagnostics() -> None:
    config = ProcessorConfig(
        camera_id="cam-digital-meter-ocr",
        meters=[
            {
                "id": "digital-pressure-ocr",
                "name": "Digital Pressure OCR",
                "type": "meter",
                "x": 0,
                "y": 0,
                "width": 168,
                "height": 78,
                "threshold_min": 0,
                "threshold_max": 2,
                "meter_type": "digital",
                "digital_decimal_places": 3,
                "digital_polarity": "bright",
                "ocr_enabled": True,
                "ocr_backend": "opencv_digit",
                "ocr_min_confidence": 0.5,
                "display_precision": 3,
            }
        ],
    )
    processor = VideoProcessor(config)
    frame = build_digital_meter_image("1179")
    result = processor.process_frame(frame)

    meter_result = result.roi_results[0]
    assert meter_result["value"] == 1.179
    assert meter_result["recognition_source"] == "ocr"
    assert meter_result["ocr_text"] == "1179"
    assert meter_result["ocr_confidence"] >= 0.5
    assert meter_result["ocr_accepted"] is True


def test_process_frame_reports_rejected_digital_meter_ocr_candidate() -> None:
    config = ProcessorConfig(
        camera_id="cam-digital-meter-ocr-rejected",
        meters=[
            {
                "id": "digital-pressure-ocr-rejected",
                "name": "Digital Pressure OCR Rejected",
                "type": "meter",
                "x": 0,
                "y": 0,
                "width": 60,
                "height": 78,
                "threshold_min": 0,
                "threshold_max": 10,
                "meter_type": "digital",
                "digital_polarity": "bright",
                "ocr_enabled": True,
                "ocr_backend": "opencv_digit",
                "ocr_min_confidence": 0.75,
            }
        ],
    )
    processor = VideoProcessor(config)
    frame = build_digital_meter_image("8")
    result = processor.process_frame(frame)

    meter_result = result.roi_results[0]
    assert meter_result["recognition_source"] == "seven_segment"
    assert meter_result["ocr_text"] == "8"
    assert meter_result["ocr_confidence"] < 0.75
    assert meter_result["ocr_accepted"] is False
    assert meter_result["ocr_min_confidence"] == 0.75
    assert meter_result["ocr_rejected_reason"] == "below_min_confidence"


def test_process_frame_stabilizes_meter_value_spikes(monkeypatch) -> None:
    config = ProcessorConfig(
        camera_id="cam-meter-stability",
        meters=[
            {
                "id": "digital-pressure-stable",
                "name": "Digital Pressure Stable",
                "type": "meter",
                "x": 0,
                "y": 0,
                "width": 4,
                "height": 4,
                "threshold_min": 0,
                "threshold_max": 2,
                "meter_type": "digital",
            }
        ],
    )
    processor = VideoProcessor(config)
    readings = iter(
        [
            {"value": 1.1, "adjusted_value": 1.1, "raw_text": "8", "recognition_source": "seven_segment"},
            {"value": 8.0, "adjusted_value": 8.0, "raw_text": "8", "recognition_source": "seven_segment"},
            {"value": 1.1, "adjusted_value": 1.1, "raw_text": "8", "recognition_source": "seven_segment"},
        ]
    )
    monkeypatch.setattr("backend.core.video_processor.detect_meter_reading", lambda *args, **kwargs: next(readings))
    monkeypatch.setattr(processor.motion_detector, "detect", lambda frame: (False, 0.0))

    frame = np.zeros((10, 10, 3), dtype=np.uint8)
    processor.process_frame(frame)
    processor.process_frame(frame)
    result = processor.process_frame(frame)

    meter_result = result.roi_results[0]
    assert meter_result["value"] == 1.1
    assert meter_result["meter_instant_value"] == 1.1
    assert meter_result["meter_value_status"] == "stable_median"
    assert meter_result["meter_stability_window"] == 3


def test_process_frame_holds_last_good_meter_value_when_temporarily_unreadable(monkeypatch) -> None:
    config = ProcessorConfig(
        camera_id="cam-meter-hold-last-good",
        meters=[
            {
                "id": "digital-pressure-held",
                "name": "Digital Pressure Held",
                "type": "meter",
                "x": 0,
                "y": 0,
                "width": 4,
                "height": 4,
                "threshold_min": 0,
                "threshold_max": 2,
                "meter_type": "digital",
                "digital_display_crop_required": False,
            }
        ],
    )
    processor = VideoProcessor(config)
    readings = iter(
        [
            {"value": 1.1, "adjusted_value": 1.1, "raw_text": "8", "recognition_source": "seven_segment"},
            None,
        ]
    )
    monkeypatch.setattr("backend.core.video_processor.detect_meter_reading", lambda *args, **kwargs: next(readings))
    monkeypatch.setattr(processor.motion_detector, "detect", lambda frame: (False, 0.0))

    frame = np.zeros((10, 10, 3), dtype=np.uint8)
    processor.process_frame(frame)
    result = processor.process_frame(frame)

    meter_result = result.roi_results[0]
    assert meter_result["value"] is None
    assert meter_result["meter_reference_value"] == 1.1
    assert meter_result["state"] == "unavailable"
    assert meter_result["meter_value_status"] == "held_last_good"
    assert meter_result["meter_hold_frames"] == 1
    assert meter_result["is_abnormal"] is False


def test_process_frame_rejects_meter_value_spike_before_stability_window(monkeypatch) -> None:
    config = ProcessorConfig(
        camera_id="cam-meter-spike-gate",
        meters=[
            {
                "id": "digital-humidity-spike",
                "name": "Digital Humidity Spike",
                "type": "meter",
                "x": 0,
                "y": 0,
                "width": 4,
                "height": 4,
                "threshold_min": 20,
                "threshold_max": 100,
                "meter_type": "digital",
                "meter_max_delta": 5,
                "meter_hold_last_good_frames": 3,
            }
        ],
    )
    processor = VideoProcessor(config)
    readings = iter(
        [
            {"value": 32.7, "adjusted_value": 32.7, "raw_text": "32.7", "recognition_source": "ocr"},
            {"value": 1.1, "adjusted_value": 1.1, "raw_text": "1.1", "recognition_source": "ocr"},
        ]
    )
    monkeypatch.setattr("backend.core.video_processor.detect_meter_reading", lambda *args, **kwargs: next(readings))
    monkeypatch.setattr(processor.motion_detector, "detect", lambda frame: (False, 0.0))

    frame = np.zeros((10, 10, 3), dtype=np.uint8)
    processor.process_frame(frame)
    result = processor.process_frame(frame)

    meter_result = result.roi_results[0]
    assert meter_result["value"] is None
    assert meter_result["meter_reference_value"] == 32.7
    assert meter_result["meter_value_status"] == "rejected_spike"
    assert meter_result["meter_rejected_value"] == 1.1
    assert meter_result["meter_last_good_value"] == 32.7
    assert meter_result["is_abnormal"] is False


def test_process_frame_rejects_meter_mad_outlier(monkeypatch) -> None:
    config = ProcessorConfig(
        camera_id="cam-meter-mad-gate",
        meters=[
            {
                "id": "digital-pressure-mad",
                "name": "Digital Pressure MAD",
                "type": "meter",
                "x": 0,
                "y": 0,
                "width": 4,
                "height": 4,
                "threshold_min": 0,
                "threshold_max": 50,
                "meter_type": "digital",
                "meter_mad_multiplier": 3.0,
                "meter_mad_min_delta": 1.0,
            }
        ],
    )
    processor = VideoProcessor(config)
    readings = iter(
        [
            {"value": 20.0, "adjusted_value": 20.0, "raw_text": "20.0"},
            {"value": 20.1, "adjusted_value": 20.1, "raw_text": "20.1"},
            {"value": 19.9, "adjusted_value": 19.9, "raw_text": "19.9"},
            {"value": 80.0, "adjusted_value": 80.0, "raw_text": "80.0"},
        ]
    )
    monkeypatch.setattr("backend.core.video_processor.detect_meter_reading", lambda *args, **kwargs: next(readings))
    monkeypatch.setattr(processor.motion_detector, "detect", lambda frame: (False, 0.0))

    frame = np.zeros((10, 10, 3), dtype=np.uint8)
    for _ in range(3):
        processor.process_frame(frame)
    result = processor.process_frame(frame)

    meter_result = result.roi_results[0]
    assert meter_result["meter_value_status"] == "rejected_mad_outlier"
    assert meter_result["value"] is None
    assert meter_result["meter_reference_value"] == 20.0
    assert meter_result["meter_rejected_value"] == 80.0


def test_process_frame_accepts_meter_value_change_within_delta(monkeypatch) -> None:
    config = ProcessorConfig(
        camera_id="cam-meter-normal-delta",
        meters=[
            {
                "id": "digital-temp-normal",
                "name": "Digital Temp Normal",
                "type": "meter",
                "x": 0,
                "y": 0,
                "width": 4,
                "height": 4,
                "threshold_min": 0,
                "threshold_max": 60,
                "meter_type": "digital",
                "meter_max_delta": 5,
            }
        ],
    )
    processor = VideoProcessor(config)
    readings = iter(
        [
            {"value": 24.7, "adjusted_value": 24.7, "raw_text": "24.7", "recognition_source": "ocr"},
            {"value": 25.1, "adjusted_value": 25.1, "raw_text": "25.1", "recognition_source": "ocr"},
        ]
    )
    monkeypatch.setattr("backend.core.video_processor.detect_meter_reading", lambda *args, **kwargs: next(readings))
    monkeypatch.setattr(processor.motion_detector, "detect", lambda frame: (False, 0.0))

    frame = np.zeros((10, 10, 3), dtype=np.uint8)
    processor.process_frame(frame)
    result = processor.process_frame(frame)

    meter_result = result.roi_results[0]
    assert meter_result["value"] == 25.1
    assert "meter_value_status" not in meter_result


def test_process_frame_injects_digital_meter_history_context_into_ocr_config(monkeypatch) -> None:
    config = ProcessorConfig(
        camera_id="cam-digital-history-context",
        meters=[
            {
                "id": "digital-temp-history",
                "name": "Digital Temp History",
                "type": "meter",
                "x": 0,
                "y": 0,
                "width": 4,
                "height": 4,
                "meter_type": "digital",
                "ocr_enabled": True,
                "ocr_backend": "red_led_segment_field_v2",
                "meter_max_delta": 5,
            }
        ],
    )
    processor = VideoProcessor(config)
    processor._meter_value_histories["digital-temp-history"] = deque([24.7], maxlen=5)
    processor._meter_last_good["digital-temp-history"] = {
        "value": 24.7,
        "reading": {
            "value": 24.7,
            "adjusted_value": 24.7,
            "raw_text": "24.7",
            "recognition_source": "ocr",
        },
    }

    captured_configs = []

    def fake_detect_meter_reading(_roi_frame, _meter_type, meter_config):
        captured_configs.append(dict(meter_config))
        return {
            "value": 24.8,
            "adjusted_value": 24.8,
            "raw_text": "24.8",
            "recognition_source": "ocr",
        }

    monkeypatch.setattr("backend.core.video_processor.detect_meter_reading", fake_detect_meter_reading)
    monkeypatch.setattr(processor.motion_detector, "detect", lambda frame: (False, 0.0))

    frame = np.zeros((10, 10, 3), dtype=np.uint8)
    result = processor.process_frame(frame)

    assert captured_configs
    assert captured_configs[0]["_history_text"] == "24.7"
    assert captured_configs[0]["_last_good_value"] == 24.7
    meter_result = result.roi_results[0]
    assert meter_result["value"] == 24.8


def test_process_frame_translates_global_meter_center_to_roi_coordinates() -> None:
    roi_x = 40
    roi_y = 30
    roi_frame = build_analog_meter_image(45)
    frame = np.full((320, 320, 3), 255, dtype=np.uint8)
    frame[roi_y:roi_y + roi_frame.shape[0], roi_x:roi_x + roi_frame.shape[1]] = roi_frame
    config = ProcessorConfig(
        camera_id="cam-global-meter-center",
        meters=[
            {
                "id": "analog-pressure",
                "name": "Analog Pressure",
                "type": "meter",
                "x": roi_x,
                "y": roi_y,
                "width": roi_frame.shape[1],
                "height": roi_frame.shape[0],
                "meter_type": "analog",
                "scale_min": 0,
                "scale_max": 100,
                "angle_min": 0,
                "angle_max": 90,
                "center_x": roi_x + roi_frame.shape[1] / 2,
                "center_y": roi_y + roi_frame.shape[0] / 2,
                "pointer_backend": "line_pointer",
            }
        ],
    )
    processor = VideoProcessor(config)

    result = processor.process_frame(frame)

    meter_result = result.roi_results[0]
    assert meter_result["roi_id"] == "analog-pressure"
    assert 45.0 <= meter_result["value"] <= 55.0
    assert 40.0 <= meter_result["pointer_angle"] <= 50.0
    assert meter_result["pointer_backend"] == "line_pointer"
    assert meter_result["center_x"] == roi_frame.shape[1] / 2
    assert meter_result["center_y"] == roi_frame.shape[0] / 2
    assert meter_result["center_coordinate_source"] == "global"


def test_process_frame_falls_back_to_roi_center_when_global_center_is_roi_origin() -> None:
    roi_x = 40
    roi_y = 30
    roi_frame = build_analog_meter_image(45)
    frame = np.full((320, 320, 3), 255, dtype=np.uint8)
    frame[roi_y:roi_y + roi_frame.shape[0], roi_x:roi_x + roi_frame.shape[1]] = roi_frame
    config = ProcessorConfig(
        camera_id="cam-origin-meter-center",
        meters=[
            {
                "id": "analog-pressure-origin",
                "name": "Analog Pressure Origin",
                "type": "meter",
                "x": roi_x,
                "y": roi_y,
                "width": roi_frame.shape[1],
                "height": roi_frame.shape[0],
                "meter_type": "analog",
                "scale_min": 0,
                "scale_max": 100,
                "angle_min": 0,
                "angle_max": 90,
                "center_x": roi_x,
                "center_y": roi_y,
                "pointer_backend": "line_pointer",
            }
        ],
    )
    processor = VideoProcessor(config)

    result = processor.process_frame(frame)

    meter_result = result.roi_results[0]
    assert meter_result["roi_id"] == "analog-pressure-origin"
    assert 45.0 <= meter_result["value"] <= 55.0
    assert meter_result["center_x"] == roi_frame.shape[1] / 2
    assert meter_result["center_y"] == roi_frame.shape[0] / 2
    assert meter_result["center_coordinate_source"] == "auto_roi_center"


def test_process_frame_falls_back_for_530_field_roi_origin_center_configuration() -> None:
    config = ProcessorConfig(camera_id="cam-field-530-center")
    processor = VideoProcessor(config)
    roi = {
        "id": "field-530-pressure",
        "x": 732,
        "y": 367,
        "width": 680,
        "height": 574,
        "center_x": 732,
        "center_y": 367,
    }
    roi_frame = np.zeros((574, 680, 3), dtype=np.uint8)
    frame = np.zeros((1200, 1600, 3), dtype=np.uint8)

    normalized = processor._normalize_roi_center_for_crop(
        roi,
        roi_frame,
        frame,
        fallback_to_roi_center=True,
    )

    assert normalized["center_x"] == 340
    assert normalized["center_y"] == 287
    assert normalized["_center_coordinate_source"] == "auto_roi_center"


def test_process_frame_reports_radial_scan_when_broad_hsv_includes_scale_marks() -> None:
    roi_frame = build_polluted_pressure_meter_image(72)
    config = ProcessorConfig(
        camera_id="cam-polluted-pressure-meter",
        meters=[
            {
                "id": "analog-pressure-polluted",
                "name": "Analog Pressure Polluted",
                "type": "meter",
                "x": 0,
                "y": 0,
                "width": roi_frame.shape[1],
                "height": roi_frame.shape[0],
                "meter_type": "analog",
                "scale_min": 0,
                "scale_max": 2.5,
                "angle_min": 0,
                "angle_max": 180,
                "center_x": 130,
                "center_y": 140,
                "pointer_backend": "line_pointer",
                "needle_hsv_lower": [0, 0, 0],
                "needle_hsv_upper": [179, 180, 180],
                "display_precision": 2,
            }
        ],
    )
    processor = VideoProcessor(config)

    result = processor.process_frame(roi_frame)

    meter_result = result.roi_results[0]
    assert meter_result["roi_id"] == "analog-pressure-polluted"
    assert 0.9 <= meter_result["value"] <= 1.1
    assert meter_result["pointer_detection_method"] == "radial_scan"
    assert meter_result["needle_hsv_range_too_broad"] is True
    assert "radial scan fallback" in meter_result["diagnostic_message"]


def test_alarm_rules_enrich_indicator_meter_and_switch_roi_results(monkeypatch):
    config = ProcessorConfig(
        camera_id="cam-alarm-rules",
        indicator_confirmation_frames=1,
        meter_confirmation_frames=1,
        indicators=[
            {
                "id": "indicator-rule",
                "name": "Fault Light",
                "x": 0,
                "y": 0,
                "width": 4,
                "height": 4,
                "threshold_min": 0,
                "threshold_max": 1,
                "hsv_lower": (0, 80, 80),
                "hsv_upper": (15, 255, 255),
                "brightness_min": 0,
                "hsv_calibrated": True,
                "alarm_rules": [
                    {
                        "id": "fault-on",
                        "name": "Fault light on",
                        "condition": "state_is",
                        "state": "on",
                        "severity": "critical",
                        "message": "Fault indicator is on.",
                    }
                ],
            }
        ],
        meters=[
            {
                "id": "meter-rule",
                "name": "Pressure",
                "x": 0,
                "y": 0,
                "width": 4,
                "height": 4,
                "threshold_min": 0,
                "threshold_max": 100,
                "meter_type": "analog",
                "alarm_rules": [
                    {
                        "id": "pressure-high",
                        "name": "Pressure high",
                        "condition": "value_gt",
                        "threshold": 80,
                        "severity": "error",
                        "message": "Pressure is above limit.",
                    }
                ],
            }
        ],
        switches=[
            {
                "id": "switch-rule",
                "name": "Selector",
                "x": 0,
                "y": 0,
                "width": 4,
                "height": 4,
                    "normal_state": "auto",
                    "state_confirmation_required": 1,
                "states": [
                    {"code": "auto", "label": "Auto", "angle": 90.0},
                    {"code": "stop", "label": "Stop", "angle": 180.0},
                ],
                "alarm_rules": [
                    {
                        "id": "selector-stop",
                        "name": "Selector stopped",
                        "condition": "state_is",
                        "state": "stop",
                        "severity": "critical",
                        "message": "Selector is in stop.",
                    }
                ],
            }
        ],
    )
    processor = VideoProcessor(config)
    monkeypatch.setattr(
        "backend.core.video_processor.detect_indicator_state",
        lambda *args, **kwargs: "on",
    )
    monkeypatch.setattr(
        "backend.core.video_processor.detect_meter_value",
        lambda *args, **kwargs: 85.0,
    )
    monkeypatch.setattr(
        "backend.core.video_processor.detect_switch_state",
        lambda *args, **kwargs: {
            "state": "stop",
            "state_label": "Stop",
            "confidence": 0.96,
            "angle": 180.0,
        },
    )
    monkeypatch.setattr(processor.motion_detector, "detect", lambda frame: (False, 0.0))

    result = processor.process_frame(np.zeros((10, 10, 3), dtype=np.uint8))
    roi_results = {item["roi_id"]: item for item in result.roi_results}

    assert roi_results["indicator-rule"]["is_abnormal"] is True
    assert roi_results["indicator-rule"]["severity"] == "critical"
    assert roi_results["indicator-rule"]["rule_id"] == "fault-on"
    assert roi_results["indicator-rule"]["rule_name"] == "Fault light on"
    assert roi_results["indicator-rule"]["rule_message"] == "Fault indicator is on."

    assert roi_results["meter-rule"]["state"] == "normal"
    assert roi_results["meter-rule"]["is_abnormal"] is True
    assert roi_results["meter-rule"]["severity"] == "error"
    assert roi_results["meter-rule"]["rule_condition"] == "value_gt"
    assert roi_results["meter-rule"]["rule_message"] == "Pressure is above limit."

    assert roi_results["switch-rule"]["is_abnormal"] is True
    assert roi_results["switch-rule"]["severity"] == "critical"
    assert roi_results["switch-rule"]["rule_id"] == "selector-stop"
    assert roi_results["switch-rule"]["rule_message"] == "Selector is in stop."
    assert {item["roi_id"] for item in result.detections} == {
        "indicator-rule",
        "meter-rule",
        "switch-rule",
    }


def test_no_alarm_rules_preserves_threshold_and_normal_state_fallback(monkeypatch):
    config = ProcessorConfig(
        camera_id="cam-no-alarm-rules",
        meters=[
            {
                "id": "meter-fallback",
                "name": "Fallback Meter",
                "x": 0,
                "y": 0,
                "width": 4,
                "height": 4,
                "threshold_min": 10,
                "threshold_max": 20,
                "meter_type": "analog",
            }
        ],
        switches=[
            {
                "id": "switch-fallback",
                "name": "Fallback Switch",
                "x": 0,
                "y": 0,
                "width": 4,
                "height": 4,
                "normal_state": "auto",
                "alarm_severity": "error",
            }
        ],
    )
    processor = VideoProcessor(config)
    monkeypatch.setattr(
        "backend.core.video_processor.detect_meter_value",
        lambda *args, **kwargs: 21.0,
    )
    monkeypatch.setattr(
        "backend.core.video_processor.detect_switch_state",
        lambda *args, **kwargs: {
            "state": "manual",
            "state_label": "Manual",
            "confidence": 0.95,
            "angle": 270.0,
        },
    )
    monkeypatch.setattr(processor.motion_detector, "detect", lambda frame: (False, 0.0))

    result = processor.process_frame(np.zeros((10, 10, 3), dtype=np.uint8))
    roi_results = {item["roi_id"]: item for item in result.roi_results}

    assert roi_results["meter-fallback"]["is_abnormal"] is True
    assert roi_results["meter-fallback"]["state"] == "high"
    assert "rule_id" not in roi_results["meter-fallback"]
    assert roi_results["switch-fallback"]["is_abnormal"] is True
    assert roi_results["switch-fallback"]["severity"] == "error"
    assert "rule_id" not in roi_results["switch-fallback"]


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
        "switches": [
            {
                "id": "switch-1",
                "name": "Selector Switch",
                "x": 9,
                "y": 10,
                "width": 11,
                "height": 12,
                "switch_type": "selector",
                "detect_mode": "angle",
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
    assert processor.config.switches == config["switches"]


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
        "switches": [
            {
                "id": "switch-1",
                "name": "Selector Switch",
                "x": 9,
                "y": 10,
                "width": 11,
                "height": 12,
                "switch_type": "selector",
                "detect_mode": "angle",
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
    assert processor.config.switches == config["switches"]


def test_add_camera_uses_dedicated_fire_smoke_model_for_fire_smoke_only_tasks(monkeypatch):
    engine = AIEngine()
    calls = []
    config = {
        "model_path": "./assets/models/general.pt",
        "fire_smoke_model_path": "./assets/models/fire-smoke.pt",
        "detect_types": ["fire", "smoke"],
    }

    def fake_load_model(self, model_path="yolov8n.pt", use_gpu=True):
        calls.append(("general", model_path, use_gpu))
        return False

    def fake_load_fire_smoke_model(self, model_path, use_gpu=True):
        calls.append(("fire_smoke", model_path, use_gpu))
        return True

    monkeypatch.setattr(VideoProcessor, "load_model", fake_load_model)
    monkeypatch.setattr(VideoProcessor, "load_fire_smoke_model", fake_load_fire_smoke_model, raising=False)
    monkeypatch.setattr(VideoProcessor, "probe_stream", lambda self, attempts=2, delay=0.2: True)
    monkeypatch.setattr(VideoProcessor, "start", lambda self: None)

    assert engine.add_camera("cam-fire-smoke", "rtsp://example", config) is True
    assert calls == [("fire_smoke", "./assets/models/fire-smoke.pt", True)]


def test_process_frame_combines_general_and_fire_smoke_detections(monkeypatch):
    import backend.core.video_processor as video_processor_module

    class FakeBox:
        def __init__(self, cls_id, confidence):
            self.cls = np.array([cls_id])
            self.conf = np.array([confidence])
            self.xyxy = np.array([[0, 0, 10, 10]])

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

    processor = VideoProcessor(
        ProcessorConfig(
            camera_id="cam-dual-model",
            detect_types=["fire", "intrusion"],
            analyze_interval=0.0,
            fire_confirmation_frames=1,
            intrusion_confirmation_frames=1,
        )
    )
    processor.motion_detector.detect = lambda frame: (False, 0.0)
    processor.model = FakeYOLO({0: "person"}, [FakeBox(0, 0.91)])
    processor.fire_smoke_model = FakeYOLO({0: "fire"}, [FakeBox(0, 0.96)])

    result = processor.process_frame(np.zeros((12, 12, 3), dtype=np.uint8))
    labels = [item["label"] for item in result.detections]

    assert labels == ["intrusion", "fire"]


def test_process_frame_caches_latest_roi_results(monkeypatch):
    config = ProcessorConfig(
        camera_id="cam-cache",
        meter_confirmation_frames=1,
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
        "backend.core.video_processor.detect_meter_value",
        lambda *args, **kwargs: 21.0,
    )
    monkeypatch.setattr(processor.motion_detector, "detect", lambda frame: (False, 0.0))

    processor.process_frame(np.zeros((10, 10, 3), dtype=np.uint8))

    cached = processor.get_latest_roi_results()
    assert len(cached) == 1
    assert cached[0]["roi_id"] == "meter-cache"
    assert cached[0]["value"] == 21.0
    assert cached[0]["is_abnormal"] is True
    assert cached[0]["confirmed"] is True
    assert cached[0]["operational_status"] == "warning"
    assert isinstance(cached[0]["value"], float)
    assert isinstance(cached[0]["threshold_min"], float)
    assert isinstance(cached[0]["threshold_max"], float)


def test_process_frame_emits_roi_update_callback_with_normalized_results(monkeypatch):
    roi_updates = []
    config = ProcessorConfig(
        camera_id="cam-roi-update",
        meter_confirmation_frames=1,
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
        "backend.core.video_processor.detect_meter_value",
        lambda *args, **kwargs: 21.0,
    )
    monkeypatch.setattr(processor.motion_detector, "detect", lambda frame: (False, 0.0))

    processor.process_frame(np.zeros((10, 10, 3), dtype=np.uint8))

    assert len(roi_updates) == 1
    assert roi_updates[0][0] == "cam-roi-update"
    assert roi_updates[0][1][0]["roi_id"] == "meter-update"
    assert roi_updates[0][1][0]["confirmed"] is True
    assert roi_updates[0][1][0]["operational_status"] == "warning"


def test_switch_roi_uses_confirmation_flow_in_critical_mode(monkeypatch):
    roi_updates = []
    config = ProcessorConfig(
        camera_id="cam-switch-confirm",
        critical_mode=True,
        indicator_confirmation_frames=2,
        switches=[
            {
                "id": "switch-confirm",
                "name": "Selector Switch",
                "x": 0,
                "y": 0,
                "width": 4,
                "height": 4,
                "normal_state": "auto",
                "states": [
                    {"code": "auto", "label": "自动", "angle": 90.0},
                    {"code": "manual", "label": "手动", "angle": 270.0},
                ],
            }
        ],
    )
    processor = VideoProcessor(
        config,
        roi_update_callback=lambda camera_id, results: roi_updates.append((camera_id, results)),
    )
    monkeypatch.setattr(
        "backend.core.video_processor.detect_switch_state",
        lambda *args, **kwargs: {
            "state": "manual",
            "state_label": "手动",
            "confidence": 0.96,
            "angle": 270.0,
        },
    )
    monkeypatch.setattr(processor.motion_detector, "detect", lambda frame: (False, 0.0))

    first = processor.process_frame(np.zeros((10, 10, 3), dtype=np.uint8))
    second = processor.process_frame(np.zeros((10, 10, 3), dtype=np.uint8))

    assert first.detections == []
    assert len(second.detections) == 1
    assert second.detections[0]["roi_id"] == "switch-confirm"
    assert second.detections[0]["label"] == "switch"
    assert roi_updates[-1][1][0]["confirmed"] is True
    assert roi_updates[-1][1][0]["confirmation_count"] == 2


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
                "hsv_lower": (0, 80, 80),
                "hsv_upper": (15, 255, 255),
                "brightness_min": 0,
                "hsv_calibrated": True,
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
        "backend.core.video_processor.detect_meter_value",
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
        "camera_name": "Camera 7",
        "scene_name": "A07进线柜",
        "cabinet_name": "7号低压进线柜",
        "roi_id": "roi-7",
        "roi_name": "Line Meter",
        "roi_type": "meter",
        "current_value": 88.4,
        "display_value": "88.4 A",
        "unit": "A",
        "state": "high",
        "state_label": "偏高",
        "normal_state": "",
        "normal_state_label": "",
        "quality_status": "normal",
        "quality_ok": True,
        "threshold_min": 10.0,
        "threshold_max": 80.0,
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
    assert alarm.description == "7号低压进线柜 Line Meter 当前值 88.4 A，超出阈值范围 [10.0, 80.0]"


def test_create_ai_alarm_describes_switch_state_with_expected_normal_state():
    alarm = create_ai_alarm(
        "cam-9",
        "Camera 9",
        AlarmType.ABNORMAL,
        [{"label": "switch", "roi_id": "switch-1"}],
        roi_payload={
            "camera_id": "cam-9",
            "camera_name": "Camera 9",
            "scene_name": "A09切换柜",
            "cabinet_name": "切换柜",
            "roi_id": "switch-1",
            "roi_name": "转换开关",
            "roi_type": "switch",
            "current_value": 270.0,
            "display_value": "手动",
            "unit": "",
            "state": "manual",
            "state_label": "手动",
            "normal_state": "auto",
            "normal_state_label": "自动",
            "quality_status": "normal",
            "quality_ok": True,
            "threshold_min": None,
            "threshold_max": None,
            "threshold": {"min": None, "max": None},
            "severity": "warning",
        },
    )

    assert "转换开关" in alarm.description
    assert "手动" in alarm.description
    assert "自动" in alarm.description


def test_create_ai_alarm_describes_water_leak_against_dry_normal_state():
    alarm = create_ai_alarm(
        "cam-water-1",
        "Camera Water 1",
        AlarmType.WATER_LEAK,
        [{"label": "water_leak", "roi_id": "water-floor-1"}],
        roi_payload={
            "camera_id": "cam-water-1",
            "camera_name": "Camera Water 1",
            "scene_name": "A02地面积水点",
            "cabinet_name": "",
            "roi_id": "water-floor-1",
            "roi_name": "地面积水点",
            "roi_type": "water_leak",
            "current_value": 0.25,
            "display_value": "积水（25.0%）",
            "unit": "",
            "state": "wet",
            "state_label": "积水",
            "normal_state": "dry",
            "normal_state_label": "干燥",
            "quality_status": "normal",
            "quality_ok": True,
            "threshold_min": None,
            "threshold_max": 0.12,
            "threshold": {"min": None, "max": 0.12},
            "severity": "error",
        },
    )

    assert "地面积水点" in alarm.description
    assert "积水（25.0%）" in alarm.description
    assert "干燥" in alarm.description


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
    camera.config.scene_name = "A01进线柜"
    camera.config.cabinet_name = "1号低压进线柜"
    camera.meters = [
        CameraMeter(
            id="meter-1",
            name="Line Meter",
            x=0,
            y=0,
            width=10,
            height=10,
            meter_type="analog",
            unit="A",
            display_precision=1,
            threshold_min=10.0,
            threshold_max=80.0,
        )
    ]
    service.update_camera(camera)

    created = []

    def capture_alarm(alarm, cooldown=60, *, dedupe_open=False):
        created.append((alarm, cooldown, dedupe_open))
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
                "state": "high",
                "quality_status": "normal",
                "quality_ok": True,
            }
        ],
    )

    assert len(created) == 1
    alarm, cooldown, dedupe_open = created[0]
    assert cooldown == 60
    assert dedupe_open is True
    assert alarm.data["roi"] == {
        "camera_id": camera.id,
        "camera_name": "Camera A",
        "scene_name": "A01进线柜",
        "cabinet_name": "1号低压进线柜",
        "roi_id": "meter-1",
        "roi_name": "Line Meter",
        "roi_type": "meter",
        "current_value": 88.4,
        "display_value": "88.4 A",
        "unit": "A",
        "state": "high",
        "state_label": "偏高",
        "normal_state": "",
        "normal_state_label": "",
        "quality_status": "normal",
        "quality_ok": True,
        "threshold_min": 10.0,
        "threshold_max": 80.0,
        "threshold": {
            "min": 10.0,
            "max": 80.0,
        },
        "severity": "error",
    }
    assert alarm.trigger_value == 88.4
    assert alarm.threshold_value == 80.0
    assert alarm.description == "1号低压进线柜 Line Meter 当前值 88.4 A，超出阈值范围 [10.0, 80.0]"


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


def test_meter_closeup_requirement_returns_unavailable_without_alarm(monkeypatch):
    config = ProcessorConfig(
        camera_id="cam-closeup-required",
        meters=[
            {
                "id": "meter-closeup",
                "name": "Low Resolution Meter",
                "x": 0,
                "y": 0,
                "width": 4,
                "height": 4,
                "meter_type": "analog",
                "closeup_required": True,
            }
        ],
    )
    processor = VideoProcessor(config)
    monkeypatch.setattr(processor.motion_detector, "detect", lambda frame: (False, 0.0))

    result = processor.process_frame(np.zeros((10, 10, 3), dtype=np.uint8))
    meter_result = result.roi_results[0]
    assert meter_result["state"] == "unavailable"
    assert meter_result["meter_status"] == "unavailable"
    assert meter_result["is_abnormal"] is False
    assert "dedicated_closeup_camera_id" in meter_result["diagnostic_message"]
    assert result.detections == []
