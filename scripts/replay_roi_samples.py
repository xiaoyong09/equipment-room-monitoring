from __future__ import annotations

import argparse
from datetime import UTC, datetime
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

import cv2
import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.core.indicator_detector import detect_indicator_state
from backend.core.meter_detector import detect_meter_reading, detect_meter_value
from backend.core.switch_detector import detect_switch_state


DEFAULT_MANIFEST_PATH = PROJECT_ROOT / "samples" / "field-roi" / "manifest.json"
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "logs" / "roi-sample-replay"
RECOMMENDED_CHALLENGE_TAGS = {
    "indicator": [
        "fixed_camera",
        "nominal",
        "state_transition",
        "lighting_stable",
        "glare",
        "occlusion",
        "low_light",
        "view_angle",
    ],
    "meter": [
        "fixed_camera",
        "analog_pointer",
        "low_reading",
        "normal_reading",
        "high_reading",
        "digital_display",
        "glare",
        "blue_pointer",
        "low_light",
        "view_angle",
        "cabinet_type_power_distribution",
    ],
    "switch": [
        "fixed_camera",
        "selector_angle",
        "nominal",
        "normal_state_deviation",
        "glare",
        "occlusion",
        "label_nearby",
        "view_angle",
        "cabinet_type_pump_control",
    ],
    "water_leak": [
        "fixed_camera",
        "baseline_reference",
        "dry_floor",
        "wet_floor",
        "glare",
        "shadow_change",
        "low_light",
        "view_angle",
    ],
}


def load_manifest(path: str | Path = DEFAULT_MANIFEST_PATH) -> Dict[str, Any]:
    manifest_path = Path(path).resolve()
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    if int(payload.get("schema_version", 0)) != 1:
        raise ValueError("field ROI sample manifest schema_version must be 1.")
    if not isinstance(payload.get("samples"), list):
        raise ValueError("field ROI sample manifest must contain a samples list.")
    payload["_manifest_path"] = str(manifest_path)
    return payload


def _resolve_sample_path(manifest_path: Path, raw_path: str) -> Path:
    candidate = Path(str(raw_path or "").strip())
    if candidate.is_absolute():
        return candidate
    return (manifest_path.parent / candidate).resolve()


def _read_image(path: Path) -> np.ndarray:
    frame = cv2.imdecode(np.frombuffer(path.read_bytes(), dtype=np.uint8), cv2.IMREAD_COLOR)
    if frame is None or frame.size == 0:
        raise ValueError(f"Sample image cannot be read: {path}")
    return frame


def _crop(frame: np.ndarray, roi: Dict[str, Any]) -> np.ndarray:
    x = int(max(0, roi.get("x", 0)))
    y = int(max(0, roi.get("y", 0)))
    width = int(max(0, roi.get("width", frame.shape[1])))
    height = int(max(0, roi.get("height", frame.shape[0])))
    x2 = min(frame.shape[1], x + width)
    y2 = min(frame.shape[0], y + height)
    if x2 <= x or y2 <= y:
        raise ValueError(f"Invalid ROI bounds: {roi}")
    return frame[y:y2, x:x2]


def _state_from_meter_value(value: float | None, roi: Dict[str, Any]) -> str:
    if value is None:
        return "unavailable"
    threshold_min = roi.get("threshold_min")
    threshold_max = roi.get("threshold_max")
    if threshold_min is not None and value < float(threshold_min):
        return "low"
    if threshold_max is not None and value > float(threshold_max):
        return "high"
    return "normal"


def _full_scale_span(roi: Dict[str, Any]) -> float:
    scale_min = float(roi.get("scale_min", 0.0))
    scale_max = float(roi.get("scale_max", 100.0))
    return max(abs(scale_max - scale_min), 1e-6)


