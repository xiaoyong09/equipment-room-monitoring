"""Video processing and camera AI orchestration."""

from __future__ import annotations

import base64
import logging
import pickle
import queue
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

import cv2
import numpy as np

from ..models.camera import DEFAULT_CAMERA_DETECT_TYPES, normalize_detect_types, normalize_visual_label
from .indicator_detector import detect_indicator_state
from .meter_detector import detect_meter_value
from .switch_detector import detect_switch_state

try:
    from ultralytics import YOLO

    YOLO_AVAILABLE = True
except ImportError:
    YOLO_AVAILABLE = False
    YOLO = None

try:
    import torch
except ImportError:
    torch = None

try:
    import onnxruntime as ort

    ONNX_AVAILABLE = True
except ImportError:
    ONNX_AVAILABLE = False
    ort = None


logger = logging.getLogger(__name__)

FIRE_SMOKE_DETECT_TYPES = {"fire", "smoke"}


@dataclass
class ProcessorConfig:
    """Video processing configuration."""

    camera_id: str = ""
    stream_url: str = ""

    analyze_interval: float = 5.0
    fast_interval: float = 1.0
    motion_trigger_interval: float = 0.5

    roi_x1: int = 0
    roi_y1: int = 0
    roi_x2: int = 0
    roi_y2: int = 0
    use_roi: bool = False

    confidence_threshold: float = 0.6
    motion_threshold: float = 0.1
    use_sub_stream: bool = True
    use_gpu: bool = True
    fire_smoke_model_path: str = ""
    detect_types: List[str] = field(default_factory=lambda: list(DEFAULT_CAMERA_DETECT_TYPES))
    indicators: List[Dict] = field(default_factory=list)
    meters: List[Dict] = field(default_factory=list)
    switches: List[Dict] = field(default_factory=list)
    water_leak_rois: List[Dict] = field(default_factory=list)

    critical_mode: bool = False
    target_alarm_latency_seconds: float = 3.0
    fire_confirmation_frames: int = 2
    smoke_confirmation_frames: int = 2
    water_confirmation_frames: int = 2
    intrusion_confirmation_frames: int = 2
    indicator_confirmation_frames: int = 3
    meter_confirmation_frames: int = 3
    recovery_confirmation_frames: int = 2
    enable_roi_diagnostics: bool = False
    fire_min_area_ratio: float = 0.0
    smoke_min_area_ratio: float = 0.0
    roi_dark_threshold: float = 10.0
    roi_bright_threshold: float = 245.0
    roi_blur_threshold: float = 0.0

    def __post_init__(self):
        self.detect_types = normalize_detect_types(self.detect_types)


@dataclass
class DetectionResult:
    """Detection output for a single processed frame."""

    camera_id: str
    frame_time: datetime
    detections: List[Dict] = field(default_factory=list)
    roi_results: List[Dict] = field(default_factory=list)
    motion_detected: bool = False
    motion_level: float = 0.0
    processing_time: float = 0.0
    frame_shape: Tuple[int, int] = (0, 0)


class MotionDetector:
    """Simple frame-diff motion detector."""

    def __init__(self, threshold: float = 0.1, history_size: int = 5):
        self.threshold = threshold
        self.history_size = history_size
        self._prev_frame = None
        self._diff_history: List[float] = []

    def detect(self, frame: np.ndarray) -> Tuple[bool, float]:
        if frame is None or frame.size == 0:
            return False, 0.0

        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        gray = cv2.GaussianBlur(gray, (21, 21), 0)

        if self._prev_frame is None:
            self._prev_frame = gray
            return False, 0.0

        diff = cv2.absdiff(self._prev_frame, gray)
        thresh = cv2.threshold(diff, 25, 255, cv2.THRESH_BINARY)[1]
        motion_ratio = np.sum(thresh > 0) / thresh.size

        self._diff_history.append(motion_ratio)
        if len(self._diff_history) > self.history_size:
            self._diff_history.pop(0)

        avg_motion = float(np.mean(self._diff_history))
        self._prev_frame = gray
        return avg_motion > self.threshold, avg_motion

    def reset(self):
        self._prev_frame = None
        self._diff_history.clear()


