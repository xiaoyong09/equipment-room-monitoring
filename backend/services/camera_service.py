"""
摄像头服务
"""

import os
import uuid
import threading
import time
import base64
from datetime import datetime, timedelta
from typing import List, Optional, Dict, Callable

from ..models.camera import Camera, CameraStatus, CameraType, normalize_detect_types, normalize_visual_label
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
        self._latest_roi_results: Dict[str, List[Dict]] = {}
        self._roi_update_subscribers: List[Callable[[str, List[Dict]], None]] = []
        self._preview_sessions: Dict[str, Dict] = {}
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
            try:
                rtsp_url = StreamFactory.create_stream_url(
                    camera_type.value,
                    ip=ip,
                    user=username,
                    password=password,
                    channel=1,
                    stream_type="sub",
                )
            except Exception:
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
        self._latest_roi_results.pop(camera_id, None)
        return self.db.delete_camera(camera_id)
    
    def _alert_callback(self, camera_id: str, detections: List[Dict]):
        """AI检测报警回调"""
        camera = self.db.get_camera(camera_id)
        if not camera:
            return
        
        for det in detections:
            at = self._map_alarm_type(det.get('label', ''))
            if at is None:
                continue
            roi_payload = self._build_roi_alarm_payload(camera_id, det) if det.get("roi_id") else None
            alarm = create_ai_alarm(
                camera_id,
                camera.name,
                at,
                [dict(det)],
                roi_payload=roi_payload,
            )
            cooldown = max(0, int(getattr(self.system_config, "alarm_cooldown", 60) or 0))
            self.alarm_service.create_alarm(alarm, cooldown=cooldown)

    def _roi_update_callback(self, camera_id: str, results: List[Dict]):
        cached_results = [dict(result) for result in results]
        self._latest_roi_results[camera_id] = cached_results
        for callback in list(self._roi_update_subscribers):
            callback(camera_id, [dict(result) for result in cached_results])

    def subscribe_roi_updates(self, callback: Callable[[str, List[Dict]], None]):
        self._roi_update_subscribers.append(callback)

    def _map_alarm_type(self, label: str) -> Optional[AType]:
        """AI妫€娴嬫爣绛惧埌鎶ヨ绫诲瀷鏄犲皠"""
        canonical = normalize_visual_label(label)
        label_map = {
            'fire': AType.FIRE,
            'smoke': AType.SMOKE,
            'water_leak': AType.WATER_LEAK,
            'intrusion': AType.INTRUSION,
            'indicator': AType.ABNORMAL,
            'meter': AType.ABNORMAL,
        }
        return label_map.get(canonical or str(label or '').strip().lower())
    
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
            'use_gpu': self.system_config.use_gpu,
            'analyze_interval': camera.config.analyze_interval,
            'fast_interval': camera.config.fast_interval,
            'motion_trigger_interval': camera.config.fast_interval,
            'confidence_threshold': camera.config.confidence_threshold,
            'motion_threshold': camera.config.motion_threshold,
            'use_roi': camera.config.use_roi and len(camera.rois) > 0,
            'use_sub_stream': camera.config.use_sub_stream,
            'detect_types': normalize_detect_types(camera.config.detect_types),
            'critical_mode': getattr(camera.config, 'critical_mode', False),
            'target_alarm_latency_seconds': getattr(camera.config, 'target_alarm_latency_seconds', 3.0),
            'water_confirmation_frames': getattr(camera.config, 'water_confirmation_frames', 2),
            'intrusion_confirmation_frames': getattr(camera.config, 'intrusion_confirmation_frames', 2),
            'indicator_confirmation_frames': getattr(camera.config, 'indicator_confirmation_frames', 3),
            'meter_confirmation_frames': getattr(camera.config, 'meter_confirmation_frames', 3),
            'recovery_confirmation_frames': getattr(camera.config, 'recovery_confirmation_frames', 2),
            'enable_roi_diagnostics': getattr(camera.config, 'enable_roi_diagnostics', False),
            'roi_dark_threshold': getattr(camera.config, 'roi_dark_threshold', 10.0),
            'roi_bright_threshold': getattr(camera.config, 'roi_bright_threshold', 245.0),
            'roi_blur_threshold': getattr(camera.config, 'roi_blur_threshold', 0.0),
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
        try:
            started = self._ai_engine.add_camera(
                camera_id=camera_id,
                stream_url=stream_url,
                config=config,
                alert_callback=self._alert_callback,
                roi_update_callback=self._roi_update_callback,
            )
        except TypeError:
            started = self._ai_engine.add_camera(
                camera_id=camera_id,
                stream_url=stream_url,
                config=config,
                alert_callback=self._alert_callback,
            )
        if not started:
            camera.update_status(CameraStatus.ERROR)
            self.db.update_camera_status(camera.id, CameraStatus.ERROR)
            return False
        
        processor = self._ai_engine.get_processor(camera_id)
        if not processor:
            camera.update_status(CameraStatus.ERROR)
            self.db.update_camera_status(camera.id, CameraStatus.ERROR)
            return False

        self._processors[camera_id] = processor
        camera.update_status(CameraStatus.ANALYZING)
        self.db.update_camera_status(camera.id, CameraStatus.ANALYZING)
        
        return True
    
    def stop_analysis(self, camera_id: str) -> bool:
        """停止分析"""
        camera = self.db.get_camera(camera_id)
        if camera:
            camera.update_status(CameraStatus.ONLINE)
            self.db.update_camera_status(camera.id, CameraStatus.ONLINE)
        
        self._ai_engine.remove_camera(camera_id)
        self._processors.pop(camera_id, None)
        
        return True
    
    def restart_analysis(self, camera_id: str) -> bool:
        """重启分析"""
        self.stop_analysis(camera_id)
        return self.start_analysis(camera_id)

    def reconcile_runtime_state(self) -> int:
        """Normalize persisted camera runtime state for a fresh process."""
        reconciled = 0
        for camera in self.db.get_all_cameras(enabled_only=False):
            if camera.status != CameraStatus.ANALYZING:
                continue
            if camera.id in self._processors:
                continue

            self.db.update_camera_status(camera.id, CameraStatus.ONLINE)
            self._latest_roi_results.pop(camera.id, None)
            reconciled += 1
        return reconciled
    
    def get_stats(self, camera_id: str) -> Optional[Dict]:
        """获取摄像头统计"""
        processor = self._processors.get(camera_id)
        if processor:
            return processor.get_stats()
        return None
    
    def get_latest_roi_results(self, camera_id: str) -> List[Dict]:
        """获取摄像头最新ROI结果"""
        processor = self._processors.get(camera_id)
        if processor and hasattr(processor, "get_latest_roi_results"):
            latest_results = processor.get_latest_roi_results() or []
            cached_results = [dict(result) for result in latest_results]
            self._latest_roi_results[camera_id] = cached_results
            return [dict(result) for result in cached_results]

        cached_results = self._latest_roi_results.get(camera_id, [])
        return [dict(result) for result in cached_results]

    def get_all_stats(self) -> Dict[str, Dict]:
        """获取所有摄像头统计"""
        return self._ai_engine.get_all_stats()

    def bulk_start_analysis(self, camera_ids: List[str]) -> Dict[str, int]:
        started = sum(1 for camera_id in camera_ids if self.start_analysis(camera_id))
        return {"requested": len(camera_ids), "started": started}

    def bulk_stop_analysis(self, camera_ids: List[str]) -> Dict[str, int]:
        stopped = sum(1 for camera_id in camera_ids if self.stop_analysis(camera_id))
        return {"requested": len(camera_ids), "stopped": stopped}

    def bulk_upsert(self, items: List[Dict]) -> Dict[str, int]:
        created = 0
        updated = 0
        for item in items or []:
            camera_id = str(item.get("id", "")).strip()
            existing = self.db.get_camera(camera_id) if camera_id else None
            if existing:
                for key, value in item.items():
                    if hasattr(existing, key):
                        setattr(existing, key, value)
                self.update_camera(existing)
                updated += 1
                continue
            self.create_camera(
                name=item.get("name", ""),
                ip=item.get("ip", ""),
                camera_type=CameraType(item.get("camera_type", CameraType.HIKVISION.value)),
                username=item.get("username", "admin"),
                password=item.get("password", ""),
                room=item.get("room", ""),
                location=item.get("location", ""),
                rtsp_url=item.get("rtsp_url", ""),
            )
            created += 1
        return {"requested": len(items or []), "created": created, "updated": updated}

    @staticmethod
    def _normalize_indicator_payload(items: List[Dict]) -> List[Dict]:
        normalized = []
        for index, item in enumerate(items or [], start=1):
            normalized.append(
                {
                    "id": item.get("id", f"indicator-{index}"),
                    "name": item.get("name", f"Indicator {index}"),
                    "x": int(item.get("x", 0)),
                    "y": int(item.get("y", 0)),
                    "width": int(item.get("width", 0)),
                    "height": int(item.get("height", 0)),
                    "enabled": bool(item.get("enabled", True)),
                    "hsv_lower": list(item.get("hsv_lower", [0, 0, 0])),
                    "hsv_upper": list(item.get("hsv_upper", [179, 255, 255])),
                    "brightness_min": float(item.get("brightness_min", 0.0)),
                    "threshold_min": item.get("threshold_min"),
                    "threshold_max": item.get("threshold_max"),
                }
            )
        return normalized

    @staticmethod
    def _normalize_meter_payload(items: List[Dict]) -> List[Dict]:
        normalized = []
        for index, item in enumerate(items or [], start=1):
            normalized.append(
                {
                    "id": item.get("id", f"meter-{index}"),
                    "name": item.get("name", f"Meter {index}"),
                    "x": int(item.get("x", 0)),
                    "y": int(item.get("y", 0)),
                    "width": int(item.get("width", 0)),
                    "height": int(item.get("height", 0)),
                    "meter_type": item.get("meter_type", "analog"),
                    "enabled": bool(item.get("enabled", True)),
                    "scale_min": float(item.get("scale_min", 0.0)),
                    "scale_max": float(item.get("scale_max", 100.0)),
                    "threshold_min": item.get("threshold_min"),
                    "threshold_max": item.get("threshold_max"),
                }
            )
        return normalized

    def start_roi_preview(self, camera_id: str, indicators: List[Dict], meters: List[Dict], duration_seconds: int = 90) -> Dict:
        camera = self.db.get_camera(camera_id)
        if not camera:
            raise ValueError("camera not found")

        preview = {
            "camera_id": camera_id,
            "preview_active": True,
            "expires_at": (datetime.now() + timedelta(seconds=max(5, int(duration_seconds or 5)))).isoformat(),
            "indicators": self._normalize_indicator_payload(indicators),
            "meters": self._normalize_meter_payload(meters),
        }
        self._preview_sessions[camera_id] = preview

        processor = self._processors.get(camera_id)
        if processor and hasattr(processor, "update_config"):
            processor.update_config(
                indicators=preview["indicators"],
                meters=preview["meters"],
            )

        return dict(preview)

    def clear_roi_preview(self, camera_id: str) -> bool:
        preview = self._preview_sessions.pop(camera_id, None)
        if not preview:
            return False

        camera = self.db.get_camera(camera_id)
        processor = self._processors.get(camera_id)
        if camera and processor and hasattr(processor, "update_config"):
            processor.update_config(
                indicators=[
                    {
                        "id": i.id,
                        "name": i.name,
                        "x": i.x,
                        "y": i.y,
                        "width": i.width,
                        "height": i.height,
                        "enabled": i.enabled,
                        "hsv_lower": i.hsv_lower,
                        "hsv_upper": i.hsv_upper,
                        "brightness_min": i.brightness_min,
                        "threshold_min": i.threshold_min,
                        "threshold_max": i.threshold_max,
                    } for i in camera.indicators
                ],
                meters=[
                    {
                        "id": m.id,
                        "name": m.name,
                        "x": m.x,
                        "y": m.y,
                        "width": m.width,
                        "height": m.height,
                        "meter_type": m.meter_type,
                        "enabled": m.enabled,
                        "scale_min": m.scale_min,
                        "scale_max": m.scale_max,
                        "threshold_min": m.threshold_min,
                        "threshold_max": m.threshold_max,
                    } for m in camera.meters
                ],
            )
        return True

    def get_roi_preview(self, camera_id: str) -> Optional[Dict]:
        preview = self._preview_sessions.get(camera_id)
        if not preview:
            return None
        expires_at = datetime.fromisoformat(preview["expires_at"])
        if expires_at < datetime.now():
            self.clear_roi_preview(camera_id)
            return None
        return dict(preview)

    def copy_roi_profile(self, source_camera_id: str, target_camera_ids: List[str]) -> int:
        source = self.db.get_camera(source_camera_id)
        if not source:
            return 0

        copied = 0
        for target_id in target_camera_ids:
            target = self.db.get_camera(target_id)
            if not target:
                continue
            target.rois = [self.db._serialize_runtime_item(item) for item in source.rois]
            target.indicators = [self.db._serialize_runtime_item(item) for item in source.indicators]
            target.meters = [self.db._serialize_runtime_item(item) for item in source.meters]
            self.db.save_camera(target)
            copied += 1
        return copied
    
    def capture_snapshot(self, camera_id: str) -> Optional[str]:
        """捕获快照"""
        return self._ai_engine.get_snapshot(camera_id)
    
    def get_snapshot_payload(self, camera_id: str) -> Optional[Dict]:
        camera = self.db.get_camera(camera_id)
        if not camera:
            return None

        snapshot = self.capture_snapshot(camera_id)
        if snapshot:
            return {
                "camera_id": camera.id,
                "status": camera.status.value,
                "available": True,
                "reason": None,
                "image": snapshot,
            }

        return {
            "camera_id": camera.id,
            "status": camera.status.value,
            "available": False,
            "reason": "camera_not_analyzing" if camera.status != CameraStatus.ANALYZING else "snapshot_unavailable",
            "image": None,
        }

    def capture_annotation_sample(self, camera_id: str, annotation_service, project_id: str, filename: str = ""):
        snapshot = self.capture_snapshot(camera_id)
        if not snapshot:
            return None
        image_bytes = base64.b64decode(snapshot.encode("ascii"))
        fallback_name = filename or f"{camera_id}-{datetime.now().strftime('%Y%m%d-%H%M%S')}.jpg"
        return annotation_service.enqueue_item(
            project_id=project_id,
            camera_id=camera_id,
            filename=fallback_name,
            image_bytes=image_bytes,
            source_type="camera_snapshot",
        )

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
            "current_value": roi_result.get("value"),
            "threshold": {
                "min": roi_result.get("threshold_min"),
                "max": roi_result.get("threshold_max"),
            },
            "severity": roi_result.get("severity"),
        }

    def shutdown(self):
        """关闭服务"""
        for camera_id in list(self._processors.keys()):
            self.stop_analysis(camera_id)
