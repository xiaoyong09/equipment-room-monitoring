"""
视频处理器 - 实现降帧策略和AI推理
"""

import cv2
import logging
import threading
import time
import queue
import numpy as np
from pathlib import Path
from typing import Dict, List, Optional, Callable, Tuple
from dataclasses import dataclass, field
from datetime import datetime
import base64
import io

from .indicator_detector import detect_indicator_state
from .meter_detector import detect_meter_value_stub

try:
    from ultralytics import YOLO
    YOLO_AVAILABLE = True
except ImportError:
    YOLO_AVAILABLE = False

try:
    import onnxruntime as ort
    ONNX_AVAILABLE = True
except ImportError:
    ONNX_AVAILABLE = False


logger = logging.getLogger(__name__)


@dataclass
class ProcessorConfig:
    """视频处理器配置"""
    camera_id: str = ""
    stream_url: str = ""
    
    # 分析频率策略
    analyze_interval: float = 5.0          # 常规分析间隔（秒）
    fast_interval: float = 1.0            # 快速分析间隔（秒）
    motion_trigger_interval: float = 0.5   # 动检触发时的分析间隔（秒）
    
    # ROI配置
    roi_x1: int = 0
    roi_y1: int = 0
    roi_x2: int = 0
    roi_y2: int = 0
    use_roi: bool = False
    
    # 检测阈值
    confidence_threshold: float = 0.6
    motion_threshold: float = 0.1
    
    # 码流选择
    use_sub_stream: bool = True            # 使用子码流进行分析
    
    # 检测类型
    detect_types: List[str] = field(default_factory=lambda: ['fire', 'smoke', 'water', 'intrusion'])
    # 指示灯与仪表配置
    indicators: List[Dict] = field(default_factory=list)
    meters: List[Dict] = field(default_factory=list)


@dataclass
class DetectionResult:
    """检测结果"""
    camera_id: str
    frame_time: datetime
    detections: List[Dict] = field(default_factory=list)
    roi_results: List[Dict] = field(default_factory=list)
    motion_detected: bool = False
    motion_level: float = 0.0
    processing_time: float = 0.0
    frame_shape: Tuple[int, int] = (0, 0)


class MotionDetector:
    """
    轻量级运动检测器
    使用帧间差分实现，用于触发GPU推理
    """

    def __init__(self, threshold: float = 0.1, history_size: int = 5):
        self.threshold = threshold
        self.history_size = history_size
        self._prev_frame = None
        self._diff_history: List[float] = []

    def detect(self, frame: np.ndarray) -> Tuple[bool, float]:
        """
        检测是否有显著运动

        Returns:
            Tuple[has_motion, motion_level]
        """
        if frame is None or frame.size == 0:
            return False, 0.0

        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        gray = cv2.GaussianBlur(gray, (21, 21), 0)

        if self._prev_frame is None:
            self._prev_frame = gray
            return False, 0.0

        # 计算帧差
        diff = cv2.absdiff(self._prev_frame, gray)
        thresh = cv2.threshold(diff, 25, 255, cv2.THRESH_BINARY)[1]
        
        # 计算运动比例
        motion_ratio = np.sum(thresh > 0) / thresh.size
        
        # 记录历史
        self._diff_history.append(motion_ratio)
        if len(self._diff_history) > self.history_size:
            self._diff_history.pop(0)
        
        # 平滑判断
        avg_motion = np.mean(self._diff_history)
        has_motion = avg_motion > self.threshold

        self._prev_frame = gray
        return has_motion, avg_motion

    def reset(self):
        """重置检测器"""
        self._prev_frame = None
        self._diff_history.clear()