def _failure_reason(expected: Dict[str, Any], actual: Dict[str, Any], roi: Dict[str, Any]) -> str:
    expected_state = str(expected.get("state", "")).strip()
    actual_state = str(actual.get("state", "")).strip()
    if expected_state and actual_state != expected_state:
        return f"state_mismatch expected={expected_state} actual={actual_state}"

    if expected.get("value") is not None:
        actual_value = actual.get("value")
        if actual_value is None:
            return "value_unavailable"
        tolerance = float(expected.get("tolerance", 0.0))
        error = abs(float(actual_value) - float(expected["value"]))
        if error > tolerance:
            return f"value_error {error:.3f} exceeds tolerance {tolerance:.3f}"

    if actual.get("state") == "unavailable":
        return "recognition_unavailable"
    return ""


def _replay_indicator(manifest_path: Path, sample: Dict[str, Any]) -> Dict[str, Any]:
    roi = dict(sample.get("roi") or {})
    frame_paths = sample.get("frames") or [sample.get("image")]
    states: List[str] = []
    for raw_path in frame_paths:
        frame = _read_image(_resolve_sample_path(manifest_path, str(raw_path)))
        roi_frame = _crop(frame, roi)
        states.append(
            detect_indicator_state(
                roi_frame,
                hsv_range=(tuple(roi.get("hsv_lower", (0, 0, 0))), tuple(roi.get("hsv_upper", (179, 255, 255)))),
                brightness_min=float(roi.get("brightness_min", 0.0)),
                ratio_threshold=float(roi.get("ratio_threshold", 0.01)),
            )
        )

    if "on" in states and "off" in states:
        state = "blink"
    elif states and all(item == "on" for item in states):
        state = "on"
    else:
        state = "off"
    return {
        "state": state,
        "value": 1.0 if state == "on" else 0.0,
        "frame_states": states,
    }


def _replay_meter(manifest_path: Path, sample: Dict[str, Any]) -> Dict[str, Any]:
    roi = dict(sample.get("roi") or {})
    frame = _read_image(_resolve_sample_path(manifest_path, str(sample.get("image"))))
    meter_type = str(roi.get("meter_type", "analog"))
    use_full_frame_for_digital = (
        meter_type == "digital"
        and int(roi.get("x", 0) or 0) == 0
        and int(roi.get("y", 0) or 0) == 0
        and (
            isinstance(roi.get("sub_displays"), list)
            or any(
                key in roi
                for key in (
                    "digital_display_crop_x",
                    "digital_display_crop_y",
                    "digital_display_crop_width",
                    "digital_display_crop_height",
                )
            )
        )
    )
    meter_frame = frame if use_full_frame_for_digital else _crop(frame, roi)
    reading = detect_meter_reading(meter_frame, meter_type, roi)
    value = None if reading is None else reading.get("value")
    if value is None:
        value = detect_meter_value(meter_frame, meter_type, roi)
    state = _state_from_meter_value(value, roi)
    actual = {
        "state": state,
        "value": None if value is None else round(float(value), 3),
    }
    if isinstance(reading, dict):
        raw_text = reading.get("raw_text")
        if raw_text is not None:
            actual["raw_text"] = str(raw_text)
        if reading.get("recognition_source") is not None:
            actual["recognition_source"] = str(reading.get("recognition_source") or "")
        ocr_candidate = reading.get("ocr_candidate")
        if isinstance(ocr_candidate, dict):
            actual["ocr_backend"] = str(ocr_candidate.get("backend", "") or "")
            actual["ocr_confidence"] = float(ocr_candidate.get("confidence", 0.0) or 0.0)
        elif reading.get("ocr_backend") is not None:
            actual["ocr_backend"] = str(reading.get("ocr_backend") or "")
        if reading.get("pointer_backend") is not None:
            actual["pointer_backend"] = str(reading.get("pointer_backend") or "")
        if reading.get("pointer_angle") is not None:
            actual["pointer_angle"] = round(float(reading.get("pointer_angle")), 3)
        if reading.get("pointer_confidence") is not None:
            actual["pointer_confidence"] = round(float(reading.get("pointer_confidence")), 3)
    return actual


