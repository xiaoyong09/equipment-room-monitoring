"""
摄像头服务
"""

import os
import uuid
import threading
import time
from typing import List, Optional, Dict, Callable

from ..models.camera import Camera, CameraStatus, CameraType
from ..models.config import SystemConfig
from ..core.video_processor import VideoProcessor, ProcessorConfig, AIEngine, ai_engine
from ..core.stream_adapter import StreamFactory, HikvisionAdapter
from .database import DatabaseService
from .alarm_service import AlarmService
from ..models.alarm import create_ai_alarm, AlarmType as AType


class CameraService:
    """摄像头服务"""
    
    def __init__(self, db: DatabaseService, alarm_service: AlarmService,
                 system_config: Optional[SystemConfig] = None):
        self.db = db
        self.alarm_service = alarm_service
        self.system_config = system_config or SystemConfig()
        self._processors: Dict[str, VideoProcessor] = {}
        self._ai_engine = AIEngine()
    
    def create_camera(
        self,
        name: str,
        ip: str,
        camera_type: CameraType = CameraType.HIKVISION,
        username: str = "admin",
        password: str = "",
        room: str = "",
        location: str = "",
        rtsp_url: str = ""
    ) -> Camera:
        """创建摄像头"""
        # 自动生成RTSP地址
        if not rtsp_url and ip:
            if camera_type == CameraType.HIKVISION:
                rtsp_url = HikvisionAdapter.get_sub_stream_url(ip, username, password)
        
        camera = Camera(
            id=str(uuid.uuid4()),
            name=name,
            ip=ip,
            camera_type=camera_type,
            username=username,
            password=password,
            rtsp_url=rtsp_url,
            rtsp_sub=rtsp_url,  # 子码流用于分析
            rtsp_main=rtsp_url.replace('sub', 'main') if 'sub' in rtsp_url else rtsp_url,
            room=room,
            location=location,
            status=CameraStatus.OFFLINE
        )
        
        self.db.save_camera(camera)
        return camera
    
    def get_camera(self, camera_id: str) -> Optional[Camera]:
        """获取摄像头"""
        return self.db.get_camera(camera_id)
    
    def get_all_cameras(self, room: Optional[str] = None) -> List[Camera]:
        """获取所有摄像头"""
        return self.db.get_all_cameras(room=room)
    
    def update_camera(self, camera: Camera) -> bool:
        """更新摄像头"""
        camera.updated_at
        return self.db.save_camera(camera)
    
    def delete_camera(self, camera_id: str) -> bool:
        """删除摄像头"""
        self.stop_analysis(camera_id)
        return self.db.delete_camera(camera_id)
    
    def _alert_callback(self, camera_id: str, detections: List[Dict]):
        """AI检测报警回调"""
        camera = self.db.get_camera(camera_id)
        if not camera:
            return
        
        for det in detections:
            at = self._map_alarm_type(det.get('label', ''))
            
            alarm = create_ai_alarm(camera_id, camera.name, at, detections)
            self.alarm_service.create_alarm(alarm, cooldown=60)

    def _map_alarm_type(self, label: str) -> AType:
        """AI妫€娴嬫爣绛惧埌鎶ヨ绫诲瀷鏄犲皠"""
        label_map = {
            'fire': AType.FIRE,
            'smoke': AType.SMOKE,
            'water': AType.WATER_LEAK,
            'person': AType.INTRUSION,
            'intrusion': AType.INTRUSION,
            'indicator': AType.ABNORMAL,
            'meter': AType.ABNORMAL,
        }
        return label_map.get(label, AType.ABNORMAL)
    
    def start_analysis(self, camera_id: str) -> bool:
        """启动分析"""
        camera = self.db.get_camera(camera_id)
        if not camera:
            return False
        
        if camera_id in self._processors:
            return True  # 已启动
        
        # 获取流地址
        stream_url = camera.get_stream_url(use_sub=True)
        if not stream_url:
            return False
        
        # 创建配置
        config = {
            'model_path': self.system_config.model_path,
            'analyze_interval': camera.config.analyze_interval,
            'fast_interval': camera.config.fast_interval,
            'confidence_threshold': camera.config.confidence_threshold,
            'use_roi': camera.config.use_roi and len(camera.rois) > 0,
            'use_sub_stream': camera.config.use_sub_stream,
            'detect_types': camera.config.detect_types,
            'indicators': [
                {
                    'id': i.id,
                    'name': i.name,
                    'x': i.x,
                    'y': i.y,
                    'width': i.width,
                    'height': i.height,
                    'hsv_lower': i.hsv_lower,
                    'hsv_upper': i.hsv_upper,
                    'brightness_min': i.brightness_min,
                    'threshold_min': i.threshold_min,
                    'threshold_max': i.threshold_max,
                } for i in camera.indicators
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
                    'scale_min': m.scale_min,
                    'scale_max': m.scale_max,
                    'threshold_min': m.threshold_min,
                    'threshold_max': m.threshold_max,
                } for m in camera.meters
            ],
        }
        
        # 设置ROI
        detection_roi = next((r for r in camera.rois if r.type == 'detection'), None)
        if detection_roi:
            config['roi_x1'] = detection_roi.x
            config['roi_y1'] = detection_roi.y
            config['roi_x2'] = detection_roi.x + detection_roi.width
            config['roi_y2'] = detection_roi.y + detection_roi.height
        
        # 添加到AI引擎
        started = self._ai_engine.add_camera(
            camera_id=camera_id,
            stream_url=stream_url,
            config=config,
            alert_callback=self._alert_callback
        )
        if not started:
            camera.update_status(CameraStatus.ERROR)
            self.db.save_camera(camera)
            return False
        
        processor = self._ai_engine.get_processor(camera_id)
        if not processor:
            camera.update_status(CameraStatus.ERROR)
            self.db.save_camera(camera)
            return False

        self._processors[camera_id] = processor
        camera.update_status(CameraStatus.ANALYZING)
        self.db.save_camera(camera)
        
        return True
    
    def stop_analysis(self, camera_id: str) -> bool:
        """停止分析"""
        camera = self.db.get_camera(camera_id)
        if camera:
            camera.update_status(CameraStatus.ONLINE)
            self.db.save_camera(camera)
        
        self._ai_engine.remove_camera(camera_id)
        self._processors.pop(camera_id, None)
        
        return True
    
    def restart_analysis(self, camera_id: str) -> bool:
        """重启分析"""
        self.stop_analysis(camera_id)
        return self.start_analysis(camera_id)
    
    def get_stats(self, camera_id: str) -> Optional[Dict]:
        """获取摄像头统计"""
        processor = self._processors.get(camera_id)
        if processor:
            return processor.get_stats()
        return None
    
    def get_all_stats(self) -> Dict[str, Dict]:
        """获取所有摄像头统计"""
        return self._ai_engine.get_all_stats()
    
    def capture_snapshot(self, camera_id: str) -> Optional[str]:
        """捕获快照"""
        return self._ai_engine.get_snapshot(camera_id)
    
    def get_analyzing_cameras(self) -> List[str]:
        """获取正在分析的摄像头ID列表"""
        return list(self._processors.keys())
    
    @staticmethod
    def _build_roi_alarm_payload(camera_id: str, roi_result: Dict) -> Dict:
        return {
            "camera_id": camera_id,
            "roi_id": roi_result.get("roi_id"),
            "roi_name": roi_result.get("roi_name"),
            "roi_type": roi_result.get("roi_type"),
            "value": roi_result.get("value"),
            "threshold_min": roi_result.get("threshold_min"),
            "threshold_max": roi_result.get("threshold_max"),
            "severity": roi_result.get("severity"),
        }

    def shutdown(self):
        """关闭服务"""
        for camera_id in list(self._processors.keys()):
            self.stop_analysis(camera_id)