class VideoProcessor:
    """Single-camera video processor."""

    def __init__(
        self,
        config: ProcessorConfig,
        alert_callback: Optional[Callable] = None,
        roi_update_callback: Optional[Callable[[str, List[Dict]], None]] = None,
    ):
        self.config = config
        self.alert_callback = alert_callback
        self.roi_update_callback = roi_update_callback

        self.running = False
        self._thread: Optional[threading.Thread] = None
        self._capture: Optional[cv2.VideoCapture] = None
        self._capture_lock = threading.Lock()

        self.motion_detector = MotionDetector(threshold=config.motion_threshold)
        self.model = None
        self.fire_smoke_model = None

        self._stats = {
            "frames_read": 0,
            "frames_analyzed": 0,
            "alerts_triggered": 0,
            "last_motion": None,
            "last_analyze": None,
            "uptime": 0,
            "last_frame_at": None,
            "last_analyze_at": None,
            "last_successful_read_at": None,
            "frame_read_failures": 0,
        }

        self._start_time = time.time()
        self._last_motion_time = 0.0
        self._last_analyze_time = 0.0
        self._in_motion_mode = False
        self._consecutive_read_failures = 0
        self._latest_roi_results: List[Dict] = []
        self._latest_frame: Optional[np.ndarray] = None
        self._roi_confirmation_counts: Dict[str, int] = {}
        self._roi_recovery_counts: Dict[str, int] = {}
        self._detection_confirmation_counts: Dict[str, int] = {}
        self._detection_recovery_counts: Dict[str, int] = {}
        self._water_reference_frames: Dict[str, np.ndarray] = {}

    @staticmethod
    def _configure_capture_timeouts(capture) -> None:
        if not hasattr(capture, "set"):
            return
        open_timeout = getattr(cv2, "CAP_PROP_OPEN_TIMEOUT_MSEC", None)
        read_timeout = getattr(cv2, "CAP_PROP_READ_TIMEOUT_MSEC", None)
        if open_timeout is not None:
            capture.set(open_timeout, 1500)
        if read_timeout is not None:
            capture.set(read_timeout, 1500)

    def _get_capture_source(self):
        stream_url = self.config.stream_url
        if isinstance(stream_url, int):
            return stream_url

        normalized = str(stream_url or "").strip()
        lowered = normalized.lower()
        for prefix in ("local://", "webcam://", "camera://"):
            if not lowered.startswith(prefix):
                continue
            index_text = normalized[len(prefix):].strip()
            if index_text.isdigit():
                return int(index_text)
            break

        return normalized

    @staticmethod
    def _move_model_to_device(model, use_gpu: bool = True):
        if hasattr(model, "to"):
            target_device = "cuda" if use_gpu and torch is not None and torch.cuda.is_available() else "cpu"
            model.to(target_device)
        return model

    def _load_yolo_model(self, model_path: str, use_gpu: bool = True):
        if not YOLO_AVAILABLE:
            logger.warning("ultralytics is not installed; falling back to mock detection.")
            return None
        if not model_path or not Path(model_path).exists():
            logger.error("Model file does not exist: %s", model_path)
            return None

        try:
            model = YOLO(model_path)
            self._move_model_to_device(model, use_gpu=use_gpu)
            logger.info("Model loaded successfully: %s", model_path)
            return model
        except Exception as exc:
            if self._is_weights_only_compat_error(exc):
                logger.warning("Retrying model load with torch weights_only compatibility fallback: %s", model_path)
                try:
                    model = self._load_yolo_with_weights_compat(model_path)
                    self._move_model_to_device(model, use_gpu=use_gpu)
                    logger.info("Model loaded successfully after compatibility retry: %s", model_path)
                    return model
                except Exception:
                    logger.exception("Compatibility retry failed for model: %s", model_path)
            logger.exception("Failed to load model: %s", model_path)
            return None

    def load_model(self, model_path: str = "yolov8n.pt", use_gpu: bool = True):
        self.model = self._load_yolo_model(model_path, use_gpu=use_gpu)
        return self.model is not None

    def load_fire_smoke_model(self, model_path: str, use_gpu: bool = True):
        self.fire_smoke_model = self._load_yolo_model(model_path, use_gpu=use_gpu)
        return self.fire_smoke_model is not None

    @staticmethod
    def _is_weights_only_compat_error(error: Exception) -> bool:
        message = str(error)
        return isinstance(error, pickle.UnpicklingError) or "Weights only load failed" in message or "weights_only" in message

    @staticmethod
    def _load_yolo_with_weights_compat(model_path: str):
        if torch is None:
            raise RuntimeError("torch is not available for compatibility retry")

        original_load = torch.load

        def load_with_compat(*args, **kwargs):
            kwargs.setdefault("weights_only", False)
            return original_load(*args, **kwargs)

        torch.load = load_with_compat
        try:
            return YOLO(model_path)
        finally:
            torch.load = original_load

    def load_onnx_model(self, model_path: str):
        if not ONNX_AVAILABLE:
            logger.warning("onnxruntime is not installed.")
            return False

        try:
            self.model = ort.InferenceSession(model_path)
            logger.info("ONNX model loaded successfully: %s", model_path)
            return True
        except Exception:
            logger.exception("Failed to load ONNX model: %s", model_path)
            return False

    def probe_stream(self, attempts: int = 2, delay: float = 0.2, timeout_seconds: float = 3.0) -> bool:
        result: Dict[str, bool] = {"value": False}
        capture_source = self._get_capture_source()

        def worker():
            capture = cv2.VideoCapture()
            try:
                self._configure_capture_timeouts(capture)
                capture.open(capture_source)
                if not capture.isOpened():
                    result["value"] = False
                    return

                for _ in range(attempts):
                    ret, frame = capture.read()
                    if ret and frame is not None and getattr(frame, "size", 0) > 0:
                        result["value"] = True
                        return
                    time.sleep(delay)
            finally:
                capture.release()

        thread = threading.Thread(target=worker, daemon=True)
        thread.start()
        thread.join(timeout_seconds)
        if thread.is_alive():
            logger.error("Stream probe timed out: %s", self.config.camera_id)
            return False
        return result["value"]

    def _get_analyze_interval(self) -> float:
        interval = self.config.motion_trigger_interval if self._in_motion_mode else self.config.analyze_interval
        if self.config.critical_mode:
            target_interval = max(0.5, float(self.config.target_alarm_latency_seconds) / 3.0)
            interval = min(interval, target_interval)
        return max(0.0, float(interval))

    def _apply_roi(self, frame: np.ndarray) -> np.ndarray:
        if not self.config.use_roi:
            return frame

        x1 = max(0, self.config.roi_x1)
        y1 = max(0, self.config.roi_y1)
        x2 = min(frame.shape[1], self.config.roi_x2)
        y2 = min(frame.shape[0], self.config.roi_y2)
        if x2 > x1 and y2 > y1:
            return frame[y1:y2, x1:x2]
        return frame

    def _is_local_file_stream(self) -> bool:
        stream_url = str(self.config.stream_url or "").strip()
        if not stream_url:
            return False
        if Path(stream_url).exists():
            return True
        return Path(stream_url).suffix.lower() in {".mp4", ".avi", ".mov", ".mkv", ".wmv"}

    def _open_capture(self, capture_source):
        capture = cv2.VideoCapture(capture_source)
        self._configure_capture_timeouts(capture)
        return capture

    def _ensure_capture(self, capture_source) -> Optional[cv2.VideoCapture]:
        with self._capture_lock:
            if self._capture and self._capture.isOpened():
                return self._capture
            if self._capture:
                self._capture.release()
            self._capture = self._open_capture(capture_source)
            if not self._capture.isOpened():
                self._capture.release()
                self._capture = None
                return None
            return self._capture

    def _read_capture_frame(self) -> Tuple[bool, Optional[np.ndarray]]:
        with self._capture_lock:
            if not self._capture or not self._capture.isOpened():
                return False, None
            return self._capture.read()

    def _release_capture(self) -> None:
        with self._capture_lock:
            if self._capture:
                self._capture.release()
                self._capture = None

    def _crop_roi(self, frame: np.ndarray, roi: Dict) -> Optional[np.ndarray]:
        x = int(max(0, roi.get("x", 0)))
        y = int(max(0, roi.get("y", 0)))
        w = int(max(0, roi.get("width", 0)))
        h = int(max(0, roi.get("height", 0)))
        if w <= 0 or h <= 0:
            return None
        x2 = min(frame.shape[1], x + w)
        y2 = min(frame.shape[0], y + h)
        if x2 <= x or y2 <= y:
            return None
        return frame[y:y2, x:x2]

    def _threshold_violation(self, value: float, minimum: Optional[float], maximum: Optional[float]) -> Optional[float]:
        if minimum is not None and value < minimum:
            return minimum
        if maximum is not None and value > maximum:
            return maximum
        return None

    @staticmethod
    def _normalize_optional_float(value: Optional[float]) -> Optional[float]:
        if value is None:
            return None
        return float(value)

    @staticmethod
    def _classify_roi_severity(is_abnormal: bool) -> str:
        return "warning" if is_abnormal else "normal"

    def _classify_meter_severity(self, value: float, minimum: Optional[float], maximum: Optional[float]) -> str:
        if minimum is None and maximum is None:
            return "normal"

        if minimum is not None and value < minimum:
            distance = minimum - value
        elif maximum is not None and value > maximum:
            distance = value - maximum
        else:
            return "normal"

        span = None
        if minimum is not None and maximum is not None and maximum > minimum:
            span = maximum - minimum
        elif minimum is not None:
            span = abs(minimum) if minimum != 0 else 1.0
        elif maximum is not None:
            span = abs(maximum) if maximum != 0 else 1.0

        ratio = distance / max(float(span or 1.0), 1e-6)
        if ratio <= 0.1:
            return "warning"
        if ratio <= 0.25:
            return "error"
        return "critical"

    def _get_required_confirmation_count(self, category: str) -> int:
        if not self.config.critical_mode:
            return 1
        mapping = {
            "fire": self.config.fire_confirmation_frames,
            "smoke": self.config.smoke_confirmation_frames,
            "water": self.config.water_confirmation_frames,
            "water_leak": self.config.water_confirmation_frames,
            "intrusion": self.config.intrusion_confirmation_frames,
            "indicator": self.config.indicator_confirmation_frames,
            "meter": self.config.meter_confirmation_frames,
            "switch": self.config.indicator_confirmation_frames,
        }
        return max(1, int(mapping.get(category, 1)))

    def _get_detection_min_area_ratio(self, label: str) -> float:
        if label == "fire":
            return max(0.0, float(getattr(self.config, "fire_min_area_ratio", 0.0) or 0.0))
        if label == "smoke":
            return max(0.0, float(getattr(self.config, "smoke_min_area_ratio", 0.0) or 0.0))
        return 0.0

    def _update_confirmation_state(
        self,
        counts: Dict[str, int],
        recovery_counts: Dict[str, int],
        key: str,
        is_abnormal: bool,
        required_count: int,
    ) -> Tuple[int, bool]:
        recovery_required = max(1, int(self.config.recovery_confirmation_frames))
        if is_abnormal:
            counts[key] = counts.get(key, 0) + 1
            recovery_counts[key] = 0
            count = counts[key]
            return count, count >= required_count

        recovery_counts[key] = recovery_counts.get(key, 0) + 1
        if recovery_counts[key] >= recovery_required:
            counts[key] = 0
        return counts.get(key, 0), False

    def _build_quality_metadata(self, roi_frame: Optional[np.ndarray]) -> Optional[Dict]:
        if not self.config.enable_roi_diagnostics:
            return None

        if roi_frame is None or roi_frame.size == 0:
            return {
                "quality_ok": False,
                "quality_status": "invalid_roi",
                "quality_score": 0.0,
                "diagnostic_message": "ROI is invalid or empty.",
            }

        gray = cv2.cvtColor(roi_frame, cv2.COLOR_BGR2GRAY)
        mean_brightness = float(np.mean(gray))
        bright_ratio = float(np.mean(gray >= self.config.roi_bright_threshold))
        blur_score = float(cv2.Laplacian(gray, cv2.CV_64F).var())

        status = "normal"
        message = ""
        if mean_brightness < float(self.config.roi_dark_threshold):
            status = "too_dark"
            message = "ROI is too dark for reliable recognition."
        elif bright_ratio > 0.4:
            status = "too_bright"
            message = "ROI is overexposed."
        elif self.config.roi_blur_threshold > 0 and blur_score < float(self.config.roi_blur_threshold):
            status = "blurry"
            message = "ROI is too blurry for reliable recognition."

        quality_ok = status == "normal"
        score = 1.0 if quality_ok else 0.0
        return {
            "quality_ok": quality_ok,
            "quality_status": status,
            "quality_score": score,
            "diagnostic_message": message,
        }

    def _attach_roi_runtime_metadata(self, roi_result: Dict, quality_metadata: Optional[Dict]) -> Dict:
        if not (self.config.critical_mode or self.config.enable_roi_diagnostics):
            return roi_result

        roi_type = str(roi_result.get("roi_type", ""))
        roi_id = str(roi_result.get("roi_id", ""))
        required_count = self._get_required_confirmation_count(roi_type)
        quality_ok = True if quality_metadata is None else bool(quality_metadata["quality_ok"])
        is_abnormal = bool(roi_result.get("is_abnormal")) and quality_ok

        count, confirmed = self._update_confirmation_state(
            self._roi_confirmation_counts,
            self._roi_recovery_counts,
            f"{roi_type}:{roi_id}",
            is_abnormal,
            required_count,
        )

        roi_result.update(
            {
                "confirmed": bool(is_abnormal and confirmed),
                "confirmation_count": count if is_abnormal else 0,
                "required_confirmation_count": required_count,
                "quality_ok": quality_ok,
                "quality_status": "normal" if quality_metadata is None else quality_metadata["quality_status"],
                "quality_score": 1.0 if quality_metadata is None else quality_metadata["quality_score"],
                "diagnostic_message": "" if quality_metadata is None else quality_metadata["diagnostic_message"],
            }
        )

        if not quality_ok:
            roi_result["is_abnormal"] = False
            roi_result["severity"] = "info"
            roi_result["state"] = "unavailable"

        return roi_result

    def _build_indicator_roi_result(self, indicator: Dict, value: float, state: str) -> Dict:
        threshold_min = self._normalize_optional_float(indicator.get("threshold_min"))
        threshold_max = self._normalize_optional_float(indicator.get("threshold_max"))
        is_abnormal = self._threshold_violation(value, threshold_min, threshold_max) is not None
        return {
            "roi_id": indicator.get("id"),
            "roi_name": indicator.get("name") or indicator.get("id"),
            "roi_type": "indicator",
            "value": float(value),
            "threshold_min": threshold_min,
            "threshold_max": threshold_max,
            "is_abnormal": is_abnormal,
            "severity": self._classify_roi_severity(is_abnormal),
            "state": state,
        }

    def _build_meter_roi_result(self, meter: Dict, value: float) -> Dict:
        threshold_min = self._normalize_optional_float(meter.get("threshold_min"))
        threshold_max = self._normalize_optional_float(meter.get("threshold_max"))
        value = float(value)
        is_abnormal = self._threshold_violation(value, threshold_min, threshold_max) is not None
        state = "normal"
        if threshold_min is not None and value < threshold_min:
            state = "low"
        elif threshold_max is not None and value > threshold_max:
            state = "high"
        return {
            "roi_id": meter.get("id"),
            "roi_name": meter.get("name") or meter.get("id"),
            "roi_type": "meter",
            "value": value,
            "threshold_min": threshold_min,
            "threshold_max": threshold_max,
            "is_abnormal": is_abnormal,
            "severity": self._classify_meter_severity(value, threshold_min, threshold_max),
            "state": state,
        }

    def _build_switch_roi_result(self, switch: Dict, detection: Dict) -> Dict:
        state = str(detection.get("state", "")).strip()
        state_label = str(detection.get("state_label") or state or "").strip()
        normal_state = str(switch.get("normal_state", "")).strip()
        is_abnormal = bool(normal_state) and state != normal_state
        severity = "normal"
        if is_abnormal:
            severity = str(switch.get("alarm_severity") or "warning").strip() or "warning"
        value = detection.get("angle")
        if value is None:
            value = float(detection.get("confidence", 0.0))
        return {
            "roi_id": switch.get("id"),
            "roi_name": switch.get("name") or switch.get("id"),
            "roi_type": "switch",
            "value": float(value),
            "threshold_min": None,
            "threshold_max": None,
            "is_abnormal": is_abnormal,
            "severity": severity,
            "state": state,
            "state_label": state_label,
            "normal_state": normal_state,
            "confidence": float(detection.get("confidence", 0.0)),
        }

    @staticmethod
    def _get_water_roi_option(roi: Dict, key: str, default):
        if key in roi and roi.get(key) is not None:
            return roi.get(key)
        config = roi.get("config") or {}
        if isinstance(config, dict) and config.get(key) is not None:
            return config.get(key)
        return default

    def _build_water_leak_roi_result(
        self,
        water_roi: Dict,
        change_ratio: float,
        baseline_ready: bool,
        baseline_status: str = "",
        baseline_message: str = "",
    ) -> Dict:
        threshold = float(self._get_water_roi_option(water_roi, "change_ratio_threshold", 0.12) or 0.12)
        is_abnormal = bool(baseline_ready and change_ratio >= threshold)
        state = "baseline_pending"
        state_label = "Baseline Pending"
        if baseline_ready:
            state = "wet" if is_abnormal else "dry"
            state_label = "Wet" if is_abnormal else "Dry"
        severity = "info"
        if baseline_ready:
            severity = "normal"
        if is_abnormal:
            severity = str(self._get_water_roi_option(water_roi, "alarm_severity", "warning") or "warning").strip() or "warning"
        return {
            "roi_id": water_roi.get("id"),
            "roi_name": water_roi.get("name") or water_roi.get("id"),
            "roi_type": "water_leak",
            "value": float(change_ratio),
            "threshold_min": None,
            "threshold_max": threshold,
            "is_abnormal": is_abnormal,
            "severity": severity,
            "state": state,
            "state_label": state_label,
            "baseline_status": str(baseline_status or ("captured" if baseline_ready else "uncaptured")).strip(),
            "baseline_message": str(baseline_message or "").strip(),
            "baseline_captured_at": str(self._get_water_roi_option(water_roi, "baseline_captured_at", "") or "").strip(),
        }

    @staticmethod
    def _load_persisted_water_reference_frame(
        baseline_path: str,
        expected_shape: Tuple[int, int],
    ) -> Tuple[Optional[np.ndarray], str, str]:
        path = Path(str(baseline_path or "").strip())
        if not path.exists():
            return None, "missing", "Persisted baseline file is missing."

        image = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
        if image is None or image.size == 0:
            return None, "invalid", "Persisted baseline file could not be read."

        if tuple(image.shape[:2]) != tuple(expected_shape):
            return None, "shape_mismatch", "Persisted baseline size does not match ROI size."

        return image.astype(np.float32), "captured", ""

    def _evaluate_water_leak_rois(self, frame: np.ndarray) -> List[Dict]:
        results: List[Dict] = []

        for water_roi in self.config.water_leak_rois:
            roi_frame = self._crop_roi(frame, water_roi)
            quality_metadata = self._build_quality_metadata(roi_frame)
            if roi_frame is None:
                if quality_metadata:
                    results.append(
                        self._attach_roi_runtime_metadata(
                            {
                                "roi_id": water_roi.get("id"),
                                "roi_name": water_roi.get("name") or water_roi.get("id"),
                                "roi_type": "water_leak",
                                "value": None,
                                "threshold_min": None,
                                "threshold_max": float(self._get_water_roi_option(water_roi, "change_ratio_threshold", 0.12) or 0.12),
                                "is_abnormal": False,
                                "severity": "info",
                                "state": "unavailable",
                                "state_label": "Unavailable",
                            },
                            quality_metadata,
                        )
                    )
                continue

            gray = cv2.cvtColor(roi_frame, cv2.COLOR_BGR2GRAY)
            blurred = cv2.GaussianBlur(gray, (5, 5), 0)
            roi_id = str(water_roi.get("id") or "")
            reference = self._water_reference_frames.get(roi_id)
            baseline_status = "uncaptured"
            baseline_message = ""

            if reference is None:
                baseline_path = str(self._get_water_roi_option(water_roi, "baseline_image_path", "") or "").strip()
                if baseline_path:
                    reference, baseline_status, baseline_message = self._load_persisted_water_reference_frame(
                        baseline_path,
                        blurred.shape[:2],
                    )
                    if reference is not None:
                        self._water_reference_frames[roi_id] = reference

            if reference is None:
                if baseline_status not in {"", "uncaptured"}:
                    roi_result = self._build_water_leak_roi_result(
                        water_roi,
                        0.0,
                        baseline_ready=False,
                        baseline_status=baseline_status,
                        baseline_message=baseline_message,
                    )
                    results.append(self._attach_roi_runtime_metadata(roi_result, quality_metadata))
                    continue

                self._water_reference_frames[roi_id] = blurred.astype(np.float32)
                roi_result = self._build_water_leak_roi_result(
                    water_roi,
                    0.0,
                    baseline_ready=False,
                    baseline_status=baseline_status,
                    baseline_message=baseline_message,
                )
                results.append(self._attach_roi_runtime_metadata(roi_result, quality_metadata))
                continue

            if baseline_status == "uncaptured" and self._get_water_roi_option(water_roi, "baseline_captured_at", ""):
                baseline_status = "captured"

            reference_uint8 = cv2.convertScaleAbs(reference)
            diff = cv2.absdiff(reference_uint8, blurred)
            pixel_diff_threshold = int(self._get_water_roi_option(water_roi, "diff_threshold", 20) or 20)
            changed_mask = diff >= max(1, pixel_diff_threshold)
            change_ratio = float(np.mean(changed_mask))

            roi_result = self._build_water_leak_roi_result(
                water_roi,
                change_ratio,
                baseline_ready=True,
                baseline_status=baseline_status,
            )
            results.append(self._attach_roi_runtime_metadata(roi_result, quality_metadata))

            if not roi_result["is_abnormal"]:
                updated_reference = cv2.addWeighted(
                    reference.astype(np.float32),
                    0.95,
                    blurred.astype(np.float32),
                    0.05,
                    0.0,
                )
                self._water_reference_frames[roi_id] = updated_reference

        return results

    def _evaluate_indicator_meter(self, frame: np.ndarray) -> List[Dict]:
        results: List[Dict] = []

        for indicator in self.config.indicators:
            roi_frame = self._crop_roi(frame, indicator)
            quality_metadata = self._build_quality_metadata(roi_frame)
            if roi_frame is None:
                if quality_metadata:
                    results.append(
                        self._attach_roi_runtime_metadata(
                            {
                                "roi_id": indicator.get("id"),
                                "roi_name": indicator.get("name") or indicator.get("id"),
                                "roi_type": "indicator",
                                "value": None,
                                "threshold_min": self._normalize_optional_float(indicator.get("threshold_min")),
                                "threshold_max": self._normalize_optional_float(indicator.get("threshold_max")),
                                "is_abnormal": False,
                                "severity": "info",
                                "state": "unavailable",
                            },
                            quality_metadata,
                        )
                    )
                continue

            state = detect_indicator_state(
                roi_frame,
                hsv_range=(
                    tuple(indicator.get("hsv_lower", (0, 0, 0))),
                    tuple(indicator.get("hsv_upper", (179, 255, 255))),
                ),
                brightness_min=float(indicator.get("brightness_min", 0.0)),
                ratio_threshold=0.01,
            )
            value = 1.0 if state == "on" else 0.0
            roi_result = self._build_indicator_roi_result(indicator, value, state)
            results.append(self._attach_roi_runtime_metadata(roi_result, quality_metadata))

        for meter in self.config.meters:
            roi_frame = self._crop_roi(frame, meter)
            quality_metadata = self._build_quality_metadata(roi_frame)
            if roi_frame is None:
                if quality_metadata:
                    results.append(
                        self._attach_roi_runtime_metadata(
                            {
                                "roi_id": meter.get("id"),
                                "roi_name": meter.get("name") or meter.get("id"),
                                "roi_type": "meter",
                                "value": None,
                                "threshold_min": self._normalize_optional_float(meter.get("threshold_min")),
                                "threshold_max": self._normalize_optional_float(meter.get("threshold_max")),
                                "is_abnormal": False,
                                "severity": "info",
                                "state": "unavailable",
                            },
                            quality_metadata,
                        )
                    )
                continue

            value = detect_meter_value(roi_frame, meter.get("meter_type", "analog"), meter)
            if value is None:
                continue
            roi_result = self._build_meter_roi_result(meter, value)
            results.append(self._attach_roi_runtime_metadata(roi_result, quality_metadata))

        return results

    def _evaluate_switches(self, frame: np.ndarray) -> List[Dict]:
        results: List[Dict] = []

        for switch in self.config.switches:
            roi_frame = self._crop_roi(frame, switch)
            quality_metadata = self._build_quality_metadata(roi_frame)
            if roi_frame is None:
                if quality_metadata:
                    results.append(
                        self._attach_roi_runtime_metadata(
                            {
                                "roi_id": switch.get("id"),
                                "roi_name": switch.get("name") or switch.get("id"),
                                "roi_type": "switch",
                                "value": None,
                                "threshold_min": None,
                                "threshold_max": None,
                                "is_abnormal": False,
                                "severity": "info",
                                "state": "unavailable",
                                "state_label": "",
                                "normal_state": str(switch.get("normal_state", "")).strip(),
                                "confidence": 0.0,
                            },
                            quality_metadata,
                        )
                    )
                continue

            detection = detect_switch_state(roi_frame, switch)
            if detection is None:
                continue
            roi_result = self._build_switch_roi_result(switch, detection)
            results.append(self._attach_roi_runtime_metadata(roi_result, quality_metadata))

        return results

    def _detect_with_yolo_model(
        self,
        model,
        frame: np.ndarray,
        allowed_labels: Optional[set] = None,
    ) -> List[Dict]:
        if model is None:
            return []

        labels_filter = set(allowed_labels or set(self.config.detect_types))
        frame_area = max(1, int(frame.shape[0]) * int(frame.shape[1]))
        results = model(frame, verbose=False)
        detections = []
        for result in results:
            for box in result.boxes:
                cls_id = int(box.cls[0])
                confidence = float(box.conf[0])
                raw_label = model.names[cls_id]
                label = self._normalize_detection_label(raw_label)
                if confidence <= self.config.confidence_threshold or label not in labels_filter:
                    continue

                x1, y1, x2, y2 = map(int, box.xyxy[0])
                bbox_area = max(0, (x2 - x1) * (y2 - y1))
                min_area_ratio = self._get_detection_min_area_ratio(label)
                if min_area_ratio > 0 and (bbox_area / frame_area) < min_area_ratio:
                    continue
                detections.append(
                    {
                        "label": label,
                        "model_label": raw_label,
                        "confidence": round(confidence, 3),
                        "bbox": [x1, y1, x2, y2],
                        "area": bbox_area,
                        "area_ratio": round(bbox_area / frame_area, 6),
                    }
                )
        return detections

    def _detect_with_yolo(self, frame: np.ndarray) -> List[Dict]:
        return self._detect_with_yolo_model(self.model, frame, allowed_labels=set(self.config.detect_types))

    @staticmethod
    def _normalize_detection_label(raw_label: str) -> str:
        return normalize_visual_label(raw_label) or str(raw_label or "").strip().lower()

    def _detect_with_onnx(self, frame: np.ndarray) -> List[Dict]:
        return []

    def _get_fire_smoke_detect_types(self) -> set:
        requested = set(self.config.detect_types)
        if self.fire_smoke_model is None:
            return set()
        return requested & FIRE_SMOKE_DETECT_TYPES

    def _get_water_leak_roi_detect_types(self) -> set:
        requested = set(self.config.detect_types)
        if not self.config.water_leak_rois:
            return set()
        return requested & {"water_leak"}

    def _get_general_detect_types(self) -> set:
        requested = set(self.config.detect_types)
        return requested - self._get_fire_smoke_detect_types() - self._get_water_leak_roi_detect_types()

    def _filter_confirmed_ai_detections(self, detections: List[Dict]) -> List[Dict]:
        if not self.config.critical_mode:
            return detections

        grouped: Dict[str, List[Dict]] = {}
        for detection in detections:
            grouped.setdefault(str(detection.get("label", "")), []).append(detection)

        tracked_labels = {"fire", "smoke", "intrusion", "water_leak"}
        confirmed_detections: List[Dict] = []

        for label in tracked_labels:
            required = self._get_required_confirmation_count(label)
            present = label in grouped
            count, confirmed = self._update_confirmation_state(
                self._detection_confirmation_counts,
                self._detection_recovery_counts,
                label,
                present,
                required,
            )
            if present and confirmed:
                for detection in grouped[label]:
                    enriched = dict(detection)
                    enriched["confirmed"] = True
                    enriched["confirmation_count"] = count
                    enriched["required_confirmation_count"] = required
                    confirmed_detections.append(enriched)

        for label, label_detections in grouped.items():
            if label not in tracked_labels:
                confirmed_detections.extend(label_detections)

        return confirmed_detections

    def process_frame(self, frame: np.ndarray) -> DetectionResult:
        start_time = time.time()
        self._latest_frame = frame.copy() if frame is not None else None
        processed_frame = self._apply_roi(frame)

        has_motion, motion_level = self.motion_detector.detect(processed_frame)
        if has_motion:
            self._last_motion_time = time.time()
            self._in_motion_mode = True
        elif time.time() - self._last_motion_time > 5.0:
            self._in_motion_mode = False

        detections: List[Dict] = []
        current_time = time.time()
        analyze_interval = self._get_analyze_interval()

        if current_time - self._last_analyze_time >= analyze_interval:
            general_detect_types = self._get_general_detect_types()
            fire_smoke_detect_types = self._get_fire_smoke_detect_types()

            if self.model is not None and general_detect_types:
                if YOLO_AVAILABLE and YOLO is not None and isinstance(self.model, YOLO):
                    detections.extend(self._detect_with_yolo_model(self.model, processed_frame, general_detect_types))
                else:
                    detections.extend(self._detect_with_onnx(processed_frame))

            if self.fire_smoke_model is not None and fire_smoke_detect_types:
                if YOLO_AVAILABLE and YOLO is not None and isinstance(self.fire_smoke_model, YOLO):
                    detections.extend(
                        self._detect_with_yolo_model(self.fire_smoke_model, processed_frame, fire_smoke_detect_types)
                    )
            self._last_analyze_time = current_time
            self._stats["frames_analyzed"] += 1
            self._stats["last_analyze_at"] = datetime.now().isoformat()

        detections = self._filter_confirmed_ai_detections(detections)

        roi_results = self._evaluate_indicator_meter(frame)
        roi_results.extend(self._evaluate_switches(frame))
        if self._get_water_leak_roi_detect_types():
            roi_results.extend(self._evaluate_water_leak_rois(frame))
        roi_alerts = [
            {**dict(result), "label": str(result.get("roi_type", ""))}
            for result in roi_results
            if result.get("is_abnormal") and (not self.config.critical_mode or result.get("confirmed", True))
        ]
        detections.extend(roi_alerts)

        self._latest_roi_results = [dict(roi_result) for roi_result in roi_results]
        if self.roi_update_callback:
            self.roi_update_callback(
                self.config.camera_id,
                [dict(roi_result) for roi_result in roi_results],
            )

        result = DetectionResult(
            camera_id=self.config.camera_id,
            frame_time=datetime.now(),
            detections=detections,
            roi_results=roi_results,
            motion_detected=has_motion,
            motion_level=round(motion_level, 4),
            processing_time=round(time.time() - start_time, 4),
            frame_shape=frame.shape[:2],
        )

        if detections and self.alert_callback:
            self.alert_callback(self.config.camera_id, detections)
            self._stats["alerts_triggered"] += 1

        return result

    def _capture_loop(self):
        capture_source = self._get_capture_source()
        while self.running:
            capture = self._ensure_capture(capture_source)
            if not capture:
                time.sleep(5)
                continue

            ret, frame = self._read_capture_frame()
            if not ret:
                self._stats["frame_read_failures"] += 1
                if self._is_local_file_stream():
                    rewound = capture.set(cv2.CAP_PROP_POS_FRAMES, 0)
                    if not rewound:
                        self._release_capture()
                    continue
                self._consecutive_read_failures += 1
                if self._consecutive_read_failures >= 3:
                    logger.warning(
                        "Camera frame read failed repeatedly, reopening capture: %s",
                        self.config.camera_id,
                    )
                    self._release_capture()
                    time.sleep(1)
                    continue
                logger.warning("Camera frame read failed, retrying: %s", self.config.camera_id)
                time.sleep(2)
                continue

            self._consecutive_read_failures = 0
            self._stats["frames_read"] += 1
            timestamp = datetime.now().isoformat()
            self._stats["last_frame_at"] = timestamp
            self._stats["last_successful_read_at"] = timestamp
            try:
                self.process_frame(frame)
            except Exception:
                logger.exception("Frame processing failed for camera %s", self.config.camera_id)

            time.sleep(0.01)

    def start(self):
        if self.running:
            return

        self.running = True
        self._start_time = time.time()
        self._thread = threading.Thread(target=self._capture_loop, daemon=True)
        self._thread.start()
        logger.info("Video analysis started for camera %s", self.config.camera_id)

    def stop(self):
        self.running = False
        if self._thread:
            self._thread.join(timeout=2)
        self._release_capture()
        logger.info("Video analysis stopped for camera %s", self.config.camera_id)

    def get_stats(self) -> Dict:
        return {
            **self._stats,
            "uptime": int(time.time() - self._start_time),
            "in_motion_mode": self._in_motion_mode,
            "last_analyze": self._last_analyze_time,
            "model_loaded": self.model is not None,
            "critical_mode": self.config.critical_mode,
            "effective_analyze_interval": self._get_analyze_interval(),
            "last_frame_at": self._stats.get("last_frame_at"),
            "last_analyze_at": self._stats.get("last_analyze_at"),
            "last_successful_read_at": self._stats.get("last_successful_read_at"),
            "frame_read_failures": self._stats.get("frame_read_failures", 0),
        }

    def get_latest_roi_results(self) -> List[Dict]:
        return [dict(result) for result in self._latest_roi_results]

    def update_config(self, **kwargs):
        for key, value in kwargs.items():
            if key == "detect_types":
                value = normalize_detect_types(value)
            if hasattr(self.config, key):
                setattr(self.config, key, value)
        if "motion_threshold" in kwargs:
            self.motion_detector.threshold = float(self.config.motion_threshold)
        if "water_leak_rois" in kwargs or "detect_types" in kwargs:
            self._water_reference_frames.clear()

    def capture_snapshot(self) -> Optional[str]:
        frame = self._latest_frame.copy() if self._latest_frame is not None else None

        if frame is None:
            ret, live_frame = self._read_capture_frame()
            if ret and live_frame is not None and getattr(live_frame, "size", 0) > 0:
                frame = live_frame

        if frame is not None and getattr(frame, "size", 0) > 0:
            _, buffer = cv2.imencode(".jpg", frame)
            return base64.b64encode(buffer).decode()
        return None


