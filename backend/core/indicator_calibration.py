"""Human-approval-only indicator calibration proposals from labelled ROI samples."""

from __future__ import annotations

import base64
import json
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Iterable

import cv2
import numpy as np

from .indicator_detector import build_indicator_active_mask


def decode_indicator_samples(samples: Iterable[dict[str, Any]], roi: dict[str, int] | None = None) -> list[dict[str, Any]]:
    """Decode API samples and optionally crop full snapshots to one indicator ROI."""
    decoded = []
    bounds = dict(roi or {})
    for raw in samples or []:
        if not isinstance(raw, dict):
            continue
        encoded = str(raw.get("image_base64") or "").strip()
        if not encoded:
            continue
        if "," in encoded and encoded.lower().startswith("data:"):
            encoded = encoded.split(",", 1)[1]
        try:
            image = cv2.imdecode(np.frombuffer(base64.b64decode(encoded), dtype=np.uint8), cv2.IMREAD_COLOR)
        except (ValueError, TypeError):
            continue
        if image is None or image.size == 0:
            continue
        if raw.get("cropped") is not True and bounds:
            x = max(0, int(bounds.get("x", 0)))
            y = max(0, int(bounds.get("y", 0)))
            width = max(0, int(bounds.get("width", 0)))
            height = max(0, int(bounds.get("height", 0)))
            image = image[y : y + height, x : x + width]
        if image.size:
            decoded.append({"image": image, "expected_state": raw.get("expected_state")})
    return decoded


class IndicatorCalibrationStore:
    """Persist approval-only calibration proposals and replay evidence."""

    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, proposal_id: str) -> Path:
        normalized = str(proposal_id or "").strip()
        if not normalized or normalized != Path(normalized).name:
            raise ValueError("invalid calibration proposal id")
        return self.root / f"indicator-calibration-{normalized}.json"

    def create(self, camera_id: str, indicator_id: str, operator: str, result: dict) -> dict:
        if result.get("ready") is not True:
            raise ValueError(str(result.get("reason") or "calibration proposal is not ready"))
        proposal_id = uuid.uuid4().hex
        record = {
            "schema_version": "indicator-calibration-proposal.v1",
            "proposal_id": proposal_id,
            "camera_id": str(camera_id or "").strip(),
            "indicator_id": str(indicator_id or "").strip(),
            "status": "pending_approval",
            "created_by": str(operator or "").strip(),
            "created_at": datetime.now(UTC).isoformat(),
            "sample_count": int(result.get("sample_count") or 0),
            "on_sample_count": int(result.get("on_sample_count") or 0),
            "off_sample_count": int(result.get("off_sample_count") or 0),
            "proposal": dict(result.get("proposal") or {}),
            "approval_required": True,
        }
        self._path(proposal_id).write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        return record

    def get(self, proposal_id: str) -> dict:
        path = self._path(proposal_id)
        if not path.exists():
            raise ValueError("indicator calibration proposal not found")
        payload = json.loads(path.read_text(encoding="utf-8"))
        return payload if isinstance(payload, dict) else {}

    def approve(self, proposal_id: str, operator: str, replay_evidence: dict) -> dict:
        record = self.get(proposal_id)
        if record.get("status") != "pending_approval":
            raise ValueError("indicator calibration proposal is not pending approval")
        evidence = dict(replay_evidence or {})
        report_path = Path(str(evidence.get("report_path") or "").strip())
        try:
            sample_total = int(evidence.get("sample_total") or 0)
            before_rate = float(evidence.get("before_pass_rate"))
            after_rate = float(evidence.get("after_pass_rate"))
        except (TypeError, ValueError):
            raise ValueError("valid before/after replay metrics are required")
        if sample_total < 2 or after_rate < before_rate or after_rate < 0.98:
            raise ValueError("replay evidence must include at least two samples, no regression, and after pass rate >= 98%")
        if not str(report_path) or not report_path.is_file():
            raise ValueError("replay report file is required")
        record.update(
            {
                "status": "approved",
                "approved_by": str(operator or "").strip(),
                "approved_at": datetime.now(UTC).isoformat(),
                "replay_evidence": {
                    **evidence,
                    "report_path": str(report_path.resolve()),
                    "sample_total": sample_total,
                    "before_pass_rate": before_rate,
                    "after_pass_rate": after_rate,
                },
            }
        )
        self._path(proposal_id).write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        return record

    def mark_applied(self, proposal_id: str) -> dict:
        record = self.get(proposal_id)
        if record.get("status") != "approved":
            raise ValueError("indicator calibration proposal is not approved")
        record["status"] = "applied"
        record["applied_at"] = datetime.now(UTC).isoformat()
        self._path(proposal_id).write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        return record


