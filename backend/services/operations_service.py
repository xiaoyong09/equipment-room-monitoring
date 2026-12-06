"""
Operations overview and background monitoring service.
"""

from __future__ import annotations

from datetime import datetime
import logging
import shutil
import threading
import time
from pathlib import Path
from typing import Dict, List, Optional

from ..core.deployment import collect_delivery_readiness
from ..core.diagnostics import cleanup_diagnostics_history
from ..models.alarm import AlarmLevel, AlarmStatus, AlarmType, create_system_alarm
from ..models.camera import CameraStatus
from ..models.config import SystemConfig
from ..models.sensor import SensorStatus


logger = logging.getLogger(__name__)


class OperationsService:
    """Builds operational overview and raises offline/system alarms."""

    def __init__(
        self,
        db,
        alarm_service,
        camera_service,
        sensor_service,
        gateway_service=None,
        system_config: Optional[SystemConfig] = None,
        *,
        config_path: str = "./config/system.json",
        service_started_at: Optional[datetime] = None,
    ):
        self.db = db
        self.alarm_service = alarm_service
        self.camera_service = camera_service
        self.sensor_service = sensor_service
        self.gateway_service = gateway_service
        self.system_config = system_config or SystemConfig()
        self.config_path = config_path
        self.service_started_at = service_started_at or datetime.now()
        self._running = False
        self._thread: Optional[threading.Thread] = None

    def start(self):
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self):
        self._running = False
        if self._thread:
            self._thread.join(timeout=2)

    def _loop(self):
        while self._running:
            interval = max(5, int(getattr(self.system_config, "operations_check_interval_seconds", 30) or 30))
            time.sleep(interval)
            if not self._running:
                break
            self._run_cycle()

    def _run_cycle(self):
        if self.gateway_service:
            try:
                self.gateway_service.poll_due_gateways()
            except Exception:
                logger.exception("Gateway polling cycle failed")
        try:
            cleanup_diagnostics_history(Path(self.system_config.backup_path) / "diagnostics", self.system_config)
        except Exception:
            logger.exception("Diagnostics cleanup cycle failed")
        try:
            self.run_checks()
        except Exception:
            logger.exception("Operations health-check cycle failed")

    @staticmethod
    def _format_uptime(uptime_seconds: int) -> str:
        hours = uptime_seconds // 3600
        minutes = (uptime_seconds % 3600) // 60
        return f"{hours}h {minutes}m"

    @staticmethod
    def _parse_timestamp(value) -> Optional[datetime]:
        if not value:
            return None
        if isinstance(value, datetime):
            return value
        if isinstance(value, (int, float)):
            return datetime.fromtimestamp(value)
        if isinstance(value, str):
            try:
                return datetime.fromisoformat(value)
            except ValueError:
                return None
        return None

    def _camera_in_commissioning_grace(self, camera, now: datetime) -> bool:
        grace_seconds = max(
            int(getattr(self.system_config, "camera_offline_after_seconds", 30) or 30),
            300,
        )
        created_at = self._parse_timestamp(getattr(camera, "created_at", None))
        if not created_at:
            return False
        if (now - created_at).total_seconds() >= grace_seconds:
            return False

        status = getattr(camera, "status", None)
        last_seen = self._parse_timestamp(getattr(camera, "last_seen", None))
        return status in {CameraStatus.OFFLINE, CameraStatus.ONLINE} and last_seen is None

    def _sensor_in_commissioning_grace(self, sensor, gateway, now: datetime) -> bool:
        grace_seconds = max(
            int(getattr(self.system_config, "sensor_offline_after_seconds", 300) or 300),
            int(getattr(self.system_config, "gateway_offline_after_seconds", 300) or 300),
            300,
        )
        if sensor.status != SensorStatus.OFFLINE or self._parse_timestamp(sensor.last_value_time):
            return False

        created_at = self._parse_timestamp(getattr(sensor, "created_at", None))
        if created_at and (now - created_at).total_seconds() < grace_seconds:
            return True

        if gateway is None or str(getattr(gateway, "status", "") or "").strip().lower() != "online":
            return False
        last_seen = self._parse_timestamp(getattr(gateway, "last_seen", None))
        return bool(last_seen and (now - last_seen).total_seconds() < grace_seconds)

    @staticmethod
    def _build_camera_offline_risk(
        status: CameraStatus,
        *,
        in_commissioning_grace: bool,
        stale_runtime: bool,
        last_frame_at: Optional[datetime],
        offline_after: int,
    ) -> tuple[Optional[str], Optional[str]]:
        if in_commissioning_grace:
            return "commissioning", "新建设备处于调试宽限期"
        if status == CameraStatus.OFFLINE:
            return "offline", "设备状态为离线"
        if status == CameraStatus.ERROR:
            return "error", "设备状态为异常"
        if stale_runtime:
            if last_frame_at:
                return "stale_frame", f"最后一帧距今超过 {offline_after} 秒"
            return "no_frame", "分析中但尚未建立有效帧"
        return None, None

    def _build_service_overview(self) -> Dict:
        uptime_seconds = max(0, int((datetime.now() - self.service_started_at).total_seconds()))
        return {
            "started_at": self.service_started_at.isoformat(),
            "uptime_seconds": uptime_seconds,
            "uptime_text": self._format_uptime(uptime_seconds),
            "readiness": collect_delivery_readiness(self.system_config, self.config_path),
        }

    def _build_storage_overview(self) -> Dict:
        probe_path = Path(self.system_config.db_path).expanduser().resolve()
        probe_target = probe_path if probe_path.exists() else probe_path.parent
        usage = shutil.disk_usage(probe_target)
        free_gb = usage.free / (1024 ** 3)
        threshold = float(getattr(self.system_config, "disk_free_warning_gb", 5.0) or 5.0)
        return {
            "total_bytes": usage.total,
            "used_bytes": usage.used,
            "free_bytes": usage.free,
            "free_gb": round(free_gb, 2),
            "warning_threshold_gb": threshold,
            "is_low": free_gb <= threshold,
        }

    def _build_camera_entries(self) -> List[Dict]:
        entries = []
        offline_after = int(getattr(self.system_config, "camera_offline_after_seconds", 30) or 30)
        now = datetime.now()
        for camera in self.camera_service.get_all_cameras(room=None):
            processor = self.camera_service._processors.get(camera.id)
            stats = processor.get_stats() if processor and hasattr(processor, "get_stats") else {}
            last_frame_at = self._parse_timestamp(stats.get("last_frame_at"))
            last_analyze_at = self._parse_timestamp(stats.get("last_analyze_at"))
            in_commissioning_grace = self._camera_in_commissioning_grace(camera, now)
            effective_status = (
                CameraStatus.OFFLINE
                if in_commissioning_grace and camera.status == CameraStatus.ONLINE
                else camera.status
            )
            stale_runtime = bool(
                camera.status == CameraStatus.ANALYZING
                and last_frame_at
                and (now - last_frame_at).total_seconds() > offline_after
            )
            offline_risk_code, offline_risk_reason = self._build_camera_offline_risk(
                effective_status,
                in_commissioning_grace=in_commissioning_grace,
                stale_runtime=stale_runtime,
                last_frame_at=last_frame_at,
                offline_after=offline_after,
            )
            entries.append(
                {
                    "id": camera.id,
                    "name": camera.name,
                    "room": camera.room,
                    "location": camera.location,
                    "status": effective_status.value,
                    "frames_read": stats.get("frames_read", 0),
                    "frames_analyzed": stats.get("frames_analyzed", 0),
                    "alerts_triggered": stats.get("alerts_triggered", 0),
                    "uptime": stats.get("uptime"),
                    "last_frame_at": last_frame_at.isoformat() if last_frame_at else None,
                    "last_analyze_at": last_analyze_at.isoformat() if last_analyze_at else None,
                    "last_successful_read_at": stats.get("last_successful_read_at"),
                    "frame_read_failures": stats.get("frame_read_failures", 0),
                    "is_offline_risk": (stale_runtime or effective_status in {CameraStatus.OFFLINE, CameraStatus.ERROR}) and not in_commissioning_grace,
                    "offline_risk_code": offline_risk_code,
                    "offline_risk_reason": offline_risk_reason,
                }
            )
        return entries

    def _build_sensor_entries(self) -> List[Dict]:
        entries = []
        offline_after = int(getattr(self.system_config, "sensor_offline_after_seconds", 300) or 300)
        now = datetime.now()
        gateways_by_id = {}
        if self.gateway_service:
            gateways_by_id = {gateway.id: gateway for gateway in self.gateway_service.get_all_gateways()}
        for sensor in self.sensor_service.get_all_sensors():
            last_value_time = self._parse_timestamp(sensor.last_value_time)
            stale = bool(last_value_time and (now - last_value_time).total_seconds() > offline_after)
            gateway = gateways_by_id.get(str(sensor.gateway_id or "").strip())
            in_commissioning_grace = self._sensor_in_commissioning_grace(sensor, gateway, now)
            offline_risk = (stale or sensor.status == SensorStatus.OFFLINE) and not in_commissioning_grace
            offline_risk_code = None
            if in_commissioning_grace:
                offline_risk_code = "commissioning"
            elif stale:
                offline_risk_code = "stale_value"
            elif sensor.status == SensorStatus.OFFLINE:
                offline_risk_code = "offline"
            entries.append(
                {
                    "id": sensor.id,
                    "name": sensor.name,
                    "room": sensor.room,
                    "location": sensor.location,
                    "gateway_id": sensor.gateway_id,
                    "status": sensor.status.value,
                    "current_value": sensor.current_value,
                    "last_value_time": last_value_time.isoformat() if last_value_time else None,
                    "is_offline_risk": offline_risk,
                    "offline_risk_code": offline_risk_code,
                }
            )
        return entries

    def _build_gateway_entries(self, sensor_entries: List[Dict]) -> List[Dict]:
        grouped: Dict[str, List[Dict]] = {}
        offline_after = int(getattr(self.system_config, "gateway_offline_after_seconds", 300) or 300)
        now = datetime.now()
        for sensor in sensor_entries:
            gateway_id = str(sensor.get("gateway_id", "")).strip()
            if not gateway_id:
                continue
            grouped.setdefault(gateway_id, []).append(sensor)

        entries_by_id: Dict[str, Dict] = {}
        if self.gateway_service:
            for gateway in self.gateway_service.get_all_gateways():
                last_seen = gateway.last_seen
                stale = bool(last_seen and (now - last_seen).total_seconds() > offline_after)
                entries_by_id[gateway.id] = {
                    "id": gateway.id,
                    "name": gateway.name,
                    "device_type": gateway.device_type,
                    "room": gateway.room,
                    "sensor_count": 0,
                    "last_seen": last_seen.isoformat() if last_seen else None,
                    "is_offline_risk": stale or gateway.status == "offline",
                    "direct_offline_risk": stale or gateway.status == "offline",
                    "sensor_offline_risk_count": 0,
                }

        for gateway_id, sensors in grouped.items():
            last_times = [self._parse_timestamp(sensor.get("last_value_time")) for sensor in sensors if sensor.get("last_value_time")]
            last_seen = max(last_times) if last_times else None
            stale = bool(last_seen and (now - last_seen).total_seconds() > offline_after)
            base = entries_by_id.get(gateway_id, {
                "id": gateway_id,
                "name": gateway_id,
                "device_type": "unknown",
                "room": "",
                "sensor_count": 0,
                "last_seen": None,
                "is_offline_risk": False,
                "direct_offline_risk": False,
                "sensor_offline_risk_count": 0,
            })
            if last_seen and (not base["last_seen"] or last_seen.isoformat() > base["last_seen"]):
                base["last_seen"] = last_seen.isoformat()
            base["sensor_count"] = len(sensors)
            sensor_offline_count = sum(1 for sensor in sensors if sensor.get("is_offline_risk"))
            base["sensor_offline_risk_count"] = sensor_offline_count
            has_registered_gateway = gateway_id in entries_by_id
            if has_registered_gateway:
                base["is_offline_risk"] = bool(base.get("direct_offline_risk")) or stale
            else:
                base["is_offline_risk"] = base["is_offline_risk"] or stale or sensor_offline_count > 0
            entries_by_id[gateway_id] = base

        return list(entries_by_id.values())

    @staticmethod
    def _iter_water_acceptance_remediation_candidates(room_name: str, commissioning: Dict) -> List[Dict]:
        candidates: List[Dict] = []
        for item in commissioning.get("items", []):
            if str(item.get("status", "") or "").strip() != "success":
                continue

            camera_id = str(item.get("camera_id", "") or "").strip()
            camera_name = str(item.get("camera_name", "") or "").strip()
            if not camera_id:
                continue

            enabled_rois = [roi for roi in item.get("rois", []) if bool(roi.get("enabled", True))]
            if not enabled_rois:
                candidates.append(
                    {
                        "priority": 30,
                        "camera_id": camera_id,
                        "camera_name": camera_name,
                        "roi_id": "",
                        "roi_name": "",
                        "roi_type": "water_leak",
                        "issue_code": "no_roi",
                        "issue_label": "未配置积水 ROI",
                        "room_name": room_name,
                    }
                )
                continue

            for roi in enabled_rois:
                baseline_status = str(roi.get("baseline_status", "") or "").strip()
                if baseline_status == "file_missing":
                    candidates.append(
                        {
                            "priority": 10,
                            "camera_id": camera_id,
                            "camera_name": camera_name,
                            "roi_id": str(roi.get("roi_id", "") or "").strip(),
                            "roi_name": str(roi.get("roi_name", "") or "").strip(),
                            "roi_type": "water_leak",
                            "issue_code": "baseline_file_missing",
                            "issue_label": "基线文件缺失",
                            "room_name": room_name,
                        }
                    )
                elif baseline_status == "missing":
                    candidates.append(
                        {
                            "priority": 20,
                            "camera_id": camera_id,
                            "camera_name": camera_name,
                            "roi_id": str(roi.get("roi_id", "") or "").strip(),
                            "roi_name": str(roi.get("roi_name", "") or "").strip(),
                            "roi_type": "water_leak",
                            "issue_code": "baseline_missing",
                            "issue_label": "待采集基线",
                            "room_name": room_name,
                        }
                    )

        return sorted(
            candidates,
            key=lambda item: (
                int(item.get("priority", 999)),
                str(item.get("camera_name", "") or ""),
                str(item.get("roi_name", "") or ""),
                str(item.get("camera_id", "") or ""),
            ),
        )

    @staticmethod
    def _build_water_acceptance_remediation_target(candidates: List[Dict]) -> Optional[Dict]:
        if not candidates:
            return None
        target = dict(candidates[0])
        target.pop("priority", None)
        return target

    @classmethod
    def _build_water_acceptance_remediation_targets(cls, candidates: List[Dict]) -> List[Dict]:
        targets: List[Dict] = []
        for candidate in candidates:
            target = cls._build_water_acceptance_remediation_target([candidate])
            if target:
                targets.append(target)
        return targets

    def _build_water_acceptance_overview(self) -> Dict:
        water_rooms: Dict[str, List[str]] = {}
        for camera in self.camera_service.get_all_cameras(room=None):
            detect_types = list(getattr(getattr(camera, "config", None), "detect_types", []) or [])
            if "water_leak" not in detect_types:
                continue
            room_name = str(getattr(camera, "room", "") or "").strip() or "未分配"
            water_rooms.setdefault(room_name, []).append(camera.id)

        report_items = list((self.camera_service.list_water_leak_acceptance_reports() or {}).get("items") or [])
        latest_reports_by_room: Dict[str, Dict] = {}
        for item in report_items:
            room_name = str(item.get("room_name", "") or "").strip()
            if not room_name or room_name in latest_reports_by_room:
                continue
            latest_reports_by_room[room_name] = dict(item)

        rooms = []
        summary = {
            "room_count": 0,
            "baseline_ready_count": 0,
            "baseline_pending_count": 0,
            "report_missing_count": 0,
            "report_stale_count": 0,
            "pass_count": 0,
            "manual_pending_count": 0,
            "fail_count": 0,
        }

        for room_name in sorted(water_rooms.keys()):
            camera_ids = water_rooms[room_name]
            commissioning = self.camera_service.build_water_leak_commissioning_summary(camera_ids)
            remediation_candidates = self._iter_water_acceptance_remediation_candidates(room_name, commissioning)
            remediation_targets = self._build_water_acceptance_remediation_targets(remediation_candidates)
            enabled_roi_count = 0
            ready_roi_count = 0
            pending_roi_count = 0
            file_missing_count = 0
            for item in commissioning.get("items", []):
                if item.get("status") != "success":
                    continue
                for roi in item.get("rois", []):
                    if not bool(roi.get("enabled", True)):
                        continue
                    enabled_roi_count += 1
                    baseline_status = str(roi.get("baseline_status", "") or "").strip()
                    if baseline_status == "captured":
                        ready_roi_count += 1
                    elif baseline_status == "file_missing":
                        file_missing_count += 1
                        pending_roi_count += 1
                    else:
                        pending_roi_count += 1

            baseline_ready = enabled_roi_count > 0 and pending_roi_count == 0 and file_missing_count == 0
            latest_report = latest_reports_by_room.get(room_name)
            report_status = str((latest_report or {}).get("overall_status", "") or "").strip() or "report_missing"
            report_freshness = str((latest_report or {}).get("report_freshness", "") or "").strip()
            report_needs_refresh = bool((latest_report or {}).get("report_needs_refresh"))
            if latest_report is None:
                report_status = "report_missing"
                report_freshness = "missing"
                report_needs_refresh = False
            elif not report_freshness:
                report_freshness = "unknown"

            if report_status == "fail":
                acceptance_state = "fail"
            elif not baseline_ready:
                acceptance_state = "baseline_pending"
            elif report_status == "report_missing":
                acceptance_state = "report_missing"
            elif report_status == "manual_pending":
                acceptance_state = "manual_pending"
            elif report_status == "pass":
                acceptance_state = "pass"
            else:
                acceptance_state = report_status

            summary["room_count"] += 1
            if baseline_ready:
                summary["baseline_ready_count"] += 1
            else:
                summary["baseline_pending_count"] += 1
            if report_status == "report_missing":
                summary["report_missing_count"] += 1
            elif report_status == "pass":
                summary["pass_count"] += 1
            elif report_status == "manual_pending":
                summary["manual_pending_count"] += 1
            elif report_status == "fail":
                summary["fail_count"] += 1
            if report_needs_refresh:
                summary["report_stale_count"] += 1

            rooms.append(
                {
                    "room_name": room_name,
                    "camera_count": len(camera_ids),
                    "enabled_roi_count": enabled_roi_count,
                    "ready_roi_count": ready_roi_count,
                    "pending_roi_count": pending_roi_count,
                    "file_missing_count": file_missing_count,
                    "baseline_ready": baseline_ready,
                    "report_status": report_status,
                    "acceptance_state": acceptance_state,
                    "latest_report_id": latest_report.get("report_id") if latest_report else "",
                    "latest_report_name": latest_report.get("report_name") if latest_report else "",
                    "latest_checked_at": latest_report.get("checked_at") if latest_report else "",
                    "latest_saved_at": latest_report.get("saved_at") if latest_report else "",
                    "latest_room_activity_at": latest_report.get("latest_room_activity_at") if latest_report else "",
                    "report_freshness": report_freshness,
                    "report_needs_refresh": report_needs_refresh,
                    "remediation_target": remediation_targets[0] if remediation_targets else None,
                    "remediation_targets": remediation_targets,
                }
            )

        return {
            "summary": summary,
            "rooms": rooms,
        }

    def build_overview(self) -> Dict:
        service = self._build_service_overview()
        storage = self._build_storage_overview()
        cameras = self._build_camera_entries()
        sensors = self._build_sensor_entries()
        gateways = self._build_gateway_entries(sensors)
        water_acceptance = self._build_water_acceptance_overview()
        offline_risks = {
            "camera_count": sum(1 for item in cameras if item["is_offline_risk"]),
            "sensor_count": sum(1 for item in sensors if item["is_offline_risk"]),
            "gateway_count": sum(1 for item in gateways if item["is_offline_risk"]),
        }
        return {
            "service": service,
            "storage": storage,
            "cameras": cameras,
            "sensors": sensors,
            "gateways": gateways,
            "offline_risks": offline_risks,
            "water_acceptance": water_acceptance,
        }

    @staticmethod
    def _status_value(value) -> str:
        return str(getattr(value, "value", value) or "unknown").strip() or "unknown"

    def _build_device_room_stats(self) -> Dict[str, Dict]:
        room_index: Dict[str, Dict] = {}

        def ensure_room(room_name: str, floor_name: str = "") -> Dict:
            normalized_room = room_name or "unassigned"
            room_entry = room_index.get(normalized_room)
            if room_entry is None:
                room_entry = {
                    "room_name": normalized_room,
                    "floor_name": floor_name or "",
                    "camera_count": 0,
                    "sensor_count": 0,
                    "gateway_count": 0,
                    "camera_ids": [],
                    "sensor_ids": [],
                    "gateway_ids": [],
                    "camera_status_counts": {},
                    "sensor_status_counts": {},
                    "gateway_status_counts": {},
                }
                room_index[normalized_room] = room_entry
            elif floor_name and not room_entry.get("floor_name"):
                room_entry["floor_name"] = floor_name
            return room_entry

        def bump_status(room_entry: Dict, key: str, status) -> None:
            status_key = self._status_value(status)
            bucket = room_entry.setdefault(key, {})
            bucket[status_key] = int(bucket.get(status_key, 0) or 0) + 1

        for camera in self.camera_service.get_all_cameras(room=None):
            room_entry = ensure_room(camera.room, getattr(camera, "floor", ""))
            room_entry["camera_count"] += 1
            room_entry["camera_ids"].append(camera.id)
            bump_status(room_entry, "camera_status_counts", getattr(camera, "status", "unknown"))

        for sensor in self.sensor_service.get_all_sensors():
            room_entry = ensure_room(sensor.room)
            room_entry["sensor_count"] += 1
            room_entry["sensor_ids"].append(sensor.id)
            bump_status(room_entry, "sensor_status_counts", getattr(sensor, "status", "unknown"))

        if self.gateway_service:
            for gateway in self.gateway_service.get_all_gateways():
                room_entry = ensure_room(gateway.room)
                room_entry["gateway_count"] += 1
                room_entry["gateway_ids"].append(gateway.id)
                bump_status(room_entry, "gateway_status_counts", getattr(gateway, "status", "unknown"))

        return room_index

    def _build_master_asset_inventory(self, sites, rooms, assets) -> Dict:
        device_room_stats = self._build_device_room_stats()
        rooms_by_site: Dict[str, List[Dict]] = {}
        assets_by_room: Dict[str, List[Dict]] = {}
        assets_by_site: Dict[str, List[Dict]] = {}

        for asset in assets:
            payload = asset.to_dict()
            assets_by_room.setdefault(asset.room_id, []).append(payload)
            assets_by_site.setdefault(asset.site_id, []).append(payload)

        room_payloads: List[Dict] = []
        for room in rooms:
            base = room.to_dict()
            stats = dict(device_room_stats.get(room.name, {}))
            base.update(
                {
                    "room_name": room.name,
                    "camera_count": int(stats.get("camera_count", 0) or 0),
                    "sensor_count": int(stats.get("sensor_count", 0) or 0),
                    "gateway_count": int(stats.get("gateway_count", 0) or 0),
                    "camera_ids": list(stats.get("camera_ids", [])),
                    "sensor_ids": list(stats.get("sensor_ids", [])),
                    "gateway_ids": list(stats.get("gateway_ids", [])),
                    "camera_status_counts": dict(stats.get("camera_status_counts", {})),
                    "sensor_status_counts": dict(stats.get("sensor_status_counts", {})),
                    "gateway_status_counts": dict(stats.get("gateway_status_counts", {})),
                    "asset_count": len(assets_by_room.get(room.id, [])),
                    "assets": assets_by_room.get(room.id, []),
                    "master_data": True,
                }
            )
            room_payloads.append(base)
            rooms_by_site.setdefault(room.site_id, []).append(base)

        sites_payload = []
        for site in sites:
            site_rooms = sorted(
                rooms_by_site.get(site.id, []),
                key=lambda item: (str(item.get("floor_name", "") or ""), str(item.get("room_name", "") or "")),
            )
            floor_index: Dict[str, Dict] = {}
            for room in site_rooms:
                floor_name = str(room.get("floor_name", "") or "").strip() or "unassigned"
                floor_entry = floor_index.setdefault(
                    floor_name,
                    {
                        "floor_name": floor_name,
                        "room_count": 0,
                        "camera_count": 0,
                        "sensor_count": 0,
                        "gateway_count": 0,
                        "asset_count": 0,
                        "rooms": [],
                    },
                )
                floor_entry["room_count"] += 1
                floor_entry["camera_count"] += int(room.get("camera_count", 0) or 0)
                floor_entry["sensor_count"] += int(room.get("sensor_count", 0) or 0)
                floor_entry["gateway_count"] += int(room.get("gateway_count", 0) or 0)
                floor_entry["asset_count"] += int(room.get("asset_count", 0) or 0)
                floor_entry["rooms"].append(room)
            sites_payload.append(
                {
                    **site.to_dict(),
                    "site_name": site.name,
                    "room_count": len(site_rooms),
                    "asset_count": len(assets_by_site.get(site.id, [])),
                    "camera_count": sum(int(room.get("camera_count", 0) or 0) for room in site_rooms),
                    "sensor_count": sum(int(room.get("sensor_count", 0) or 0) for room in site_rooms),
                    "gateway_count": sum(int(room.get("gateway_count", 0) or 0) for room in site_rooms),
                    "floors": sorted(floor_index.values(), key=lambda item: str(item.get("floor_name", "") or "")),
                    "rooms": site_rooms,
                    "assets": assets_by_site.get(site.id, []),
                }
            )

        return {
            "summary": {
                "site_count": len(sites_payload),
                "floor_count": sum(len(site.get("floors", [])) for site in sites_payload),
                "room_count": len(room_payloads),
                "asset_count": len(assets),
                "camera_count": sum(int(site.get("camera_count", 0) or 0) for site in sites_payload),
                "sensor_count": sum(int(site.get("sensor_count", 0) or 0) for site in sites_payload),
                "gateway_count": sum(int(site.get("gateway_count", 0) or 0) for site in sites_payload),
                "master_data": True,
            },
            "sites": sites_payload,
            "rooms": room_payloads,
            "assets": [asset.to_dict() for asset in assets],
        }

    def build_asset_inventory(self) -> Dict:
        sites = self.db.list_asset_sites()
        rooms = self.db.list_asset_rooms()
        assets = self.db.list_asset_records()
        if sites or rooms or assets:
            return self._build_master_asset_inventory(sites, rooms, assets)

        site_name = str(getattr(self.system_config, "site_name", "") or "").strip() or "default"
        room_index: Dict[str, Dict] = {}
        floor_index: Dict[str, Dict] = {}

        def ensure_room(room_name: str, floor_name: str = "") -> Dict:
            normalized_room = room_name or "unassigned"
            room_entry = room_index.get(normalized_room)
            if room_entry is None:
                room_entry = {
                    "room_name": normalized_room,
                    "floor_name": floor_name or "",
                    "camera_count": 0,
                    "sensor_count": 0,
                    "gateway_count": 0,
                    "camera_ids": [],
                    "sensor_ids": [],
                    "gateway_ids": [],
                    "camera_status_counts": {},
                    "sensor_status_counts": {},
                    "gateway_status_counts": {},
                }
                room_index[normalized_room] = room_entry
            elif floor_name and not room_entry.get("floor_name"):
                room_entry["floor_name"] = floor_name
            return room_entry

        def bump_status(room_entry: Dict, key: str, status: str) -> None:
            status_key = str(status or "unknown").strip() or "unknown"
            bucket = room_entry.setdefault(key, {})
            bucket[status_key] = int(bucket.get(status_key, 0) or 0) + 1

        for camera in self.camera_service.get_all_cameras(room=None):
            room_entry = ensure_room(camera.room, getattr(camera, "floor", ""))
            room_entry["camera_count"] += 1
            room_entry["camera_ids"].append(camera.id)
            bump_status(room_entry, "camera_status_counts", getattr(camera, "status", "unknown"))

        for sensor in self.sensor_service.get_all_sensors():
            room_entry = ensure_room(sensor.room)
            room_entry["sensor_count"] += 1
            room_entry["sensor_ids"].append(sensor.id)
            bump_status(room_entry, "sensor_status_counts", getattr(sensor, "status", "unknown"))

        if self.gateway_service:
            for gateway in self.gateway_service.get_all_gateways():
                room_entry = ensure_room(gateway.room)
                room_entry["gateway_count"] += 1
                room_entry["gateway_ids"].append(gateway.id)
                bump_status(room_entry, "gateway_status_counts", getattr(gateway, "status", "unknown"))

        rooms = sorted(room_index.values(), key=lambda item: (str(item.get("floor_name", "") or ""), str(item.get("room_name", "") or "")))
        for room_entry in rooms:
            floor_name = str(room_entry.get("floor_name", "") or "").strip() or "unassigned"
            floor_entry = floor_index.setdefault(
                floor_name,
                {
                    "floor_name": floor_name,
                    "room_count": 0,
                    "camera_count": 0,
                    "sensor_count": 0,
                    "gateway_count": 0,
                    "rooms": [],
                },
            )
            floor_entry["room_count"] += 1
            floor_entry["camera_count"] += int(room_entry.get("camera_count", 0) or 0)
            floor_entry["sensor_count"] += int(room_entry.get("sensor_count", 0) or 0)
            floor_entry["gateway_count"] += int(room_entry.get("gateway_count", 0) or 0)
            floor_entry["rooms"].append(room_entry)

        site_summary = {
            "site_name": site_name,
            "floor_count": len(floor_index),
            "room_count": len(room_index),
            "camera_count": sum(item["camera_count"] for item in rooms),
            "sensor_count": sum(item["sensor_count"] for item in rooms),
            "gateway_count": sum(item["gateway_count"] for item in rooms),
        }
        return {
            "summary": site_summary,
            "sites": [
                {
                    "site_name": site_name,
                    "floors": sorted(floor_index.values(), key=lambda item: str(item.get("floor_name", "") or "")),
                    "rooms": rooms,
                }
            ],
        }

    def run_checks(self) -> int:
        created = 0
        overview = self.build_overview()
        self._persist_runtime_statuses(overview)

        healthy_sources = {
            AlarmType.CAMERA_OFFLINE: {
                str(camera.get("id")) for camera in overview["cameras"] if not camera.get("is_offline_risk")
            },
            AlarmType.SENSOR_OFFLINE: {
                str(sensor.get("id")) for sensor in overview["sensors"] if not sensor.get("is_offline_risk")
            },
            AlarmType.GATEWAY_OFFLINE: {
                str(gateway.get("id")) for gateway in overview["gateways"] if not gateway.get("is_offline_risk")
            },
        }
        recovery_notes = {
            AlarmType.CAMERA_OFFLINE: "检测到摄像头已恢复取流，系统自动关闭离线告警。",
            AlarmType.SENSOR_OFFLINE: "检测到传感器已恢复上报，系统自动关闭离线告警。",
            AlarmType.GATEWAY_OFFLINE: "检测到网关已恢复通讯，系统自动关闭离线告警。",
        }
        for status in (AlarmStatus.PENDING, AlarmStatus.HANDLING):
            for alarm in self.alarm_service.get_alarms(status=status, limit=1000):
                healthy_ids = healthy_sources.get(alarm.alarm_type)
                if healthy_ids is not None and str(alarm.source_id) in healthy_ids:
                    self.alarm_service.resolve_alarm(
                        alarm.id,
                        handler="system",
                        note=recovery_notes[alarm.alarm_type],
                    )

        for camera in overview["cameras"]:
            if not camera["is_offline_risk"]:
                continue
            alarm = create_system_alarm(
                AlarmType.CAMERA_OFFLINE,
                title=f"{camera['name']} - 摄像头离线",
                description="摄像头长时间未读取到新帧或状态异常。",
                source_id=camera["id"],
                source_name=camera["name"],
                room=camera.get("room", ""),
                location=camera.get("location", ""),
                level=AlarmLevel.ERROR,
                data={"camera": camera},
            )
            if self.alarm_service.create_alarm(alarm, cooldown=int(self.system_config.alarm_cooldown), dedupe_open=True):
                created += 1

        for sensor in overview["sensors"]:
            if not sensor["is_offline_risk"]:
                continue
            alarm = create_system_alarm(
                AlarmType.SENSOR_OFFLINE,
                title=f"{sensor['name']} - 传感器离线",
                description="传感器长时间未上报或状态异常。",
                source_id=sensor["id"],
                source_name=sensor["name"],
                room=sensor.get("room", ""),
                location=sensor.get("location", ""),
                level=AlarmLevel.WARNING,
                data={"sensor": sensor},
            )
            if self.alarm_service.create_alarm(alarm, cooldown=int(self.system_config.alarm_cooldown), dedupe_open=True):
                created += 1

        for gateway in overview["gateways"]:
            if not gateway["is_offline_risk"]:
                continue
            alarm = create_system_alarm(
                AlarmType.GATEWAY_OFFLINE,
                title=f"{gateway['name']} - 网关离线",
                description="网关关联设备长时间未上报，疑似网关离线。",
                source_id=gateway["id"],
                source_name=gateway["name"],
                level=AlarmLevel.WARNING,
                data={"gateway": gateway},
            )
            if self.alarm_service.create_alarm(alarm, cooldown=int(self.system_config.alarm_cooldown), dedupe_open=True):
                created += 1

        if overview["storage"]["is_low"]:
            alarm = create_system_alarm(
                AlarmType.DISK_LOW,
                title="磁盘空间不足",
                description=f"磁盘剩余空间仅 {overview['storage']['free_gb']} GB。",
                source_id="disk",
                source_name="disk",
                level=AlarmLevel.CRITICAL,
                data={"storage": overview["storage"]},
            )
            if self.alarm_service.create_alarm(alarm, cooldown=int(self.system_config.alarm_cooldown)):
                created += 1

        if not overview["service"]["readiness"]["ready"]:
            alarm = create_system_alarm(
                AlarmType.SERVICE_ANOMALY,
                title="服务就绪状态异常",
                description="系统就绪检查未通过，请检查配置、模型、前端构建与运行目录。",
                source_id="service",
                source_name="service",
                level=AlarmLevel.ERROR,
                data={"readiness": overview["service"]["readiness"]},
            )
            if self.alarm_service.create_alarm(
                alarm,
                cooldown=int(self.system_config.alarm_cooldown),
                dedupe_open=True,
            ):
                created += 1

        return created

    def _persist_runtime_statuses(self, overview: Dict) -> None:
        """Persist runtime liveness so dashboards and alarms share one state."""
        now = datetime.now()
        sensor_timeout = int(getattr(self.system_config, "sensor_offline_after_seconds", 300) or 300)
        gateway_timeout = int(getattr(self.system_config, "gateway_offline_after_seconds", 300) or 300)

        for entry in overview.get("sensors", []):
            sensor = self.db.get_sensor(entry.get("id"))
            if not sensor:
                continue
            last_value = self._parse_timestamp(sensor.last_value_time)
            gateway = self.db.get_gateway(str(getattr(sensor, "gateway_id", "") or "")) if getattr(sensor, "gateway_id", "") else None
            in_grace = self._sensor_in_commissioning_grace(sensor, gateway, now)
            fresh = bool(last_value and (now - last_value).total_seconds() <= sensor_timeout)
            target = SensorStatus.ONLINE if fresh else SensorStatus.OFFLINE
            if in_grace:
                continue
            if sensor.status != target:
                sensor.status = target
                self.db.save_sensor(sensor)

        if not self.gateway_service:
            return
        for gateway in self.gateway_service.get_all_gateways():
            last_seen = self._parse_timestamp(getattr(gateway, "last_seen", None))
            fresh = bool(last_seen and (now - last_seen).total_seconds() <= gateway_timeout)
            target = "online" if fresh else "offline"
            if str(getattr(gateway, "status", "") or "").lower() != target:
                gateway.status = target
                self.db.save_gateway(gateway)
