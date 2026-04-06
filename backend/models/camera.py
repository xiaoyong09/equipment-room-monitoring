"""
摄像头模型
"""

from enum import Enum
from datetime import datetime
from dataclasses import dataclass, field
from typing import Optional, List, Dict, Any
import json


class CameraType(str, Enum):
    """摄像头类型"""
    HIKVISION = "hikvision"
    EZVIZ = "ezviz"
    DAHUA = "dahua"
    UNIVIEW = "uniview"
    OTHER = "other"


class CameraStatus(str, Enum):
    """摄像头状态"""
    ONLINE = "online"
    OFFLINE = "offline"
    ANALYZING = "analyzing"
    ERROR = "error"


@dataclass
class CameraROI:
    """摄像头ROI配置"""
    id: str
    name: str
    type: str  # detection, mask, gauge, indicator
    x: int
    y: int
    width: int
    height: int
    enabled: bool = True


@dataclass
class CameraIndicator:
    """指示灯配置"""
    id: str
    name: str
    x: int
    y: int
    width: int
    height: int
    enabled: bool = True
    hsv_lower: List[int] = field(default_factory=lambda: [0, 0, 0])
    hsv_upper: List[int] = field(default_factory=lambda: [179, 255, 255])
    brightness_min: float = 0.0
    blink_enabled: bool = False
    blink_min_hz: float = 0.0
    blink_max_hz: float = 0.0
    threshold_min: Optional[float] = None
    threshold_max: Optional[float] = None


@dataclass
class CameraMeter:
    """仪表配置"""
    id: str
    name: str
    x: int
    y: int
    width: int
    height: int
    meter_type: str  # analog / digital
    enabled: bool = True
    scale_min: float = 0.0
    scale_max: float = 100.0
    threshold_min: Optional[float] = None
    threshold_max: Optional[float] = None


@dataclass
class CameraConfig:
    """摄像头分析配置"""
    analyze_interval: float = 5.0      # 分析间隔(秒)
    fast_interval: float = 1.0          # 快速分析间隔(秒)
    confidence_threshold: float = 0.6   # 置信度阈值
    motion_threshold: float = 0.1      # 运动阈值
    use_sub_stream: bool = True        # 使用子码流
    use_roi: bool = True               # 使用ROI区域
    detect_types: List[str] = field(default_factory=lambda: ['fire', 'smoke', 'water', 'intrusion'])


