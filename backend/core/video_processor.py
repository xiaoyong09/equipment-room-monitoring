"""Video processing and camera AI orchestration."""

from __future__ import annotations

import base64
import logging
import pickle
import queue
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import urlsplit, urlunsplit

import cv2
import numpy as np

from ..models.camera import (
    DEFAULT_CAMERA_DETECT_TYPES,
    DEFAULT_WATER_LEAK_CHANGE_RATIO_THRESHOLD,
    DEFAULT_WATER_LEAK_DIFF_THRESHOLD,
    normalize_detect_types,
    normalize_visual_label,
)
from .indicator_detector import detect_indicator_state
from .meter_detector import detect_meter_reading, detect_meter_value
from .roi_alarm_rules import evaluate_roi_alarm_rules, is_roi_unreadable
from .meter_geometry import validate_meter_perspective
from .digital_meter_fields import validate_digital_meter_fields
from .roi_freshness import ROI_RESULT_MAX_AGE_SECONDS, project_roi_freshness
from .switch_detector import detect_switch_state
from .onnx_detection import OnnxDetector

try:
    from ultralytics import YOLO

    YOLO_AVAILABLE = True
    YOLO_IMPORT_ERROR = ""
except Exception as exc:
    YOLO_AVAILABLE = False
    YOLO = None
    YOLO_IMPORT_ERROR = str(exc)

try:
    import torch
    TORCH_IMPORT_ERROR = ""
except Exception as exc:
    torch = None
    TORCH_IMPORT_ERROR = str(exc)

try:
    import onnxruntime as ort

    ONNX_AVAILABLE = True
except ImportError:
    ONNX_AVAILABLE = False
    ort = None


logger = logging.getLogger(__name__)

