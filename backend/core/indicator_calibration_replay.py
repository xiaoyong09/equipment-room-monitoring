"""Replay labelled ROI crops through the actual processor without alert callbacks."""

import cv2
import numpy as np

from .video_processor import ProcessorConfig, VideoProcessor


def _recognize(frame, indicator, processor_options, previous):
    # Saved samples are ROI crops, not full-camera frames. Keep all recognition
    # and quality settings, and replace only their crop coordinates.
    roi = {**indicator, "x": 0, "y": 0, "width": frame.shape[1], "height": frame.shape[0], "enabled": True}
    config = {key: value for key, value in processor_options.items() if key in ProcessorConfig.__dataclass_fields__}
    config.update(indicators=[roi], meters=[], switches=[], water_leak_rois=[], detect_types=[])
    processor = VideoProcessor(ProcessorConfig(**config))
    processor._indicator_hysteresis_states[str(roi["id"])] = previous
    result = processor._evaluate_indicator_meter(frame)
    return result[0] if result else {"state": "unavailable", "quality_ok": False}


def replay_indicator_calibration(samples, indicator, proposal, *, processor_options=None):
    processor_options = processor_options or {}
    candidate = {**indicator, **proposal}
    rows = []
    variants = {"exposure_90": 0.9, "exposure_110": 1.1}
    robustness = []
    for sample in samples:
        frame, expected = sample["image"], sample["expected_state"]
        row = {"observation_id": sample.get("observation_id", ""), "expected_state": expected,
               "capture_quality_ok": sample.get("capture_quality_ok", True) is True,
               "before": {}, "after": {}}
        for label, config in (("before", indicator), ("after", candidate)):
            for previous in ("on", "off"):
                result = _recognize(frame, config, processor_options, previous)
                row[label][previous] = {"state": result.get("state"), "quality_ok": result.get("quality_ok") is True,
                                        "passed": result.get("state") == expected and result.get("quality_ok") is True,
                                        "diagnostic_message": result.get("diagnostic_message", "")}
        row["before_passed"] = row["capture_quality_ok"] and all(result["passed"] for result in row["before"].values())
        row["after_passed"] = row["capture_quality_ok"] and all(result["passed"] for result in row["after"].values())
        rows.append(row)
        images = {name: np.clip(frame.astype(np.float32) * factor, 0, 255).astype(np.uint8)
                  for name, factor in variants.items()}
        ok, encoded = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 75])
        if ok:
            decoded = cv2.imdecode(encoded, cv2.IMREAD_COLOR)
            if decoded is not None:
                images["jpeg_75"] = decoded
        for name, image in images.items():
            states = [_recognize(image, candidate, processor_options, previous) for previous in ("on", "off")]
            robustness.append({"observation_id": sample.get("observation_id", ""), "variant": name,
                               "expected_state": expected,
                               "passed": row["capture_quality_ok"] and all(result.get("state") == expected and result.get("quality_ok") is True for result in states),
                               "states": [result.get("state") for result in states]})
    before = sum(row["before_passed"] for row in rows)
    after = sum(row["after_passed"] for row in rows)
    source_passed = {row["expected_state"] for row in rows} == {"on", "off"} and after == len(rows) and after >= before
    robustness_passed = bool(robustness) and all(item["passed"] for item in robustness)
    return {
        "schema_version": "indicator-source-replay.v1", "sample_total": len(rows),
        "field_accepted": False, "independent_validation": False,
        "before_passed": before, "after_passed": after, "source_replay_passed": source_passed,
        "robustness_passed": robustness_passed, "robustness_total": len(robustness),
        "robustness_failures": sum(not item["passed"] for item in robustness),
        "rows": rows, "robustness": robustness,
        "warnings": [] if robustness_passed else ["模拟曝光或压缩变化下仍有不一致，请补充实际昼夜及曝光工况样本。"],
        "scope": "已用于拟合的 ROI 截图回放及合成扰动检查，不是独立盲测或现场准确率；闪烁需连续视频验证。",
    }