def suggest_indicator_calibration(samples: Iterable[dict[str, Any]], *, active_region_shape="ellipse", active_region_ratio=0.8) -> dict[str, Any]:
    """Return conservative HSV/brightness proposals; never changes a live ROI."""
    on_pixels: list[np.ndarray] = []
    on_brightness: list[float] = []
    off_brightness: list[float] = []
    accepted = 0
    for sample in samples:
        frame = sample.get("image") if isinstance(sample, dict) else None
        expected_state = str((sample or {}).get("expected_state") or "").strip().lower()
        if not isinstance(frame, np.ndarray) or frame.size == 0 or expected_state not in {"on", "off"}:
            continue
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        active_mask = build_indicator_active_mask(*hsv.shape[:2], active_region_shape, active_region_ratio)
        active_pixels = hsv[active_mask]
        if not active_pixels.size:
            continue
        brightness = active_pixels[:, 2].astype(float)
        if expected_state == "on":
            active = active_pixels[brightness >= np.percentile(brightness, 50)]
            colored = active[active[:, 1] >= 40]
            if len(colored) >= max(1, len(active_pixels) * 0.1):
                active = colored
            if active.size:
                on_pixels.append(active.reshape(-1, 3))
            on_brightness.append(float(np.percentile(brightness, 95)))
        else:
            off_brightness.append(float(np.percentile(brightness, 95)))
        accepted += 1

    result: dict[str, Any] = {
        "approval_required": True,
        "sample_count": accepted,
        "on_sample_count": len(on_brightness),
        "off_sample_count": len(off_brightness),
        "ready": False,
        "reason": "requires at least one labelled on and off sample",
        "proposal": {},
    }
    if not on_pixels or not off_brightness:
        return result

    pixels = np.concatenate(on_pixels, axis=0)
    lower = np.percentile(pixels, 10, axis=0)
    upper = np.percentile(pixels, 90, axis=0)
    on_floor = float(np.percentile(on_brightness, 10))
    off_ceiling = float(np.percentile(off_brightness, 90))
    gap = on_floor - off_ceiling
    if gap < 8:
        result["reason"] = "labelled on/off brightness distributions overlap; collect additional exposure-controlled samples"
        return result
    lower = np.maximum(np.floor(lower - np.array([0, 15, 20])), 0).astype(int)
    upper = np.minimum(np.ceil(upper + np.array([0, 15, 20])), np.array([179, 255, 255])).astype(int)
    if float(np.percentile(pixels[:, 1], 90)) < 40:
        lower[0], upper[0] = 0, 179
    else:
        hues = np.sort(pixels[:, 0].astype(float))
        count = max(1, int(np.ceil(len(hues) * 0.9)))
        extended = np.concatenate([hues, hues + 180])
        widths = extended[count - 1:count - 1 + len(hues)] - hues
        start = int(np.argmin(widths))
        if widths[start] > 35:
            result["reason"] = "on samples contain incompatible hue groups; check labels and reflections"
            return result
        lower[0] = int(np.floor(extended[start] - 4)) % 180
        upper[0] = int(np.ceil(extended[start + count - 1] + 4)) % 180
    # Keep separation from the labelled off state, while allowing exposure
    # changes within the observed gap instead of matching the exact on image.
    lower[2] = min(lower[2], max(0, int(off_ceiling + gap * 0.25)))
    on_threshold, off_threshold = off_ceiling + gap * 0.65, off_ceiling + gap * 0.35
    result.update(
        {
            "ready": True,
            "reason": "proposal only; approval and replay comparison are required before applying",
            "proposal": {
                "hsv_lower": lower.tolist(),
                "hsv_upper": upper.tolist(),
                "brightness_on_threshold": round(on_threshold, 2),
                "brightness_off_threshold": round(off_threshold, 2),
                "hsv_calibrated": True,
            },
            "brightness_separation": {"on_p10": on_floor, "off_p90": off_ceiling, "gap": gap},
        }
    )
    return result