class AIEngine:
    """Manages video processors for all cameras."""

    def __init__(self):
        self.processors: Dict[str, VideoProcessor] = {}
        self.alert_queue = queue.Queue()
        self._running = False

    def add_camera(
        self,
        camera_id: str,
        stream_url: str,
        config: Dict,
        alert_callback: Optional[Callable] = None,
        roi_update_callback: Optional[Callable[[str, List[Dict]], None]] = None,
    ) -> bool:
        if camera_id in self.processors:
            logger.warning("Camera processor already exists: %s", camera_id)
            return False

        proc_config = ProcessorConfig(
            camera_id=camera_id,
            stream_url=stream_url,
            analyze_interval=config.get("analyze_interval", 5.0),
            fast_interval=config.get("fast_interval", 1.0),
            motion_trigger_interval=config.get("motion_trigger_interval", 0.5),
            use_roi=config.get("use_roi", False),
            roi_x1=config.get("roi_x1", 0),
            roi_y1=config.get("roi_y1", 0),
            roi_x2=config.get("roi_x2", 0),
            roi_y2=config.get("roi_y2", 0),
            confidence_threshold=config.get("confidence_threshold", 0.6),
            motion_threshold=config.get("motion_threshold", 0.1),
            use_sub_stream=config.get("use_sub_stream", True),
            use_gpu=bool(config.get("use_gpu", True)),
            fire_smoke_model_path=str(config.get("fire_smoke_model_path", "") or "").strip(),
            detect_types=normalize_detect_types(config.get("detect_types", DEFAULT_CAMERA_DETECT_TYPES)),
            indicators=list(config.get("indicators", [])),
            meters=list(config.get("meters", [])),
            switches=list(config.get("switches", [])),
            water_leak_rois=list(config.get("water_leak_rois", [])),
            critical_mode=bool(config.get("critical_mode", False)),
            target_alarm_latency_seconds=float(config.get("target_alarm_latency_seconds", 3.0)),
            fire_confirmation_frames=int(config.get("fire_confirmation_frames", 2)),
            smoke_confirmation_frames=int(config.get("smoke_confirmation_frames", 2)),
            water_confirmation_frames=int(config.get("water_confirmation_frames", 2)),
            intrusion_confirmation_frames=int(config.get("intrusion_confirmation_frames", 2)),
            indicator_confirmation_frames=int(config.get("indicator_confirmation_frames", 3)),
            meter_confirmation_frames=int(config.get("meter_confirmation_frames", 3)),
            recovery_confirmation_frames=int(config.get("recovery_confirmation_frames", 2)),
            enable_roi_diagnostics=bool(config.get("enable_roi_diagnostics", False)),
            fire_min_area_ratio=float(config.get("fire_min_area_ratio", 0.0)),
            smoke_min_area_ratio=float(config.get("smoke_min_area_ratio", 0.0)),
            roi_dark_threshold=float(config.get("roi_dark_threshold", 10.0)),
            roi_bright_threshold=float(config.get("roi_bright_threshold", 245.0)),
            roi_blur_threshold=float(config.get("roi_blur_threshold", 0.0)),
        )

        processor = VideoProcessor(
            proc_config,
            alert_callback=alert_callback,
            roi_update_callback=roi_update_callback,
        )

        model_path = config.get("model_path", "yolov8n.pt")
        fire_smoke_model_path = str(config.get("fire_smoke_model_path", "") or "").strip()
        requested_detect_types = set(proc_config.detect_types)
        dedicated_fire_smoke_detect_types = requested_detect_types & FIRE_SMOKE_DETECT_TYPES if fire_smoke_model_path else set()
        water_leak_roi_detect_types = requested_detect_types & {"water_leak"} if proc_config.water_leak_rois else set()
        general_detect_types = requested_detect_types - dedicated_fire_smoke_detect_types - water_leak_roi_detect_types
        has_roi_workload = bool(
            proc_config.indicators or proc_config.meters or proc_config.switches or proc_config.water_leak_rois
        )
        model_loaded = not general_detect_types
        if general_detect_types:
            try:
                model_loaded = processor.load_model(model_path, use_gpu=proc_config.use_gpu)
            except TypeError:
                model_loaded = processor.load_model(model_path)

        fire_smoke_loaded = not dedicated_fire_smoke_detect_types
        if dedicated_fire_smoke_detect_types:
            try:
                fire_smoke_loaded = processor.load_fire_smoke_model(
                    fire_smoke_model_path,
                    use_gpu=proc_config.use_gpu,
                )
            except TypeError:
                fire_smoke_loaded = processor.load_fire_smoke_model(fire_smoke_model_path)

        has_ai_workload = bool(requested_detect_types)
        general_runtime_ready = (not general_detect_types) or bool(model_loaded or processor.model)
        fire_smoke_runtime_ready = (not dedicated_fire_smoke_detect_types) or bool(
            fire_smoke_loaded or processor.fire_smoke_model
        )
        ai_runtime_ready = general_runtime_ready and fire_smoke_runtime_ready
        if has_ai_workload and not ai_runtime_ready and not has_roi_workload:
            return False
        if has_ai_workload and not ai_runtime_ready and has_roi_workload:
            logger.warning("Proceeding with ROI-only processing after AI model load failure: %s", camera_id)
        elif not processor.model and not processor.fire_smoke_model and has_roi_workload:
            logger.warning("Proceeding without model for ROI-only processing: %s", camera_id)

        if not processor.probe_stream():
            logger.error("Stream probe failed: %s", camera_id)
            return False

        processor.start()
        self.processors[camera_id] = processor
        return True

    def remove_camera(self, camera_id: str) -> bool:
        if camera_id not in self.processors:
            return False
        self.processors[camera_id].stop()
        del self.processors[camera_id]
        return True

    def start_all(self):
        self._running = True
        for processor in self.processors.values():
            if not processor.running:
                processor.start()

    def stop_all(self):
        self._running = False
        for processor in self.processors.values():
            processor.stop()

    def get_all_stats(self) -> Dict[str, Dict]:
        return {camera_id: processor.get_stats() for camera_id, processor in self.processors.items()}

    def get_snapshot(self, camera_id: str) -> Optional[str]:
        processor = self.processors.get(camera_id)
        if processor:
            return processor.capture_snapshot()
        return None

    def get_processor(self, camera_id: str) -> Optional[VideoProcessor]:
        return self.processors.get(camera_id)


ai_engine = AIEngine()
