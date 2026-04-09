"""
运动检测模块
用于动静检测触发AI推理
"""

import cv2
import numpy as np
from typing import Tuple, Optional, List
from collections import deque


class MotionDetector:
    """
    轻量级运动检测器
    
    使用帧间差分算法，用于触发GPU推理
    特点：
    - 极低算力消耗
    - 可配置灵敏度
    - 支持区域屏蔽
    """
    
    def __init__(
        self,
        threshold: float = 0.1,
        blur_size: int = 21,
        dilate_iterations: int = 2,
        history_size: int = 5
    ):
        """
        初始化运动检测器
        
        Args:
            threshold: 运动阈值 (0-1)，超过此比例的像素变化视为运动
            blur_size: 高斯模糊核大小
            dilate_iterations: 膨胀迭代次数，用于填充细小间隙
            history_size: 历史记录长度，用于平滑判断
        """
        self.threshold = threshold
        self.blur_size = blur_size
        self.dilate_iterations = dilate_iterations
        self.history_size = history_size
        
        self._prev_frame = None
        self._history: deque = deque(maxlen=history_size)
        
    def detect(self, frame: np.ndarray, mask: Optional[np.ndarray] = None) -> Tuple[bool, float]:
        """
        检测运动
        
        Args:
            frame: 当前帧 (BGR格式)
            mask: 可选的关注区域掩码 (白色区域为检测区域)
        
        Returns:
            Tuple[has_motion, motion_level]:
                - has_motion: 是否检测到运动
                - motion_level: 运动程度 (0-1)
        """
        if frame is None or frame.size == 0:
            return False, 0.0
        
        # 转换为灰度并模糊
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        gray = cv2.GaussianBlur(gray, (self.blur_size, self.blur_size), 0)
        
        if self._prev_frame is None:
            self._prev_frame = gray
            return False, 0.0
        
        # 计算帧差
        diff = cv2.absdiff(self._prev_frame, gray)
        
        # 应用阈值
        thresh = cv2.threshold(diff, 25, 255, cv2.THRESH_BINARY)[1]
        
        # 膨胀处理
        if self.dilate_iterations > 0:
            thresh = cv2.dilate(thresh, None, iterations=self.dilate_iterations)
        
        # 应用掩码（如果有）
        if mask is not None:
            if len(mask.shape) == 3:
                mask = cv2.cvtColor(mask, cv2.COLOR_BGR2GRAY)
            thresh = cv2.bitwise_and(thresh, thresh, mask=mask)
        
        # 计算运动比例
        motion_pixels = np.sum(thresh > 0)
        total_pixels = thresh.size
        motion_ratio = motion_pixels / total_pixels
        
        # 记录历史
        self._history.append(motion_ratio)
        
        # 平滑判断（使用历史均值）
        avg_motion = np.mean(list(self._history))
        has_motion = avg_motion > self.threshold
        
        # 更新前一帧
        self._prev_frame = gray
        
        return has_motion, round(avg_motion, 4)
    
    def detect_regions(self, frame: np.ndarray, regions: List[Tuple[int, int, int, int]]) -> List[bool]:
        """
        检测多个区域的运动
        
        Args:
            frame: 当前帧
            regions: 区域列表 [(x1,y1,x2,y2), ...]
        
        Returns:
            每个区域的运动状态列表
        """
        results = []
        for x1, y1, x2, y2 in regions:
            region_frame = frame[y1:y2, x1:x2]
            has_motion, _ = self.detect(region_frame)
            results.append(has_motion)
        
        return results
    
    def get_motion_map(self, frame: np.ndarray) -> np.ndarray:
        """
        获取运动热力图
        
        Returns:
            运动掩码图
        """
        if self._prev_frame is None:
            return np.zeros(frame.shape[:2], dtype=np.uint8)
        
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        gray = cv2.GaussianBlur(gray, (self.blur_size, self.blur_size), 0)
        
        diff = cv2.absdiff(self._prev_frame, gray)
        thresh = cv2.threshold(diff, 25, 255, cv2.THRESH_BINARY)[1]
        
        return thresh
    
    def set_threshold(self, threshold: float):
        """设置运动阈值"""
        self.threshold = threshold
    
    def reset(self):
        """重置检测器"""
        self._prev_frame = None
        self._history.clear()
    
    def get_stats(self) -> dict:
        """获取统计信息"""
        return {
            'threshold': self.threshold,
            'history_size': len(self._history),
            'avg_motion': round(np.mean(list(self._history)), 4) if self._history else 0,
            'current_motion': round(list(self._history)[-1], 4) if self._history else 0
        }


