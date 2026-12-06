"""Optional HTTP client for the independent ROI recognition service.

The client is disabled unless ROI_RECOGNITION_SERVICE_URL is configured. It is
stateless and does not import VisionOS or share data/config/log directories.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Dict, Optional


DEFAULT_TIMEOUT_SECONDS = 3.0
SCHEMA_VERSION = "roi.v1"

ROI_CONFIG_ALLOWLIST = {
    "algorithm_profile",
    "require_opencv_adapter",
    "meter_type",
    "unit",
    "scale_min",
    "scale_max",
    "threshold_min",
    "threshold_max",
    "display_precision",
    "center_x",
    "center_y",
    "dial_radius",
    "angle_min",
    "angle_max",
    "angle_calibration_points",
    "calibration_points",
    "needle_hsv_lower",
    "needle_hsv_upper",
    "pointer_backend",
    "pointer_min_confidence",
    "panel_detection_profile",
    "digital_polarity",
    "digital_decimal_places",
    "digital_scale",
    "digital_offset",
    "digital_min_digits",
    "digital_max_digits",
    "digital_value_min",
    "digital_value_max",
    "digital_require_decimal_point",
    "digital_forbid_decimal_point",
    "digital_forbidden_patterns",
    "digital_display_crop_required",
    "digital_display_crop_x",
    "digital_display_crop_y",
    "digital_display_crop_width",
    "digital_display_crop_height",
    "ocr_enabled",
    "ocr_backend",
    "ocr_command",
    "ocr_timeout_seconds",
    "ocr_min_confidence",
    "ocr_digits_only",
    "hsv_lower",
    "hsv_upper",
    "brightness_min",
    "ratio_threshold",
    "normal_state",
    "detect_mode",
    "states",
    "left_state",
    "right_state",
    "sub_displays",
    "red_led_controller_digit_boxes",
    "red_led_controller_text",
}


@dataclass(frozen=True)
class RoiRecognitionServiceClient:
    base_url: str = ""
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS
    api_token: str = ""

    @classmethod
    def from_env(cls) -> "RoiRecognitionServiceClient":
        return cls(
            base_url=str(os.environ.get("ROI_RECOGNITION_SERVICE_URL") or "").rstrip("/"),
            timeout_seconds=_coerce_timeout(os.environ.get("ROI_RECOGNITION_SERVICE_TIMEOUT_SECONDS")),
            api_token=str(os.environ.get("ROI_RECOGNITION_SERVICE_TOKEN") or os.environ.get("ROI_SERVICE_API_TOKEN") or "").strip(),
        )

    @property
    def configured(self) -> bool:
        return bool(self.base_url)

    def status(self) -> Dict[str, Any]:
        if not self.configured:
            return {
                "ok": False,
                "configured": False,
                "message": "ROI_RECOGNITION_SERVICE_URL is not configured.",
            }
        response = self._request("GET", "/health")
        return {
            "ok": bool(response.get("ok")),
            "configured": True,
            "url": self.base_url,
            "health": response,
        }

    def recognize(self, payload: Dict[str, Any], roi_type: Optional[str] = None) -> Dict[str, Any]:
        if not self.configured:
            return {
                "ok": False,
                "configured": False,
                "message": "ROI_RECOGNITION_SERVICE_URL is not configured.",
            }
        normalized_type = str(roi_type or payload.get("roi_type") or payload.get("config", {}).get("type") or "").strip()
        endpoint = "/roi/recognize/batch" if "items" in payload else f"/roi/recognize/{normalized_type}"
        if endpoint.endswith("/"):
            return {"ok": False, "configured": True, "message": "roi_type is required."}
        result = self._request("POST", endpoint, payload)
        return {"ok": True, "configured": True, "url": self.base_url, "result": result}

    def _request(self, method: str, path: str, payload: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        url = f"{self.base_url}{path}"
        data = None
        headers = {"Accept": "application/json"}
        if self.api_token:
            headers["Authorization"] = f"Bearer {self.api_token}"
        if payload is not None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json; charset=utf-8"
        request = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                body = response.read().decode("utf-8")
                return json.loads(body or "{}")
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            try:
                payload = json.loads(body or "{}")
            except json.JSONDecodeError:
                payload = {"message": body}
            payload.setdefault("status", exc.code)
            raise RuntimeError(json.dumps(payload, ensure_ascii=False)) from exc
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise RuntimeError(str(exc)) from exc


def _coerce_timeout(value: Any) -> float:
    try:
        return max(0.2, min(30.0, float(value)))
    except (TypeError, ValueError):
        return DEFAULT_TIMEOUT_SECONDS


def build_roi_recognition_request(
    *,
    image_base64: str,
    roi_type: str,
    roi_config: Dict[str, Any],
    overrides: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Build the independent service request from a local ROI config dict."""

    normalized_type = str(roi_type or roi_config.get("type") or roi_config.get("roi_type") or "").strip()
    if normalized_type not in {"meter", "indicator", "switch"}:
        raise ValueError("roi_type must be meter, indicator, or switch")
    if not str(image_base64 or "").strip():
        raise ValueError("image_base64 is required")
    config_source = {**dict(roi_config or {}), **dict(overrides or {})}
    roi = {
        "id": str(config_source.get("id") or config_source.get("roi_id") or "roi-preview"),
        "x": int(_coerce_float(config_source.get("x"), 0)),
        "y": int(_coerce_float(config_source.get("y"), 0)),
        "width": int(_coerce_float(config_source.get("width"), 0)),
        "height": int(_coerce_float(config_source.get("height"), 0)),
    }
    if roi["width"] <= 0 or roi["height"] <= 0:
        raise ValueError("roi width and height must be positive")

    recognition_config = {
        key: _copy_json_value(value)
        for key, value in config_source.items()
        if key in ROI_CONFIG_ALLOWLIST and value is not None and value != ""
    }
    recognition_config["type"] = normalized_type
    recognition_config.setdefault("algorithm_profile", "equipment_room")
    if normalized_type == "indicator":
        _normalize_indicator_config(recognition_config)
    elif normalized_type == "meter":
        recognition_config.setdefault("meter_type", str(config_source.get("meter_type") or "analog"))
    elif normalized_type == "switch":
        recognition_config.setdefault("normal_state", str(config_source.get("normal_state") or "auto"))

    return {
        "schema_version": SCHEMA_VERSION,
        "image_base64": str(image_base64).strip(),
        "roi_type": normalized_type,
        "roi": roi,
        "config": recognition_config,
    }


