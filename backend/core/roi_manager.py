"""
ROI区域管理器
"""

import json
import numpy as np
from typing import List, Optional, Tuple, Dict
from dataclasses import dataclass, field, asdict
import cv2


@dataclass
class ROI:
    """ROI区域定义"""
    id: str
    name: str
    type: str  # 'detection', 'mask', 'gauge', 'indicator'
    x: int
    y: int
    width: int
    height: int
    color: Tuple[int, int, int] = (0, 255, 0)
    enabled: bool = True
    config: Dict = field(default_factory=dict)  # 额外配置

    def to_dict(self) -> dict:
        return {
            'id': self.id,
            'name': self.name,
            'type': self.type,
            'x': self.x,
            'y': self.y,
            'width': self.width,
            'height': self.height,
            'color': list(self.color),
            'enabled': self.enabled,
            'config': self.config
        }

    @classmethod
    def from_dict(cls, data: dict) -> 'ROI':
        return cls(
            id=data['id'],
            name=data['name'],
            type=data['type'],
            x=data['x'],
            y=data['y'],
            width=data['width'],
            height=data['height'],
            color=tuple(data['color']) if 'color' in data else (0, 255, 0),
            enabled=data.get('enabled', True),
            config=data.get('config', {})
        )

    def to_slice(self) -> Tuple[slice, slice]:
        """转换为numpy切片"""
        return slice(self.y, self.y + self.height), slice(self.x, self.x + self.width)

    def contains_point(self, px: int, py: int) -> bool:
        """检查点是否在ROI内"""
        return (self.x <= px <= self.x + self.width and 
                self.y <= py <= self.y + self.height)

    def get_center(self) -> Tuple[int, int]:
        """获取中心点"""
        return (self.x + self.width // 2, self.y + self.height // 2)


class ROIManager:
    """
    ROI管理器
    
    功能：
    - 管理多个ROI区域
    - 生成ROI掩码
    - 可视化ROI绘制
    - 持久化存储
    """
    
    # 颜色配置
    COLORS = {
        'detection': (0, 255, 0),      # 绿色 - 检测区域
        'mask': (128, 128, 128),        # 灰色 - 屏蔽区域
        'gauge': (255, 255, 0),       # 青色 - 仪表区域
        'indicator': (255, 0, 255),    # 紫色 - 指示灯区域
        'alarm': (0, 0, 255),          # 红色 - 报警区域
    }
    
    def __init__(self):
        self._rois: List[ROI] = []
        self._mask_cache: Optional[np.ndarray] = None
        self._mask_dirty = True
        self._frame_shape: Tuple[int, int] = (480, 640)

    def set_frame_shape(self, height: int, width: int):
        """设置帧尺寸"""
        self._frame_shape = (height, width)
        self._mask_dirty = True

    def add_roi(self, roi: ROI) -> bool:
        """添加ROI"""
        # 检测区域同一类型只能有一个（检测区域），其他类型可以有多个
        if roi.type == 'detection':
            existing = self.get_rois_by_type('detection')
            if existing:
                return False  # 已存在检测区域
        
        self._rois.append(roi)
        self._mask_dirty = True
        return True

    def remove_roi(self, roi_id: str) -> bool:
        """移除ROI"""
        original_len = len(self._rois)
        self._rois = [r for r in self._rois if r.id != roi_id]
        if len(self._rois) < original_len:
            self._mask_dirty = True
            return True
        return False

    def update_roi(self, roi_id: str, **kwargs) -> bool:
        """更新ROI"""
        for roi in self._rois:
            if roi.id == roi_id:
                for key, value in kwargs.items():
                    if hasattr(roi, key):
                        setattr(roi, key, value)
                self._mask_dirty = True
                return True
        return False

    def get_roi(self, roi_id: str) -> Optional[ROI]:
        """获取ROI"""
        for roi in self._rois:
            if roi.id == roi_id:
                return roi
        return None

    def get_rois_by_type(self, roi_type: str) -> List[ROI]:
        """按类型获取ROI"""
        return [r for r in self._rois if r.type == roi_type and r.enabled]

    def get_detection_roi(self) -> Optional[ROI]:
        """获取检测ROI"""
        detection_rois = self.get_rois_by_type('detection')
        return detection_rois[0] if detection_rois else None

    def get_mask_rois(self) -> List[ROI]:
        """获取屏蔽ROI"""
        return self.get_rois_by_type('mask')

    def get_all(self) -> List[ROI]:
        """获取所有ROI"""
        return self._rois.copy()

    def generate_mask(self, frame_shape: Optional[Tuple[int, int]] = None) -> np.ndarray:
        """
        生成ROI掩码
        
        掩码为二值图，白色(255)区域为需要检测的区域
        """
        h, w = frame_shape or self._frame_shape
        
        if not self._mask_dirty and self._mask_cache is not None:
            if self._mask_cache.shape[:2] == (h, w):
                return self._mask_cache.copy()
        
        # 创建全白掩码
        mask = np.ones((h, w), dtype=np.uint8) * 255
        
        # 将屏蔽区域设为黑色
        for roi in self.get_mask_rois():
            x1 = max(0, roi.x)
            y1 = max(0, roi.y)
            x2 = min(w, roi.x + roi.width)
            y2 = min(h, roi.y + roi.height)
            if x2 > x1 and y2 > y1:
                mask[y1:y2, x1:x2] = 0
        
        self._mask_cache = mask
        self._mask_dirty = False
        return mask.copy()

    def generate_roi_mask(self, roi: ROI, frame_shape: Optional[Tuple[int, int]] = None) -> np.ndarray:
        """为单个ROI生成掩码"""
        h, w = frame_shape or self._frame_shape
        mask = np.zeros((h, w), dtype=np.uint8)
        
        x1 = max(0, roi.x)
        y1 = max(0, roi.y)
        x2 = min(w, roi.x + roi.width)
        y2 = min(h, roi.y + roi.height)
        
        if x2 > x1 and y2 > y1:
            mask[y1:y2, x1:x2] = 255
        
        return mask

    def apply_mask(self, frame: np.ndarray, inverse: bool = False) -> np.ndarray:
        """应用掩码到帧"""
        mask = self.generate_mask(frame.shape[:2])
        if inverse:
            mask = cv2.bitwise_not(mask)
        return cv2.bitwise_and(frame, frame, mask=mask)

    def draw_rois(self, frame: np.ndarray, show_labels: bool = True, 
                   show_id: bool = False) -> np.ndarray:
        """在帧上绘制所有ROI"""
        result = frame.copy()
        
        for roi in self._rois:
            if not roi.enabled:
                continue
            
            color = roi.color or self.COLORS.get(roi.type, (0, 255, 0))
            x1, y1 = roi.x, roi.y
            x2, y2 = x1 + roi.width, y1 + roi.height
            
            # 绘制矩形
            if roi.type == 'mask':
                # 屏蔽区域半透明填充
                overlay = result.copy()
                cv2.rectangle(overlay, (x1, y1), (x2, y2), color, -1)
                cv2.addWeighted(overlay, 0.3, result, 0.7, 0, result)
                cv2.rectangle(result, (x1, y1), (x2, y2), color, 1)
            else:
                cv2.rectangle(result, (x1, y1), (x2, y2), color, 2)
            
            # 绘制标签
            if show_labels:
                label_parts = [roi.name]
                if show_id:
                    label_parts.insert(0, f"[{roi.id}]")
                
                label = ' '.join(label_parts)
                label_size = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)[0]
                
                # 标签背景
                cv2.rectangle(
                    result, 
                    (x1, y1 - label_size[1] - 6), 
                    (x1 + label_size[0], y1), 
                    color, -1
                )
                cv2.putText(
                    result, label, 
                    (x1, y1 - 4), 
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1
                )
        
        return result

    def to_dict(self) -> dict:
        """序列化为字典"""
        return {
            'rois': [roi.to_dict() for roi in self._rois],
            'frame_shape': list(self._frame_shape)
        }

    def to_json(self) -> str:
        """序列化为JSON"""
        return json.dumps(self.to_dict(), ensure_ascii=False)

    def from_dict(self, data: dict):
        """从字典加载"""
        self._rois = [ROI.from_dict(r) for r in data.get('rois', [])]
        if 'frame_shape' in data:
            self._frame_shape = tuple(data['frame_shape'])
        self._mask_dirty = True

    def from_json(self, json_str: str):
        """从JSON加载"""
        self.from_dict(json.loads(json_str))

    def save(self, filepath: str):
        """保存到文件"""
        with open(filepath, 'w', encoding='utf-8') as f:
            f.write(self.to_json())

    def load(self, filepath: str):
        """从文件加载"""
        with open(filepath, 'r', encoding='utf-8') as f:
            self.from_json(f.read())

    def clear(self):
        """清空所有ROI"""
        self._rois.clear()
        self._mask_cache = None
        self._mask_dirty = True

    def reset(self):
        """重置"""
        self.clear()
        self._frame_shape = (480, 640)