FIRE_SMOKE_DETECT_TYPES = {"fire", "smoke"}
DEFAULT_STREAM_PROBE_ATTEMPTS = 3
DEFAULT_STREAM_PROBE_RETRY_DELAY_SECONDS = 1.0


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
    fire_confirmation_frames: int = 3
    smoke_confirmation_frames: int = 3
    water_confirmation_frames: int = 2
    intrusion_confirmation_frames: int = 2
    indicator_confirmation_frames: int = 3
    meter_confirmation_frames: int = 3
    recovery_confirmation_frames: int = 3
    fire_confirmation_window: int = 5
    smoke_confirmation_window: int = 5
    intrusion_confirmation_window: int = 5
    indicator_confirmation_window: int = 5
    meter_confirmation_window: int = 5
    fire_recovery_frames: int = 3
    smoke_recovery_frames: int = 5
    water_recovery_frames: int = 5
    intrusion_recovery_frames: int = 3
    indicator_recovery_frames: int = 3
    meter_recovery_frames: int = 3
    water_required_duration_seconds: float = 5.0
    fire_expansion_ratio: float = 0.1
    smoke_temporal_change_ratio: float = 0.05
    enable_roi_diagnostics: bool = False
    fire_min_area_ratio: float = 0.0
    smoke_min_area_ratio: float = 0.0
    roi_dark_threshold: float = 10.0
    roi_bright_threshold: float = 245.0
    roi_blur_threshold: float = 0.0
    roi_quality_failure_frames: int = 3
    roi_motion_suppression_threshold: float = 0.0
    roi_occlusion_edge_density_threshold: float = 0.0
    fire_smoke_exclusion_masks: List[Dict] = field(default_factory=list)
    fire_smoke_day_night_profiles: Dict[str, Any] = field(default_factory=dict)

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
    frame_quality: Dict = field(default_factory=dict)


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
        electrical_state_provider: Optional[Callable[[str], Optional[object]]] = None,
    ):
        self.config = config
        self.alert_callback = alert_callback
        self.roi_update_callback = roi_update_callback
        self.electrical_state_provider = electrical_state_provider

        self.running = False
        self._thread: Optional[threading.Thread] = None
        self._capture: Optional[cv2.VideoCapture] = None
        self._capture_lock = threading.Lock()

        self.motion_detector = MotionDetector(threshold=config.motion_threshold)
        self.model = None
        self.fire_smoke_model = None
        self._inference_errors: List[str] = []
        self._inference_warnings: List[str] = []
        self._unavailable_detection_labels: set = set()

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
            "last_frame_quality": {},
            "last_inference_at": None,
            "inference_failures": 0,
            "last_inference_errors": [],
            "last_inference_warnings": [],
        }

        self._start_time = time.time()
        self._last_motion_time = 0.0
        self._last_analyze_time = 0.0
        self._in_motion_mode = False
        self._consecutive_read_failures = 0
        self._latest_roi_results: List[Dict] = []
        self._latest_roi_observed_monotonic: Optional[float] = None
        self._latest_frame: Optional[np.ndarray] = None
        self._roi_confirmation_counts: Dict[str, int] = {}
        self._roi_recovery_counts: Dict[str, int] = {}
        self._roi_confirmation_histories: Dict[str, deque] = {}
        self._roi_abnormal_started_at: Dict[str, float] = {}
        self._roi_active_rule_keys: Dict[str, str] = {}
        self._roi_quality_failure_counts: Dict[str, int] = {}
        self._detection_confirmation_counts: Dict[str, int] = {}
        self._detection_recovery_counts: Dict[str, int] = {}
        self._detection_confirmation_histories: Dict[str, deque] = {}
        self._detection_geometry_histories: Dict[str, deque] = {}
        self._fire_smoke_tracks: Dict[str, Dict] = {}
        self._water_reference_frames: Dict[str, np.ndarray] = {}
        self._water_wet_reference_frames: Dict[str, np.ndarray] = {}
        self._meter_value_histories: Dict[str, deque] = {}
        self._meter_last_good: Dict[str, Dict] = {}
        self._meter_hold_counts: Dict[str, int] = {}
        self._indicator_state_histories: Dict[str, deque] = {}
        self._indicator_hysteresis_states: Dict[str, str] = {}
        self._switch_state_holds: Dict[str, Dict] = {}
        self._switch_state_confirmations: Dict[str, Dict] = {}
        self._current_motion_level = 0.0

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
        if Path(model_path).suffix.lower() == ".onnx":
            return self.load_onnx_model(model_path)
        self.model = self._load_yolo_model(model_path, use_gpu=use_gpu)
        return self.model is not None

    def load_fire_smoke_model(self, model_path: str, use_gpu: bool = True):
        if Path(model_path).suffix.lower() == ".onnx":
            self.fire_smoke_model = self._load_onnx_detector(model_path)
            return self.fire_smoke_model is not None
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

    def _load_onnx_detector(self, model_path: str):
        if not ONNX_AVAILABLE:
            logger.warning("onnxruntime is not installed.")
            return None

        try:
            session = ort.InferenceSession(model_path, providers=["CPUExecutionProvider"])
            detector = OnnxDetector(session, model_path)
            logger.info("ONNX model loaded successfully: %s", model_path)
            return detector
        except Exception:
            logger.exception("Failed to load ONNX model: %s", model_path)
            return None

    def load_onnx_model(self, model_path: str):
        self.model = self._load_onnx_detector(model_path)
        return self.model is not None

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

    def _normalize_roi_center_for_crop(
        self,
        roi: Dict,
        roi_frame: np.ndarray,
        frame: np.ndarray,
        *,
        fallback_to_roi_center: bool = False,
    ) -> Dict:
        normalized = dict(roi)
        x = float(roi.get("x", 0) or 0)
        y = float(roi.get("y", 0) or 0)
        roi_height, roi_width = roi_frame.shape[:2]

        try:
            center_x = float(roi.get("center_x"))
            center_y = float(roi.get("center_y"))
        except (TypeError, ValueError):
            return normalized

        roi_center_x = float(roi_width) / 2.0
        roi_center_y = float(roi_height) / 2.0
        center_is_inside_local_roi = 0 <= center_x <= float(roi_width) and 0 <= center_y <= float(roi_height)
        center_is_inside_source_roi = (
            x <= center_x <= x + float(roi_width)
            and y <= center_y <= y + float(roi_height)
            and (x > 0 or y > 0)
        )
        center_matches_roi_origin = abs(center_x - x) <= 1.0 and abs(center_y - y) <= 1.0 and (x > 0 or y > 0)
        global_center_x = center_x - x
        global_center_y = center_y - y
        local_distance = float(np.hypot(center_x - roi_center_x, center_y - roi_center_y))
        global_distance = float(np.hypot(global_center_x - roi_center_x, global_center_y - roi_center_y))
        global_candidate_is_better = center_is_inside_source_roi and (
            not center_is_inside_local_roi
            or center_matches_roi_origin
            or global_distance + max(8.0, min(float(roi_width), float(roi_height)) * 0.08) < local_distance
        )
        if global_candidate_is_better:
            normalized["center_x"] = center_x - x
            normalized["center_y"] = center_y - y
            normalized["_center_coordinate_source"] = "global"
        else:
            normalized["_center_coordinate_source"] = "roi"
        if fallback_to_roi_center:
            normalized_center_x = float(normalized.get("center_x", roi_width / 2.0))
            normalized_center_y = float(normalized.get("center_y", roi_height / 2.0))
            edge_margin_x = max(4.0, float(roi_width) * 0.08)
            edge_margin_y = max(4.0, float(roi_height) * 0.08)
            center_is_near_edge = (
                normalized_center_x <= edge_margin_x
                or normalized_center_y <= edge_margin_y
                or normalized_center_x >= float(roi_width) - edge_margin_x
                or normalized_center_y >= float(roi_height) - edge_margin_y
            )
            if center_is_near_edge:
                normalized["center_x"] = roi_center_x
                normalized["center_y"] = roi_center_y
                normalized["_center_coordinate_source"] = "auto_roi_center"
        return normalized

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

    def _get_confirmation_window(self, category: str) -> int:
        mapping = {
            "fire": self.config.fire_confirmation_window,
            "smoke": self.config.smoke_confirmation_window,
            "water": self.config.water_confirmation_frames,
            "water_leak": self.config.water_confirmation_frames,
            "intrusion": self.config.intrusion_confirmation_window,
            "indicator": self.config.indicator_confirmation_window,
            "meter": self.config.meter_confirmation_window,
            "switch": self.config.indicator_confirmation_window,
        }
        required = self._get_required_confirmation_count(category)
        return max(required, int(mapping.get(category, required)))

    def _get_recovery_confirmation_count(self, category: str) -> int:
        mapping = {
            "fire": self.config.fire_recovery_frames,
            "smoke": self.config.smoke_recovery_frames,
            "water": self.config.water_recovery_frames,
            "water_leak": self.config.water_recovery_frames,
            "intrusion": self.config.intrusion_recovery_frames,
            "indicator": self.config.indicator_recovery_frames,
            "meter": self.config.meter_recovery_frames,
            "switch": self.config.indicator_recovery_frames,
        }
        return max(1, int(mapping.get(category, self.config.recovery_confirmation_frames)))

    def _get_detection_min_area_ratio(self, label: str, profile: Optional[Dict] = None) -> float:
        profile = profile if isinstance(profile, dict) else {}
        configured = profile.get(f"{label}_min_area_ratio")
        if configured is not None:
            try:
                return max(0.0, float(configured))
            except (TypeError, ValueError):
                pass
        if label == "fire":
            return max(0.0, float(getattr(self.config, "fire_min_area_ratio", 0.0) or 0.0))
        if label == "smoke":
            return max(0.0, float(getattr(self.config, "smoke_min_area_ratio", 0.0) or 0.0))
        return 0.0

    def _get_fire_smoke_threshold_profile(self, frame: np.ndarray) -> Tuple[str, Dict]:
        """Select a calibrated day/night profile from frame brightness without changing unconfigured cameras."""
        profiles = getattr(self.config, "fire_smoke_day_night_profiles", {})
        if not isinstance(profiles, dict) or not profiles.get("enabled"):
            return "default", {}

        try:
            threshold = float(profiles.get("night_brightness_threshold", 80.0))
        except (TypeError, ValueError):
            threshold = 80.0
        brightness = float(np.mean(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY))) if frame is not None and frame.size else 0.0
        profile_name = "night" if brightness < max(0.0, min(255.0, threshold)) else "day"
        profile = profiles.get(profile_name)
        return profile_name, dict(profile) if isinstance(profile, dict) else {}

    def _get_detection_confidence_threshold(self, label: str, profile: Optional[Dict] = None) -> float:
        profile = profile if isinstance(profile, dict) else {}
        configured = profile.get(f"{label}_confidence_threshold", profile.get("confidence_threshold"))
        if configured is not None:
            try:
                return max(0.0, min(1.0, float(configured)))
            except (TypeError, ValueError):
                pass
        return max(0.0, min(1.0, float(self.config.confidence_threshold)))

    def _update_confirmation_state(
        self,
        counts: Dict[str, int],
        recovery_counts: Dict[str, int],
        key: str,
        is_abnormal: bool,
        required_count: int,
        *,
        histories: Optional[Dict[str, deque]] = None,
        window_size: Optional[int] = None,
        recovery_required: Optional[int] = None,
    ) -> Tuple[int, bool]:
        recovery_required = max(
            1,
            int(recovery_required or self.config.recovery_confirmation_frames),
        )
        window_size = max(required_count, int(window_size or required_count))
        if histories is not None:
            history = histories.get(key)
            if history is None or history.maxlen != window_size:
                history = deque(list(history or [])[-window_size:], maxlen=window_size)
                histories[key] = history
            history.append(bool(is_abnormal))
            counts[key] = sum(1 for item in history if item)

        if is_abnormal:
            if histories is None:
                counts[key] = counts.get(key, 0) + 1
            recovery_counts[key] = 0
            count = counts[key]
            return count, count >= required_count

        recovery_counts[key] = recovery_counts.get(key, 0) + 1
        if recovery_counts[key] >= recovery_required:
            counts[key] = 0
            if histories is not None:
                histories.pop(key, None)
        return counts.get(key, 0), False

    def _build_quality_metadata(self, roi_frame: Optional[np.ndarray], force: bool = False) -> Optional[Dict]:
        if not (self.config.enable_roi_diagnostics or force):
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
        edge_density = float(np.mean(cv2.Canny(gray, 60, 120) > 0))

        dark_threshold = max(0.0, float(self.config.roi_dark_threshold))
        bright_threshold = min(255.0, max(dark_threshold + 1.0, float(self.config.roi_bright_threshold)))
        brightness_score = 1.0
        if mean_brightness < dark_threshold:
            brightness_score = max(0.0, mean_brightness / max(dark_threshold, 1.0))
        elif mean_brightness > bright_threshold:
            brightness_score = max(0.0, 1.0 - (mean_brightness - bright_threshold) / max(255.0 - bright_threshold, 1.0))
        exposure_score = 1.0 if bright_ratio <= 0.4 else max(0.0, 1.0 - (bright_ratio - 0.4) / 0.6)
        blur_threshold = max(0.0, float(self.config.roi_blur_threshold))
        sharpness_score = 1.0 if blur_threshold <= 0 else min(1.0, blur_score / blur_threshold)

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
        score = round(min(brightness_score, exposure_score, sharpness_score), 3)
        return {
            "quality_ok": quality_ok,
            "quality_status": status,
            "quality_score": score,
            "diagnostic_message": message,
            "mean_brightness": round(mean_brightness, 2),
            "bright_pixel_ratio": round(bright_ratio, 3),
            "blur_score": round(blur_score, 2),
            "edge_density": round(edge_density, 4),
        }

    @staticmethod
    def _roi_runtime_option(roi: Dict, key: str, default):
        if roi.get(key) is not None:
            return roi.get(key)
        nested = roi.get("config") or {}
        return nested.get(key, default) if isinstance(nested, dict) else default

    def _build_roi_quality_metadata(self, roi_frame: Optional[np.ndarray], roi: Dict) -> Optional[Dict]:
        motion_threshold = max(
            0.0,
            float(self._roi_runtime_option(roi, "motion_suppression_threshold", self.config.roi_motion_suppression_threshold) or 0.0),
        )
        occlusion_threshold = max(
            0.0,
            float(self._roi_runtime_option(roi, "occlusion_edge_density_threshold", self.config.roi_occlusion_edge_density_threshold) or 0.0),
        )
        metadata = self._build_quality_metadata(
            roi_frame,
            force=motion_threshold > 0 or occlusion_threshold > 0,
        )
        if metadata is None:
            return None
        if motion_threshold > 0 and self._current_motion_level >= motion_threshold:
            metadata.update(
                {
                    "quality_ok": False,
                    "quality_status": "camera_motion",
                    "diagnostic_message": "ROI recognition suppressed while camera motion exceeds the configured threshold.",
                    "motion_level": round(self._current_motion_level, 4),
                    "motion_suppression_threshold": motion_threshold,
                }
            )
        elif occlusion_threshold > 0 and float(metadata.get("edge_density", 0.0)) < occlusion_threshold:
            metadata.update(
                {
                    "quality_ok": False,
                    "quality_status": "occluded",
                    "diagnostic_message": "ROI has insufficient edge detail and is likely occluded.",
                    "occlusion_edge_density_threshold": occlusion_threshold,
                }
            )
        return metadata

    def _attach_roi_runtime_metadata(self, roi_result: Dict, quality_metadata: Optional[Dict]) -> Dict:
        roi_type = str(roi_result.get("roi_type", ""))
        quality_ok = True if quality_metadata is None else bool(quality_metadata["quality_ok"])
        if not quality_ok:
            # A bad image is evidence of lost recognition, never evidence of a
            # device fault. Only an explicitly configured unavailable rule may
            # alarm through the quality gate.
            for key in ("matched_rule", "rule_id", "rule_name", "rule_message", "rule_condition", "alarm_category"):
                roi_result.pop(key, None)
            roi_result.update(state="unavailable", value=None, is_abnormal=False, severity="info", quality_ok=False)
            collections = {"indicator": self.config.indicators, "meter": self.config.meters, "switch": self.config.switches}
            roi_config = next((item for item in collections.get(roi_type, [])
                               if str(item.get("id")) == str(roi_result.get("roi_id"))), {})
            roi_result = evaluate_roi_alarm_rules(roi_result, roi_config.get("alarm_rules", []))
        required_duration_seconds = self._get_required_roi_duration_seconds(roi_result)
        requires_runtime_gate = self._roi_requires_confirmation(roi_type) or required_duration_seconds > 0
        if not (requires_runtime_gate or self.config.enable_roi_diagnostics or quality_metadata is not None):
            return roi_result

        roi_id = str(roi_result.get("roi_id", ""))
        required_count = self._get_required_confirmation_count(roi_type)
        try:
            required_count = max(required_count, int(roi_result.get("required_confirmation_count_override", 1) or 1))
        except (TypeError, ValueError):
            pass
        rule = roi_result.get("matched_rule") or {}
        try:
            required_count = max(required_count, int(rule.get("confirmation_frames", 1) or 1))
        except (TypeError, ValueError, OverflowError):
            pass
        recognition_alarm = roi_result.get("rule_condition") == "unavailable"
        is_abnormal = bool(roi_result.get("is_abnormal")) and (quality_ok or recognition_alarm)

        runtime_key = f"{roi_type}:{roi_id}"
        quality_issue_count = 0
        calibration_recommended = False
        if quality_metadata is not None:
            if quality_ok:
                self._roi_quality_failure_counts.pop(runtime_key, None)
            else:
                quality_issue_count = self._roi_quality_failure_counts.get(runtime_key, 0) + 1
                self._roi_quality_failure_counts[runtime_key] = quality_issue_count
                calibration_recommended = quality_issue_count >= max(1, int(self.config.roi_quality_failure_frames))
        rule_key = f"{runtime_key}|{roi_result.get('rule_condition', '')}:{roi_result.get('rule_id', '')}" if rule else runtime_key
        previous_key = self._roi_active_rule_keys.get(runtime_key)
        if previous_key and previous_key != rule_key:
            for cache in (self._roi_confirmation_counts, self._roi_recovery_counts, self._roi_confirmation_histories,
                          self._roi_abnormal_started_at):
                cache.pop(previous_key, None)
        self._roi_active_rule_keys[runtime_key] = rule_key
        count, frame_confirmed = self._update_confirmation_state(
            self._roi_confirmation_counts,
            self._roi_recovery_counts,
            rule_key,
            is_abnormal,
            required_count,
            histories=self._roi_confirmation_histories,
            window_size=self._get_confirmation_window(roi_type),
            recovery_required=self._get_recovery_confirmation_count(roi_type),
        )
        if is_abnormal and required_duration_seconds > 0:
            now = time.monotonic()
            started_at = self._roi_abnormal_started_at.get(rule_key)
            if started_at is None:
                started_at = now
                self._roi_abnormal_started_at[rule_key] = started_at
            abnormal_duration_seconds = max(0.0, now - started_at)
        else:
            self._roi_abnormal_started_at.pop(rule_key, None)
            abnormal_duration_seconds = 0.0
        duration_confirmed = abnormal_duration_seconds >= required_duration_seconds
        confirmed = frame_confirmed and duration_confirmed

        roi_result.update(
            {
                "confirmed": bool(is_abnormal and confirmed),
                "confirmation_count": count if is_abnormal else 0,
                "required_confirmation_count": required_count,
                "confirmation_window": max(required_count, self._get_confirmation_window(roi_type)),
                "quality_ok": quality_ok,
                "quality_status": "normal" if quality_metadata is None else quality_metadata["quality_status"],
                "quality_score": 1.0 if quality_metadata is None else quality_metadata["quality_score"],
                "quality_issue_count": quality_issue_count,
                "required_quality_issue_count": max(1, int(self.config.roi_quality_failure_frames)),
                "calibration_recommended": calibration_recommended,
                "diagnostic_message": (quality_metadata or {}).get("diagnostic_message") or roi_result.get("diagnostic_message", ""),
            }
        )
        if quality_metadata:
            roi_result.update({
                key: quality_metadata[key]
                for key in ("mean_brightness", "bright_pixel_ratio", "blur_score", "edge_density", "motion_level", "motion_suppression_threshold", "occlusion_edge_density_threshold")
                if key in quality_metadata
            })

        if not quality_ok and not recognition_alarm:
            roi_result["is_abnormal"] = False
            roi_result["severity"] = "info"
            roi_result["state"] = "unavailable"

        if roi_type in {"indicator", "meter", "switch"} and is_roi_unreadable(roi_result):
            roi_result["recognition_available"] = False
            roi_result["value"] = None
            if roi_type == "meter":
                roi_result["meter_status"] = "unavailable"

        roi_result["operational_status"] = self._resolve_operational_status(roi_result, quality_ok)

        if required_duration_seconds > 0:
            roi_result.update(
                {
                    "required_duration_seconds": required_duration_seconds,
                    "abnormal_duration_seconds": round(abnormal_duration_seconds, 3),
                    "duration_confirmed": bool(is_abnormal and duration_confirmed),
                }
            )

        return roi_result

    def _get_required_roi_duration_seconds(self, roi_result: Dict) -> float:
        default_duration = (
            max(0.0, float(self.config.water_required_duration_seconds))
            if str((roi_result or {}).get("roi_type", "")).strip() in {"water", "water_leak"}
            else 0.0
        )
        rule = roi_result.get("matched_rule") if isinstance(roi_result, dict) else None
        if not isinstance(rule, dict):
            return default_duration
        try:
            return max(default_duration, float(rule.get("duration_seconds", 0) or 0))
        except (TypeError, ValueError):
            return default_duration

    def _roi_requires_confirmation(self, roi_type: str) -> bool:
        normalized = str(roi_type or "").strip()
        return normalized in {"indicator", "meter", "switch", "water", "water_leak"}

    @staticmethod
    def _resolve_operational_status(result: Dict, quality_ok: bool = True) -> str:
        if not quality_ok:
            return "quality_bad"
        state = str(result.get("state") or "").strip().lower()
        if state in {"unknown", "unavailable", "stale", "quality_bad", "communication_lost"}:
            return state
        if state in {"baseline_pending", "suppressed"}:
            return "unavailable"
        if bool(result.get("is_abnormal")):
            severity = str(result.get("severity") or "warning").strip().lower()
            return "critical" if severity in {"critical", "error", "emergency"} else "warning"
        return "normal"

    @staticmethod
    def _apply_roi_alarm_rules(roi_result: Dict, roi_config: Dict) -> Dict:
        rules = roi_config.get("alarm_rules") if isinstance(roi_config, dict) else None
        if not rules:
            return roi_result
        return evaluate_roi_alarm_rules(roi_result, rules)

    def _resolve_indicator_state(self, indicator: Dict, raw_state: str) -> str:
        """Return a stable indicator state, including configured blinking lamps."""
        if raw_state in {"unknown", "unavailable"}:
            return raw_state
        if not bool(indicator.get("blink_enabled", False)):
            return raw_state

        indicator_id = str(indicator.get("id") or indicator.get("name") or id(indicator))
        now = time.monotonic()
        history = self._indicator_state_histories.setdefault(indicator_id, deque())
        history.append((now, raw_state))
        try:
            frame_window = max(2, min(60, int(indicator.get("blink_window_frames", 15) or 15)))
        except (TypeError, ValueError):
            frame_window = 15
        while len(history) > frame_window:
            history.popleft()
        window_seconds = max(1.0, min(10.0, float(indicator.get("blink_window_seconds", 5.0) or 5.0)))
        while history and now - history[0][0] > window_seconds:
            history.popleft()

        transitions = []
        previous_state = None
        for timestamp, state in history:
            if previous_state is not None and state != previous_state:
                transitions.append(timestamp)
            previous_state = state

        if len(transitions) < 2:
            return raw_state

        elapsed = transitions[-1] - transitions[0]
        if elapsed <= 0:
            return raw_state
        frequency_hz = len(transitions) / (2.0 * elapsed)
        minimum_hz = max(0.1, float(indicator.get("blink_min_hz", 0.5) or 0.5))
        maximum_hz = max(minimum_hz, float(indicator.get("blink_max_hz", 5.0) or 5.0))
        return "blink" if minimum_hz <= frequency_hz <= maximum_hz else raw_state

    def _resolve_indicator_hysteresis_state(self, indicator: Dict, roi_frame: np.ndarray) -> str:
        indicator_id = str(indicator.get("id") or indicator.get("name") or id(indicator))
        lower = tuple(indicator.get("hsv_lower", (0, 0, 0)))
        upper = tuple(indicator.get("hsv_upper", (179, 255, 255)))
        calibrated = bool(indicator.get("hsv_calibrated", False))
        if not calibrated or (lower == (0, 0, 0) and upper == (179, 255, 255)):
            return "unknown"
        gray = cv2.cvtColor(roi_frame, cv2.COLOR_BGR2GRAY)
        minimum_brightness = float(indicator.get("quality_min_brightness", 0.0) or 0.0)
        maximum_bright_ratio = float(indicator.get("quality_max_bright_ratio", 1.0) or 1.0)
        blur_threshold = float(indicator.get("quality_blur_threshold", 0.0) or 0.0)
        if minimum_brightness > 0 and float(np.mean(gray)) < minimum_brightness:
            return "unknown"
        if maximum_bright_ratio < 1.0 and float(np.mean(gray >= 245)) > maximum_bright_ratio:
            return "unknown"
        if blur_threshold > 0 and float(cv2.Laplacian(gray, cv2.CV_64F).var()) < blur_threshold:
            return "unknown"
        try:
            on_threshold = float(indicator.get("brightness_on_threshold", indicator.get("brightness_min", 0.0)) or 0.0)
        except (TypeError, ValueError):
            on_threshold = float(indicator.get("brightness_min", 0.0) or 0.0)
        try:
            off_threshold = float(indicator.get("brightness_off_threshold", max(0.0, on_threshold - 20.0)) or 0.0)
        except (TypeError, ValueError):
            off_threshold = max(0.0, on_threshold - 20.0)
        off_threshold = min(on_threshold, max(0.0, off_threshold))
        options = {
            "hsv_range": (lower, upper),
            "ratio_threshold": float(indicator.get("ratio_threshold", 0.01) or 0.01),
            "active_region_shape": str(indicator.get("active_region_shape", "ellipse") or "ellipse"),
            "active_region_ratio": float(indicator.get("active_region_ratio", 0.8) or 0.8),
        }
        previous = self._indicator_hysteresis_states.get(indicator_id, "off")
        if previous == "on":
            stable = detect_indicator_state(roi_frame, brightness_min=off_threshold, **options)
        else:
            stable = detect_indicator_state(roi_frame, brightness_min=on_threshold, **options)
        self._indicator_hysteresis_states[indicator_id] = stable
        return stable

    def _build_indicator_roi_result(self, indicator: Dict, value: float, state: str) -> Dict:
        threshold_min = self._normalize_optional_float(indicator.get("threshold_min"))
        threshold_max = self._normalize_optional_float(indicator.get("threshold_max"))
        normal_state = str(indicator.get("normal_state", "")).strip()
        threshold_abnormal = self._threshold_violation(value, threshold_min, threshold_max) is not None
        state_abnormal = bool(normal_state) and state != normal_state
        is_abnormal = threshold_abnormal or state_abnormal
        result = {
            "roi_id": indicator.get("id"),
            "roi_name": indicator.get("name") or indicator.get("id"),
            "roi_type": "indicator",
            "value": float(value),
            "threshold_min": threshold_min,
            "threshold_max": threshold_max,
            "is_abnormal": is_abnormal,
            "severity": (
                str(indicator.get("alarm_severity") or "warning").strip() or "warning"
                if is_abnormal
                else "normal"
            ),
            "state": state,
        }
        if normal_state:
            result["normal_state"] = normal_state
        if "abnormal_confirmation_frames" in indicator:
            result["required_confirmation_count_override"] = max(
                1,
                int(indicator.get("abnormal_confirmation_frames", 3) or 3),
            )
        if state in {"unknown", "unavailable"}:
            result.update(
                {
                    "is_abnormal": False,
                    "severity": "info",
                    "diagnostic_message": "Indicator HSV calibration or image quality is insufficient for a reliable state.",
                }
            )
        return result

    @staticmethod
    def _format_display_value(value: float, precision: int) -> str:
        precision = max(0, min(6, int(precision)))
        return f"{float(value):.{precision}f}"

    def _build_meter_roi_result(self, meter: Dict, value: float, reading: Optional[Dict] = None) -> Dict:
        threshold_min = self._normalize_optional_float(meter.get("threshold_min"))
        threshold_max = self._normalize_optional_float(meter.get("threshold_max"))
        normal_min = self._normalize_optional_float(meter.get("normal_min"))
        normal_max = self._normalize_optional_float(meter.get("normal_max"))
        warning_min = self._normalize_optional_float(meter.get("warning_min"))
        warning_max = self._normalize_optional_float(meter.get("warning_max"))
        value = float(value)

        has_normal_band = normal_min is not None or normal_max is not None
        if has_normal_band:
            is_low = normal_min is not None and value < normal_min
            is_high = normal_max is not None and value > normal_max
            is_abnormal = is_low or is_high
            outer_min = warning_min if warning_min is not None else threshold_min
            outer_max = warning_max if warning_max is not None else threshold_max
            severe = (
                (outer_min is not None and value < outer_min)
                or (outer_max is not None and value > outer_max)
            )
            severity = "critical" if severe else ("warning" if is_abnormal else "normal")
            result_threshold_min = outer_min
            result_threshold_max = outer_max
        else:
            is_low = threshold_min is not None and value < threshold_min
            is_high = threshold_max is not None and value > threshold_max
            is_abnormal = is_low or is_high
            severity = self._classify_meter_severity(value, threshold_min, threshold_max)
            result_threshold_min = threshold_min
            result_threshold_max = threshold_max

        state = "normal"
        if is_low:
            state = "low"
        elif is_high:
            state = "high"
        result = {
            "roi_id": meter.get("id"),
            "roi_name": meter.get("name") or meter.get("id"),
            "roi_type": "meter",
            "value": value,
            "threshold_min": result_threshold_min,
            "threshold_max": result_threshold_max,
            "is_abnormal": is_abnormal,
            "severity": severity,
            "state": state,
            "meter_status": "critical" if severity == "critical" else ("warning" if is_abnormal else "normal"),
            "state_machine_version": "meter-status-v1",
        }
        if has_normal_band:
            result.update(
                {
                    "normal_min": normal_min,
                    "normal_max": normal_max,
                    "warning_min": warning_min,
                    "warning_max": warning_max,
                }
            )
        if "display_precision" in meter or isinstance(reading, dict):
            display_precision = int(meter.get("display_precision", 0) or 0)
            result["display_value"] = self._format_display_value(value, display_precision)
            result["display_precision"] = display_precision
        if isinstance(reading, dict):
            result.update(
                {
                    "raw_text": reading.get("raw_text", ""),
                    "raw_value": reading.get("raw_value"),
                    "adjusted_value": reading.get("adjusted_value", value),
                    "digital_decimal_places": reading.get("decimal_places"),
                    "display_precision": reading.get("display_precision", result.get("display_precision", 0)),
                    "decimal_precision_source": reading.get("decimal_precision_source", ""),
                    "digital_scale": reading.get("scale"),
                    "digital_offset": reading.get("offset"),
                    "digital_polarity": reading.get("polarity"),
                    "recognition_source": reading.get("recognition_source"),
                    "ocr_text": reading.get("ocr_text", ""),
                    "ocr_confidence": reading.get("ocr_confidence"),
                    "ocr_backend": reading.get("ocr_backend", ""),
                    "ocr_accepted": reading.get("ocr_accepted"),
                    "ocr_min_confidence": reading.get("ocr_min_confidence"),
                    "ocr_rejected_reason": reading.get("ocr_rejected_reason", ""),
                    "pointer_angle": reading.get("pointer_angle"),
                    "pointer_confidence": reading.get("pointer_confidence"),
                    "pointer_min_confidence": reading.get("pointer_min_confidence"),
                    "pointer_rejected_reason": reading.get("pointer_rejected_reason", ""),
                    "pointer_confidence_components": reading.get("pointer_confidence_components", {}),
                    "pointer_color_score": reading.get("pointer_color_score"),
                    "pointer_radial_continuity_score": reading.get("pointer_radial_continuity_score"),
                    "pointer_length_score": reading.get("pointer_length_score"),
                    "pointer_center_consistency_score": reading.get("pointer_center_consistency_score"),
                    "pointer_backend": reading.get("pointer_backend", ""),
                    "pointer_detection_method": reading.get("pointer_detection_method", ""),
                    "needle_hsv_range_too_broad": reading.get("needle_hsv_range_too_broad", False),
                    "angle_mapping": reading.get("angle_mapping", ""),
                    "pointer_tip_x": reading.get("pointer_tip_x"),
                    "pointer_tip_y": reading.get("pointer_tip_y"),
                    "center_x": reading.get("center_x"),
                    "center_y": reading.get("center_y"),
                    "center_coordinate_source": reading.get("center_coordinate_source", ""),
                    "diagnostic_message": reading.get("diagnostic_message", ""),
                    "fields": reading.get("fields", {}),
                    "primary_field": reading.get("primary_field", ""),
                }
            )
            if reading.get("meter_rejected_raw_text"):
                result["meter_rejected_raw_text"] = reading["meter_rejected_raw_text"]
        return result

    def _meter_stability_key(self, meter: Dict) -> str:
        return str(meter.get("id") or meter.get("name") or id(meter))

    def _meter_stability_window(self, meter: Dict) -> int:
        try:
            value = int(meter.get("meter_stability_window", 5) or 5)
        except (TypeError, ValueError):
            value = 5
        return max(1, min(15, value))

    def _meter_hold_last_good_frames(self, meter: Dict) -> int:
        try:
            raw = meter.get("meter_hold_last_good_frames", 3)
            value = int(3 if raw is None else raw)
        except (TypeError, ValueError):
            value = 3
        return max(0, min(30, value))

    def _meter_max_delta(self, meter: Dict) -> Optional[float]:
        raw_value = meter.get("meter_max_delta")
        if raw_value is None:
            raw_value = meter.get("meter_max_change")
        if raw_value in (None, ""):
            return None
        try:
            value = float(raw_value)
        except (TypeError, ValueError):
            return None
        return value if value > 0 else None

    def _meter_max_change_ratio(self, meter: Dict) -> Optional[float]:
        raw_value = meter.get("meter_max_change_ratio")
        if raw_value is None:
            raw_value = meter.get("meter_change_ratio")
        if raw_value in (None, ""):
            return None
        try:
            value = float(raw_value)
        except (TypeError, ValueError):
            return None
        return value if value > 0 else None

    @staticmethod
    def _meter_positive_float(meter: Dict, key: str) -> Optional[float]:
        try:
            value = float(meter.get(key))
        except (TypeError, ValueError):
            return None
        return value if value > 0 else None

    def _reject_meter_mad_outlier_if_needed(
        self,
        meter: Dict,
        value: float,
        reading: Optional[Dict],
    ) -> Optional[Tuple[float, Optional[Dict], Dict]]:
        multiplier = self._meter_positive_float(meter, "meter_mad_multiplier")
        min_delta = self._meter_positive_float(meter, "meter_mad_min_delta")
        if multiplier is None or min_delta is None:
            return None

        key = self._meter_stability_key(meter)
        history = self._meter_value_histories.get(key)
        last_good = self._meter_last_good.get(key)
        if history is None or len(history) < 3 or not last_good:
            return None

        values = np.asarray(history, dtype=float)
        median = float(np.median(values))
        mad = float(np.median(np.abs(values - median)))
        robust_sigma = mad * 1.4826
        allowed_delta = max(min_delta, multiplier * robust_sigma)
        delta = abs(float(value) - median)
        if delta <= allowed_delta:
            return None

        held_value = float(last_good["value"])
        held_reading = dict(last_good.get("reading") or {})
        held_reading["value"] = held_value
        held_reading["adjusted_value"] = held_value
        held_reading["meter_rejected_raw_text"] = str(reading.get("raw_text") or "") if isinstance(reading, dict) else ""
        self._meter_hold_counts[key] = self._meter_hold_counts.get(key, 0) + 1
        return (
            held_value,
            held_reading,
            {
                "meter_value_status": "rejected_mad_outlier",
                "meter_rejected_value": float(value),
                "meter_last_good_value": held_value,
                "meter_history_median": median,
                "meter_history_mad": mad,
                "meter_allowed_delta": allowed_delta,
            },
        )

    def _reject_meter_spike_if_needed(
        self,
        meter: Dict,
        value: float,
        reading: Optional[Dict],
    ) -> Optional[Tuple[float, Optional[Dict], Dict]]:
        max_delta = self._meter_max_delta(meter)
        max_ratio = self._meter_max_change_ratio(meter)
        if max_delta is None and max_ratio is None:
            return None

        key = self._meter_stability_key(meter)
        last_good = self._meter_last_good.get(key)
        if not last_good:
            return None

        last_value = float(last_good["value"])
        delta = abs(float(value) - last_value)
        ratio = delta / max(abs(last_value), 1e-6)
        exceeded_delta = max_delta is not None and delta > max_delta
        exceeded_ratio = max_ratio is not None and ratio > max_ratio
        if not (exceeded_delta or exceeded_ratio):
            return None

        held_reading = dict(last_good.get("reading") or {})
        held_reading["value"] = last_value
        held_reading["adjusted_value"] = last_value
        held_reading["meter_rejected_raw_text"] = str(reading.get("raw_text") or "") if isinstance(reading, dict) else ""
        diagnostic = str(held_reading.get("diagnostic_message") or "")
        spike_message = (
            f"Meter reading spike rejected: candidate={float(value):g}, last_good={last_value:g}, "
            f"delta={delta:g}, ratio={ratio:.3f}."
        )
        held_reading["diagnostic_message"] = f"{diagnostic} {spike_message}".strip()
        self._meter_hold_counts[key] = self._meter_hold_counts.get(key, 0) + 1
        return (
            last_value,
            held_reading,
            {
                "meter_value_status": "rejected_spike",
                "meter_rejected_value": float(value),
                "meter_last_good_value": last_value,
                "meter_value_delta": float(delta),
                "meter_value_change_ratio": float(ratio),
            },
        )

    def _stabilize_meter_value(self, meter: Dict, value: float, reading: Optional[Dict]) -> Tuple[float, Optional[Dict], Dict]:
        rejected_mad_outlier = self._reject_meter_mad_outlier_if_needed(meter, float(value), reading)
        if rejected_mad_outlier is not None:
            return rejected_mad_outlier
        rejected_spike = self._reject_meter_spike_if_needed(meter, float(value), reading)
        if rejected_spike is not None:
            return rejected_spike

        key = self._meter_stability_key(meter)
        window_size = self._meter_stability_window(meter)
        history = self._meter_value_histories.setdefault(key, deque(maxlen=window_size))
        instant_value = float(value)
        history.append(instant_value)
        self._meter_hold_counts[key] = 0

        stabilized_value = instant_value
        metadata: Dict = {}
        if len(history) >= 3:
            stabilized_value = float(np.median(np.array(history, dtype=float)))
            metadata = {
                "meter_instant_value": instant_value,
                "meter_value_status": "stable_median",
                "meter_stability_window": len(history),
            }

        stabilized_reading = dict(reading) if isinstance(reading, dict) else reading
        if isinstance(stabilized_reading, dict):
            stabilized_reading["value"] = stabilized_value
            stabilized_reading["adjusted_value"] = stabilized_value

        self._meter_last_good[key] = {
            "value": stabilized_value,
            "observed_at": time.monotonic(),
            "reading": dict(stabilized_reading) if isinstance(stabilized_reading, dict) else None,
        }
        return stabilized_value, stabilized_reading, metadata

    def _held_last_good_meter_value(self, meter: Dict) -> Optional[Tuple[float, Optional[Dict], Dict]]:
        key = self._meter_stability_key(meter)
        last_good = self._meter_last_good.get(key)
        if not last_good:
            return None
        hold_limit = self._meter_hold_last_good_frames(meter)
        if hold_limit <= 0:
            self._clear_meter_reading_history(meter)
            return None
        hold_count = self._meter_hold_counts.get(key, 0) + 1
        self._meter_hold_counts[key] = hold_count
        reading = dict(last_good.get("reading") or {})
        reading["value"] = float(last_good["value"])
        reading["adjusted_value"] = float(last_good["value"])
        diagnostic = str(reading.get("diagnostic_message") or "")
        hold_message = f"Meter temporarily unreadable; holding last good value for {hold_count} frame(s)."
        reading["diagnostic_message"] = f"{diagnostic} {hold_message}".strip()
        return (
            float(last_good["value"]),
            reading,
            {
                "meter_value_status": "held_last_good",
                "meter_hold_frames": hold_count,
            },
        )

    def _inject_digital_meter_runtime_context(self, meter: Dict, meter_config: Dict) -> Dict:
        enriched = dict(meter_config)
        key = self._meter_stability_key(meter)

        history = self._meter_value_histories.get(key)
        if history:
            recent_value = history[-1]
            if recent_value is not None:
                enriched["_history_text"] = f"{float(recent_value):g}"

        last_good = self._meter_last_good.get(key)
        if last_good:
            last_good_value = last_good.get("value")
            if last_good_value is not None:
                enriched["_last_good_value"] = float(last_good_value)
            last_good_reading = last_good.get("reading") or {}
            last_good_text = str(last_good_reading.get("raw_text") or "").strip()
            if last_good_text:
                enriched["_history_text"] = last_good_text

        return enriched

    @staticmethod
    def _apply_meter_perspective(
        roi_frame: np.ndarray,
        meter: Dict,
    ) -> Tuple[np.ndarray, bool, Optional[np.ndarray]]:
        points = meter.get("perspective_points") or []
        try:
            validate_meter_perspective(meter)
        except ValueError:
            return roi_frame, False, None
        if not isinstance(points, list) or len(points) != 4 or roi_frame is None or roi_frame.size == 0:
            return roi_frame, False, None
        height, width = roi_frame.shape[:2]
        try:
            source = np.asarray([[float(point["x"]), float(point["y"])] for point in points], dtype=np.float32)
        except (TypeError, ValueError, KeyError):
            return roi_frame, False, None
        if float(np.max(np.abs(source))) <= 1.0:
            source[:, 0] *= width
            source[:, 1] *= height
        # The four points are dial corners. Rectifying them onto a square makes a
        # physical circular dial circular again before pointer geometry is scored.
        side = max(2, min(width, height))
        destination = np.asarray([[0, 0], [side - 1, 0], [side - 1, side - 1], [0, side - 1]], dtype=np.float32)
        try:
            transform = cv2.getPerspectiveTransform(source, destination)
            return cv2.warpPerspective(roi_frame, transform, (side, side)), True, transform
        except cv2.error:
            return roi_frame, False, None

    @staticmethod
    def _transform_meter_calibration_for_perspective(
        meter: Dict,
        source_shape: Tuple[int, int],
        transform: Optional[np.ndarray],
        output_shape: Tuple[int, int],
    ) -> Dict:
        if transform is None:
            return meter
        source_height, source_width = source_shape
        output_height, output_width = output_shape
        transformed = dict(meter)
        raw_x = meter.get("center_x")
        raw_y = meter.get("center_y")
        try:
            center_x = float(raw_x)
            center_y = float(raw_y)
        except (TypeError, ValueError):
            return transformed

        if 0.0 <= center_x <= 1.0 and 0.0 <= center_y <= 1.0:
            center_x *= source_width
            center_y *= source_height
        elif not (0.0 <= center_x < source_width and 0.0 <= center_y < source_height):
            center_x -= float(meter.get("x", 0) or 0)
            center_y -= float(meter.get("y", 0) or 0)

        point = np.asarray([[[center_x, center_y]]], dtype=np.float32)
        transformed_point = cv2.perspectiveTransform(point, transform)[0][0]
        transformed["center_x"] = float(transformed_point[0])
        transformed["center_y"] = float(transformed_point[1])
        raw_radius = meter.get("dial_radius")
        try:
            radius = float(raw_radius)
        except (TypeError, ValueError):
            radius = 0.0
        if radius > 0.0:
            transformed["dial_radius"] = radius * min(output_width / source_width, output_height / source_height)
        return transformed

    def _clear_meter_reading_history(self, meter: Dict) -> None:
        key = self._meter_stability_key(meter)
        for cache in (self._meter_value_histories, self._meter_last_good, self._meter_hold_counts):
            cache.pop(key, None)

    def _attach_meter_stability_metadata(self, roi_result: Dict, metadata: Dict, meter: Dict) -> Dict:
        if metadata:
            roi_result.update(metadata)
        if metadata.get("meter_value_status") in {"held_last_good", "rejected_spike", "rejected_mad_outlier"}:
            key = self._meter_stability_key(meter)
            reference = self._meter_last_good.get(key) or {}
            count = self._meter_hold_counts.get(key, 0)
            limit = self._meter_hold_last_good_frames(meter)
            expired = limit <= 0 or count > limit
            reason = ("当前仪表未识别到读数" if metadata["meter_value_status"] == "held_last_good"
                      else "当前读数突变，已被稳定性规则拒绝")
            roi_result.update(value=None, adjusted_value=None, raw_value=None, display_value="", raw_text="", ocr_text="",
                              fields={}, recognition_available=False, state="unavailable", meter_status="unavailable",
                              is_abnormal=False, severity="info", meter_hold_frames=count,
                              meter_reference_value=None if expired else reference.get("value", metadata.get("meter_last_good_value")),
                              meter_reference_only=True, meter_reference_expired=expired,
                              meter_reference_limit_frames=limit,
                              meter_reference_age_seconds=(round(max(0.0, time.monotonic() - reference["observed_at"]), 3)
                                                           if reference.get("observed_at") is not None else None),
                              diagnostic_message=f"{reason}；历史值仅供参考，不作为当前读数或设备正常依据。")
            for field in ("pointer_angle", "pointer_confidence", "pointer_tip_x", "pointer_tip_y"):
                roi_result.pop(field, None)
            if expired:
                roi_result.pop("meter_last_good_value", None)
                self._clear_meter_reading_history(meter)
        return roi_result

    def _build_meter_unavailable_roi_result(self, meter: Dict, diagnostic_override: str = "") -> Dict:
        meter_type = str(meter.get("meter_type", "analog") or "analog").strip().lower()
        diagnostic_message = diagnostic_override or (
            "Digital meter value was not recognized. Check the ROI box, display polarity, "
            "decimal places, glare, or focus."
            if meter_type == "digital"
            else "Meter pointer was not recognized. Check the ROI box, center point, "
            "angle range, scale range, or needle_hsv_lower/upper calibration."
        )
        return {
            "roi_id": meter.get("id"),
            "roi_name": meter.get("name") or meter.get("id"),
            "roi_type": "meter",
            "value": None,
            "threshold_min": self._normalize_optional_float(meter.get("threshold_min")),
            "threshold_max": self._normalize_optional_float(meter.get("threshold_max")),
            "is_abnormal": False,
            "severity": "info",
            "state": "unavailable",
            "meter_status": "unavailable",
            "state_machine_version": "meter-status-v1",
            "diagnostic_message": diagnostic_message,
        }

    @staticmethod
    def _meter_resolution_diagnostic(meter: Dict, roi_frame: np.ndarray) -> str:
        height, width = roi_frame.shape[:2]
        min_width = max(0, int(meter.get("min_roi_width_px", 0) or 0))
        min_height = max(0, int(meter.get("min_roi_height_px", 0) or 0))
        if min_width > 0 and width < min_width or min_height > 0 and height < min_height:
            return (
                f"Meter ROI resolution {width}x{height} is below the configured minimum "
                f"{min_width}x{min_height}; configure a dedicated close-up camera before using this reading."
            )
        if bool(meter.get("closeup_required", False)) and not str(meter.get("dedicated_closeup_camera_id") or "").strip():
            return "This meter requires a dedicated close-up camera, but dedicated_closeup_camera_id is not configured."
        return ""

    @staticmethod
    def _indicator_resolution_diagnostic(indicator: Dict, roi_frame: np.ndarray) -> str:
        """Fail closed when an indicator ROI is too small for a reliable read."""
        height, width = roi_frame.shape[:2]
        min_width = max(0, int(indicator.get("min_roi_width_px", 0) or 0))
        min_height = max(0, int(indicator.get("min_roi_height_px", 0) or 0))
        if (min_width > 0 and width < min_width) or (min_height > 0 and height < min_height):
            return (
                f"Indicator ROI resolution {width}x{height} is below the configured minimum "
                f"{min_width}x{min_height}; configure a fixed close-up camera before using this state."
            )
        if bool(indicator.get("closeup_required", False)) and not str(
            indicator.get("dedicated_closeup_camera_id") or ""
        ).strip():
            return "This indicator requires a dedicated close-up camera, but dedicated_closeup_camera_id is not configured."
        return ""

    def _build_indicator_unavailable_roi_result(
        self,
        indicator: Dict,
        diagnostic_override: str = "",
    ) -> Dict:
        return {
            "roi_id": indicator.get("id"),
            "roi_name": indicator.get("name") or indicator.get("id"),
            "roi_type": "indicator",
            "value": None,
            "threshold_min": self._normalize_optional_float(indicator.get("threshold_min")),
            "threshold_max": self._normalize_optional_float(indicator.get("threshold_max")),
            "is_abnormal": False,
            "severity": "info",
            "state": "unavailable",
            "state_label": "Unavailable",
            "diagnostic_message": diagnostic_override or "Indicator ROI is unavailable for reliable recognition.",
        }

    @staticmethod
    def _meter_configuration_diagnostic(meter: Dict) -> str:
        meter_type = str(meter.get("meter_type", "analog") or "analog").strip().lower()
        if meter_type == "digital" and not meter.get("sub_displays") and bool(meter.get("digital_display_crop_required", True)):
            crop = (
                float(meter.get("digital_display_crop_x", 0.0) or 0.0),
                float(meter.get("digital_display_crop_y", 0.0) or 0.0),
                float(meter.get("digital_display_crop_width", 1.0) or 1.0),
                float(meter.get("digital_display_crop_height", 1.0) or 1.0),
            )
            if crop[0] <= 0.0 and crop[1] <= 0.0 and crop[2] >= 1.0 and crop[3] >= 1.0:
                return "Digital display crop is required. Configure a display-only crop; full-device OCR is disabled."
        return ""

    def _build_switch_roi_result(self, switch: Dict, detection: Dict) -> Dict:
        state = str(detection.get("state", "")).strip()
        state_label = str(detection.get("state_label") or state or "").strip()
        normal_state = str(switch.get("normal_state", "")).strip()
        confidence = float(detection.get("confidence", 0.0))
        raw_confidence_margin = detection.get("confidence_margin")
        confidence_margin = float(raw_confidence_margin) if raw_confidence_margin is not None else 1.0
        configured_min_confidence = switch.get("min_confidence")
        try:
            min_confidence = max(0.0, min(1.0, float(configured_min_confidence))) if configured_min_confidence is not None else None
        except (TypeError, ValueError):
            min_confidence = None
        try:
            configured_min_margin = switch.get("min_confidence_margin")
            min_confidence_margin = (
                max(0.0, min(1.0, float(configured_min_margin)))
                if configured_min_margin is not None
                else None
            )
        except (TypeError, ValueError):
            min_confidence_margin = None
        is_uncertain = (
            (min_confidence is not None and confidence < min_confidence)
            or (min_confidence_margin is not None and confidence_margin < min_confidence_margin)
        )
        if is_uncertain:
            state = "unknown"
            state_label = "Unknown"
        is_abnormal = not is_uncertain and bool(normal_state) and state != normal_state
        severity = "normal"
        if is_abnormal:
            severity = str(switch.get("alarm_severity") or "warning").strip() or "warning"
        value = detection.get("angle")
        if value is None:
            value = float(detection.get("confidence", 0.0))
        result = {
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
            "confidence": confidence,
        }
        if raw_confidence_margin is not None or min_confidence_margin is not None:
            result["confidence_margin"] = confidence_margin
        for key in (
            "geometry", "allowed_angle_range", "electrical_sensor_id", "electrical_raw_value",
            "electrical_state", "electrical_quality", "visual_state", "electrical_visual_match",
            "electrical_override", "state_confirmation_pending", "state_confirmation_window",
            "state_confirmation_required", "state_confirmation_matches", "state_hold_pending",
            "state_hold_seconds", "state_hold_elapsed_seconds",
        ):
            if key in detection:
                result[key] = detection[key]
        if detection.get("diagnostic_message"):
            result["diagnostic_message"] = str(detection["diagnostic_message"])
        if is_uncertain:
            reasons = []
            if min_confidence is not None and confidence < min_confidence:
                reasons.append(f"confidence {confidence:.3f} is below the configured minimum {min_confidence:.3f}")
            if min_confidence_margin is not None and confidence_margin < min_confidence_margin:
                reasons.append(
                    f"confidence margin {confidence_margin:.3f} is below the configured minimum {min_confidence_margin:.3f}"
                )
            result["diagnostic_message"] = f"Switch classification is uncertain: {'; '.join(reasons)}."
        return result

    def _apply_switch_state_hold(self, switch: Dict, detection: Dict) -> Dict:
        """Require a newly observed selector state to remain stable before accepting it."""
        try:
            hold_seconds = max(0.0, float(switch.get("state_hold_seconds", 0.0) or 0.0))
        except (TypeError, ValueError):
            hold_seconds = 0.0
        state = str(detection.get("state", "")).strip()
        key = str(switch.get("id") or switch.get("name") or id(switch))
        if hold_seconds <= 0 or not state:
            return detection
        now = time.monotonic()
        runtime = self._switch_state_holds.get(key)
        if runtime is None:
            self._switch_state_holds[key] = {"stable": state, "candidate": "", "started_at": now}
            return detection
        if state == runtime.get("stable"):
            runtime["candidate"] = ""
            runtime["started_at"] = now
            return detection
        if state != runtime.get("candidate"):
            runtime["candidate"] = state
            runtime["started_at"] = now
        elapsed = max(0.0, now - float(runtime.get("started_at", now)))
        if elapsed >= hold_seconds:
            runtime["stable"] = state
            runtime["candidate"] = ""
            return detection
        held = dict(detection)
        held.update(
            {
                "state": "unknown",
                "state_label": "Unknown",
                "state_hold_pending": True,
                "state_hold_seconds": hold_seconds,
                "state_hold_elapsed_seconds": round(elapsed, 3),
                "diagnostic_message": "Switch state change is pending the configured stability hold.",
            }
        )
        return held

    def _apply_switch_frame_confirmation(self, switch: Dict, detection: Dict) -> Dict:
        try:
            window = max(1, min(30, int(switch.get("state_confirmation_window", 1) or 1)))
            required = max(1, min(window, int(switch.get("state_confirmation_required", 1) or 1)))
        except (TypeError, ValueError):
            return detection
        state = str(detection.get("state") or "").strip()
        if not state or state in {"unknown", "unavailable"} or required <= 1:
            return detection
        key = str(switch.get("id") or switch.get("name") or id(switch))
        runtime = self._switch_state_confirmations.get(key)
        if runtime is None:
            self._switch_state_confirmations[key] = {"stable": state, "history": deque([state], maxlen=window)}
            return detection
        history = runtime.setdefault("history", deque(maxlen=window))
        if history.maxlen != window:
            history = deque(history, maxlen=window)
            runtime["history"] = history
        history.append(state)
        if state == runtime.get("stable"):
            return detection
        matches = sum(1 for item in history if item == state)
        if matches >= required:
            runtime["stable"] = state
            history.clear()
            history.append(state)
            return detection
        pending = dict(detection)
        pending.update(
            {
                "state": "unknown",
                "state_label": "Unknown",
                "state_confirmation_pending": True,
                "state_confirmation_window": window,
                "state_confirmation_required": required,
                "state_confirmation_matches": matches,
                "diagnostic_message": "Switch state change is pending frame confirmation.",
            }
        )
        return pending

    def _apply_switch_electrical_state(self, switch: Dict, detection: Dict) -> Dict:
        sensor_id = str(switch.get("electrical_sensor_id") or "").strip()
        if not sensor_id or self.electrical_state_provider is None:
            return detection
        try:
            sample = self.electrical_state_provider(sensor_id)
        except Exception:
            return detection
        if sample is None:
            return detection
        if isinstance(sample, dict):
            raw_value = sample.get("value")
            quality = str(sample.get("quality") or "good").lower()
        else:
            raw_value = sample
            quality = "good"
        if quality not in {"good", "online", "valid"}:
            return detection
        state_map = switch.get("electrical_state_map") or {}
        electrical_state = str(state_map.get(str(raw_value), "")).strip() if isinstance(state_map, dict) else ""
        if not electrical_state:
            return detection
        visual_state = str(detection.get("state") or "").strip()
        enriched = dict(detection)
        enriched.update(
            {
                "electrical_sensor_id": sensor_id,
                "electrical_raw_value": raw_value,
                "electrical_state": electrical_state,
                "electrical_quality": quality,
                "visual_state": visual_state,
                "electrical_visual_match": visual_state in {"", "unknown", electrical_state},
            }
        )
        if bool(switch.get("electrical_preferred", True)):
            enriched.update(
                {
                    "state": electrical_state,
                    "state_label": electrical_state,
                    "confidence": 1.0,
                    "confidence_margin": 1.0,
                    "electrical_override": True,
                }
            )
            if visual_state not in {"", "unknown", electrical_state}:
                enriched["diagnostic_message"] = "Electrical auxiliary contact overrides a conflicting visual switch state."
        return enriched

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
        wet_change_ratio: Optional[float] = None,
        dual_baseline_ready: bool = False,
    ) -> Dict:
        threshold = float(
            self._get_water_roi_option(
                water_roi,
                "change_ratio_threshold",
                DEFAULT_WATER_LEAK_CHANGE_RATIO_THRESHOLD,
            )
            or DEFAULT_WATER_LEAK_CHANGE_RATIO_THRESHOLD
        )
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
            "dual_baseline_ready": bool(dual_baseline_ready),
            "wet_baseline_change_ratio": None if wet_change_ratio is None else float(wet_change_ratio),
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

    def _evaluate_water_leak_rois(
        self,
        frame: np.ndarray,
        *,
        motion_detected: bool = False,
        motion_level: float = 0.0,
    ) -> List[Dict]:
        results: List[Dict] = []

        for water_roi in self.config.water_leak_rois:
            roi_frame = self._crop_roi(frame, water_roi)
            quality_metadata = self._build_roi_quality_metadata(roi_frame, water_roi)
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
                                "threshold_max": float(
                                    self._get_water_roi_option(
                                        water_roi,
                                        "change_ratio_threshold",
                                        DEFAULT_WATER_LEAK_CHANGE_RATIO_THRESHOLD,
                                    )
                                    or DEFAULT_WATER_LEAK_CHANGE_RATIO_THRESHOLD
                                ),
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
            motion_suppression_threshold = max(
                0.0,
                float(self._get_water_roi_option(water_roi, "motion_suppression_threshold", 0.0) or 0.0),
            )
            if motion_suppression_threshold > 0 and float(motion_level) >= motion_suppression_threshold:
                roi_result = self._build_water_leak_roi_result(
                    water_roi,
                    0.0,
                    baseline_ready=roi_id in self._water_reference_frames,
                    baseline_status="motion_suppressed",
                    baseline_message="Water-leak evaluation is suppressed while scene motion is above the configured limit.",
                )
                roi_result = self._attach_roi_runtime_metadata(roi_result, quality_metadata)
                roi_result.update(
                    {
                        "is_abnormal": False,
                        "severity": "info",
                        "state": "suppressed",
                        "state_label": "Suppressed",
                        "motion_detected": bool(motion_detected),
                        "motion_level": round(float(motion_level), 4),
                        "motion_suppression_threshold": motion_suppression_threshold,
                    }
                )
                results.append(roi_result)
                continue

            reference = self._water_reference_frames.get(roi_id)
            wet_reference = self._water_wet_reference_frames.get(roi_id)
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

            if wet_reference is None:
                wet_baseline_path = str(self._get_water_roi_option(water_roi, "wet_baseline_image_path", "") or "").strip()
                if wet_baseline_path:
                    wet_reference, _wet_status, _wet_message = self._load_persisted_water_reference_frame(
                        wet_baseline_path,
                        blurred.shape[:2],
                    )
                    if wet_reference is not None:
                        self._water_wet_reference_frames[roi_id] = wet_reference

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
            pixel_diff_threshold = int(
                self._get_water_roi_option(water_roi, "diff_threshold", DEFAULT_WATER_LEAK_DIFF_THRESHOLD)
                or DEFAULT_WATER_LEAK_DIFF_THRESHOLD
            )
            changed_mask = diff >= max(1, pixel_diff_threshold)
            change_ratio = float(np.mean(changed_mask))
            wet_change_ratio = None
            if wet_reference is not None:
                wet_diff = cv2.absdiff(cv2.convertScaleAbs(wet_reference), blurred)
                wet_change_ratio = float(np.mean(wet_diff >= max(1, pixel_diff_threshold)))

            roi_result = self._build_water_leak_roi_result(
                water_roi,
                change_ratio,
                baseline_ready=True,
                baseline_status=baseline_status,
                wet_change_ratio=wet_change_ratio,
                dual_baseline_ready=wet_reference is not None,
            )
            # A wet reference is diagnostic evidence, not an implicit suppression:
            # unmodelled real leaks must still be reported from the dry baseline.
            if wet_change_ratio is not None:
                roi_result["dual_baseline_classification"] = (
                    "matches_wet_reference"
                    if wet_change_ratio < change_ratio
                    else "differs_from_both_references"
                )
            results.append(self._attach_roi_runtime_metadata(roi_result, quality_metadata))

            if not roi_result["is_abnormal"] and (quality_metadata is None or quality_metadata["quality_ok"]):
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
            if indicator.get("enabled", True) is False:
                continue
            roi_frame = self._crop_roi(frame, indicator)
            quality_metadata = self._build_roi_quality_metadata(roi_frame, indicator)
            if roi_frame is None and quality_metadata is None:
                quality_metadata = self._build_quality_metadata(None, force=True)
            if roi_frame is None:
                if quality_metadata:
                    roi_result = self._apply_roi_alarm_rules(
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
                        indicator,
                    )
                    results.append(
                        self._attach_roi_runtime_metadata(
                            roi_result,
                            quality_metadata,
                        )
                    )
                continue

            resolution_diagnostic = self._indicator_resolution_diagnostic(indicator, roi_frame)
            if resolution_diagnostic:
                roi_result = self._build_indicator_unavailable_roi_result(indicator, resolution_diagnostic)
                roi_result = self._apply_roi_alarm_rules(roi_result, indicator)
                results.append(self._attach_roi_runtime_metadata(roi_result, quality_metadata))
                continue

            raw_state = self._resolve_indicator_hysteresis_state(indicator, roi_frame)
            state = self._resolve_indicator_state(indicator, raw_state)
            value = 1.0 if raw_state == "on" else 0.0
            roi_result = self._build_indicator_roi_result(indicator, value, state)
            roi_result = self._apply_roi_alarm_rules(roi_result, indicator)
            results.append(self._attach_roi_runtime_metadata(roi_result, quality_metadata))

        for meter in self.config.meters:
            if meter.get("enabled", True) is False:
                continue
            roi_frame = self._crop_roi(frame, meter)
            quality_metadata = self._build_roi_quality_metadata(roi_frame, meter)
            if roi_frame is None and quality_metadata is None:
                quality_metadata = self._build_quality_metadata(None, force=True)
            if roi_frame is None:
                self._clear_meter_reading_history(meter)
                if quality_metadata:
                    roi_result = self._apply_roi_alarm_rules(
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
                            "meter_status": "unavailable",
                            "state_machine_version": "meter-status-v1",
                        },
                        meter,
                    )
                    results.append(
                        self._attach_roi_runtime_metadata(
                            roi_result,
                            quality_metadata,
                        )
                    )
                continue

            try:
                validate_digital_meter_fields(meter)
                fields_diagnostic = ""
            except ValueError as exc:
                fields_diagnostic = str(exc)
            resolution_diagnostic = fields_diagnostic or self._meter_resolution_diagnostic(meter, roi_frame)
            if resolution_diagnostic:
                self._clear_meter_reading_history(meter)
                roi_result = self._build_meter_unavailable_roi_result(meter, resolution_diagnostic)
                roi_result = self._apply_roi_alarm_rules(roi_result, meter)
                results.append(self._attach_roi_runtime_metadata(roi_result, quality_metadata))
                continue

            source_shape = roi_frame.shape[:2]
            try:
                validate_meter_perspective({**meter, "width": source_shape[1], "height": source_shape[0]})
            except ValueError as exc:
                self._clear_meter_reading_history(meter)
                roi_result = self._build_meter_unavailable_roi_result(meter, str(exc))
                roi_result = self._apply_roi_alarm_rules(roi_result, meter)
                results.append(self._attach_roi_runtime_metadata(roi_result, quality_metadata))
                continue
            roi_frame, perspective_corrected, perspective_transform = self._apply_meter_perspective(roi_frame, meter)
            meter_for_processing = self._transform_meter_calibration_for_perspective(
                meter,
                source_shape,
                perspective_transform,
                roi_frame.shape[:2],
            )
            reading = None
            meter_type = str(meter_for_processing.get("meter_type", "analog") or "analog").strip().lower()
            meter_config = self._normalize_roi_center_for_crop(
                meter_for_processing,
                roi_frame,
                frame,
                fallback_to_roi_center=meter_type == "analog",
            )
            if meter_type == "digital":
                meter_config = self._inject_digital_meter_runtime_context(meter, meter_config)
                reading = detect_meter_reading(roi_frame, meter.get("meter_type", "analog"), meter_config)
                value = None if reading is None else reading.get("value")
            else:
                if meter_config.get("pointer_min_confidence") is not None:
                    reading = detect_meter_reading(roi_frame, meter.get("meter_type", "analog"), meter_config)
                    value = None if reading is None else reading.get("value")
                else:
                    value = detect_meter_value(roi_frame, meter.get("meter_type", "analog"), meter_config)
                    if value is not None:
                        reading = detect_meter_reading(roi_frame, meter.get("meter_type", "analog"), meter_config)
            if value is not None:
                try:
                    finite_value = not isinstance(value, (bool, np.bool_)) and np.isfinite(float(value))
                except (TypeError, ValueError, OverflowError):
                    finite_value = False
                if not finite_value:
                    value = None
                    reading = {"value": None, "reading_status": "unavailable", "diagnostic_message": "当前仪表结果不是有效有限数值，已拒绝作为读数。"}
            if quality_metadata and not quality_metadata.get("quality_ok", True):
                self._clear_meter_reading_history(meter)
                roi_result = self._build_meter_unavailable_roi_result(meter, quality_metadata.get("diagnostic_message", ""))
                roi_result = self._apply_roi_alarm_rules(roi_result, meter)
                results.append(self._attach_roi_runtime_metadata(roi_result, quality_metadata))
                continue
            if value is None:
                configuration_diagnostic = self._meter_configuration_diagnostic(meter)
                reading_unavailable = isinstance(reading, dict) and reading.get("reading_status") == "unavailable"
                if configuration_diagnostic or reading_unavailable:
                    self._clear_meter_reading_history(meter)
                    diagnostic_message = configuration_diagnostic or str(reading.get("diagnostic_message") or "")
                    roi_result = self._build_meter_unavailable_roi_result(meter, diagnostic_message)
                    if isinstance(reading, dict):
                        for field in ("pointer_angle", "pointer_confidence", "pointer_rejected_reason", "angle_mapping",
                                      "fields", "primary_field", "raw_text", "text_value", "recognition_source"):
                            if field in reading:
                                roi_result[field] = reading[field]
                    if perspective_corrected:
                        roi_result["perspective_corrected"] = True
                    roi_result = self._apply_roi_alarm_rules(roi_result, meter)
                    results.append(self._attach_roi_runtime_metadata(roi_result, quality_metadata))
                    continue
                held = self._held_last_good_meter_value(meter)
                if held is not None:
                    held_value, held_reading, stability_metadata = held
                    roi_result = self._build_meter_roi_result(meter, held_value, held_reading)
                    if perspective_corrected:
                        roi_result["perspective_corrected"] = True
                    roi_result = self._attach_meter_stability_metadata(roi_result, stability_metadata, meter)
                    roi_result = self._apply_roi_alarm_rules(roi_result, meter)
                    results.append(self._attach_roi_runtime_metadata(roi_result, quality_metadata))
                    continue
                roi_result = self._build_meter_unavailable_roi_result(
                    meter,
                    self._meter_configuration_diagnostic(meter),
                )
                if perspective_corrected:
                    roi_result["perspective_corrected"] = True
                roi_result = self._apply_roi_alarm_rules(roi_result, meter)
                results.append(self._attach_roi_runtime_metadata(roi_result, quality_metadata))
                continue
            value, reading, stability_metadata = self._stabilize_meter_value(meter, float(value), reading)
            roi_result = self._build_meter_roi_result(meter, value, reading)
            if perspective_corrected:
                roi_result["perspective_corrected"] = True
            roi_result = self._attach_meter_stability_metadata(roi_result, stability_metadata, meter)
            roi_result = self._apply_roi_alarm_rules(roi_result, meter)
            results.append(self._attach_roi_runtime_metadata(roi_result, quality_metadata))

        return results

    def _evaluate_switches(self, frame: np.ndarray) -> List[Dict]:
        results: List[Dict] = []

        for switch in self.config.switches:
            if switch.get("enabled", True) is False:
                continue
            roi_frame = self._crop_roi(frame, switch)
            quality_metadata = self._build_roi_quality_metadata(roi_frame, switch)
            if roi_frame is None and quality_metadata is None:
                quality_metadata = self._build_quality_metadata(None, force=True)
            if roi_frame is None:
                if quality_metadata:
                    roi_result = self._apply_roi_alarm_rules(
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
                        switch,
                    )
                    results.append(
                        self._attach_roi_runtime_metadata(
                            roi_result,
                            quality_metadata,
                        )
                    )
                continue

            switch_config = self._normalize_roi_center_for_crop(switch, roi_frame, frame)
            detection = detect_switch_state(roi_frame, switch_config)
            if detection is None:
                continue
            detection = self._apply_switch_electrical_state(switch, detection)
            detection = self._apply_switch_frame_confirmation(switch, detection)
            detection = self._apply_switch_state_hold(switch, detection)
            roi_result = self._build_switch_roi_result(switch, detection)
            roi_result = self._apply_roi_alarm_rules(roi_result, switch)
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

        labels_filter = set(allowed_labels if allowed_labels is not None else self.config.detect_types)
        _, threshold_profile = self._get_fire_smoke_threshold_profile(frame)
        minimum_confidence = min(
            [self._get_detection_confidence_threshold(label, threshold_profile if label in FIRE_SMOKE_DETECT_TYPES else None)
             for label in labels_filter] or [self.config.confidence_threshold]
        )
        # Ultralytics defaults to 0.25; passing the actual threshold preserves
        # camera profiles configured below that value for small/early targets.
        results = model.predict(frame, verbose=False, conf=max(0.001, minimum_confidence)) if hasattr(model, "predict") else model(frame, verbose=False)
        predictions = []
        for result in results:
            for box in result.boxes:
                predictions.append({"model_label": model.names[int(box.cls[0])],
                                    "confidence": float(box.conf[0]), "bbox": list(map(float, box.xyxy[0]))})
        return self._filter_model_detections(predictions, frame, labels_filter)

    def _filter_model_detections(self, predictions: List[Dict], frame: np.ndarray, labels_filter: set) -> List[Dict]:
        frame_area = max(1, int(frame.shape[0]) * int(frame.shape[1]))
        threshold_profile_name, threshold_profile = self._get_fire_smoke_threshold_profile(frame)
        detections = []
        for prediction in predictions:
            confidence = float(prediction["confidence"])
            raw_label = prediction["model_label"]
            label = self._normalize_detection_label(raw_label)
            confidence_threshold = self._get_detection_confidence_threshold(
                label,
                threshold_profile if label in FIRE_SMOKE_DETECT_TYPES else None,
            )
            if not np.isfinite(confidence) or confidence < confidence_threshold or label not in labels_filter:
                continue

            coordinates = np.asarray(prediction["bbox"], dtype=float)
            if coordinates.shape != (4,) or not np.all(np.isfinite(coordinates)):
                continue
            x1, y1, x2, y2 = map(int, coordinates)
            x1, x2 = max(0, x1), min(frame.shape[1], x2)
            y1, y2 = max(0, y1), min(frame.shape[0], y2)
            bbox_area = max(0, (x2 - x1) * (y2 - y1))
            if x2 <= x1 or y2 <= y1:
                continue
            min_area_ratio = self._get_detection_min_area_ratio(
                label,
                threshold_profile if label in FIRE_SMOKE_DETECT_TYPES else None,
            )
            if min_area_ratio > 0 and (bbox_area / frame_area) < min_area_ratio:
                continue
            if label in FIRE_SMOKE_DETECT_TYPES and self._is_fire_smoke_excluded(x1, y1, x2, y2, frame.shape):
                continue
            detections.append(
                {
                    "label": label,
                    "model_label": raw_label,
                    "confidence": round(confidence, 3),
                    "bbox": [x1, y1, x2, y2],
                    "area": bbox_area,
                    "area_ratio": round(bbox_area / frame_area, 6),
                    "threshold_profile": threshold_profile_name if label in FIRE_SMOKE_DETECT_TYPES else "default",
                    "confidence_threshold": round(confidence_threshold, 3),
                    "min_area_ratio": round(min_area_ratio, 6),
                }
            )
        return detections

    def _is_fire_smoke_excluded(self, x1: int, y1: int, x2: int, y2: int, frame_shape: Tuple[int, ...]) -> bool:
        height, width = int(frame_shape[0]), int(frame_shape[1])
        center_x, center_y = (x1 + x2) / 2.0, (y1 + y2) / 2.0
        for mask in self.config.fire_smoke_exclusion_masks or []:
            if not isinstance(mask, dict):
                continue
            try:
                mx = float(mask.get("x", 0.0))
                my = float(mask.get("y", 0.0))
                mw = float(mask.get("width", 0.0))
                mh = float(mask.get("height", 0.0))
            except (TypeError, ValueError):
                continue
            if max(abs(mx), abs(my), abs(mw), abs(mh)) <= 1.0:
                mx, my, mw, mh = mx * width, my * height, mw * width, mh * height
            if mw > 0 and mh > 0 and mx <= center_x <= mx + mw and my <= center_y <= my + mh:
                return True
        return False

    def _detect_with_yolo(self, frame: np.ndarray) -> List[Dict]:
        return self._detect_with_yolo_model(self.model, frame, allowed_labels=set(self.config.detect_types))

    @staticmethod
    def _normalize_detection_label(raw_label: str) -> str:
        return normalize_visual_label(raw_label) or str(raw_label or "").strip().lower()

    def _detect_with_onnx(self, frame: np.ndarray) -> List[Dict]:
        return self._detect_with_onnx_model(self.model, frame, set(self.config.detect_types))

    def _detect_with_onnx_model(self, model, frame: np.ndarray, allowed_labels: set) -> List[Dict]:
        if not isinstance(model, OnnxDetector):
            raise RuntimeError("ONNX detector is unavailable or its export is unsupported")
        predictions = [{**item, "model_label": model.names[item["class_id"]]} for item in model.predict(frame)]
        return self._filter_model_detections(predictions, frame, allowed_labels)

    def _run_model_detection(self, model, frame: np.ndarray, labels: set, *, dedicated: bool = False) -> List[Dict]:
        if not labels:
            return []
        try:
            if model is None:
                raise RuntimeError("Detection model is not loaded")
            if hasattr(model, "names"):
                names = model.names.values() if isinstance(model.names, dict) else model.names
                missing = labels - {self._normalize_detection_label(name) for name in names}
                if missing:
                    self._inference_warnings.append("unsupported_labels:" + ",".join(sorted(missing)))
                    self._unavailable_detection_labels.update(missing)
            if isinstance(model, OnnxDetector):
                return self._detect_with_onnx_model(model, frame, labels)
            if YOLO_AVAILABLE and YOLO is not None and isinstance(model, YOLO):
                return self._detect_with_yolo_model(model, frame, labels)
            # Retain the general-engine seam used by alternate adapters.
            if not dedicated:
                return self._detect_with_onnx(frame)
            raise RuntimeError("Unsupported dedicated model backend")
        except Exception as exc:
            self._unavailable_detection_labels.update(labels)
            self._inference_errors.append(f"inference_failed:{type(exc).__name__}:{exc}")
            logger.exception("Model inference failed for camera %s", self.config.camera_id)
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

    def _update_fire_smoke_temporal_evidence(self, label: str, detections: List[Dict]) -> Dict:
        window = self._get_confirmation_window(label)
        history = self._detection_geometry_histories.get(label)
        if history is None or history.maxlen != window:
            history = deque(list(history or [])[-window:], maxlen=window)
            self._detection_geometry_histories[label] = history

        sample = None
        candidates = self._assign_fire_smoke_tracks(label, [item for item in detections if item.get("bbox")])
        if candidates:
            selected = next((item for item in candidates if item.get("is_primary_track")), candidates[0])
            x1, y1, x2, y2 = [float(value) for value in selected["bbox"]]
            sample = {
                "area": float(selected.get("area_ratio", selected.get("area", 0.0)) or 0.0),
                "center_x": (x1 + x2) / 2.0,
                "center_y": (y1 + y2) / 2.0,
                "diagonal": max(1.0, ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5),
                "track_id": str(selected.get("track_id") or ""),
                "track_iou": float(selected.get("track_iou", 0.0) or 0.0),
            }
        history.append(sample)
        samples = [item for item in history if item is not None]
        evidence = {
            "temporal_sample_count": len(samples),
            "area_expanding": False,
            "shape_changing": False,
            "track_id": str(sample.get("track_id") or "") if sample else "",
            "track_iou": float(sample.get("track_iou", 0.0) or 0.0) if sample else 0.0,
        }
        if len(samples) < 2:
            return evidence

        first, last = samples[0], samples[-1]
        base_area = max(abs(float(first["area"])), 1e-6)
        area_change_ratio = abs(float(last["area"]) - float(first["area"])) / base_area
        center_change_ratio = (
            ((float(last["center_x"]) - float(first["center_x"])) ** 2
             + (float(last["center_y"]) - float(first["center_y"])) ** 2) ** 0.5
            / max(float(last["diagonal"]), 1.0)
        )
        smoke_threshold = max(0.0, float(self.config.smoke_temporal_change_ratio))
        evidence.update(
            {
                "area_change_ratio": round(area_change_ratio, 4),
                "center_change_ratio": round(center_change_ratio, 4),
                "shape_changing": bool(
                    area_change_ratio >= smoke_threshold or center_change_ratio >= smoke_threshold
                ),
            }
        )
        if len(samples) >= 3:
            growth_threshold = max(0.0, float(self.config.fire_expansion_ratio))
            areas = [float(item["area"]) for item in samples]
            positive_steps = sum(1 for previous, current in zip(areas, areas[1:]) if current > previous)
            evidence["area_expanding"] = bool(
                areas[-1] >= areas[0] * (1.0 + growth_threshold)
                and positive_steps >= min(2, len(areas) - 1)
            )
        return evidence

    @staticmethod
    def _bbox_iou(first: List[float], second: List[float]) -> float:
        ax1, ay1, ax2, ay2 = [float(value) for value in first]
        bx1, by1, bx2, by2 = [float(value) for value in second]
        intersection_width = max(0.0, min(ax2, bx2) - max(ax1, bx1))
        intersection_height = max(0.0, min(ay2, by2) - max(ay1, by1))
        intersection = intersection_width * intersection_height
        union = max((ax2 - ax1) * (ay2 - ay1) + (bx2 - bx1) * (by2 - by1) - intersection, 1e-9)
        return intersection / union

    def _assign_fire_smoke_tracks(self, label: str, detections: List[Dict]) -> List[Dict]:
        if not detections:
            return detections
        track = dict(self._fire_smoke_tracks.get(label) or {})
        previous_bbox = track.get("bbox")
        if previous_bbox:
            selected = max(detections, key=lambda item: self._bbox_iou(item["bbox"], previous_bbox))
            iou = self._bbox_iou(selected["bbox"], previous_bbox)
            # A far-away detection starts a new primary track rather than borrowing
            # temporal evidence from an unrelated flame/smoke candidate.
            if iou < 0.1:
                selected = max(detections, key=lambda item: float(item.get("area_ratio", item.get("area", 0.0)) or 0.0))
                track = {"id": f"{label}-{int(track.get('generation', 0) or 0) + 1}", "generation": int(track.get("generation", 0) or 0) + 1, "length": 0}
                iou = 0.0
        else:
            selected = max(detections, key=lambda item: float(item.get("area_ratio", item.get("area", 0.0)) or 0.0))
            track = {"id": f"{label}-1", "generation": 1, "length": 0}
            iou = 0.0
        track["bbox"] = list(selected["bbox"])
        track["length"] = int(track.get("length", 0) or 0) + 1
        self._fire_smoke_tracks[label] = track
        for item in detections:
            item["track_id"] = str(track["id"])
            item["track_iou"] = round(iou if item is selected else 0.0, 4)
            item["track_length"] = int(track["length"]) if item is selected else 0
            item["is_primary_track"] = item is selected
        return detections

    def _filter_confirmed_ai_detections(
        self,
        detections: List[Dict],
        *,
        update_state: bool = True,
        unavailable_labels: Optional[set] = None,
    ) -> List[Dict]:
        if not update_state:
            return detections

        grouped: Dict[str, List[Dict]] = {}
        for detection in detections:
            grouped.setdefault(str(detection.get("label", "")), []).append(detection)

        tracked_labels = ("fire", "smoke", "intrusion", "water_leak")
        tracked_label_set = set(tracked_labels)
        ordered_tracked_labels = [label for label in grouped if label in tracked_label_set]
        ordered_tracked_labels.extend(label for label in tracked_labels if label not in grouped)
        confirmed_detections: List[Dict] = []

        for label in ordered_tracked_labels:
            if label in (unavailable_labels or set()):
                # An unavailable engine is not a negative observation. Keep
                # other engines confirming while this category is degraded.
                continue
            required = self._get_required_confirmation_count(label)
            present = label in grouped
            count, confirmed = self._update_confirmation_state(
                self._detection_confirmation_counts,
                self._detection_recovery_counts,
                label,
                present,
                required,
                histories=self._detection_confirmation_histories,
                window_size=self._get_confirmation_window(label),
                recovery_required=self._get_recovery_confirmation_count(label),
            )
            temporal_evidence = {}
            if label in FIRE_SMOKE_DETECT_TYPES:
                temporal_evidence = self._update_fire_smoke_temporal_evidence(label, grouped.get(label, []))
            if label == "fire":
                confirmed = confirmed or bool(temporal_evidence.get("area_expanding"))
            elif label == "smoke":
                confirmed = confirmed and bool(temporal_evidence.get("shape_changing"))
            if present and confirmed:
                for detection in grouped[label]:
                    enriched = dict(detection)
                    enriched["confirmed"] = True
                    enriched["confirmation_count"] = count
                    enriched["required_confirmation_count"] = required
                    enriched["confirmation_window"] = self._get_confirmation_window(label)
                    enriched["recovery_confirmation_frames"] = self._get_recovery_confirmation_count(label)
                    enriched["operational_status"] = "critical" if label == "fire" else "warning"
                    enriched.update(temporal_evidence)
                    confirmed_detections.append(enriched)

        for label, label_detections in grouped.items():
            if label not in tracked_label_set:
                confirmed_detections.extend(label_detections)

        return confirmed_detections

    def _reset_temporal_evidence_after_gap(self) -> None:
        for cache in (self._roi_confirmation_counts, self._roi_recovery_counts, self._roi_confirmation_histories,
                      self._roi_abnormal_started_at, self._roi_active_rule_keys, self._roi_quality_failure_counts,
                      self._detection_confirmation_counts, self._detection_recovery_counts, self._detection_confirmation_histories,
                      self._detection_geometry_histories, self._fire_smoke_tracks,
                      self._meter_value_histories, self._meter_last_good, self._meter_hold_counts,
                      self._indicator_state_histories, self._indicator_hysteresis_states,
                      self._switch_state_holds, self._switch_state_confirmations):
            cache.clear()

    def process_frame(self, frame: np.ndarray) -> DetectionResult:
        frame_started = time.monotonic()
        frame_observed_at = datetime.now(timezone.utc).isoformat()
        if (self._latest_roi_observed_monotonic is not None
                and frame_started - self._latest_roi_observed_monotonic > ROI_RESULT_MAX_AGE_SECONDS):
            self._reset_temporal_evidence_after_gap()
        start_time = time.time()
        self._latest_frame = frame.copy() if frame is not None else None
        processed_frame = self._apply_roi(frame)

        has_motion, motion_level = self.motion_detector.detect(processed_frame)
        self._current_motion_level = float(motion_level)
        if has_motion:
            self._last_motion_time = time.time()
            self._in_motion_mode = True
        elif time.time() - self._last_motion_time > 5.0:
            self._in_motion_mode = False

        detections: List[Dict] = []
        analysis_performed = False
        current_time = time.time()
        analyze_interval = self._get_analyze_interval()

        if current_time - self._last_analyze_time >= analyze_interval:
            analysis_performed = True
            self._inference_errors = []
            self._inference_warnings = []
            self._unavailable_detection_labels = set()
            general_detect_types = self._get_general_detect_types()
            fire_smoke_detect_types = self._get_fire_smoke_detect_types()

            detections.extend(self._run_model_detection(self.model, processed_frame, general_detect_types))
            detections.extend(self._run_model_detection(self.fire_smoke_model, processed_frame, fire_smoke_detect_types, dedicated=True))
            self._last_analyze_time = current_time
            self._stats["frames_analyzed"] += 1
            self._stats["last_analyze_at"] = datetime.now().isoformat()

        if analysis_performed:
            frame_quality = self._build_quality_metadata(processed_frame, force=True) or {}
            frame_quality["operational_status"] = (
                "unavailable" if self._inference_errors else ("normal" if frame_quality.get("quality_ok", False) else "quality_bad")
            )
            frame_quality["inference_errors"] = list(self._inference_errors)
            frame_quality["inference_warnings"] = list(self._inference_warnings)
            frame_quality["unavailable_labels"] = sorted(self._unavailable_detection_labels)
            self._stats["last_inference_errors"] = list(self._inference_errors)
            self._stats["last_inference_warnings"] = list(self._inference_warnings)
            if self._inference_errors:
                self._stats["inference_failures"] += 1
            elif general_detect_types or fire_smoke_detect_types:
                self._stats["last_inference_at"] = datetime.now().isoformat()
            frame_quality["inspected_at"] = datetime.now().isoformat()
            self._stats["last_frame_quality"] = dict(frame_quality)
        else:
            frame_quality = dict(self._stats.get("last_frame_quality") or {})

        detections = self._filter_confirmed_ai_detections(
            detections,
            update_state=analysis_performed,
            unavailable_labels=self._unavailable_detection_labels,
        )
        for detection in detections:
            detection["frame_quality_status"] = frame_quality.get("quality_status", "unknown")
            detection["frame_quality_score"] = frame_quality.get("quality_score")

        roi_results = self._evaluate_indicator_meter(frame)
        roi_results.extend(self._evaluate_switches(frame))
        if self._get_water_leak_roi_detect_types():
            roi_results.extend(
                self._evaluate_water_leak_rois(
                    frame,
                    motion_detected=has_motion,
                    motion_level=motion_level,
                )
            )
        result_age = max(0.0, time.monotonic() - frame_started)
        for roi_result in roi_results:
            roi_result["roi_observed_at"] = frame_observed_at
        roi_results = [project_roi_freshness(item, result_age) for item in roi_results]
        if result_age > ROI_RESULT_MAX_AGE_SECONDS:
            detections = []
            self._reset_temporal_evidence_after_gap()
        roi_alerts = []
        for result in roi_results:
            if not result.get("is_abnormal"):
                continue
            roi_type = str(result.get("roi_type", ""))
            requires_duration = self._get_required_roi_duration_seconds(result) > 0
            if (self._roi_requires_confirmation(roi_type) or requires_duration) and not result.get("confirmed", False):
                continue
            roi_alerts.append({**dict(result), "label": roi_type})
        detections.extend(roi_alerts)

        self._latest_roi_observed_monotonic = frame_started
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
            frame_quality=frame_quality,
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
            "model_loaded": self.model is not None or self.fire_smoke_model is not None,
            "general_model_loaded": self.model is not None,
            "fire_smoke_model_loaded": self.fire_smoke_model is not None,
            "critical_mode": self.config.critical_mode,
            "effective_analyze_interval": self._get_analyze_interval(),
            "last_frame_at": self._stats.get("last_frame_at"),
            "last_analyze_at": self._stats.get("last_analyze_at"),
            "last_successful_read_at": self._stats.get("last_successful_read_at"),
            "frame_read_failures": self._stats.get("frame_read_failures", 0),
        }

    def get_latest_roi_results(self) -> List[Dict]:
        age = (time.monotonic() - self._latest_roi_observed_monotonic
               if self._latest_roi_observed_monotonic is not None else None)
        return [project_roi_freshness(result, age) for result in self._latest_roi_results]

    def update_config(self, **kwargs):
        if any(key in kwargs and kwargs[key] != getattr(self.config, key, None)
               for key in ("indicators", "meters", "switches", "water_leak_rois")):
            for cache in (self._roi_confirmation_counts, self._roi_recovery_counts, self._roi_confirmation_histories,
                          self._roi_abnormal_started_at, self._roi_active_rule_keys, self._roi_quality_failure_counts):
                cache.clear()
            self._latest_roi_results = []
        for collection, caches in (
            ("indicators", (self._indicator_state_histories, self._indicator_hysteresis_states)),
            ("meters", (self._meter_value_histories, self._meter_last_good, self._meter_hold_counts)),
            ("switches", (self._switch_state_holds, self._switch_state_confirmations)),
            ("water_leak_rois", (self._water_reference_frames, self._water_wet_reference_frames)),
        ):
            if collection in kwargs and kwargs[collection] != getattr(self.config, collection, None):
                for cache in caches:
                    cache.clear()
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

    @staticmethod
    def _normalize_positive_int(value, default: int) -> int:
        try:
            return max(1, int(value))
        except (TypeError, ValueError):
            return default

    @staticmethod
    def _normalize_nonnegative_float(value, default: float) -> float:
        try:
            return max(0.0, float(value))
        except (TypeError, ValueError):
            return default

    @staticmethod
    def _sanitize_stream_source(stream_url) -> str:
        text = str(stream_url or "").strip()
        if not text:
            return ""
        try:
            parts = urlsplit(text)
        except ValueError:
            return text
        if not parts.username and not parts.password:
            return text
        host = parts.hostname or ""
        if parts.port:
            host = f"{host}:{parts.port}"
        user = parts.username or "user"
        return urlunsplit((parts.scheme, f"{user}:***@{host}", parts.path, parts.query, parts.fragment))

    def _probe_stream_with_retries(
        self,
        processor: VideoProcessor,
        retry_attempts: int,
        retry_delay_seconds: float,
    ) -> bool:
        stream_source = self._sanitize_stream_source(processor.config.stream_url)
        for attempt in range(1, retry_attempts + 1):
            if processor.probe_stream():
                if attempt > 1:
                    logger.info(
                        "Stream probe recovered after retry: camera=%s attempt=%s/%s source=%s",
                        processor.config.camera_id,
                        attempt,
                        retry_attempts,
                        stream_source,
                    )
                return True
            if attempt >= retry_attempts:
                break
            logger.warning(
                "Stream probe failed, retrying: camera=%s attempt=%s/%s source=%s",
                processor.config.camera_id,
                attempt,
                retry_attempts,
                stream_source,
            )
            if retry_delay_seconds > 0:
                time.sleep(retry_delay_seconds)
        return False

    def add_camera(
        self,
        camera_id: str,
        stream_url: str,
        config: Dict,
        alert_callback: Optional[Callable] = None,
        roi_update_callback: Optional[Callable[[str, List[Dict]], None]] = None,
        electrical_state_provider: Optional[Callable[[str], Optional[object]]] = None,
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
            fire_confirmation_frames=int(config.get("fire_confirmation_frames", 3)),
            smoke_confirmation_frames=int(config.get("smoke_confirmation_frames", 3)),
            water_confirmation_frames=int(config.get("water_confirmation_frames", 2)),
            intrusion_confirmation_frames=int(config.get("intrusion_confirmation_frames", 2)),
            indicator_confirmation_frames=int(config.get("indicator_confirmation_frames", 3)),
            meter_confirmation_frames=int(config.get("meter_confirmation_frames", 3)),
            recovery_confirmation_frames=int(config.get("recovery_confirmation_frames", 3)),
            fire_confirmation_window=int(config.get("fire_confirmation_window", 5)),
            smoke_confirmation_window=int(config.get("smoke_confirmation_window", 5)),
            intrusion_confirmation_window=int(config.get("intrusion_confirmation_window", 5)),
            indicator_confirmation_window=int(config.get("indicator_confirmation_window", 5)),
            meter_confirmation_window=int(config.get("meter_confirmation_window", 5)),
            fire_recovery_frames=int(config.get("fire_recovery_frames", 3)),
            smoke_recovery_frames=int(config.get("smoke_recovery_frames", 5)),
            water_recovery_frames=int(config.get("water_recovery_frames", 5)),
            intrusion_recovery_frames=int(config.get("intrusion_recovery_frames", 3)),
            indicator_recovery_frames=int(config.get("indicator_recovery_frames", 3)),
            meter_recovery_frames=int(config.get("meter_recovery_frames", 3)),
            water_required_duration_seconds=float(config.get("water_required_duration_seconds", 5.0)),
            fire_expansion_ratio=float(config.get("fire_expansion_ratio", 0.1)),
            smoke_temporal_change_ratio=float(config.get("smoke_temporal_change_ratio", 0.05)),
            enable_roi_diagnostics=bool(config.get("enable_roi_diagnostics", False)),
            fire_min_area_ratio=float(config.get("fire_min_area_ratio", 0.0)),
            smoke_min_area_ratio=float(config.get("smoke_min_area_ratio", 0.0)),
            roi_dark_threshold=float(config.get("roi_dark_threshold", 10.0)),
            roi_bright_threshold=float(config.get("roi_bright_threshold", 245.0)),
            roi_blur_threshold=float(config.get("roi_blur_threshold", 0.0)),
            roi_quality_failure_frames=max(1, int(config.get("roi_quality_failure_frames", 3) or 3)),
            roi_motion_suppression_threshold=float(config.get("roi_motion_suppression_threshold", 0.0) or 0.0),
            roi_occlusion_edge_density_threshold=float(config.get("roi_occlusion_edge_density_threshold", 0.0) or 0.0),
            fire_smoke_exclusion_masks=list(config.get("fire_smoke_exclusion_masks", []) or []),
            fire_smoke_day_night_profiles=dict(config.get("fire_smoke_day_night_profiles", {}) or {}),
        )

        processor = VideoProcessor(
            proc_config,
            alert_callback=alert_callback,
            roi_update_callback=roi_update_callback,
            electrical_state_provider=electrical_state_provider,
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

        stream_probe_attempts = self._normalize_positive_int(
            config.get("stream_probe_attempts", DEFAULT_STREAM_PROBE_ATTEMPTS),
            DEFAULT_STREAM_PROBE_ATTEMPTS,
        )
        stream_probe_retry_delay = self._normalize_nonnegative_float(
            config.get("stream_probe_retry_delay", DEFAULT_STREAM_PROBE_RETRY_DELAY_SECONDS),
            DEFAULT_STREAM_PROBE_RETRY_DELAY_SECONDS,
        )
        if not self._probe_stream_with_retries(processor, stream_probe_attempts, stream_probe_retry_delay):
            logger.error(
                "Stream probe failed after %s attempts: camera=%s source=%s",
                stream_probe_attempts,
                camera_id,
                self._sanitize_stream_source(stream_url),
            )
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
