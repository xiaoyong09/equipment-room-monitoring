"""
摄像头服务
"""

import os
import uuid
import threading
import time
import base64
from pathlib import Path
from datetime import datetime, timedelta, timezone
from typing import List, Optional, Dict, Callable

import cv2
import numpy as np

from ..models.camera import (
    Camera,
    CameraConfig,
    CameraStatus,
    CameraType,
    merge_camera_config_patch,
    normalize_detect_types,
    normalize_room_type,
    normalize_risk_profile,
    normalize_visual_label,
)
from ..models.config import SystemConfig
from ..core.video_processor import (
    FIRE_SMOKE_DETECT_TYPES,
    VideoProcessor,
    ProcessorConfig,
    AIEngine,
    ai_engine,
)
from ..core.stream_adapter import StreamFactory, HikvisionAdapter
from ..core.water_leak_acceptance import (
    cleanup_reports as cleanup_water_leak_acceptance_reports,
    delete_report as delete_water_leak_acceptance_report,
    get_report_record as get_water_leak_acceptance_report_record,
    list_reports as list_water_leak_acceptance_reports,
    load_report as load_water_leak_acceptance_report,
    resolve_report_artifact as resolve_water_leak_acceptance_report_artifact,
    save_report as save_water_leak_acceptance_report,
)
from .database import DatabaseService
from .alarm_service import AlarmService
from ..models.alarm import create_ai_alarm, AlarmType as AType