class VideoProcessor:
    """
    视频处理器
    
    核心功能：
    1. 降帧策略 - 降低GPU负载
    2. ROI裁剪 - 减少输入数据量
    3. 动静检测触发 - 优化计算资源
    4. AI推理 - YOLOv8/ONNX模型
    """

    def __init__(self, config: ProcessorConfig, alert_callback: Optional[Callable] = None):
        self.config = config
        self.alert_callback = alert_callback
        
        self.running = False
        self._thread: Optional[threading.Thread] = None
        self._capture: Optional[cv2.VideoCapture] = None
        
        # 组件初始化
        self.motion_detector = MotionDetector(threshold=config.motion_threshold)
        self.model = None
        
        # 状态统计
        self._stats = {
            'frames_read': 0,
            'frames_analyzed': 0,
            'alerts_triggered': 0,
            'last_motion': None,
            'last_analyze': None,
            'uptime': 0
        }
        
        self._start_time = time.time()
        self._last_motion_time = 0
        self._last_analyze_time = 0
        self._in_motion_mode = False
        self._latest_roi_results: List[Dict] = []

    def load_model(self, model_path: str = "yolov8n.pt"):
        """加载AI模型"""
        if not YOLO_AVAILABLE:
            logger.warning("ultralytics is not installed; falling back to mock detection.")
            return False

        if not model_path or not Path(model_path).exists():
            logger.error("Model file does not exist: %s", model_path)
            return False
        
        try:
            self.model = YOLO(model_path)
            logger.info("Model loaded successfully: %s", model_path)
            return True
        except Exception as e:
            logger.exception("Failed to load model: %s", model_path)
            return False

    def load_onnx_model(self, model_path: str):
        """加载ONNX模型"""
        if not ONNX_AVAILABLE:
            logger.warning("onnxruntime is not installed.")
            return False
        
        try:
            self.model = ort.InferenceSession(model_path)
            logger.info("ONNX model loaded successfully: %s", model_path)
            return True
        except Exception as e:
            logger.exception("Failed to load ONNX model: %s", model_path)
            return False

    def probe_stream(self, attempts: int = 2, delay: float = 0.2) -> bool:
        """启动前探测视频流可用性"""
        capture = cv2.VideoCapture(self.config.stream_url)
        try:
            if not capture.isOpened():
                return False

            for _ in range(attempts):
                ret, frame = capture.read()
                if ret and frame is not None and getattr(frame, "size", 0) > 0:
                    return True
                time.sleep(delay)
            return False
        finally:
            capture.release()

    def _get_analyze_interval(self) -> float:
        """根据状态获取分析间隔"""
        if self._in_motion_mode:
            return self.config.motion_trigger_interval
        else:
            return self.config.analyze_interval

    def _apply_roi(self, frame: np.ndarray) -> np.ndarray:
        """应用ROI裁剪"""
        if not self.config.use_roi:
            return frame
        
        x1 = max(0, self.config.roi_x1)
        y1 = max(0, self.config.roi_y1)
        x2 = min(frame.shape[1], self.config.roi_x2)
        y2 = min(frame.shape[0], self.config.roi_y2)
        
        if x2 > x1 and y2 > y1:
            return frame[y1:y2, x1:x2]
        return frame

    def _crop_roi(self, frame: np.ndarray, roi: Dict) -> Optional[np.ndarray]:
        x = int(max(0, roi.get('x', 0)))
        y = int(max(0, roi.get('y', 0)))
        w = int(max(0, roi.get('width', 0)))
        h = int(max(0, roi.get('height', 0)))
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

    def _normalize_optional_float(self, value: Optional[float]) -> Optional[float]:
        if value is None:
            return None
        return float(value)

    def _classify_roi_severity(self, is_abnormal: bool) -> str:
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

    def _build_indicator_roi_result(self, indicator: Dict, value: float, state: str) -> Dict:
        threshold_min = self._normalize_optional_float(indicator.get('threshold_min'))
        threshold_max = self._normalize_optional_float(indicator.get('threshold_max'))
        is_abnormal = self._threshold_violation(value, threshold_min, threshold_max) is not None
        return {
            'roi_id': indicator.get('id'),
            'roi_name': indicator.get('name') or indicator.get('id'),
            'roi_type': 'indicator',
            'value': float(value),
            'threshold_min': threshold_min,
            'threshold_max': threshold_max,
            'is_abnormal': is_abnormal,
            'severity': self._classify_roi_severity(is_abnormal),
            'state': state,
        }

    def _build_meter_roi_result(self, meter: Dict, value: float) -> Dict:
        threshold_min = self._normalize_optional_float(meter.get('threshold_min'))
        threshold_max = self._normalize_optional_float(meter.get('threshold_max'))
        value = float(value)
        is_abnormal = self._threshold_violation(value, threshold_min, threshold_max) is not None
        state = 'normal'
        if threshold_min is not None and value < threshold_min:
            state = 'low'
        elif threshold_max is not None and value > threshold_max:
            state = 'high'
        return {
            'roi_id': meter.get('id'),
            'roi_name': meter.get('name') or meter.get('id'),
            'roi_type': 'meter',
            'value': value,
            'threshold_min': threshold_min,
            'threshold_max': threshold_max,
            'is_abnormal': is_abnormal,
            'severity': self._classify_meter_severity(value, threshold_min, threshold_max),
            'state': state,
        }

    def _evaluate_indicator_meter(self, frame: np.ndarray) -> List[Dict]:
        results: List[Dict] = []

        for indicator in self.config.indicators:
            roi_frame = self._crop_roi(frame, indicator)
            if roi_frame is None:
                continue
            state = detect_indicator_state(
                roi_frame,
                hsv_range=(tuple(indicator.get('hsv_lower', (0, 0, 0))), tuple(indicator.get('hsv_upper', (179, 255, 255)))),
                brightness_min=float(indicator.get('brightness_min', 0.0)),
                ratio_threshold=0.01,
            )
            value = 1.0 if state == "on" else 0.0
            results.append(self._build_indicator_roi_result(indicator, value, state))

        for meter in self.config.meters:
            roi_frame = self._crop_roi(frame, meter)
            if roi_frame is None:
                continue
            value = detect_meter_value_stub(roi_frame, meter.get('meter_type', 'analog'), meter)
            if value is None:
                continue
            results.append(self._build_meter_roi_result(meter, value))

        return results

    def _detect_with_yolo(self, frame: np.ndarray) -> List[Dict]:
        """使用YOLO进行检测"""
        if self.model is None:
            return []
        
        results = self.model(frame, verbose=False)
        detections = []
        
        for r in results:
            for box in r.boxes:
                cls_id = int(box.cls[0])
                conf = float(box.conf[0])
                raw_label = self.model.names[cls_id]
                label = self._normalize_detection_label(raw_label)
                
                if conf > self.config.confidence_threshold and label in self.config.detect_types:
                    x1, y1, x2, y2 = map(int, box.xyxy[0])
                    detections.append({
                        'label': label,
                        'model_label': raw_label,
                        'confidence': round(conf, 3),
                        'bbox': [x1, y1, x2, y2],
                        'area': (x2 - x1) * (y2 - y1)
                    })
        
        return detections

    def _normalize_detection_label(self, raw_label: str) -> str:
        """把模型标签转换为业务标签"""
        label_map = {
            'person': 'intrusion',
        }
        return label_map.get(raw_label, raw_label)

    def _detect_with_onnx(self, frame: np.ndarray) -> List[Dict]:
        """使用ONNX进行检测（占位实现）"""
        # ONNX检测实现需要根据具体模型结构
        return []

    def process_frame(self, frame: np.ndarray) -> DetectionResult:
        """处理单帧"""
        start_time = time.time()
        
        # 1. 应用ROI裁剪
        processed_frame = self._apply_roi(frame)
        
        # 2. 运动检测
        has_motion, motion_level = self.motion_detector.detect(processed_frame)
        
        # 3. 更新运动模式状态
        if has_motion:
            self._last_motion_time = time.time()
            self._in_motion_mode = True
        elif time.time() - self._last_motion_time > 5.0:
            self._in_motion_mode = False
        
        detections = []
        
        # 4. 根据间隔决定是否进行AI分析
        current_time = time.time()
        analyze_interval = self._get_analyze_interval()
        
        if current_time - self._last_analyze_time >= analyze_interval:
            # 执行AI检测
            if self.model is not None:
                if YOLO_AVAILABLE and isinstance(self.model, type(YOLO)):
                    detections = self._detect_with_yolo(processed_frame)
                elif ONNX_AVAILABLE:
                    detections = self._detect_with_onnx(processed_frame)
            
            self._last_analyze_time = current_time
            self._stats['frames_analyzed'] += 1

        # 4. 指示灯/仪表阈值检测
        roi_results = self._evaluate_indicator_meter(frame)
        detections.extend([roi_result for roi_result in roi_results if roi_result.get('is_abnormal')])
        
        # 5. 组装结果
        self._latest_roi_results = [dict(roi_result) for roi_result in roi_results]
        result = DetectionResult(
            camera_id=self.config.camera_id,
            frame_time=datetime.now(),
            detections=detections,
            roi_results=roi_results,
            motion_detected=has_motion,
            motion_level=round(motion_level, 4),
            processing_time=round(time.time() - start_time, 4),
            frame_shape=frame.shape[:2]
        )
        
        # 6. 触发报警回调
        if detections and self.alert_callback:
            self.alert_callback(self.config.camera_id, detections)
            self._stats['alerts_triggered'] += 1
        
        return result

    def _capture_loop(self):
        """视频捕获主循环"""
        while self.running:
            if not self._capture or not self._capture.isOpened():
                # 尝试重新连接
                self._capture = cv2.VideoCapture(self.config.stream_url)
                if not self._capture.isOpened():
                    time.sleep(5)
                    continue
            
            ret, frame = self._capture.read()
            if not ret:
                logger.warning("Camera frame read failed, retrying: %s", self.config.camera_id)
                time.sleep(2)
                continue
            
            self._stats['frames_read'] += 1
            
            # 处理帧（不阻塞主循环）
            try:
                self.process_frame(frame)
            except Exception as e:
                logger.exception("Frame processing failed for camera %s", self.config.camera_id)
            
            # 控制帧率
            time.sleep(0.01)

    def start(self):
        """启动处理"""
        if self.running:
            return
        
        self.running = True
        self._start_time = time.time()
        self._thread = threading.Thread(target=self._capture_loop, daemon=True)
        self._thread.start()
        logger.info("Video analysis started for camera %s", self.config.camera_id)

    def stop(self):
        """停止处理"""
        self.running = False
        if self._thread:
            self._thread.join(timeout=2)
        if self._capture:
            self._capture.release()
        logger.info("Video analysis stopped for camera %s", self.config.camera_id)

    def get_stats(self) -> Dict:
        """获取统计信息"""
        return {
            **self._stats,
            'uptime': int(time.time() - self._start_time),
            'in_motion_mode': self._in_motion_mode,
            'last_analyze': self._last_analyze_time,
            'model_loaded': self.model is not None,
        }

    def get_latest_roi_results(self) -> List[Dict]:
        return [dict(result) for result in self._latest_roi_results]

    def update_config(self, **kwargs):
        """更新配置"""
        for key, value in kwargs.items():
            if hasattr(self.config, key):
                setattr(self.config, key, value)

    def capture_snapshot(self) -> Optional[str]:
        """捕获当前帧"""
        if self._capture and self._capture.isOpened():
            ret, frame = self._capture.read()
            if ret:
                # 编码为base64
                _, buffer = cv2.imencode('.jpg', frame)
                return base64.b64encode(buffer).decode()
        return None


