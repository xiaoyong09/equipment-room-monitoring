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
from backend.core.meter_detector import detect_meter_value
from backend.core.switch_detector import detect_switch_state


DEFAULT_MANIFEST_PATH = PROJECT_ROOT / "samples" / "field-roi" / "manifest.json"
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "logs" / "roi-sample-replay"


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
    frame = cv2.imread(str(path), cv2.IMREAD_COLOR)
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
    value = detect_meter_value(_crop(frame, roi), str(roi.get("meter_type", "analog")), roi)
    state = _state_from_meter_value(value, roi)
    return {
        "state": state,
        "value": None if value is None else round(float(value), 3),
    }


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

    failure_reason = _failure_reason(expected, actual, roi)
    return {
        "sample_id": sample.get("id"),
        "roi_type": roi_type,
        "expected": expected,
        "actual": actual,
        "passed": failure_reason == "",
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


def run_replay(manifest_path: str | Path = DEFAULT_MANIFEST_PATH) -> Dict[str, Any]:
    manifest = load_manifest(manifest_path)
    manifest_file = Path(manifest["_manifest_path"])
    results = [replay_sample(manifest_file, dict(sample)) for sample in manifest["samples"]]
    failed = [result for result in results if not result["passed"]]
    report = {
        "ok": not failed,
        "checked_at": datetime.now(UTC).isoformat(),
        "manifest_path": str(manifest_file),
        "sample_set": manifest.get("sample_set", ""),
        "summary": {
            "total": len(results),
            "passed": len(results) - len(failed),
            "failed": len(failed),
        },
        "results": results,
        "meter_error_report": build_meter_error_report(results),
    }
    return report


def render_markdown_report(report: Dict[str, Any]) -> str:
    meter = report.get("meter_error_report") or {}
    lines = [
        "# ROI 样本回放报告",
        "",
        f"- 状态: `{'通过' if report.get('ok') else '失败'}`",
        f"- 样本集: `{report.get('sample_set', '')}`",
        f"- 样本数: `{report.get('summary', {}).get('total', 0)}`",
        f"- 失败数: `{report.get('summary', {}).get('failed', 0)}`",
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


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Replay anonymized field ROI samples and write a smoke report.")
    parser.add_argument("--manifest", default=str(DEFAULT_MANIFEST_PATH))
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR))
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        report = run_replay(args.manifest)
        output = write_report(report, args.output_dir)
        print(json.dumps({**report["summary"], "ok": report["ok"], "output": output}, ensure_ascii=False, indent=2))
        return 0 if report["ok"] else 1
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