class AdaptiveMotionDetector(MotionDetector):
    """
    自适应运动检测器
    
    在基础MotionDetector上增加：
    - 自动阈值调整
    - 昼夜模式切换
    - 分级灵敏度
    """
    
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._is_day = True
        self._auto_threshold = True
        
        # 白天/夜晚阈值
        self._day_threshold = 0.1
        self._night_threshold = 0.05
        
        # 学习参数
        self._baseline_history: deque = deque(maxlen=100)
    
    def detect(self, frame: np.ndarray, mask: Optional[np.ndarray] = None) -> Tuple[bool, float]:
        """检测运动（带自适应）"""
        # 检测是否为夜间模式（简单检测：平均亮度）
        avg_brightness = np.mean(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY))
        self._is_day = avg_brightness > 50
        
        # 自动调整阈值
        if self._auto_threshold:
            self.threshold = self._day_threshold if self._is_day else self._night_threshold
        
        return super().detect(frame, mask)
    
    def set_auto_threshold(self, enabled: bool):
        """设置自动阈值"""
        self._auto_threshold = enabled
    
    def learn_baseline(self, frame: np.ndarray):
        """学习基线（无运动时的状态）"""
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        self._baseline_history.append(np.mean(gray))
    
    def is_baseline_stable(self) -> bool:
        """检查基线是否稳定"""
        if len(self._baseline_history) < 10:
            return False
        std = np.std(list(self._baseline_history))
        return std < 5  # 标准差小于5视为稳定


class MotionTrigger:
    """
    运动触发器
    
    根据运动检测结果控制AI分析频率
    """
    
    def __init__(
        self,
        motion_detector: MotionDetector,
        idle_interval: float = 5.0,      # 空闲时分析间隔
        active_interval: float = 0.5,     # 活跃时分析间隔
        motion_threshold: float = 0.1    # 触发阈值
    ):
        self.motion_detector = motion_detector
        self.idle_interval = idle_interval
        self.active_interval = active_interval
        self.motion_threshold = motion_threshold
        
        self._last_analysis_time = 0
        self._is_active = False
        self._consecutive_motion = 0
        self._consecutive_static = 0
    
    def should_analyze(self, frame: np.ndarray, current_time: float) -> bool:
        """
        判断是否应该进行分析
        
        Args:
            frame: 当前帧
            current_time: 当前时间戳
        
        Returns:
            是否应该进行分析
        """
        has_motion, motion_level = self.motion_detector.detect(frame)
        
        # 状态切换
        if has_motion and motion_level > self.motion_threshold:
            self._consecutive_motion += 1
            self._consecutive_static = 0
            if self._consecutive_motion >= 3:
                self._is_active = True
        else:
            self._consecutive_static += 1
            self._consecutive_motion = 0
            if self._consecutive_static >= 5:
                self._is_active = False
        
        # 根据状态确定分析间隔
        interval = self.active_interval if self._is_active else self.idle_interval
        
        # 判断是否超时
        if current_time - self._last_analysis_time >= interval:
            self._last_analysis_time = current_time
            return True
        
        return False
    
    def get_stats(self) -> dict:
        """获取状态统计"""
        return {
            'is_active': self._is_active,
            'current_interval': self.active_interval if self._is_active else self.idle_interval,
            'consecutive_motion': self._consecutive_motion,
            'consecutive_static': self._consecutive_static
        }