def _replay_switch(manifest_path: Path, sample: Dict[str, Any]) -> Dict[str, Any]:
    roi = dict(sample.get("roi") or {})
    frame = _read_image(_resolve_sample_path(manifest_path, str(sample.get("image"))))
    detection = detect_switch_state(_crop(frame, roi), roi)
    if detection is None:
        return {
            "state": "unavailable",
            "value": None,
            "confidence": 0.0,
        }
    return {
        "state": str(detection.get("state", "")),
        "state_label": str(detection.get("state_label", "")),
        "value": round(float(detection.get("angle", 0.0)), 3),
        "confidence": float(detection.get("confidence", 0.0)),
    }


def _replay_water_leak(manifest_path: Path, sample: Dict[str, Any]) -> Dict[str, Any]:
    roi = dict(sample.get("roi") or {})
    frame = _read_image(_resolve_sample_path(manifest_path, str(sample.get("image"))))
    baseline = _read_image(_resolve_sample_path(manifest_path, str(sample.get("baseline_image"))))
    current_gray = cv2.cvtColor(_crop(frame, roi), cv2.COLOR_BGR2GRAY)
    baseline_gray = cv2.cvtColor(_crop(baseline, roi), cv2.COLOR_BGR2GRAY)
    current_blur = cv2.GaussianBlur(current_gray, (5, 5), 0)
    baseline_blur = cv2.GaussianBlur(baseline_gray, (5, 5), 0)
    diff = cv2.absdiff(baseline_blur, current_blur)
    pixel_diff_threshold = int(roi.get("diff_threshold", 20) or 20)
    change_ratio = float(np.mean(diff >= max(1, pixel_diff_threshold)))
    threshold = float(roi.get("change_ratio_threshold", 0.12) or 0.12)
    state = "wet" if change_ratio >= threshold else "dry"
    return {
        "state": state,
        "value": round(change_ratio, 6),
        "threshold_max": threshold,
    }


def replay_sample(manifest_path: Path, sample: Dict[str, Any]) -> Dict[str, Any]:
    roi_type = str(sample.get("roi_type", "")).strip()
    expected = dict(sample.get("expected") or {})
    roi = dict(sample.get("roi") or {})
    image_candidates = []
    if sample.get("image"):
        image_candidates.append(_resolve_sample_path(manifest_path, str(sample.get("image"))))
    if sample.get("baseline_image"):
        image_candidates.append(_resolve_sample_path(manifest_path, str(sample.get("baseline_image"))))
    if sample.get("frames"):
        image_candidates.extend(
            _resolve_sample_path(manifest_path, str(raw_path))
            for raw_path in list(sample.get("frames") or [])
        )
    missing_assets = [str(path) for path in image_candidates if not path.exists()]
    if missing_assets and bool(sample.get("optional_asset")):
        return {
            "sample_id": sample.get("id"),
            "roi_type": roi_type,
            "expected": expected,
            "actual": {
                "state": "skipped",
                "value": None,
            },
            "passed": True,
            "skipped": True,
            "failure_reason": "",
            "skip_reason": "optional_asset_missing",
            "missing_assets": missing_assets,
        }

    try:
        if roi_type == "indicator":
            actual = _replay_indicator(manifest_path, sample)
        elif roi_type == "meter":
            actual = _replay_meter(manifest_path, sample)
        elif roi_type == "switch":
            actual = _replay_switch(manifest_path, sample)
        elif roi_type == "water_leak":
            actual = _replay_water_leak(manifest_path, sample)
        else:
            raise ValueError(f"Unsupported ROI sample type: {roi_type}")
    except Exception as exc:
        return {
            "sample_id": sample.get("id"),
            "roi_type": roi_type,
            "expected": expected,
            "actual": {
                "state": "unavailable",
                "value": None,
                "error": str(exc),
            },
            "passed": False,
            "failure_reason": f"sample_error {exc}",
        }

    failure_reason = _failure_reason(expected, actual, roi)
    return {
        "sample_id": sample.get("id"),
        "roi_type": roi_type,
        "expected": expected,
        "actual": actual,
        "passed": failure_reason == "",
        "skipped": False,
        "failure_reason": failure_reason,
    }