class AIEngine:
    """
    AI引擎管理器
    
    管理所有摄像头的分析任务，支持动态添加/删除
    """
    
    def __init__(self):
        self.processors: Dict[str, VideoProcessor] = {}
        self.alert_queue = queue.Queue()
        self._running = False
        
    def add_camera(self, camera_id: str, stream_url: str, config: Dict, 
                   alert_callback: Optional[Callable] = None) -> bool:
        """添加摄像头"""
        if camera_id in self.processors:
            logger.warning("Camera processor already exists: %s", camera_id)
            return False
        
        # 创建配置
        proc_config = ProcessorConfig(
            camera_id=camera_id,
            stream_url=stream_url,
            analyze_interval=config.get('analyze_interval', 5.0),
            fast_interval=config.get('fast_interval', 1.0),
            use_roi=config.get('use_roi', False),
            roi_x1=config.get('roi_x1', 0),
            roi_y1=config.get('roi_y1', 0),
            roi_x2=config.get('roi_x2', 0),
            roi_y2=config.get('roi_y2', 0),
            confidence_threshold=config.get('confidence_threshold', 0.6),
            use_sub_stream=config.get('use_sub_stream', True),
            detect_types=config.get('detect_types', ['fire', 'smoke', 'water', 'intrusion']),
            indicators=list(config.get('indicators', [])),
            meters=list(config.get('meters', []))
        )
        
        # 创建处理器
        processor = VideoProcessor(proc_config, alert_callback)
        
        # 加载模型
        model_path = config.get('model_path', 'yolov8n.pt')
        has_roi_workload = bool(proc_config.indicators or proc_config.meters)
        if not processor.load_model(model_path) and not has_roi_workload:
            return False
        if not processor.model and has_roi_workload:
            logger.warning("Proceeding without model for ROI-only processing: %s", camera_id)

        if not processor.probe_stream():
            logger.error("Stream probe failed: %s", camera_id)
            return False
        
        # 启动
        processor.start()
        self.processors[camera_id] = processor
        
        return True

    def remove_camera(self, camera_id: str) -> bool:
        """移除摄像头"""
        if camera_id not in self.processors:
            return False
        
        self.processors[camera_id].stop()
        del self.processors[camera_id]
        return True

    def start_all(self):
        """启动所有处理器"""
        self._running = True
        for processor in self.processors.values():
            if not processor.running:
                processor.start()

    def stop_all(self):
        """停止所有处理器"""
        self._running = False
        for processor in self.processors.values():
            processor.stop()

    def get_all_stats(self) -> Dict[str, Dict]:
        """获取所有处理器统计"""
        return {cam_id: p.get_stats() for cam_id, p in self.processors.items()}

    def get_snapshot(self, camera_id: str) -> Optional[str]:
        """获取摄像头快照"""
        if camera_id in self.processors:
            return self.processors[camera_id].capture_snapshot()
        return None

    def get_processor(self, camera_id: str) -> Optional[VideoProcessor]:
        """获取处理器"""
        return self.processors.get(camera_id)


# 全局实例
ai_engine = AIEngine()