@dataclass
class Camera:
    """摄像头实体"""
    id: str
    name: str
    ip: str
    port: int = 554
    camera_type: CameraType = CameraType.HIKVISION
    username: str = "admin"
    password: str = ""

    # RTSP地址
    rtsp_url: str = ""
    rtsp_main: str = ""
    rtsp_sub: str = ""

    # 位置信息
    location: str = ""
    room: str = ""  # 所属机房
    floor: str = ""

    # 状态
    status: CameraStatus = CameraStatus.OFFLINE
    is_enabled: bool = True
    last_seen: Optional[datetime] = None

    # AI配置
    config: CameraConfig = field(default_factory=CameraConfig)
    rois: List[CameraROI] = field(default_factory=list)
    indicators: List[CameraIndicator] = field(default_factory=list)
    meters: List[CameraMeter] = field(default_factory=list)

    # 元数据
    manufacturer: str = ""  # 厂商
    model: str = ""  # 型号
    firmware: str = ""
    created_at: datetime = field(default_factory=datetime.now)
    updated_at: datetime = field(default_factory=datetime.now)

    def to_dict(self) -> dict:
        data = {
            'id': self.id,
            'name': self.name,
            'ip': self.ip,
            'port': self.port,
            'camera_type': self.camera_type.value,
            'username': self.username,
            'rtsp_url': self.rtsp_url,
            'rtsp_main': self.rtsp_main,
            'rtsp_sub': self.rtsp_sub,
            'location': self.location,
            'room': self.room,
            'floor': self.floor,
            'status': self.status.value,
            'is_enabled': self.is_enabled,
            'last_seen': self.last_seen.isoformat() if self.last_seen else None,
            'config': {
                'analyze_interval': self.config.analyze_interval,
                'fast_interval': self.config.fast_interval,
                'confidence_threshold': self.config.confidence_threshold,
                'motion_threshold': self.config.motion_threshold,
                'use_sub_stream': self.config.use_sub_stream,
                'use_roi': self.config.use_roi,
                'detect_types': self.config.detect_types
            },
            'rois': [
                {
                    'id': r.id,
                    'name': r.name,
                    'type': r.type,
                    'x': r.x,
                    'y': r.y,
                    'width': r.width,
                    'height': r.height,
                    'enabled': r.enabled
                } for r in self.rois
            ],
            'indicators': [
                {
                    'id': i.id,
                    'name': i.name,
                    'x': i.x,
                    'y': i.y,
                    'width': i.width,
                    'height': i.height,
                    'enabled': i.enabled,
                    'hsv_lower': i.hsv_lower,
                    'hsv_upper': i.hsv_upper,
                    'brightness_min': i.brightness_min,
                    'blink_enabled': i.blink_enabled,
                    'blink_min_hz': i.blink_min_hz,
                    'blink_max_hz': i.blink_max_hz,
                    'threshold_min': i.threshold_min,
                    'threshold_max': i.threshold_max
                } for i in self.indicators
            ],
            'meters': [
                {
                    'id': m.id,
                    'name': m.name,
                    'x': m.x,
                    'y': m.y,
                    'width': m.width,
                    'height': m.height,
                    'meter_type': m.meter_type,
                    'enabled': m.enabled,
                    'scale_min': m.scale_min,
                    'scale_max': m.scale_max,
                    'threshold_min': m.threshold_min,
                    'threshold_max': m.threshold_max
                } for m in self.meters
            ],
            'manufacturer': self.manufacturer,
            'model': self.model,
            'created_at': self.created_at.isoformat(),
            'updated_at': self.updated_at.isoformat()
        }
        return data

    @classmethod
    def from_dict(cls, data: dict) -> 'Camera':
        config_data = data.get('config', {})
        config = CameraConfig(
            analyze_interval=config_data.get('analyze_interval', 5.0),
            fast_interval=config_data.get('fast_interval', 1.0),
            confidence_threshold=config_data.get('confidence_threshold', 0.6),
            motion_threshold=config_data.get('motion_threshold', 0.1),
            use_sub_stream=config_data.get('use_sub_stream', True),
            use_roi=config_data.get('use_roi', True),
            detect_types=config_data.get('detect_types', ['fire', 'smoke', 'water', 'intrusion'])
        )

        rois = []
        for r in data.get('rois', []):
            rois.append(CameraROI(
                id=r['id'],
                name=r['name'],
                type=r['type'],
                x=r['x'],
                y=r['y'],
                width=r['width'],
                height=r['height'],
                enabled=r.get('enabled', True)
            ))

        indicators = []
        for i in data.get('indicators', []):
            indicators.append(CameraIndicator(
                id=i['id'],
                name=i['name'],
                x=i['x'],
                y=i['y'],
                width=i['width'],
                height=i['height'],
                enabled=i.get('enabled', True),
                hsv_lower=i.get('hsv_lower', [0, 0, 0]),
                hsv_upper=i.get('hsv_upper', [179, 255, 255]),
                brightness_min=i.get('brightness_min', 0.0),
                blink_enabled=i.get('blink_enabled', False),
                blink_min_hz=i.get('blink_min_hz', 0.0),
                blink_max_hz=i.get('blink_max_hz', 0.0),
                threshold_min=i.get('threshold_min'),
                threshold_max=i.get('threshold_max')
            ))

        meters = []
        for m in data.get('meters', []):
            meters.append(CameraMeter(
                id=m['id'],
                name=m['name'],
                x=m['x'],
                y=m['y'],
                width=m['width'],
                height=m['height'],
                meter_type=m.get('meter_type', 'analog'),
                enabled=m.get('enabled', True),
                scale_min=m.get('scale_min', 0.0),
                scale_max=m.get('scale_max', 100.0),
                threshold_min=m.get('threshold_min'),
                threshold_max=m.get('threshold_max')
            ))

        return cls(
            id=data['id'],
            name=data['name'],
            ip=data.get('ip', ''),
            port=data.get('port', 554),
            camera_type=CameraType(data.get('camera_type', 'hikvision')),
            username=data.get('username', 'admin'),
            password=data.get('password', ''),
            rtsp_url=data.get('rtsp_url', ''),
            rtsp_main=data.get('rtsp_main', ''),
            rtsp_sub=data.get('rtsp_sub', ''),
            location=data.get('location', ''),
            room=data.get('room', ''),
            floor=data.get('floor', ''),
            status=CameraStatus(data.get('status', 'offline')),
            is_enabled=data.get('is_enabled', True),
            config=config,
            rois=rois,
            indicators=indicators,
            meters=meters,
            manufacturer=data.get('manufacturer', ''),
            model=data.get('model', ''),
        )

    def update_status(self, status: CameraStatus):
        """更新状态"""
        self.status = status
        self.last_seen = datetime.now()
        self.updated_at = datetime.now()

    def get_stream_url(self, use_sub: bool = True) -> str:
        """获取流地址"""
        if use_sub and self.rtsp_sub:
            return self.rtsp_sub
        if self.rtsp_main:
            return self.rtsp_main
        return self.rtsp_url

    def add_roi(self, roi: CameraROI):
        """添加ROI"""
        self.rois = [r for r in self.rois if r.type != roi.type or r.name != roi.name]
        self.rois.append(roi)
        self.updated_at = datetime.now()

    def remove_roi(self, roi_id: str):
        """移除ROI"""
        self.rois = [r for r in self.rois if r.id != roi_id]
        self.updated_at = datetime.now()