def build_meter_error_report(results: List[Dict[str, Any]]) -> Dict[str, Any]:
    items: List[Dict[str, Any]] = []
    for result in results:
        if result.get("roi_type") != "meter":
            continue
        expected = dict(result.get("expected") or {})
        actual = dict(result.get("actual") or {})
        expected_value = expected.get("value")
        actual_value = actual.get("value")
        scale_span = float(expected.get("scale_span", 100.0))
        absolute_error = None
        full_scale_error_percent = None
        if expected_value is not None and actual_value is not None:
            absolute_error = round(abs(float(actual_value) - float(expected_value)), 3)
            full_scale_error_percent = round((absolute_error / max(scale_span, 1e-6)) * 100.0, 3)
        items.append(
            {
                "sample_id": result.get("sample_id"),
                "expected_value": expected_value,
                "actual_value": actual_value,
                "absolute_error": absolute_error,
                "full_scale_error_percent": full_scale_error_percent,
                "failure_reason": result.get("failure_reason") or "",
            }
        )

    numeric_errors = [item["absolute_error"] for item in items if item["absolute_error"] is not None]
    numeric_full_scale = [
        item["full_scale_error_percent"] for item in items if item["full_scale_error_percent"] is not None
    ]
    return {
        "count": len(items),
        "max_absolute_error": max(numeric_errors) if numeric_errors else None,
        "mean_absolute_error": round(sum(numeric_errors) / len(numeric_errors), 3) if numeric_errors else None,
        "max_full_scale_error_percent": max(numeric_full_scale) if numeric_full_scale else None,
        "items": items,
    }


def build_state_accuracy_report(results: List[Dict[str, Any]]) -> Dict[str, Any]:
    report: Dict[str, Any] = {}
    for roi_type in ("indicator", "switch", "water_leak"):
        items = [result for result in results if result.get("roi_type") == roi_type]
        confusion_matrix: Dict[str, Dict[str, int]] = {}
        passed = 0
        for item in items:
            expected_state = str((item.get("expected") or {}).get("state") or "").strip()
            actual_state = str((item.get("actual") or {}).get("state") or "").strip()
            if expected_state:
                expected_bucket = confusion_matrix.setdefault(expected_state, {})
                expected_bucket[actual_state] = expected_bucket.get(actual_state, 0) + 1
            if item.get("passed"):
                passed += 1

        count = len(items)
        report[roi_type] = {
            "count": count,
            "passed": passed,
            "failed": count - passed,
            "state_classification_accuracy": round(passed / count, 4) if count else None,
            "confusion_matrix": confusion_matrix,
        }
    return report


def _rate(numerator: int, denominator: int) -> float | None:
    if denominator <= 0:
        return None
    return round(numerator / denominator, 4)


def build_replay_metrics(results: List[Dict[str, Any]]) -> Dict[str, Any]:
    skipped = [result for result in results if result.get("skipped")]
    evaluated = [result for result in results if not result.get("skipped")]
    failed = [result for result in evaluated if not result.get("passed")]
    passed = [result for result in evaluated if result.get("passed")]
    roi_types = sorted({str(result.get("roi_type", "")).strip() for result in results if result.get("roi_type")})
    by_roi_type: Dict[str, Dict[str, Any]] = {}
    for roi_type in roi_types:
        typed_results = [result for result in results if result.get("roi_type") == roi_type]
        typed_skipped = [result for result in typed_results if result.get("skipped")]
        typed_evaluated = [result for result in typed_results if not result.get("skipped")]
        typed_failed = [result for result in typed_evaluated if not result.get("passed")]
        typed_passed = [result for result in typed_evaluated if result.get("passed")]
        by_roi_type[roi_type] = {
            "total": len(typed_results),
            "evaluated": len(typed_evaluated),
            "passed": len(typed_passed),
            "failed": len(typed_failed),
            "skipped": len(typed_skipped),
            "pass_rate": _rate(len(typed_passed), len(typed_evaluated)),
        }

    failure_reasons: Dict[str, int] = {}
    skip_reasons: Dict[str, int] = {}
    for result in results:
        failure_reason = str(result.get("failure_reason") or "").strip()
        if failure_reason:
            bucket = failure_reason.split()[0]
            failure_reasons[bucket] = failure_reasons.get(bucket, 0) + 1
        skip_reason = str(result.get("skip_reason") or "").strip()
        if skip_reason:
            skip_reasons[skip_reason] = skip_reasons.get(skip_reason, 0) + 1

    return {
        "total": len(results),
        "evaluated": len(evaluated),
        "passed": len(passed),
        "failed": len(failed),
        "skipped": len(skipped),
        "pass_rate": _rate(len(passed), len(evaluated)),
        "by_roi_type": by_roi_type,
        "failure_reasons": dict(sorted(failure_reasons.items())),
        "skip_reasons": dict(sorted(skip_reasons.items())),
    }