class CameraService:
    _HOT_APPLY_CONFIG_FIELDS = (
        'analyze_interval',
        'fast_interval',
        'motion_trigger_interval',
        'confidence_threshold',
        'motion_threshold',
        'use_roi',
        'detect_types',
        'room_type',
        'risk_profile',
        'scene_name',
        'cabinet_name',
        'primary_task',
        'scene_notes',
        'critical_mode',
        'target_alarm_latency_seconds',
        'fire_confirmation_frames',
        'smoke_confirmation_frames',
        'water_confirmation_frames',
        'intrusion_confirmation_frames',
        'indicator_confirmation_frames',
        'meter_confirmation_frames',
        'recovery_confirmation_frames',
        'enable_roi_diagnostics',
        'fire_min_area_ratio',
        'smoke_min_area_ratio',
        'roi_dark_threshold',
        'roi_bright_threshold',
        'roi_blur_threshold',
        'roi_x1',
        'roi_y1',
        'roi_x2',
        'roi_y2',
        'indicators',
        'meters',
        'switches',
        'water_leak_rois',
    )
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
        rtsp_url: str = "",
        config: Optional[Dict] = None,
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
        
        camera_config = CameraConfig(**dict(config or {}))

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
            status=CameraStatus.OFFLINE,
            config=camera_config,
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
            roi_payload = self._build_roi_alarm_payload(camera, det) if det.get("roi_id") else None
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
            'switch': AType.ABNORMAL,
        }
        return label_map.get(canonical or str(label or '').strip().lower())

    @staticmethod
    def _build_indicator_runtime_config(indicator) -> Dict:
        return {
            'id': indicator.id,
            'name': indicator.name,
            'x': indicator.x,
            'y': indicator.y,
            'width': indicator.width,
            'height': indicator.height,
            'enabled': indicator.enabled,
            'hsv_lower': list(indicator.hsv_lower),
            'hsv_upper': list(indicator.hsv_upper),
            'brightness_min': indicator.brightness_min,
            'blink_enabled': indicator.blink_enabled,
            'blink_min_hz': indicator.blink_min_hz,
            'blink_max_hz': indicator.blink_max_hz,
            'threshold_min': indicator.threshold_min,
            'threshold_max': indicator.threshold_max,
            'on_meaning': indicator.on_meaning,
            'off_meaning': indicator.off_meaning,
            'blink_meaning': indicator.blink_meaning,
            'normal_state': indicator.normal_state,
            'alarm_severity': indicator.alarm_severity,
        }

    @staticmethod
    def _build_meter_runtime_config(meter) -> Dict:
        return {
            'id': meter.id,
            'name': meter.name,
            'x': meter.x,
            'y': meter.y,
            'width': meter.width,
            'height': meter.height,
            'meter_type': meter.meter_type,
            'enabled': meter.enabled,
            'scale_min': meter.scale_min,
            'scale_max': meter.scale_max,
            'threshold_min': meter.threshold_min,
            'threshold_max': meter.threshold_max,
            'unit': meter.unit,
            'center_x': meter.center_x,
            'center_y': meter.center_y,
            'angle_min': meter.angle_min,
            'angle_max': meter.angle_max,
            'normal_min': meter.normal_min,
            'normal_max': meter.normal_max,
            'warning_min': meter.warning_min,
            'warning_max': meter.warning_max,
            'needle_hsv_lower': list(meter.needle_hsv_lower),
            'needle_hsv_upper': list(meter.needle_hsv_upper),
            'display_precision': meter.display_precision,
        }

    @staticmethod
    def _build_switch_runtime_config(switch) -> Dict:
        return {
            'id': switch.id,
            'name': switch.name,
            'x': switch.x,
            'y': switch.y,
            'width': switch.width,
            'height': switch.height,
            'enabled': switch.enabled,
            'switch_type': switch.switch_type,
            'detect_mode': switch.detect_mode,
            'center_x': switch.center_x,
            'center_y': switch.center_y,
            'angle_min': switch.angle_min,
            'angle_max': switch.angle_max,
            'states': [dict(state) for state in switch.states],
            'normal_state': switch.normal_state,
            'alarm_severity': switch.alarm_severity,
            'label_hint': switch.label_hint,
        }

    @staticmethod
    def _build_water_leak_runtime_config(roi) -> Dict:
        config = dict(getattr(roi, 'config', {}) or {})
        return {
            'id': roi.id,
            'name': roi.name,
            'x': roi.x,
            'y': roi.y,
            'width': roi.width,
            'height': roi.height,
            'enabled': roi.enabled,
            'config': config,
            'diff_threshold': int(config.get('diff_threshold', 20) or 20),
            'change_ratio_threshold': float(config.get('change_ratio_threshold', 0.12) or 0.12),
            'alarm_severity': str(config.get('alarm_severity', 'warning') or 'warning'),
            'baseline_image_path': str(config.get('baseline_image_path', '') or '').strip(),
            'baseline_captured_at': str(config.get('baseline_captured_at', '') or '').strip(),
        }

    @staticmethod
    def _get_analysis_stream_url(camera: Camera) -> str:
        return camera.get_stream_url(use_sub=bool(getattr(camera.config, 'use_sub_stream', True)))

    def _build_analysis_config(self, camera: Camera) -> Dict:
        config = {
            'model_path': self.system_config.model_path,
            'fire_smoke_model_path': getattr(self.system_config, 'fire_smoke_model_path', ''),
            'use_gpu': self.system_config.use_gpu,
            'analyze_interval': camera.config.analyze_interval,
            'fast_interval': camera.config.fast_interval,
            'motion_trigger_interval': camera.config.fast_interval,
            'confidence_threshold': camera.config.confidence_threshold,
            'motion_threshold': camera.config.motion_threshold,
            'use_roi': camera.config.use_roi and len(camera.rois) > 0,
            'use_sub_stream': camera.config.use_sub_stream,
            'detect_types': normalize_detect_types(camera.config.detect_types),
            'room_type': normalize_room_type(getattr(camera.config, 'room_type', '')),
            'risk_profile': normalize_risk_profile(getattr(camera.config, 'risk_profile', '')),
            'scene_name': getattr(camera.config, 'scene_name', ''),
            'cabinet_name': getattr(camera.config, 'cabinet_name', ''),
            'primary_task': getattr(camera.config, 'primary_task', ''),
            'scene_notes': getattr(camera.config, 'scene_notes', ''),
            'critical_mode': getattr(camera.config, 'critical_mode', False),
            'target_alarm_latency_seconds': getattr(camera.config, 'target_alarm_latency_seconds', 3.0),
            'fire_confirmation_frames': getattr(camera.config, 'fire_confirmation_frames', 2),
            'smoke_confirmation_frames': getattr(camera.config, 'smoke_confirmation_frames', 2),
            'water_confirmation_frames': getattr(camera.config, 'water_confirmation_frames', 2),
            'intrusion_confirmation_frames': getattr(camera.config, 'intrusion_confirmation_frames', 2),
            'indicator_confirmation_frames': getattr(camera.config, 'indicator_confirmation_frames', 3),
            'meter_confirmation_frames': getattr(camera.config, 'meter_confirmation_frames', 3),
            'recovery_confirmation_frames': getattr(camera.config, 'recovery_confirmation_frames', 2),
            'enable_roi_diagnostics': getattr(camera.config, 'enable_roi_diagnostics', False),
            'fire_min_area_ratio': getattr(camera.config, 'fire_min_area_ratio', 0.0),
            'smoke_min_area_ratio': getattr(camera.config, 'smoke_min_area_ratio', 0.0),
            'roi_dark_threshold': getattr(camera.config, 'roi_dark_threshold', 10.0),
            'roi_bright_threshold': getattr(camera.config, 'roi_bright_threshold', 245.0),
            'roi_blur_threshold': getattr(camera.config, 'roi_blur_threshold', 0.0),
            'indicators': [self._build_indicator_runtime_config(i) for i in camera.indicators],
            'meters': [self._build_meter_runtime_config(m) for m in camera.meters],
            'switches': [self._build_switch_runtime_config(s) for s in getattr(camera, 'switches', [])],
            'water_leak_rois': [
                self._build_water_leak_runtime_config(r)
                for r in camera.rois
                if getattr(r, 'type', '') == 'water_leak' and getattr(r, 'enabled', True)
            ],
        }

        detection_roi = next((r for r in camera.rois if r.type == 'detection'), None)
        if detection_roi:
            config['roi_x1'] = detection_roi.x
            config['roi_y1'] = detection_roi.y
            config['roi_x2'] = detection_roi.x + detection_roi.width
            config['roi_y2'] = detection_roi.y + detection_roi.height

        return config
    
    def start_analysis(self, camera_id: str) -> bool:
        """启动分析"""
        camera = self.db.get_camera(camera_id)
        if not camera:
            return False
        
        if camera_id in self._processors:
            return True  # 已启动
        
        # 获取流地址
        stream_url = self._get_analysis_stream_url(camera)
        if not stream_url:
            return False
        
        # 创建配置
        config = self._build_analysis_config(camera)
        legacy_config = {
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
            'scene_name': getattr(camera.config, 'scene_name', ''),
            'cabinet_name': getattr(camera.config, 'cabinet_name', ''),
            'primary_task': getattr(camera.config, 'primary_task', ''),
            'scene_notes': getattr(camera.config, 'scene_notes', ''),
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
            'indicators': [self._build_indicator_runtime_config(i) for i in camera.indicators],
            'meters': [self._build_meter_runtime_config(m) for m in camera.meters],
            'switches': [self._build_switch_runtime_config(s) for s in getattr(camera, 'switches', [])],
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

    def sync_runtime_config(self, camera_id: str) -> Dict:
        camera = self.db.get_camera(camera_id)
        processor = self._processors.get(camera_id)
        result = {
            'camera_id': camera_id,
            'processor_active': bool(processor),
            'applied': False,
            'hot_applied_fields': [],
            'restart_required': False,
            'restart_reasons': [],
        }
        if not camera or not processor:
            return result

        desired_config = self._build_analysis_config(camera)
        desired_detect_types = normalize_detect_types(desired_config.get('detect_types', []))
        desired_fire_smoke_model_path = str(desired_config.get('fire_smoke_model_path', '') or '').strip()
        desired_fire_smoke = (
            set(desired_detect_types) & FIRE_SMOKE_DETECT_TYPES if desired_fire_smoke_model_path else set()
        )
        desired_water_leak_roi = set(desired_detect_types) & {'water_leak'} if desired_config.get('water_leak_rois') else set()
        desired_general = set(desired_detect_types) - desired_fire_smoke - desired_water_leak_roi
        current_stream_url = str(getattr(processor.config, 'stream_url', '') or '').strip()
        desired_stream_url = str(self._get_analysis_stream_url(camera) or '').strip()

        restart_reasons: List[str] = []
        if desired_stream_url != current_stream_url:
            restart_reasons.append('stream_source_changed')
        if desired_general and getattr(processor, 'model', None) is None:
            restart_reasons.append('general_model_required')
        if desired_fire_smoke and getattr(processor, 'fire_smoke_model', None) is None:
            restart_reasons.append('fire_smoke_model_required')

        current_fire_smoke_model_path = str(getattr(processor.config, 'fire_smoke_model_path', '') or '').strip()
        if desired_fire_smoke and desired_fire_smoke_model_path != current_fire_smoke_model_path:
            restart_reasons.append('fire_smoke_model_path_changed')

        hot_apply_kwargs: Dict = {}
        for field in self._HOT_APPLY_CONFIG_FIELDS:
            if field not in desired_config:
                continue
            if field == 'detect_types' and (
                'general_model_required' in restart_reasons or 'fire_smoke_model_required' in restart_reasons
            ):
                continue
            hot_apply_kwargs[field] = desired_config[field]

        if desired_stream_url == current_stream_url:
            hot_apply_kwargs['use_sub_stream'] = desired_config.get('use_sub_stream', True)

        if hot_apply_kwargs:
            processor.update_config(**hot_apply_kwargs)
            result['applied'] = True
            result['hot_applied_fields'] = sorted(hot_apply_kwargs.keys())

        result['restart_required'] = bool(restart_reasons)
        result['restart_reasons'] = list(dict.fromkeys(restart_reasons))
        return result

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

    @staticmethod
    def _list_water_leak_rois(camera: Camera, enabled_only: bool = False) -> List:
        items = []
        for roi in getattr(camera, "rois", []) or []:
            if str(getattr(roi, "type", "")).strip() != "water_leak":
                continue
            if enabled_only and not bool(getattr(roi, "enabled", True)):
                continue
            items.append(roi)
        return items

    @classmethod
    def _find_water_leak_roi(cls, camera: Camera, roi_id: str):
        target_id = str(roi_id or "").strip()
        return next(
            (
                item for item in cls._list_water_leak_rois(camera)
                if str(getattr(item, "id", "")).strip() == target_id
            ),
            None,
        )

    @staticmethod
    def _append_water_leak_baseline_audit(
        config: Optional[Dict],
        *,
        action: str,
        operator: str = "",
        status: str = "success",
        reason: str = "",
        baseline_image_path: str = "",
    ) -> Dict:
        next_config = dict(config or {})
        history = [
            dict(item)
            for item in (next_config.get("baseline_audit") or [])
            if isinstance(item, dict)
        ]
        entry = {
            "action": str(action or "").strip(),
            "at": datetime.now().isoformat(),
            "status": str(status or "success").strip() or "success",
        }
        if str(operator or "").strip():
            entry["operator"] = str(operator).strip()
        if str(reason or "").strip():
            entry["reason"] = str(reason).strip()
        if str(baseline_image_path or "").strip():
            entry["baseline_image_path"] = str(baseline_image_path).strip()
        history.append(entry)
        next_config["baseline_audit"] = history[-10:]
        return next_config

    @staticmethod
    def _derive_water_leak_baseline_status(roi) -> str:
        if not bool(getattr(roi, "enabled", True)):
            return "disabled"

        config = dict(getattr(roi, "config", {}) or {})
        baseline_path = str(config.get("baseline_image_path", "") or "").strip()
        baseline_captured_at = str(config.get("baseline_captured_at", "") or "").strip()
        if not baseline_path and not baseline_captured_at:
            return "missing"
        if baseline_path and not Path(baseline_path).exists():
            return "file_missing"
        return "captured"

    def bulk_upsert(self, items: List[Dict]) -> Dict[str, int]:
        created = 0
        updated = 0
        for item in items or []:
            camera_id = str(item.get("id", "")).strip()
            existing = self.db.get_camera(camera_id) if camera_id else None
            if existing:
                for key, value in item.items():
                    if key == "config" and isinstance(value, dict):
                        existing.config = merge_camera_config_patch(existing.config, value)
                        continue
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
                config=item.get("config", {}),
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
                    "blink_enabled": bool(item.get("blink_enabled", False)),
                    "blink_min_hz": float(item.get("blink_min_hz", 0.0)),
                    "blink_max_hz": float(item.get("blink_max_hz", 0.0)),
                    "threshold_min": item.get("threshold_min"),
                    "threshold_max": item.get("threshold_max"),
                    "on_meaning": item.get("on_meaning", ""),
                    "off_meaning": item.get("off_meaning", ""),
                    "blink_meaning": item.get("blink_meaning", ""),
                    "normal_state": item.get("normal_state", ""),
                    "alarm_severity": item.get("alarm_severity", ""),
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
                    "unit": item.get("unit", ""),
                    "center_x": item.get("center_x"),
                    "center_y": item.get("center_y"),
                    "angle_min": item.get("angle_min"),
                    "angle_max": item.get("angle_max"),
                    "normal_min": item.get("normal_min"),
                    "normal_max": item.get("normal_max"),
                    "warning_min": item.get("warning_min"),
                    "warning_max": item.get("warning_max"),
                    "needle_hsv_lower": list(item.get("needle_hsv_lower") or []),
                    "needle_hsv_upper": list(item.get("needle_hsv_upper") or []),
                    "display_precision": int(item.get("display_precision", 0)),
                }
            )
        return normalized

    @staticmethod
    def _normalize_switch_payload(items: List[Dict]) -> List[Dict]:
        normalized = []
        for index, item in enumerate(items or [], start=1):
            normalized.append(
                {
                    "id": item.get("id", f"switch-{index}"),
                    "name": item.get("name", f"Switch {index}"),
                    "x": int(item.get("x", 0)),
                    "y": int(item.get("y", 0)),
                    "width": int(item.get("width", 0)),
                    "height": int(item.get("height", 0)),
                    "enabled": bool(item.get("enabled", True)),
                    "switch_type": item.get("switch_type", "selector"),
                    "detect_mode": item.get("detect_mode", "angle"),
                    "center_x": item.get("center_x"),
                    "center_y": item.get("center_y"),
                    "angle_min": item.get("angle_min"),
                    "angle_max": item.get("angle_max"),
                    "states": [dict(state) for state in (item.get("states") or []) if isinstance(state, dict)],
                    "normal_state": item.get("normal_state", ""),
                    "alarm_severity": item.get("alarm_severity", ""),
                    "label_hint": item.get("label_hint", ""),
                }
            )
        return normalized

    @staticmethod
    def _normalize_water_leak_payload(items: List[Dict]) -> List[Dict]:
        normalized = []
        for index, item in enumerate(items or [], start=1):
            normalized.append(
                {
                    "id": item.get("id", f"water-leak-{index}"),
                    "name": item.get("name", f"Water Leak {index}"),
                    "x": int(item.get("x", 0)),
                    "y": int(item.get("y", 0)),
                    "width": int(item.get("width", 0)),
                    "height": int(item.get("height", 0)),
                    "enabled": bool(item.get("enabled", True)),
                    "diff_threshold": int(item.get("diff_threshold", 20)),
                    "change_ratio_threshold": float(item.get("change_ratio_threshold", 0.12)),
                    "alarm_severity": item.get("alarm_severity", "warning"),
                    "baseline_image_path": str(item.get("baseline_image_path", "") or "").strip(),
                    "baseline_captured_at": str(item.get("baseline_captured_at", "") or "").strip(),
                }
            )
        return normalized

    @staticmethod
    def _crop_runtime_roi_frame(frame: np.ndarray, roi) -> Optional[np.ndarray]:
        x = int(max(0, getattr(roi, "x", 0)))
        y = int(max(0, getattr(roi, "y", 0)))
        width = int(max(0, getattr(roi, "width", 0)))
        height = int(max(0, getattr(roi, "height", 0)))
        if width <= 0 or height <= 0:
            return None
        x2 = min(frame.shape[1], x + width)
        y2 = min(frame.shape[0], y + height)
        if x2 <= x or y2 <= y:
            return None
        return frame[y:y2, x:x2]

    def _get_water_leak_baseline_dir(self, camera_id: str) -> Path:
        root = Path(str(getattr(self.system_config, "backup_path", "./backups") or "./backups")).resolve()
        target = root / "water-leak-baselines" / str(camera_id or "").strip()
        target.mkdir(parents=True, exist_ok=True)
        return target

    @staticmethod
    def _decode_snapshot_frame(snapshot: str) -> Optional[np.ndarray]:
        if not snapshot:
            return None
        try:
            image_bytes = base64.b64decode(str(snapshot).encode("ascii"))
        except Exception:
            return None
        if not image_bytes:
            return None
        image_buffer = np.frombuffer(image_bytes, dtype=np.uint8)
        if image_buffer.size == 0:
            return None
        frame = cv2.imdecode(image_buffer, cv2.IMREAD_COLOR)
        if frame is None or frame.size == 0:
            return None
        return frame

    def _capture_water_leak_baseline_from_frame(self, camera_id: str, water_roi, frame: np.ndarray, operator: str = "") -> Dict:
        roi_frame = self._crop_runtime_roi_frame(frame, water_roi)
        if roi_frame is None:
            raise ValueError("water leak roi is invalid")

        gray = cv2.cvtColor(roi_frame, cv2.COLOR_BGR2GRAY)
        blurred = cv2.GaussianBlur(gray, (5, 5), 0)
        baseline_dir = self._get_water_leak_baseline_dir(camera_id)
        baseline_path = (baseline_dir / f"{str(getattr(water_roi, 'id', '') or '').strip()}.png").resolve()
        if not cv2.imwrite(str(baseline_path), blurred):
            raise RuntimeError("failed to persist water leak baseline")

        captured_at = datetime.now().isoformat()
        next_config = dict(getattr(water_roi, "config", {}) or {})
        next_config["baseline_image_path"] = str(baseline_path)
        next_config["baseline_captured_at"] = captured_at
        next_config = self._append_water_leak_baseline_audit(
            next_config,
            action="capture",
            operator=operator,
            status="success",
            baseline_image_path=str(baseline_path),
        )
        water_roi.config = next_config
        return {
            "roi_id": str(getattr(water_roi, "id", "") or "").strip(),
            "roi_name": str(getattr(water_roi, "name", "") or "").strip(),
            "baseline_image_path": str(baseline_path),
            "baseline_captured_at": captured_at,
        }

    def _clear_water_leak_baseline_for_roi(self, water_roi, operator: str = "") -> Dict:
        next_config = dict(getattr(water_roi, "config", {}) or {})
        baseline_path = str(next_config.get("baseline_image_path", "") or "").strip()
        if baseline_path:
            try:
                Path(baseline_path).unlink(missing_ok=True)
            except TypeError:
                path = Path(baseline_path)
                if path.exists():
                    path.unlink()

        next_config.pop("baseline_image_path", None)
        next_config.pop("baseline_captured_at", None)
        next_config = self._append_water_leak_baseline_audit(
            next_config,
            action="clear",
            operator=operator,
            status="success",
        )
        water_roi.config = next_config
        return {
            "roi_id": str(getattr(water_roi, "id", "") or "").strip(),
            "roi_name": str(getattr(water_roi, "name", "") or "").strip(),
        }

    def capture_water_leak_baseline(self, camera_id: str, roi_id: str, operator: str = "") -> Dict:
        camera = self.db.get_camera(camera_id)
        if not camera:
            raise LookupError("camera not found")

        water_roi = self._find_water_leak_roi(camera, roi_id)
        if water_roi is None:
            raise LookupError("water leak roi not found")

        snapshot = self.capture_snapshot(camera_id)
        frame = self._decode_snapshot_frame(snapshot or "")
        if frame is None:
            raise RuntimeError("camera snapshot unavailable")

        result = self._capture_water_leak_baseline_from_frame(camera_id, water_roi, frame, operator=operator)
        self.update_camera(camera)

        return {
            "camera_id": camera_id,
            "roi_id": str(roi_id or "").strip(),
            **result,
            "runtime_sync": self.sync_runtime_config(camera.id),
        }

    def clear_water_leak_baseline(self, camera_id: str, roi_id: str, operator: str = "") -> Dict:
        camera = self.db.get_camera(camera_id)
        if not camera:
            raise LookupError("camera not found")

        water_roi = self._find_water_leak_roi(camera, roi_id)
        if water_roi is None:
            raise LookupError("water leak roi not found")

        self._clear_water_leak_baseline_for_roi(water_roi, operator=operator)
        self.update_camera(camera)

        return {
            "camera_id": camera_id,
            "roi_id": str(roi_id or "").strip(),
            "runtime_sync": self.sync_runtime_config(camera.id),
        }

    def bulk_capture_water_leak_baselines(self, camera_ids: List[str], operator: str = "") -> Dict:
        items = []
        processed = 0
        failed = 0
        for camera_id in camera_ids or []:
            camera = self.db.get_camera(camera_id)
            if not camera:
                failed += 1
                items.append({
                    "camera_id": camera_id,
                    "status": "failed",
                    "reason": "camera not found",
                    "captured": 0,
                    "operator": str(operator or "").strip(),
                })
                continue

            water_rois = self._list_water_leak_rois(camera, enabled_only=True)
            if not water_rois:
                failed += 1
                items.append({
                    "camera_id": camera.id,
                    "camera_name": camera.name,
                    "status": "failed",
                    "reason": "no water leak rois configured",
                    "captured": 0,
                    "operator": str(operator or "").strip(),
                })
                continue

            snapshot = self.capture_snapshot(camera.id)
            frame = self._decode_snapshot_frame(snapshot or "")
            if frame is None:
                failed += 1
                items.append({
                    "camera_id": camera.id,
                    "camera_name": camera.name,
                    "status": "failed",
                    "reason": "camera snapshot unavailable",
                    "captured": 0,
                    "operator": str(operator or "").strip(),
                })
                continue

            captured_items = []
            roi_errors = []
            for water_roi in water_rois:
                try:
                    captured_items.append(
                        self._capture_water_leak_baseline_from_frame(camera.id, water_roi, frame, operator=operator)
                    )
                except (RuntimeError, ValueError) as exc:
                    roi_errors.append({
                        "roi_id": str(getattr(water_roi, "id", "") or "").strip(),
                        "roi_name": str(getattr(water_roi, "name", "") or "").strip(),
                        "reason": str(exc),
                    })

            if captured_items or roi_errors:
                self.update_camera(camera)
            runtime_sync = self.sync_runtime_config(camera.id)

            status = "success"
            if roi_errors and captured_items:
                status = "partial"
            elif roi_errors:
                status = "failed"

            if captured_items:
                processed += 1
            elif status == "failed":
                failed += 1

            items.append({
                "camera_id": camera.id,
                "camera_name": camera.name,
                "status": status,
                "captured": len(captured_items),
                "failed_rois": len(roi_errors),
                "roi_results": captured_items,
                "roi_errors": roi_errors,
                "operator": str(operator or "").strip(),
                "runtime_sync": runtime_sync,
                "reason": roi_errors[0]["reason"] if status == "failed" and roi_errors else "",
            })

        return {
            "requested": len(camera_ids or []),
            "processed": processed,
            "failed": failed,
            "items": items,
        }

    def bulk_clear_water_leak_baselines(self, camera_ids: List[str], operator: str = "") -> Dict:
        items = []
        processed = 0
        failed = 0
        for camera_id in camera_ids or []:
            camera = self.db.get_camera(camera_id)
            if not camera:
                failed += 1
                items.append({
                    "camera_id": camera_id,
                    "status": "failed",
                    "reason": "camera not found",
                    "cleared": 0,
                    "operator": str(operator or "").strip(),
                })
                continue

            water_rois = self._list_water_leak_rois(camera)
            if not water_rois:
                failed += 1
                items.append({
                    "camera_id": camera.id,
                    "camera_name": camera.name,
                    "status": "failed",
                    "reason": "no water leak rois configured",
                    "cleared": 0,
                    "operator": str(operator or "").strip(),
                })
                continue

            cleared_items = []
            for water_roi in water_rois:
                config = dict(getattr(water_roi, "config", {}) or {})
                if not str(config.get("baseline_image_path", "") or "").strip() and not str(config.get("baseline_captured_at", "") or "").strip():
                    continue
                cleared_items.append(self._clear_water_leak_baseline_for_roi(water_roi, operator=operator))

            if cleared_items:
                self.update_camera(camera)
            runtime_sync = self.sync_runtime_config(camera.id)
            processed += 1
            items.append({
                "camera_id": camera.id,
                "camera_name": camera.name,
                "status": "success",
                "cleared": len(cleared_items),
                "skipped": max(0, len(water_rois) - len(cleared_items)),
                "roi_results": cleared_items,
                "operator": str(operator or "").strip(),
                "runtime_sync": runtime_sync,
            })

        return {
            "requested": len(camera_ids or []),
            "processed": processed,
            "failed": failed,
            "items": items,
        }

    def build_water_leak_commissioning_summary(self, camera_ids: List[str]) -> Dict:
        items = []
        processed = 0
        failed = 0
        for camera_id in camera_ids or []:
            camera = self.db.get_camera(camera_id)
            if not camera:
                failed += 1
                items.append({
                    "camera_id": camera_id,
                    "status": "failed",
                    "reason": "camera not found",
                    "rois": [],
                })
                continue

            roi_items = []
            ready_roi_count = 0
            pending_roi_count = 0
            for roi in self._list_water_leak_rois(camera):
                config = dict(getattr(roi, "config", {}) or {})
                baseline_status = self._derive_water_leak_baseline_status(roi)
                if baseline_status == "captured":
                    ready_roi_count += 1
                elif bool(getattr(roi, "enabled", True)):
                    pending_roi_count += 1
                audit_history = [
                    dict(item)
                    for item in (config.get("baseline_audit") or [])
                    if isinstance(item, dict)
                ]
                roi_items.append({
                    "roi_id": str(getattr(roi, "id", "") or "").strip(),
                    "roi_name": str(getattr(roi, "name", "") or "").strip(),
                    "enabled": bool(getattr(roi, "enabled", True)),
                    "diff_threshold": int(config.get("diff_threshold", 20) or 20),
                    "change_ratio_threshold": float(config.get("change_ratio_threshold", 0.12) or 0.12),
                    "alarm_severity": str(config.get("alarm_severity", "warning") or "warning"),
                    "baseline_image_path": str(config.get("baseline_image_path", "") or "").strip(),
                    "baseline_captured_at": str(config.get("baseline_captured_at", "") or "").strip(),
                    "baseline_status": baseline_status,
                    "last_audit": audit_history[-1] if audit_history else None,
                })

            processed += 1
            items.append({
                "camera_id": camera.id,
                "camera_name": camera.name,
                "room": camera.room,
                "location": camera.location,
                "status": "success",
                "water_leak_roi_count": len(roi_items),
                "ready_roi_count": ready_roi_count,
                "pending_roi_count": pending_roi_count,
                "rois": roi_items,
            })

        return {
            "requested": len(camera_ids or []),
            "processed": processed,
            "failed": failed,
            "items": items,
        }

    def _get_water_leak_acceptance_root(self) -> Path:
        log_path = str(getattr(self.system_config, "log_path", "./logs") or "./logs").strip()
        return (Path(log_path).resolve() / "water-leak-acceptance")

    @staticmethod
    def _normalize_water_acceptance_room_name(room_name) -> str:
        text = str(room_name or "").strip()
        return text or "Unassigned"

    @staticmethod
    def _parse_water_acceptance_datetime(value) -> Optional[datetime]:
        text = str(value or "").strip()
        if not text:
            return None
        try:
            parsed = datetime.fromisoformat(text)
        except ValueError:
            return None
        if parsed.tzinfo is None:
            local_tz = datetime.now().astimezone().tzinfo or timezone.utc
            parsed = parsed.replace(tzinfo=local_tz)
        return parsed.astimezone(timezone.utc)

    def build_water_leak_room_activity_index(self) -> Dict[str, str]:
        activity_index: Dict[str, str] = {}
        for camera in self.get_all_cameras(room=None):
            detect_types = list(getattr(getattr(camera, "config", None), "detect_types", []) or [])
            if "water_leak" not in detect_types:
                continue

            room_name = self._normalize_water_acceptance_room_name(getattr(camera, "room", ""))
            candidate_times: List[datetime] = []

            updated_at = getattr(camera, "updated_at", None)
            if isinstance(updated_at, datetime):
                updated_text = updated_at.isoformat()
            else:
                updated_text = updated_at
            parsed_updated_at = self._parse_water_acceptance_datetime(updated_text)
            if parsed_updated_at is not None:
                candidate_times.append(parsed_updated_at)

            for roi in getattr(camera, "rois", []) or []:
                if getattr(roi, "type", "") != "water_leak" or not getattr(roi, "enabled", True):
                    continue
                roi_config = dict(getattr(roi, "config", {}) or {})
                parsed_baseline_at = self._parse_water_acceptance_datetime(roi_config.get("baseline_captured_at"))
                if parsed_baseline_at is not None:
                    candidate_times.append(parsed_baseline_at)

            if not candidate_times:
                continue

            latest_activity_at = max(candidate_times)
            previous_activity_at = self._parse_water_acceptance_datetime(activity_index.get(room_name))
            if previous_activity_at is None or latest_activity_at > previous_activity_at:
                activity_index[room_name] = latest_activity_at.isoformat()

        return activity_index

    def _annotate_water_leak_acceptance_report_record(self, record: Dict, room_activity_index: Dict[str, str]) -> Dict:
        item = dict(record or {})
        room_name = self._normalize_water_acceptance_room_name(item.get("room_name"))
        latest_room_activity_at = room_activity_index.get(room_name, "")
        latest_activity = self._parse_water_acceptance_datetime(latest_room_activity_at)
        report_time = self._parse_water_acceptance_datetime(item.get("saved_at") or item.get("checked_at"))

        if latest_activity is None or report_time is None:
            report_freshness = "unknown"
        elif report_time < latest_activity:
            report_freshness = "stale"
        else:
            report_freshness = "fresh"

        item["latest_room_activity_at"] = latest_room_activity_at
        item["report_freshness"] = report_freshness
        item["report_needs_refresh"] = report_freshness == "stale"
        return item

    def save_water_leak_acceptance_report(self, report: Dict) -> Dict:
        return save_water_leak_acceptance_report(report, self._get_water_leak_acceptance_root())

    def list_water_leak_acceptance_reports(self) -> Dict:
        result = list_water_leak_acceptance_reports(self._get_water_leak_acceptance_root())
        room_activity_index = self.build_water_leak_room_activity_index()
        items = [
            self._annotate_water_leak_acceptance_report_record(item, room_activity_index)
            for item in list((result or {}).get("items") or [])
        ]
        return {
            **(result or {}),
            "items": items,
            "total": len(items),
        }

    def get_water_leak_acceptance_report(self, report_id: str) -> Dict:
        return load_water_leak_acceptance_report(self._get_water_leak_acceptance_root(), report_id)

    def get_water_leak_acceptance_report_record(self, report_id: str) -> Dict:
        return get_water_leak_acceptance_report_record(self._get_water_leak_acceptance_root(), report_id)

    def resolve_water_leak_acceptance_report_artifact(self, report_id: str, kind: str):
        return resolve_water_leak_acceptance_report_artifact(
            self._get_water_leak_acceptance_root(),
            report_id,
            kind,
        )

    def delete_water_leak_acceptance_report(self, report_id: str) -> bool:
        return delete_water_leak_acceptance_report(self._get_water_leak_acceptance_root(), report_id)

    def cleanup_water_leak_acceptance_reports(
        self,
        *,
        retention_count=None,
        retention_days=None,
    ) -> Dict:
        return cleanup_water_leak_acceptance_reports(
            self._get_water_leak_acceptance_root(),
            retention_count=retention_count,
            retention_days=retention_days,
        )

    def start_roi_preview(
        self,
        camera_id: str,
        indicators: List[Dict],
        meters: List[Dict],
        switches: Optional[List[Dict]] = None,
        water_leak_rois: Optional[List[Dict]] = None,
        duration_seconds: int = 90,
    ) -> Dict:
        camera = self.db.get_camera(camera_id)
        if not camera:
            raise ValueError("camera not found")

        preview = {
            "camera_id": camera_id,
            "preview_active": True,
            "expires_at": (datetime.now() + timedelta(seconds=max(5, int(duration_seconds or 5)))).isoformat(),
            "indicators": self._normalize_indicator_payload(indicators),
            "meters": self._normalize_meter_payload(meters),
            "switches": self._normalize_switch_payload(switches or []),
            "water_leak_rois": self._normalize_water_leak_payload(water_leak_rois or []),
        }
        self._preview_sessions[camera_id] = preview

        processor = self._processors.get(camera_id)
        if processor and hasattr(processor, "update_config"):
            processor.update_config(
                indicators=preview["indicators"],
                meters=preview["meters"],
                switches=preview["switches"],
                water_leak_rois=preview["water_leak_rois"],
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
                    self._build_indicator_runtime_config(i) for i in camera.indicators
                ],
                meters=[
                    self._build_meter_runtime_config(m) for m in camera.meters
                ],
                switches=[
                    self._build_switch_runtime_config(s) for s in getattr(camera, "switches", [])
                ],
                water_leak_rois=[
                    self._build_water_leak_runtime_config(r)
                    for r in camera.rois
                    if getattr(r, "type", "") == "water_leak" and getattr(r, "enabled", True)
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
            target.switches = [self.db._serialize_runtime_item(item) for item in getattr(source, "switches", [])]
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
    def _coerce_optional_float(value):
        if value is None or value == "":
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _find_camera_roi_config(camera, roi_type: str, roi_id: str):
        if camera is None:
            return None

        collections = {
            "indicator": getattr(camera, "indicators", []) or [],
            "meter": getattr(camera, "meters", []) or [],
            "switch": getattr(camera, "switches", []) or [],
            "water_leak": [
                item for item in (getattr(camera, "rois", []) or [])
                if str(getattr(item, "type", "")).strip() == "water_leak"
            ],
        }
        for item in collections.get(roi_type, []):
            if str(getattr(item, "id", "")).strip() == roi_id:
                return item
        return None

    @staticmethod
    def _normalize_roi_state_label(roi_type: str, state: str) -> str:
        label_map = {
            "indicator": {
                "normal": "正常",
                "on": "亮",
                "off": "灭",
                "blink": "闪烁",
                "unavailable": "不可用",
            },
            "meter": {
                "normal": "正常",
                "high": "偏高",
                "low": "偏低",
                "unavailable": "不可用",
            },
            "water_leak": {
                "baseline_pending": "基线待建立",
                "dry": "干燥",
                "wet": "积水",
                "unavailable": "不可用",
            },
        }
        normalized_state = str(state or "").strip()
        return label_map.get(roi_type, {}).get(normalized_state, normalized_state)

    @staticmethod
    def _lookup_switch_state_label(states: List[Dict], code: str) -> str:
        normalized_code = str(code or "").strip()
        if not normalized_code:
            return ""
        for item in states or []:
            if str(item.get("code", "")).strip() == normalized_code:
                return str(item.get("label") or normalized_code).strip()
        return normalized_code

    @staticmethod
    def _format_numeric_value(value, precision: int = 0, unit: str = "") -> str:
        if value is None or value == "":
            return ""
        try:
            numeric = float(value)
            text = f"{numeric:.{max(0, int(precision or 0))}f}"
        except (TypeError, ValueError):
            text = str(value)
        return f"{text} {unit}".strip()

    @classmethod
    def _build_roi_alarm_payload(cls, camera_or_id, roi_result: Dict) -> Dict:
        camera = camera_or_id if hasattr(camera_or_id, "id") else None
        camera_id = str(getattr(camera, "id", "") if camera is not None else camera_or_id or "").strip()
        camera_name = str(getattr(camera, "name", "") or "").strip()
        config = getattr(camera, "config", None)

        roi_id = str(roi_result.get("roi_id") or "").strip()
        roi_type = str(roi_result.get("roi_type") or "").strip()
        roi_name = str(roi_result.get("roi_name") or roi_id or "ROI").strip()
        roi_config = cls._find_camera_roi_config(camera, roi_type, roi_id)

        current_value = roi_result.get("value")
        threshold_min = cls._coerce_optional_float(roi_result.get("threshold_min"))
        threshold_max = cls._coerce_optional_float(roi_result.get("threshold_max"))
        severity = str(roi_result.get("severity") or "warning").strip() or "warning"
        state = str(roi_result.get("state") or "").strip()
        state_label = str(roi_result.get("state_label") or "").strip()
        normal_state = str(roi_result.get("normal_state") or "").strip()
        normal_state_label = ""
        quality_status = str(roi_result.get("quality_status") or "normal").strip() or "normal"
        quality_ok_raw = roi_result.get("quality_ok")
        quality_ok = bool(quality_ok_raw) if quality_ok_raw is not None else quality_status == "normal"
        unit = ""
        display_value = ""

        if roi_type == "meter":
            unit = str(getattr(roi_config, "unit", "") or "").strip()
            precision = int(getattr(roi_config, "display_precision", 0) or 0) if roi_config else 0
            state_label = state_label or cls._normalize_roi_state_label("meter", state)
            display_value = cls._format_numeric_value(current_value, precision, unit)
        elif roi_type == "indicator":
            state_label = state_label or cls._normalize_roi_state_label("indicator", state)
            normal_state = normal_state or str(getattr(roi_config, "normal_state", "") or "").strip()
            normal_state_label = cls._normalize_roi_state_label("indicator", normal_state) if normal_state else ""
            meaning_field_map = {
                "on": "on_meaning",
                "off": "off_meaning",
                "blink": "blink_meaning",
            }
            meaning_field = meaning_field_map.get(state)
            meaning = str(getattr(roi_config, meaning_field, "") or "").strip() if roi_config and meaning_field else ""
            if state_label and meaning:
                display_value = f"{state_label}（{meaning}）"
            else:
                display_value = state_label or meaning
        elif roi_type == "water_leak":
            state_label = state_label or cls._normalize_roi_state_label("water_leak", state)
            if current_value is not None:
                try:
                    ratio_text = f"{float(current_value):.1%}"
                except (TypeError, ValueError):
                    ratio_text = str(current_value)
                display_value = f"{state_label}（{ratio_text}）" if state_label else ratio_text
            else:
                display_value = state_label
        elif roi_type == "switch":
            switch_states = [dict(item) for item in getattr(roi_config, "states", [])] if roi_config else []
            state_label = state_label or cls._lookup_switch_state_label(switch_states, state)
            normal_state = normal_state or str(getattr(roi_config, "normal_state", "") or "").strip()
            normal_state_label = cls._lookup_switch_state_label(switch_states, normal_state) if normal_state else ""
            display_value = state_label or state
        else:
            state_label = state_label or state
            display_value = str(current_value) if current_value is not None else ""

        if not display_value and state_label:
            display_value = state_label
        if not display_value and current_value is not None:
            display_value = str(current_value)

        return {
            "camera_id": camera_id,
            "camera_name": camera_name,
            "scene_name": str(getattr(config, "scene_name", "") or "").strip(),
            "cabinet_name": str(getattr(config, "cabinet_name", "") or "").strip(),
            "roi_id": roi_id,
            "roi_name": roi_name,
            "roi_type": roi_type,
            "current_value": current_value,
            "display_value": display_value,
            "unit": unit,
            "state": state,
            "state_label": state_label,
            "normal_state": normal_state,
            "normal_state_label": normal_state_label,
            "quality_status": quality_status,
            "quality_ok": quality_ok,
            "threshold_min": threshold_min,
            "threshold_max": threshold_max,
            "threshold": {
                "min": threshold_min,
                "max": threshold_max,
            },
            "severity": severity,
        }

    def shutdown(self):
        """关闭服务"""
        for camera_id in list(self._processors.keys()):
            self.stop_analysis(camera_id)