def build_roi_recognition_batch_request(items: list[Dict[str, Any]]) -> Dict[str, Any]:
    requests = []
    for item in items:
        if not isinstance(item, dict):
            continue
        requests.append(
            build_roi_recognition_request(
                image_base64=str(item.get("image_base64") or ""),
                roi_type=str(item.get("roi_type") or ""),
                roi_config=dict(item.get("roi_config") or {}),
                overrides=item.get("overrides") if isinstance(item.get("overrides"), dict) else None,
            )
        )
    if not requests:
        raise ValueError("items must include at least one valid ROI request")
    return {
        "schema_version": SCHEMA_VERSION,
        "items": requests,
    }


def _normalize_indicator_config(config: Dict[str, Any]) -> None:
    lower = config.get("hsv_lower")
    upper = config.get("hsv_upper")
    if lower is not None and upper is not None and "hsv_range" not in config:
        config["hsv_range"] = [_copy_json_value(lower), _copy_json_value(upper)]
    config.setdefault("normal_state", "off")


def _coerce_float(value: Any, default: float) -> float:
    try:
        if value is None or value == "":
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def _copy_json_value(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _copy_json_value(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_copy_json_value(item) for item in value]
    if isinstance(value, tuple):
        return [_copy_json_value(item) for item in value]
    return value