def evaluate_quality_gate(
    metrics: Dict[str, Any],
    min_pass_rate: float | None = None,
    min_pass_rate_by_type: Dict[str, float] | None = None,
) -> Dict[str, Any]:
    thresholds = {
        "min_pass_rate": min_pass_rate,
        "min_pass_rate_by_type": dict(sorted((min_pass_rate_by_type or {}).items())),
    }
    violations: List[Dict[str, Any]] = []

    if min_pass_rate is not None:
        actual = metrics.get("pass_rate")
        if actual is None or float(actual) < min_pass_rate:
            violations.append(
                {
                    "scope": "global",
                    "metric": "pass_rate",
                    "threshold": min_pass_rate,
                    "actual": actual,
                    "message": f"global pass_rate {actual} below {min_pass_rate}",
                }
            )

    by_roi_type = metrics.get("by_roi_type") or {}
    for roi_type, threshold in (min_pass_rate_by_type or {}).items():
        typed_metrics = by_roi_type.get(roi_type) or {}
        actual = typed_metrics.get("pass_rate")
        if actual is None or float(actual) < threshold:
            violations.append(
                {
                    "scope": "roi_type",
                    "roi_type": roi_type,
                    "metric": "pass_rate",
                    "threshold": threshold,
                    "actual": actual,
                    "message": f"{roi_type} pass_rate {actual} below {threshold}",
                }
            )

    return {
        "ok": not violations,
        "thresholds": thresholds,
        "violations": violations,
    }


def build_coverage_summary(samples: List[Dict[str, Any]]) -> Dict[str, Any]:
    summary: Dict[str, Any] = {}
    for roi_type, recommended_tags in RECOMMENDED_CHALLENGE_TAGS.items():
        typed_samples = [sample for sample in samples if str(sample.get("roi_type", "")).strip() == roi_type]
        present_tags = sorted(
            {
                str(tag).strip()
                for sample in typed_samples
                for tag in list(sample.get("challenge_tags") or [])
                if str(tag).strip()
            }
        )
        summary[roi_type] = {
            "sample_count": len(typed_samples),
            "tagged_sample_count": sum(1 for sample in typed_samples if list(sample.get("challenge_tags") or [])),
            "present_tags": present_tags,
            "missing_recommended_tags": [tag for tag in recommended_tags if tag not in present_tags],
        }
    return summary


def run_replay(
    manifest_path: str | Path = DEFAULT_MANIFEST_PATH,
    min_pass_rate: float | None = None,
    min_pass_rate_by_type: Dict[str, float] | None = None,
) -> Dict[str, Any]:
    manifest = load_manifest(manifest_path)
    manifest_file = Path(manifest["_manifest_path"])
    results = [replay_sample(manifest_file, dict(sample)) for sample in manifest["samples"]]
    failed = [result for result in results if not result["passed"]]
    skipped = [result for result in results if result.get("skipped")]
    state_accuracy_report = build_state_accuracy_report(results)
    coverage_summary = build_coverage_summary(list(manifest["samples"]))
    metrics = build_replay_metrics(results)
    gate = evaluate_quality_gate(metrics, min_pass_rate, min_pass_rate_by_type)
    report = {
        "ok": not failed and bool(gate.get("ok")),
        "checked_at": datetime.now(UTC).isoformat(),
        "manifest_path": str(manifest_file),
        "sample_set": manifest.get("sample_set", ""),
        "summary": {
            "total": len(results),
            "passed": len(results) - len(failed),
            "failed": len(failed),
            "skipped": len(skipped),
        },
        "metrics": metrics,
        "gate": gate,
        "results": results,
        "meter_error_report": build_meter_error_report(results),
        "state_accuracy_report": state_accuracy_report,
        "coverage_summary": coverage_summary,
    }
    return report


def render_markdown_report(report: Dict[str, Any]) -> str:
    meter = report.get("meter_error_report") or {}
    metrics = report.get("metrics") or {}
    gate = report.get("gate") or {}
    state_accuracy = report.get("state_accuracy_report") or {}
    coverage_summary = report.get("coverage_summary") or {}
    lines = [
        "# ROI 样本回放报告",
        "",
        f"- 状态: `{'通过' if report.get('ok') else '失败'}`",
        f"- 样本集: `{report.get('sample_set', '')}`",
        f"- 样本数: `{report.get('summary', {}).get('total', 0)}`",
        f"- 失败数: `{report.get('summary', {}).get('failed', 0)}`",
        f"- 有效样本通过率: `{metrics.get('pass_rate')}`",
        f"- 质量门: `{'通过' if gate.get('ok', True) else '失败'}`",
        "",
        "## 分类质量指标",
        "",
        "| ROI 类型 | 样本数 | 有效样本 | 通过 | 失败 | 跳过 | 通过率 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for roi_type, item in (metrics.get("by_roi_type") or {}).items():
        lines.append(
            "| {roi_type} | {total} | {evaluated} | {passed} | {failed} | {skipped} | {pass_rate} |".format(
                roi_type=roi_type,
                total=item.get("total", 0),
                evaluated=item.get("evaluated", 0),
                passed=item.get("passed", 0),
                failed=item.get("failed", 0),
                skipped=item.get("skipped", 0),
                pass_rate=item.get("pass_rate"),
            )
        )
    if metrics.get("failure_reasons"):
        lines.extend(["", "失败原因聚合:"])
        for reason, count in (metrics.get("failure_reasons") or {}).items():
            lines.append(f"- `{reason}`: `{count}`")
    if metrics.get("skip_reasons"):
        lines.extend(["", "跳过原因聚合:"])
        for reason, count in (metrics.get("skip_reasons") or {}).items():
            lines.append(f"- `{reason}`: `{count}`")
    if gate.get("violations"):
        lines.extend(["", "质量门违规:"])
        for violation in gate.get("violations") or []:
            lines.append(f"- {violation.get('message', '')}")
    lines.extend(
        [
            "",
            "## 仪表误差报告",
            "",
            f"- 样本数: `{meter.get('count', 0)}`",
            f"- 最大绝对误差: `{meter.get('max_absolute_error')}`",
            f"- 平均绝对误差: `{meter.get('mean_absolute_error')}`",
            f"- 最大满量程误差百分比: `{meter.get('max_full_scale_error_percent')}`",
            "",
            "| 样本 | 期望值 | 识别值 | 绝对误差 | 满量程误差% | 失败原因 |",
            "| --- | ---: | ---: | ---: | ---: | --- |",
        ]
    )
    for item in meter.get("items") or []:
        lines.append(
            "| {sample_id} | {expected} | {actual} | {abs_error} | {fs_error} | {reason} |".format(
                sample_id=item.get("sample_id", ""),
                expected=item.get("expected_value"),
                actual=item.get("actual_value"),
                abs_error=item.get("absolute_error"),
                fs_error=item.get("full_scale_error_percent"),
                reason=item.get("failure_reason") or "",
            )
        )

    lines.extend(["", "## 状态准确率报告", ""])
    for roi_type in ("indicator", "switch", "water_leak"):
        item = state_accuracy.get(roi_type) or {}
        lines.append(
            f"- `{roi_type}` 样本 `{item.get('count', 0)}` / 通过 `{item.get('passed', 0)}` / "
            f"状态准确率 `{item.get('state_classification_accuracy')}`"
        )
        lines.append("  混淆矩阵:")
        confusion_matrix = item.get("confusion_matrix") or {}
        if confusion_matrix:
            for expected_state, actual_states in confusion_matrix.items():
                lines.append(f"  - expected `{expected_state}` -> {actual_states}")
        else:
            lines.append("  - 无")

    lines.extend(["", "## 覆盖摘要", ""])
    for roi_type in ("indicator", "meter", "switch", "water_leak"):
        item = coverage_summary.get(roi_type) or {}
        lines.append(
            f"- `{roi_type}` 样本 `{item.get('sample_count', 0)}` / 已标记样本 `{item.get('tagged_sample_count', 0)}`"
        )
        lines.append(f"  已覆盖标签: `{', '.join(item.get('present_tags') or [])}`")
        lines.append(f"  缺失推荐标签: `{', '.join(item.get('missing_recommended_tags') or [])}`")

    lines.extend(["", "## 样本结果", ""])
    for result in report.get("results") or []:
        lines.append(
            f"- `{result.get('sample_id')}` {result.get('roi_type')}: "
            f"`{'通过' if result.get('passed') else '失败'}` "
            f"expected={result.get('expected')} actual={result.get('actual')}"
        )
        if result.get("failure_reason"):
            lines.append(f"  failure_reason: `{result['failure_reason']}`")
    lines.append("")
    return "\n".join(lines)


def write_report(report: Dict[str, Any], output_dir: str | Path) -> Dict[str, str]:
    target_dir = Path(output_dir).resolve()
    target_dir.mkdir(parents=True, exist_ok=True)
    json_path = target_dir / "roi-sample-replay-report.json"
    markdown_path = target_dir / "roi-sample-replay-report.md"
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    markdown_path.write_text(render_markdown_report(report), encoding="utf-8")
    return {
        "json": str(json_path),
        "markdown": str(markdown_path),
    }


def _parse_pass_rate(value: str) -> float:
    try:
        parsed = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"pass rate must be a number between 0 and 1: {value}") from exc
    if parsed < 0.0 or parsed > 1.0:
        raise argparse.ArgumentTypeError(f"pass rate must be between 0 and 1: {value}")
    return parsed


def _parse_type_thresholds(items: List[str]) -> Dict[str, float]:
    thresholds: Dict[str, float] = {}
    for item in items:
        if "=" not in item:
            raise argparse.ArgumentTypeError("--min-pass-rate-by-type must use ROI_TYPE=RATE")
        roi_type, raw_rate = item.split("=", 1)
        roi_type = roi_type.strip()
        if not roi_type:
            raise argparse.ArgumentTypeError("--min-pass-rate-by-type requires a non-empty ROI type")
        thresholds[roi_type] = _parse_pass_rate(raw_rate.strip())
    return thresholds


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Replay anonymized field ROI samples and write a smoke report.")
    parser.add_argument("--manifest", default=str(DEFAULT_MANIFEST_PATH))
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR))
    parser.add_argument(
        "--min-pass-rate",
        type=_parse_pass_rate,
        default=None,
        help="Optional global evaluated-sample pass-rate gate, e.g. 0.98.",
    )
    parser.add_argument(
        "--min-pass-rate-by-type",
        action="append",
        default=[],
        metavar="ROI_TYPE=RATE",
        help="Optional per-ROI-type pass-rate gate. Can be repeated, e.g. meter=0.95.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        report = run_replay(
            args.manifest,
            min_pass_rate=args.min_pass_rate,
            min_pass_rate_by_type=_parse_type_thresholds(args.min_pass_rate_by_type),
        )
        output = write_report(report, args.output_dir)
        print(
            json.dumps(
                {
                    **report["summary"],
                    "ok": report["ok"],
                    "pass_rate": report.get("metrics", {}).get("pass_rate"),
                    "gate": report.get("gate"),
                    "output": output,
                },
                ensure_ascii=True,
                indent=2,
            )
        )
        return 0 if report["ok"] else 1
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=True, indent=2), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
