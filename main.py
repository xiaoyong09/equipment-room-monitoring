"""Monitoring system FastAPI application."""

import asyncio
import base64
import binascii
import csv
import hashlib
import io
import json
import logging
import os
import re
import subprocess
import sys
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime
import secrets
from pathlib import Path
from types import SimpleNamespace
from typing import List, Optional

from fastapi import Body, FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
import uvicorn

# 娣诲姞椤圭洰鏍圭洰褰曞埌Python璺緞
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from backend.api.realtime import (
    ConnectionManager,
    build_alarm_event,
    build_camera_roi_update_event,
)
from backend.api.routers.health import health_check, readiness_check, router as health_router
from backend.api.schemas import BulkCameraIdsRequest, CameraCreateRequest, CameraUpdateRequest, ConfigUpdateRequest
from backend.models.asset import AssetRecord, AssetRoom, AssetSite
from backend.models.audit_event import AuditEvent
from backend.models.model_release import VisualModelReleaseRecord
from backend.models.ops_health import OpsHealthRefreshJobRecord
from backend.copilot import CopilotExecutionService
from backend.copilot.audit_service import list_copilot_snapshots, rollback_copilot_snapshot
from backend.copilot.llm_adapter import build_llm_system_contract, get_llm_adapter_status
from backend.copilot.workflow_service import (
    create_copilot_workflow,
    list_copilot_workflows,
    load_copilot_workflow,
    record_copilot_workflow_action,
)
from backend.copilot.water_leak_acceptance_report import build_copilot_water_leak_acceptance_report
from backend.services.database import DatabaseService
from backend.services.alarm_service import AlarmService
from backend.services.alarm_delivery_service import AlarmDeliveryService
from backend.services.alarm_snapshot_service import AlarmSnapshotService
from backend.services.annotation_service import AnnotationService
from backend.services.ai_model_center import (
    build_copywriting,
    collect_compute_status,
    merged_inference_policy,
    public_llm_config,
)
from backend.services.background_jobs import BackgroundJobConflictError, BackgroundJobRunner
from backend.services.camera_service import CameraService
from backend.services.roi_point_verification import RoiPointVerificationService
from backend.core.roi_verification_report import build_roi_verification_archive
from backend.core.meter_sample_calibration import validate_meter_sample_mapping
from backend.core.meter_geometry import validate_meter_perspective
from backend.core.digital_meter_fields import validate_digital_meter_fields
from backend.services.audio_service import AudioSourceService
from backend.core.gateway_adapter import gateway_adapter_registry, validate_gateway_protocol_plugin_package
from backend.services.gateway_service import GatewayPollingUnsupportedError, GatewayService
from backend.services.operations_service import OperationsService
from backend.services.push_service import PushService
from backend.services.roi_recognition_client import (
    RoiRecognitionServiceClient,
    build_roi_recognition_batch_request,
    build_roi_recognition_request,
)
from backend.services.work_order_service import WorkOrderService
from backend.core.deployment import (
    collect_delivery_readiness,
    ensure_runtime_directories,
    resolve_frontend_path,
)
from backend.core.annotation_export import export_annotation_dataset
from backend.core.indicator_calibration import (
    IndicatorCalibrationStore,
    decode_indicator_samples,
    suggest_indicator_calibration,
)
from backend.core.shadow_release import ShadowReleaseStore
from backend.core.diagnostics import (
    build_diagnostics_bundle,
    build_field_diagnostics_bundle,
    delete_diagnostics_archive,
    get_cleanup_status,
    list_diagnostics_history,
    query_diagnostics_history,
    resolve_diagnostics_archive,
)
from backend.core.logging_config import configure_application_logging
from backend.core.background_task_archives import (
    build_background_job_archive,
    cleanup_background_job_archives,
)
from backend.core.background_task_center import (
    build_background_task_item,
    extract_background_task_logs,
    summarize_background_tasks,
)
from backend.core.background_task_registry import (
    get_background_task_type,
    list_background_task_types,
)
from backend.core.ops_health_archives import build_ops_health_refresh_job_archive
from backend.core.security import (
    DEFAULT_PASSWORD_HASH,
    DEFAULT_SESSION_SECRET,
    SESSION_COOKIE_NAME,
    apply_security_headers,
    build_forbidden_response,
    build_unauthorized_response,
    create_session_token,
    get_authenticated_role,
    get_authenticated_username,
    hash_password,
    is_protected_http_path,
    verify_password,
)
from backend.services.sensor_service import SensorService
from backend.services.voice_service import VoiceService
from backend.models.config import SystemConfig, validate_alarm_delivery_config
from backend.models.model_registry import (
    load_visual_model_registry,
    rollback_visual_model,
    set_active_visual_model,
)
from backend.models.camera import (
    CameraConfig,
    CameraIndicator,
    CameraMeter,
    CameraROI,
    CameraSwitch,
    CameraType,
    DEFAULT_WATER_LEAK_CHANGE_RATIO_THRESHOLD,
    DEFAULT_WATER_LEAK_DIFF_THRESHOLD,
    merge_camera_config_patch,
    normalize_detect_types,
)
from backend.models.sensor import SensorType
from scripts.generate_audio_offline_samples import generate_samples as generate_audio_offline_samples
from scripts.replay_external_roi_service_samples import run_replay as run_external_roi_replay
from scripts.replay_external_roi_service_samples import write_report as write_external_roi_replay_report
from scripts.drill_postgresql_cutover import run_cutover_drill as run_postgresql_cutover_drill
from scripts.summarize_ops_health import collect_ops_health, write_report as write_ops_health_summary_report
from scripts.verify_production_release import collect_production_release_readiness, write_evidence_pack, write_reports as write_production_release_readiness_reports
from scripts.generate_operations_acceptance_report import build_report as build_operations_acceptance_report
from scripts.generate_operations_acceptance_report import field_run_manifest_template
from scripts.generate_field_closure_pack import (
    build_closure_pack,
    validate_closure_submission,
    write_closure_pack,
    write_closure_submission_validation,
)

FIRE_SMOKE_VISUAL_LABELS = {"fire", "smoke"}
FIELD_CLOSURE_EVIDENCE_MAX_FILES = 20
FIELD_CLOSURE_EVIDENCE_MAX_FILE_BYTES = 25 * 1024 * 1024
FIELD_CLOSURE_EVIDENCE_SUFFIXES = {
    ".jpg", ".jpeg", ".png", ".webp", ".mp4", ".wav", ".mp3",
    ".json", ".csv", ".pdf", ".txt",
}


def _copy_dict_list(values):
    if not isinstance(values, list):
        return []
    return [dict(item) for item in values if isinstance(item, dict)]


def _attach_alarm_media_urls(alarm_payload: dict) -> dict:
    if not isinstance(alarm_payload, dict):
        return alarm_payload
    alarm_id = str(alarm_payload.get("id", "") or "").strip()
    data = alarm_payload.get("data")
    if isinstance(data, dict):
        snapshot_path = str(data.get("snapshot_path", "") or "").strip()
        if snapshot_path and not alarm_payload.get("image_url"):
            alarm_payload["image_url"] = f"/api/alarms/{alarm_id}/image"
        audio_clip_path = str(data.get("audio_clip_path", "") or "").strip()
        if audio_clip_path:
            alarm_payload["audio_url"] = f"/api/alarms/{alarm_id}/audio"
        else:
            alarm_payload.setdefault("audio_url", "")
    else:
        alarm_payload.setdefault("audio_url", "")
    return alarm_payload


def _get_copilot_service() -> CopilotExecutionService:
    if not camera_service:
        raise HTTPException(status_code=500, detail="服务未初始化")
    return CopilotExecutionService(camera_service=camera_service, system_config=get_runtime_config())


def _copilot_runtime_settings() -> dict:
    runtime_config = get_runtime_config()
    return {
        "enabled": bool(getattr(runtime_config, "copilot_enabled", True)),
        "beta": True,
        "persist_enabled": bool(getattr(runtime_config, "copilot_persist_enabled", False)),
        "allowed_roles": list(getattr(runtime_config, "copilot_allowed_roles", ["admin"]) or ["admin"]),
        "default_mode": "preview_then_manual_save",
    }


def _background_queue_length() -> int:
    queued = 0
    for job in (OPS_HEALTH_REFRESH_JOBS or {}).values():
        if str((job or {}).get("status") or "") in {"pending", "running"}:
            queued += 1
    try:
        if db_service:
            summary = db_service.get_background_task_summary()
            queued += int(summary.get("running", 0) or 0) + int(summary.get("pending", 0) or 0)
    except Exception:
        pass
    return queued


def _visual_model_loaded() -> bool:
    runtime_config = get_runtime_config()
    model_path = str(getattr(runtime_config, "visual_model_path", "") or getattr(runtime_config, "model_path", "") or "").strip()
    return bool(model_path and Path(model_path).exists())


def _ensure_copilot_enabled() -> None:
    if not _copilot_runtime_settings()["enabled"]:
        raise HTTPException(status_code=403, detail="Copilot is disabled by runtime configuration.")


def _ensure_copilot_persist_allowed(payload: dict) -> None:
    if bool(payload.get("enable_persist", False)) and not _copilot_runtime_settings()["persist_enabled"]:
        raise HTTPException(
            status_code=403,
            detail={
                "message": "Copilot persistence is disabled by runtime configuration.",
                "code": "copilot_persist_disabled",
            },
        )


def _request_operator(request: Request) -> str:
    runtime_config = get_runtime_config()
    if runtime_config.auth_enabled:
        username = get_authenticated_username(
            request.cookies.get(SESSION_COOKIE_NAME, ""),
            runtime_config.session_secret,
        )
        return username or "unknown"
    return "system"


def _configured_auth_users(runtime_config: SystemConfig) -> List[dict]:
    raw_users = [dict(item) for item in (getattr(runtime_config, "auth_users", []) or [])]
    users = [dict(item) for item in raw_users if dict(item).get("enabled", True)]
    if not raw_users and runtime_config.auth_username:
        users.append(
            {
                "username": runtime_config.auth_username,
                "password_hash": runtime_config.auth_password_hash,
                "role": "admin",
                "enabled": True,
            }
        )
    return users


def _find_auth_user(runtime_config: SystemConfig, username: str) -> Optional[dict]:
    normalized_username = str(username or "").strip()
    for user in _configured_auth_users(runtime_config):
        if str(user.get("username") or "").strip() == normalized_username:
            return user
    return None


def _request_role(request: Request, runtime_config: Optional[SystemConfig] = None) -> str:
    runtime_config = runtime_config or get_runtime_config()
    if not runtime_config.auth_enabled:
        return "admin"
    return get_authenticated_role(
        request.cookies.get(SESSION_COOKIE_NAME, ""),
        runtime_config.session_secret,
    ) or ""


def _requires_admin_role(path: str, method: str) -> bool:
    method = str(method or "").upper()
    if path in {"/api/config", "/api/system/audit-events"}:
        return True
    if path.startswith("/api/system/ops-health/summary/refresh-jobs/") and path.endswith("/archive/download"):
        return True
    if path.startswith("/api/system/tasks/") and (
        path.endswith("/archive/download")
        or path.endswith("/logs")
        or path.endswith("/cancel")
    ):
        return True
    admin_prefixes = (
        "/api/system/asset",
        "/api/system/database",
        "/api/system/visual-models",
        "/api/system/production-release/evidence-pack",
        "/api/system/external-roi",
        "/api/system/diagnostics",
        "/api/system/gateway-protocols",
        "/api/system/startup-wizard",
        "/api/cabinet-roi-templates",
    )
    if any(path.startswith(prefix) for prefix in admin_prefixes):
        return True
    return method in {"POST", "PUT", "PATCH", "DELETE"} and path.startswith("/api/system/")


def _get_roi_recognition_client() -> RoiRecognitionServiceClient:
    return RoiRecognitionServiceClient.from_env()


def _find_camera_roi_config(camera, roi_type: str, roi_id: str) -> Optional[dict]:
    collection_name = {
        "indicator": "indicators",
        "meter": "meters",
        "switch": "switches",
    }.get(str(roi_type or "").strip())
    if not collection_name:
        return None
    for item in getattr(camera, collection_name, []) or []:
        if str(getattr(item, "id", "") or "") == str(roi_id or ""):
            if hasattr(item, "to_dict"):
                return item.to_dict()
            return dict(getattr(item, "__dict__", {}) or {})
    return None


# 鍏ㄥ眬鏈嶅姟瀹炰緥
db_service: Optional[DatabaseService] = None
alarm_service: Optional[AlarmService] = None
annotation_service: Optional[AnnotationService] = None
camera_service: Optional[CameraService] = None
audio_source_service: Optional[AudioSourceService] = None
sensor_service: Optional[SensorService] = None
gateway_service: Optional[GatewayService] = None
voice_service: Optional[VoiceService] = None
push_service: Optional[PushService] = None
alarm_delivery_service: Optional[AlarmDeliveryService] = None
operations_service: Optional[OperationsService] = None
config: Optional[SystemConfig] = None
OPS_HEALTH_REFRESH_JOBS: dict[str, dict] = {}
OPS_HEALTH_REFRESH_JOB_LIMIT = 20


def record_operation_audit(
    *,
    actor: str = "api",
    action: str,
    resource_type: str,
    resource_id: str,
    detail: Optional[dict] = None,
) -> None:
    if not db_service:
        return
    try:
        db_service.save_audit_event(
            AuditEvent(
                id=f"audit_{uuid.uuid4().hex}",
                actor=actor or "api",
                action=action,
                resource_type=resource_type,
                resource_id=resource_id,
                outcome="success",
                detail=dict(detail or {}),
                created_at=datetime.now(),
            )
        )
    except Exception:
        logger.exception("Failed to record operation audit event: %s", action)
logger = logging.getLogger("monitoring.main")
service_started_at = datetime.now()


def get_config_path() -> str:
    return os.environ.get("MONITOR_CONFIG_PATH", "./config/system.json")


def load_runtime_config(config_path: str) -> SystemConfig:
    runtime_config = SystemConfig.load(config_path)
    config_file = Path(config_path)
    if not config_file.exists():
        runtime_config.save(config_path)
    return runtime_config


def get_runtime_config() -> SystemConfig:
    return config or load_runtime_config(get_config_path())


def get_annotation_export_root() -> Path:
    runtime_config = get_runtime_config()
    config_path = Path(get_config_path()).resolve()
    deployment_root = config_path.parent.parent if config_path.parent.name.lower() == "config" else config_path.parent
    return (deployment_root / "data" / "annotation-exports").resolve()


def get_visual_model_registry_root() -> Path:
    runtime_config = get_runtime_config()
    configured_path = str(getattr(runtime_config, "visual_model_path", "") or "").strip()
    if configured_path:
        candidate = Path(configured_path)
        if candidate.is_absolute():
            for parent in [candidate.parent, *candidate.parents]:
                if parent.name.lower() == "registry":
                    return parent
            sibling_registry = candidate.parent / "registry"
            if sibling_registry.exists():
                return sibling_registry.resolve()
            return sibling_registry.resolve()
    return (Path(get_config_path()).resolve().parent.parent / "assets" / "models" / "registry").resolve()


def _get_request_host(request: Request) -> str:
    host = request.headers.get("host", request.url.hostname or "")
    return host.split(":", 1)[0].strip().lower()


def _is_trusted_host(request: Request, runtime_config: SystemConfig) -> bool:
    trusted_hosts = {
        str(host).split(":", 1)[0].strip().lower()
        for host in runtime_config.trusted_hosts
        if str(host).strip()
    }
    if not trusted_hosts:
        return True
    return _get_request_host(request) in trusted_hosts


def _get_allowed_origin(request: Request, runtime_config: SystemConfig) -> Optional[str]:
    origin = request.headers.get("origin", "").strip()
    if not origin:
        return None

    allowed_origins = [str(item).strip() for item in runtime_config.cors_allowed_origins if str(item).strip()]
    if not allowed_origins:
        return None
    if "*" in allowed_origins:
        return origin
    if origin in allowed_origins:
        return origin
    return None


def _append_vary_header(response: Response, value: str) -> None:
    existing = response.headers.get("Vary", "")
    if not existing:
        response.headers["Vary"] = value
        return

    vary_values = {item.strip() for item in existing.split(",") if item.strip()}
    if value not in vary_values:
        vary_values.add(value)
        response.headers["Vary"] = ", ".join(sorted(vary_values))


def _apply_cors_headers(response: Response, request: Request, runtime_config: SystemConfig) -> None:
    allowed_origin = _get_allowed_origin(request, runtime_config)
    if not allowed_origin:
        return

    response.headers["Access-Control-Allow-Origin"] = allowed_origin
    response.headers["Access-Control-Allow-Credentials"] = "true"
    _append_vary_header(response, "Origin")


def _build_cors_preflight_response(request: Request, runtime_config: SystemConfig) -> Optional[Response]:
    origin = request.headers.get("origin")
    requested_method = request.headers.get("access-control-request-method")
    if request.method != "OPTIONS" or not origin or not requested_method:
        return None

    allowed_origin = _get_allowed_origin(request, runtime_config)
    if not allowed_origin:
        return JSONResponse(status_code=403, content={"detail": "CORS origin is not allowed."})

    requested_headers = request.headers.get("access-control-request-headers", "")
    response = Response(status_code=200)
    response.headers["Access-Control-Allow-Origin"] = allowed_origin
    response.headers["Access-Control-Allow-Credentials"] = "true"
    response.headers["Access-Control-Allow-Methods"] = requested_method
    response.headers["Access-Control-Allow-Headers"] = requested_headers or "*"
    response.headers["Access-Control-Max-Age"] = "600"
    _append_vary_header(response, "Origin")
    return response


def register_alarm_event_handlers(alarm_service: AlarmService, loop: asyncio.AbstractEventLoop):

    def make_callback(event_type: str):
        def callback(alarm):
            if event_type == "created" and alarm_delivery_service:
                try:
                    alarm_delivery_service.handle_created_alarm(alarm)
                except Exception:
                    logger.exception("Failed to enrich created alarm")
            elif event_type in {"updated", "resolved", "closed", "ignored"} and alarm_delivery_service:
                try:
                    alarm_delivery_service.handle_updated_alarm(alarm)
                except Exception:
                    logger.exception("Failed to sync alarm work order")
            try:
                future = asyncio.run_coroutine_threadsafe(
                    manager.broadcast(build_alarm_event(event_type, alarm)),
                    loop
                )
                future.add_done_callback(lambda f: f.exception())
            except Exception:
                logger.exception("Failed to broadcast alarm event")
            delivery_allowed = (
                not alarm_delivery_service
                or bool(alarm_delivery_service.get_external_delivery_eligibility(alarm).get("eligible"))
            )
            if event_type == "created" and voice_service and delivery_allowed:
                try:
                    voice_service.speak_alarm(alarm.alarm_type.value)
                except Exception:
                    logger.exception("Failed to queue voice notification")
            if push_service and alarm_delivery_service and alarm_delivery_service.prepare_global_push(alarm):
                push_service.send_alarm_event(event_type, alarm)
        return callback

    for event_type in ("created", "updated", "resolved", "closed", "ignored"):
        alarm_service.subscribe(event_type, make_callback(event_type))


def register_camera_roi_event_handlers(camera_service: CameraService, loop: asyncio.AbstractEventLoop):

    def callback(camera_id: str, items: List[dict]):
        try:
            future = asyncio.run_coroutine_threadsafe(
                manager.broadcast(build_camera_roi_update_event(camera_id, items)),
                loop
            )
            future.add_done_callback(lambda f: f.exception())
        except Exception:
            logger.exception("Failed to broadcast ROI update event")

    camera_service.subscribe_roi_updates(callback)


@asynccontextmanager
async def lifespan(app: FastAPI):
    global db_service, alarm_service, annotation_service, camera_service, audio_source_service, sensor_service, gateway_service, voice_service, push_service, alarm_delivery_service, operations_service, config
    
    # 鍚姩鏃跺垵濮嬪寲鏈嶅姟
    logger.info("Initializing services")
    
    # 鍔犺浇閰嶇疆
    config_path = get_config_path()
    config = load_runtime_config(config_path)
    ensure_runtime_directories(config, config_path)
    configure_application_logging(
        log_dir=config.log_path,
        level=config.log_level,
        max_mb=config.log_max_mb,
        backup_count=config.log_backup_count,
        structured=config.structured_logging_enabled,
    )
    # Initialize services after logging is configured.
    db_service = DatabaseService.from_config(config)
    reclaimed_jobs = db_service.reclaim_expired_background_tasks()
    if reclaimed_jobs:
        logger.warning("Reclaimed %s expired background task leases during startup", reclaimed_jobs)
    interrupted_jobs = db_service.mark_interrupted_ops_health_refresh_jobs()
    if interrupted_jobs:
        logger.warning("Marked %s ops health refresh jobs as interrupted during startup", interrupted_jobs)

    alarm_service = AlarmService(db_service, system_config=config)
    annotation_service = AnnotationService(db_service)
    camera_service = CameraService(
        db_service,
        alarm_service,
        system_config=config,
        annotation_service=annotation_service,
    )
    audio_source_service = AudioSourceService(db_service, alarm_service, system_config=config)
    try:
        audio_source_service.cleanup_alarm_audio_clips()
    except Exception:
        logger.exception("Failed to cleanup retained alarm audio clips during startup")
    sensor_service = SensorService(db_service, alarm_service, system_config=config)
    gateway_service = GatewayService(db_service, sensor_service=sensor_service, system_config=config)
    voice_service = VoiceService(
        enabled=config.enable_voice and config.tts_enabled,
        volume=config.voice_volume,
    )
    push_service = PushService(
        enabled=config.enable_push,
        webhook=config.push_webhook,
    )
    snapshot_service = AlarmSnapshotService(getattr(config, "alarm_snapshot_dir", "./data/alarm_snapshots"))
    work_order_service = WorkOrderService(db_service, system_config=config)
    alarm_delivery_service = AlarmDeliveryService(
        db=db_service,
        camera_service=camera_service,
        push_service=push_service,
        snapshot_service=snapshot_service,
        work_order_service=work_order_service,
        system_config=config,
    )
    operations_service = OperationsService(
        db=db_service,
        alarm_service=alarm_service,
        camera_service=camera_service,
        sensor_service=sensor_service,
        gateway_service=gateway_service,
        system_config=config,
        config_path=config_path,
        service_started_at=service_started_at,
    )
    reconciled_camera_count = camera_service.reconcile_runtime_state()
    if reconciled_camera_count:
        logger.info("Reconciled %s stale camera runtime states", reconciled_camera_count)
    
    # 鍚姩鏈嶅姟
    alarm_service.start()
    register_alarm_event_handlers(alarm_service, asyncio.get_running_loop())
    register_camera_roi_event_handlers(camera_service, asyncio.get_running_loop())
    voice_service.start()
    if bool(getattr(config, "audio_monitoring_autostart", False)):
        try:
            audio_startup = audio_source_service.start_ready_sources(
                interval_seconds=int(getattr(config, "audio_monitoring_interval_seconds", 5) or 5),
                sample_seconds=int(getattr(config, "audio_monitoring_sample_seconds", 1) or 1),
            )
            logger.info(
                "Restored audio monitoring: started=%s skipped=%s",
                audio_startup.get("started_count", 0),
                len(audio_startup.get("skipped", [])),
            )
        except Exception:
            logger.exception("Failed to restore ready audio monitoring sources")
    operations_service.start()
    logger.info("Services initialized")

    yield
    logger.info("Shutting down services")

    if camera_service:
        camera_service.shutdown()
    if audio_source_service:
        audio_source_service.shutdown()
    audio_source_service = None
    if alarm_service:
        alarm_service.stop()
    annotation_service = None
    if voice_service:
        voice_service.stop()
    if operations_service:
        operations_service.stop()
        operations_service = None
    gateway_service = None
    push_service = None
    alarm_delivery_service = None
    logger.info("Services stopped")


# 鍒涘缓FastAPI搴旂敤
app = FastAPI(
    title="璁惧鏈烘埧鏅鸿兘鐩戞帶绯荤粺",
    description="鍩轰簬AI瑙嗚鐨勮澶囨満鎴挎櫤鑳界洃鎺х郴缁烝PI",
    version="1.0.0",
    lifespan=lifespan
)
app.include_router(health_router)

# ==================== 绯荤粺API ====================

@app.middleware("http")
async def enforce_access_control(request: Request, call_next):
    runtime_config = get_runtime_config()
    if not _is_trusted_host(request, runtime_config):
        response = JSONResponse(status_code=400, content={"detail": "Untrusted host."})
        apply_security_headers(response)
        return response

    preflight_response = _build_cors_preflight_response(request, runtime_config)
    if preflight_response is not None:
        apply_security_headers(preflight_response)
        return preflight_response

    if (
        runtime_config.auth_enabled
        and request.method != "OPTIONS"
        and is_protected_http_path(request.url.path)
    ):
        username = get_authenticated_username(
            request.cookies.get(SESSION_COOKIE_NAME, ""),
            runtime_config.session_secret,
        )
        if not username:
            response = build_unauthorized_response()
            apply_security_headers(response)
            _apply_cors_headers(response, request, runtime_config)
            return response
        auth_user = _find_auth_user(runtime_config, username)
        role = _request_role(request, runtime_config)
        if not auth_user or (auth_user.get("role") or "") != role:
            response = build_unauthorized_response()
            apply_security_headers(response)
            _apply_cors_headers(response, request, runtime_config)
            return response
        if _requires_admin_role(request.url.path, request.method) and role != "admin":
            response = build_forbidden_response()
            apply_security_headers(response)
            _apply_cors_headers(response, request, runtime_config)
            return response

    response = await call_next(request)
    apply_security_headers(response)
    _apply_cors_headers(response, request, runtime_config)
    return response


@app.middleware("http")
async def serve_frontend_build(request: Request, call_next):
    path = request.url.path
    if request.method == "GET" and not path.startswith("/api") and path != "/ws":
        frontend_target = resolve_frontend_path(path.lstrip("/"))
        if frontend_target:
            return FileResponse(frontend_target)
    return await call_next(request)


@app.get("/")
async def root():
    return {
        "name": "璁惧鏈烘埧鏅鸿兘鐩戞帶绯荤粺",
        "version": "1.0.0",
        "status": "running"
    }


@app.get("/api/operations/overview")
async def get_operations_overview():
    if not operations_service:
        raise HTTPException(status_code=500, detail="服务未初始化")
    return operations_service.build_overview()


@app.get("/api/system/assets")
async def get_system_assets():
    if not operations_service:
        raise HTTPException(status_code=500, detail="服务未初始化")
    return operations_service.build_asset_inventory()


def _require_db_service():
    if not db_service:
        raise HTTPException(status_code=500, detail="服务未初始化")
    return db_service


@app.get("/api/system/asset-sites")
async def list_asset_sites():
    db = _require_db_service()
    return {"items": [site.to_dict() for site in db.list_asset_sites()]}


@app.post("/api/system/asset-sites")
async def create_asset_site(payload: dict):
    db = _require_db_service()
    site = AssetSite.from_dict(
        {
            **payload,
            "id": str(payload.get("id") or uuid.uuid4()).strip(),
        }
    )
    if not site.name:
        raise HTTPException(status_code=400, detail="site name is required")
    db.save_asset_site(site)
    record_operation_audit(
        actor="api",
        action="asset.site.save",
        resource_type="asset_site",
        resource_id=site.id,
        detail={"name": site.name},
    )
    return site.to_dict()


@app.put("/api/system/asset-sites/{site_id}")
async def update_asset_site(site_id: str, payload: dict):
    db = _require_db_service()
    existing = db.get_asset_site(site_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Asset site not found")
    merged = existing.to_dict()
    merged.update(payload)
    merged["id"] = site_id
    site = AssetSite.from_dict(merged)
    if not site.name:
        raise HTTPException(status_code=400, detail="site name is required")
    db.save_asset_site(site)
    record_operation_audit(
        actor="api",
        action="asset.site.save",
        resource_type="asset_site",
        resource_id=site.id,
        detail={"name": site.name},
    )
    return site.to_dict()


@app.delete("/api/system/asset-sites/{site_id}")
async def delete_asset_site(site_id: str):
    db = _require_db_service()
    if not db.delete_asset_site(site_id):
        raise HTTPException(status_code=404, detail="Asset site not found")
    record_operation_audit(
        actor="api",
        action="asset.site.delete",
        resource_type="asset_site",
        resource_id=site_id,
        detail={},
    )
    return {"deleted": True}


@app.get("/api/system/asset-rooms")
async def list_asset_rooms(site_id: str = ""):
    db = _require_db_service()
    return {"items": [room.to_dict() for room in db.list_asset_rooms(site_id=site_id)]}


@app.post("/api/system/asset-rooms")
async def create_asset_room(payload: dict):
    db = _require_db_service()
    room = AssetRoom.from_dict(
        {
            **payload,
            "id": str(payload.get("id") or uuid.uuid4()).strip(),
        }
    )
    if not room.site_id:
        raise HTTPException(status_code=400, detail="site_id is required")
    if not room.name:
        raise HTTPException(status_code=400, detail="room name is required")
    if not db.get_asset_site(room.site_id):
        raise HTTPException(status_code=404, detail="Asset site not found")
    db.save_asset_room(room)
    record_operation_audit(
        actor="api",
        action="asset.room.save",
        resource_type="asset_room",
        resource_id=room.id,
        detail={"site_id": room.site_id, "name": room.name},
    )
    return room.to_dict()


@app.put("/api/system/asset-rooms/{room_id}")
async def update_asset_room(room_id: str, payload: dict):
    db = _require_db_service()
    existing = db.get_asset_room(room_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Asset room not found")
    merged = existing.to_dict()
    merged.update(payload)
    merged["id"] = room_id
    room = AssetRoom.from_dict(merged)
    if not room.site_id:
        raise HTTPException(status_code=400, detail="site_id is required")
    if not room.name:
        raise HTTPException(status_code=400, detail="room name is required")
    if not db.get_asset_site(room.site_id):
        raise HTTPException(status_code=404, detail="Asset site not found")
    db.save_asset_room(room)
    record_operation_audit(
        actor="api",
        action="asset.room.save",
        resource_type="asset_room",
        resource_id=room.id,
        detail={"site_id": room.site_id, "name": room.name},
    )
    return room.to_dict()


@app.delete("/api/system/asset-rooms/{room_id}")
async def delete_asset_room(room_id: str):
    db = _require_db_service()
    if not db.delete_asset_room(room_id):
        raise HTTPException(status_code=404, detail="Asset room not found")
    record_operation_audit(
        actor="api",
        action="asset.room.delete",
        resource_type="asset_room",
        resource_id=room_id,
        detail={},
    )
    return {"deleted": True}


@app.get("/api/system/asset-records")
async def list_asset_records(site_id: str = "", room_id: str = ""):
    db = _require_db_service()
    return {"items": [asset.to_dict() for asset in db.list_asset_records(site_id=site_id, room_id=room_id)]}


@app.post("/api/system/asset-records")
async def create_asset_record(payload: dict):
    db = _require_db_service()
    asset = AssetRecord.from_dict(
        {
            **payload,
            "id": str(payload.get("id") or uuid.uuid4()).strip(),
        }
    )
    if not asset.name:
        raise HTTPException(status_code=400, detail="asset name is required")
    if asset.site_id and not db.get_asset_site(asset.site_id):
        raise HTTPException(status_code=404, detail="Asset site not found")
    if asset.room_id and not db.get_asset_room(asset.room_id):
        raise HTTPException(status_code=404, detail="Asset room not found")
    db.save_asset_record(asset)
    record_operation_audit(
        actor="api",
        action="asset.record.save",
        resource_type="asset_record",
        resource_id=asset.id,
        detail={"site_id": asset.site_id, "room_id": asset.room_id, "name": asset.name},
    )
    return asset.to_dict()


@app.put("/api/system/asset-records/{asset_id}")
async def update_asset_record(asset_id: str, payload: dict):
    db = _require_db_service()
    existing = db.get_asset_record(asset_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Asset record not found")
    merged = existing.to_dict()
    merged.update(payload)
    merged["id"] = asset_id
    asset = AssetRecord.from_dict(merged)
    if not asset.name:
        raise HTTPException(status_code=400, detail="asset name is required")
    if asset.site_id and not db.get_asset_site(asset.site_id):
        raise HTTPException(status_code=404, detail="Asset site not found")
    if asset.room_id and not db.get_asset_room(asset.room_id):
        raise HTTPException(status_code=404, detail="Asset room not found")
    db.save_asset_record(asset)
    record_operation_audit(
        actor="api",
        action="asset.record.save",
        resource_type="asset_record",
        resource_id=asset.id,
        detail={"site_id": asset.site_id, "room_id": asset.room_id, "name": asset.name},
    )
    return asset.to_dict()


@app.delete("/api/system/asset-records/{asset_id}")
async def delete_asset_record(asset_id: str):
    db = _require_db_service()
    if not db.delete_asset_record(asset_id):
        raise HTTPException(status_code=404, detail="Asset record not found")
    record_operation_audit(
        actor="api",
        action="asset.record.delete",
        resource_type="asset_record",
        resource_id=asset_id,
        detail={},
    )
    return {"deleted": True}


@app.get("/api/system/database/migration-plan")
async def get_database_migration_plan(backend: str = "postgresql"):
    if not db_service:
        raise HTTPException(status_code=500, detail="服务未初始化")
    try:
        return db_service.build_first_wave_migration_sql(backend)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/auth/me")
async def auth_me(request: Request):
    runtime_config = get_runtime_config()
    if not runtime_config.auth_enabled:
        return {"auth_enabled": False, "authenticated": True, "username": None, "role": "admin"}

    username = get_authenticated_username(
        request.cookies.get(SESSION_COOKIE_NAME, ""),
        runtime_config.session_secret,
    )
    role = ""
    if username and _find_auth_user(runtime_config, username):
        role = _request_role(request, runtime_config)
    return {
        "auth_enabled": True,
        "authenticated": bool(username and role),
        "username": username,
        "role": role,
    }


@app.post("/api/auth/login")
async def auth_login(request: Request, credentials: dict):
    runtime_config = get_runtime_config()
    if not runtime_config.auth_enabled:
        return {"auth_enabled": False, "authenticated": True, "username": None, "role": "admin"}

    username = str(credentials.get("username", "")).strip()
    password = str(credentials.get("password", ""))
    auth_user = _find_auth_user(runtime_config, username)
    if not auth_user or not verify_password(password, str(auth_user.get("password_hash") or "")):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    role = str(auth_user.get("role") or "admin").strip() or "admin"

    token = create_session_token(
        username=username,
        secret=runtime_config.session_secret,
        ttl_minutes=runtime_config.session_ttl_minutes,
        role=role,
    )
    response = JSONResponse(
        content={
            "auth_enabled": True,
            "authenticated": True,
            "username": username,
            "role": role,
        }
    )
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        max_age=runtime_config.session_ttl_minutes * 60,
        samesite="lax",
        secure=request.url.scheme == "https",
    )
    return response


@app.post("/api/auth/logout")
async def auth_logout():
    response = JSONResponse(content={"authenticated": False})
    response.delete_cookie(SESSION_COOKIE_NAME)
    return response


@app.get("/api/config")
async def get_config():
    if not config:
        raise HTTPException(status_code=500, detail="閰嶇疆鏈垵濮嬪寲")
    return config.to_dict(include_secrets=False)


@app.put("/api/config")
async def update_config(config_data: ConfigUpdateRequest):
    global config
    if not config:
        raise HTTPException(status_code=500, detail="閰嶇疆鏈垵濮嬪寲")

    merged_config = config.to_dict(include_secrets=True)
    config_payload = config_data.model_dump(exclude_unset=True)
    for key, value in config_payload.items():
        if hasattr(config, key):
            if key == "llm_api_key" and not str(value or "").strip() and str(getattr(config, "llm_api_key", "") or "").strip():
                continue
            merged_config[key] = value

    try:
        next_config = SystemConfig.from_dict(merged_config)
        validate_alarm_delivery_config(next_config.alarm_contacts, next_config.alarm_dispatch_rules)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    config = next_config
    config.save(get_config_path())
    if alarm_service:
        alarm_service.system_config = config
    if camera_service:
        camera_service.system_config = config
    if sensor_service:
        sensor_service.system_config = config
    if audio_source_service:
        audio_source_service.system_config = config
    if gateway_service:
        gateway_service.system_config = config
    if voice_service:
        voice_service.configure(
            enabled=config.enable_voice and config.tts_enabled,
            volume=config.voice_volume,
        )
    if push_service:
        push_service.configure(
            enabled=config.enable_push,
            webhook=config.push_webhook,
        )
    if alarm_delivery_service:
        alarm_delivery_service.configure(config)
    if operations_service:
        operations_service.system_config = config
        operations_service.config_path = get_config_path()
    record_operation_audit(
        actor="api",
        action="system.config.update",
        resource_type="system_config",
        resource_id=get_config_path(),
        detail={"changed_fields": sorted(config_payload.keys())},
    )
    return config.to_dict(include_secrets=False)


@app.get("/api/system/ai/llm-config")
async def get_ai_llm_config():
    return public_llm_config(get_runtime_config())


@app.put("/api/system/ai/llm-config")
async def update_ai_llm_config(payload: dict, request: Request):
    global config
    if not config:
        raise HTTPException(status_code=500, detail="配置未初始化")
    merged_config = config.to_dict(include_secrets=True)
    field_map = {
        "enabled": "llm_enabled",
        "provider": "llm_provider",
        "model": "llm_model",
        "local_model_url": "llm_local_model_url",
        "parse_enabled": "llm_parse_enabled",
        "copywriting_enabled": "llm_copywriting_enabled",
        "timeout_seconds": "llm_timeout_seconds",
    }
    changed_fields = []
    for source_key, config_key in field_map.items():
        if source_key in payload:
            merged_config[config_key] = payload[source_key]
            changed_fields.append(config_key)
    if "api_key" in payload:
        api_key = str(payload.get("api_key") or "").strip()
        if api_key and api_key != "******":
            merged_config["llm_api_key"] = api_key
            changed_fields.append("llm_api_key")
        elif payload.get("clear_api_key"):
            merged_config["llm_api_key"] = ""
            changed_fields.append("llm_api_key")
    config = SystemConfig.from_dict(merged_config)
    config.save(get_config_path())
    record_operation_audit(
        actor=_request_operator(request),
        action="ai.llm_config.update",
        resource_type="system_config",
        resource_id=get_config_path(),
        detail={"changed_fields": sorted(set(changed_fields))},
    )
    return public_llm_config(config)


@app.get("/api/system/ai/compute-status")
async def get_ai_compute_status():
    return collect_compute_status(
        get_runtime_config(),
        queue_length=_background_queue_length(),
        model_loaded=_visual_model_loaded(),
    )


@app.get("/api/system/ai/inference-policy")
async def get_ai_inference_policy():
    return {"policy": merged_inference_policy(get_runtime_config())}


@app.put("/api/system/ai/inference-policy")
async def update_ai_inference_policy(payload: dict, request: Request):
    global config
    if not config:
        raise HTTPException(status_code=500, detail="配置未初始化")
    policy = payload.get("policy") if isinstance(payload.get("policy"), dict) else payload
    merged_config = config.to_dict(include_secrets=True)
    merged_config["inference_policy"] = dict(policy or {})
    config = SystemConfig.from_dict(merged_config)
    config.save(get_config_path())
    record_operation_audit(
        actor=_request_operator(request),
        action="ai.inference_policy.update",
        resource_type="system_config",
        resource_id=get_config_path(),
        detail={"changed_fields": ["inference_policy"]},
    )
    return {"policy": merged_inference_policy(config)}


@app.post("/api/system/ai/copywriting")
async def generate_ai_copywriting(payload: dict):
    runtime_config = get_runtime_config()
    if not bool(getattr(runtime_config, "llm_copywriting_enabled", True)):
        raise HTTPException(status_code=403, detail="Copywriting generation is disabled.")
    kind = str(payload.get("kind", "") or "").strip()
    context = payload.get("context") if isinstance(payload.get("context"), dict) else {}
    return build_copywriting(kind, context, runtime_config)


def _startup_wizard_status(runtime_config: SystemConfig) -> dict:
    auth_password_ready = bool(runtime_config.auth_password_hash and runtime_config.auth_password_hash != DEFAULT_PASSWORD_HASH)
    session_ready = bool(runtime_config.session_secret and runtime_config.session_secret != DEFAULT_SESSION_SECRET)
    auth_ready = bool(runtime_config.auth_enabled and auth_password_ready and session_ready)
    return {
        "needs_setup": not auth_ready,
        "auth_enabled": bool(runtime_config.auth_enabled),
        "auth_password_configured": auth_password_ready,
        "session_secret_configured": session_ready,
        "trusted_hosts": list(runtime_config.trusted_hosts),
        "cors_allowed_origins": list(runtime_config.cors_allowed_origins),
        "readiness": collect_delivery_readiness(runtime_config, get_config_path()),
    }


@app.get("/api/system/startup-wizard")
async def get_startup_wizard_status():
    return _startup_wizard_status(get_runtime_config())


@app.post("/api/system/startup-wizard/complete")
async def complete_startup_wizard(payload: dict):
    global config
    runtime_config = get_runtime_config()
    username = str(payload.get("username") or runtime_config.auth_username or "admin").strip()
    password = str(payload.get("password") or "")
    if not username:
        raise HTTPException(status_code=400, detail="username is required")
    if len(password) < 8:
        raise HTTPException(status_code=400, detail="password must contain at least 8 characters")

    runtime_config.auth_enabled = True
    runtime_config.auth_username = username
    runtime_config.auth_password_hash = hash_password(password)
    runtime_config.session_secret = secrets.token_urlsafe(32)
    runtime_config.trusted_hosts = [str(item).strip() for item in list(payload.get("trusted_hosts") or []) if str(item).strip()]
    runtime_config.cors_allowed_origins = [str(item).strip() for item in list(payload.get("cors_allowed_origins") or []) if str(item).strip()]
    runtime_config.save(get_config_path())
    config = runtime_config
    record_operation_audit(
        actor=username,
        action="system.startup_wizard.complete",
        resource_type="system_config",
        resource_id=get_config_path(),
        detail={"trusted_hosts": runtime_config.trusted_hosts, "cors_allowed_origins": runtime_config.cors_allowed_origins},
    )
    return _startup_wizard_status(runtime_config)


def get_diagnostics_output_root() -> Path:
    return Path(get_runtime_config().backup_path) / "diagnostics"


def get_external_roi_replay_output_root() -> Path:
    return Path(get_runtime_config().log_path) / "external-roi-service-replay"


def get_external_roi_replay_manifest_path() -> Path:
    return Path(__file__).resolve().parent / "samples" / "external-roi-service" / "manifest.json"


def _latest_external_roi_replay_report_path() -> Optional[Path]:
    report_root = get_external_roi_replay_output_root()
    if not report_root.exists():
        return None
    candidates = [path for path in report_root.rglob("external-roi-service-replay-report.json") if path.is_file()]
    if not candidates:
        return None
    return max(candidates, key=lambda path: (path.stat().st_mtime, str(path)))


@app.post("/api/system/diagnostics/export")
async def export_diagnostics_bundle(redaction: str = "standard"):
    if not db_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    result = build_diagnostics_bundle(
        system_config=get_runtime_config(),
        config_path=get_config_path(),
        output_root=get_diagnostics_output_root(),
        health_snapshot=await health_check(),
        operations_snapshot=operations_service.build_overview() if operations_service else {},
        db=db_service,
        redaction=redaction,
    )
    return result


@app.get("/api/system/diagnostics/download")
async def download_diagnostics_bundle():
    result = await export_diagnostics_bundle()
    archive_path = Path(result["archive_path"])
    return FileResponse(
        archive_path,
        media_type="application/zip",
        filename=archive_path.name,
    )


@app.post("/api/system/diagnostics/field-package")
async def export_field_diagnostics_bundle():
    if not db_service:
        raise HTTPException(status_code=500, detail="服务未初始化")
    return build_field_diagnostics_bundle(
        system_config=get_runtime_config(),
        config_path=get_config_path(),
        output_root=get_diagnostics_output_root(),
        health_snapshot=await health_check(),
        operations_snapshot=operations_service.build_overview() if operations_service else {},
        db=db_service,
    )


@app.get("/api/system/diagnostics/field-package/download")
async def download_field_diagnostics_bundle():
    result = await export_field_diagnostics_bundle()
    archive_path = Path(result["archive_path"])
    return FileResponse(
        archive_path,
        media_type="application/zip",
        filename=archive_path.name,
    )


@app.get("/api/system/diagnostics/history")
async def get_diagnostics_history(
    redaction: str = "",
    date_from: str = "",
    date_to: str = "",
    page: int = 1,
    page_size: int = 20,
):
    return query_diagnostics_history(
        get_diagnostics_output_root(),
        redaction=redaction or None,
        date_from=date_from or None,
        date_to=date_to or None,
        page=page,
        page_size=page_size,
    )


@app.get("/api/system/diagnostics/history/{archive_name}")
async def download_diagnostics_history_item(archive_name: str):
    try:
        archive_path = resolve_diagnostics_archive(get_diagnostics_output_root(), archive_name)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Diagnostics archive not found")
    return FileResponse(
        archive_path,
        media_type="application/zip",
        filename=archive_path.name,
    )


@app.delete("/api/system/diagnostics/history/{archive_name}")
async def delete_diagnostics_history_item(archive_name: str):
    deleted = delete_diagnostics_archive(get_diagnostics_output_root(), archive_name)
    if not deleted:
        raise HTTPException(status_code=404, detail="Diagnostics archive not found")
    return {"deleted": True, "name": archive_name}


@app.post("/api/system/diagnostics/cleanup")
async def cleanup_diagnostics():
    from backend.core.diagnostics import cleanup_diagnostics_history

    return cleanup_diagnostics_history(get_diagnostics_output_root(), get_runtime_config())


@app.get("/api/system/diagnostics/cleanup-status")
async def diagnostics_cleanup_status():
    return get_cleanup_status(get_diagnostics_output_root())


@app.get("/api/annotations/projects")
async def list_annotation_projects():
    if not annotation_service:
        raise HTTPException(status_code=500, detail="服务未初始化")
    return [project.to_dict() for project in annotation_service.list_projects()]


@app.post("/api/annotations/projects")
async def create_annotation_project(payload: dict):
    if not annotation_service:
        raise HTTPException(status_code=500, detail="服务未初始化")
    project = annotation_service.create_project(
        name=str(payload.get("name", "")),
        description=str(payload.get("description", "")),
        labels=list(payload.get("labels") or []),
    )
    return project.to_dict()


@app.get("/api/annotations/items")
async def list_annotation_items(project_id: str = "", status: str = ""):
    if not annotation_service:
        raise HTTPException(status_code=500, detail="服务未初始化")
    items = annotation_service.list_items(project_id=project_id, status=status)
    return {"items": [item.to_dict() for item in items]}


@app.get("/api/annotations/items/{item_id}")
async def get_annotation_item(item_id: str):
    if not annotation_service:
        raise HTTPException(status_code=500, detail="服务未初始化")
    item = annotation_service.get_item(item_id)
    if not item:
        raise HTTPException(status_code=404, detail="标注样本不存在")
    return item.to_dict()


@app.get("/api/annotations/items/{item_id}/image")
async def get_annotation_item_image(item_id: str):
    if not annotation_service:
        raise HTTPException(status_code=500, detail="服务未初始化")
    item = annotation_service.get_item(item_id)
    if not item:
        raise HTTPException(status_code=404, detail="标注样本不存在")
    image_path = Path(item.image_path)
    if not image_path.exists():
        raise HTTPException(status_code=404, detail="标注图片不存在")
    return FileResponse(image_path)


@app.post("/api/annotations/items/{item_id}/review")
async def review_annotation_item(item_id: str, payload: dict):
    if not annotation_service:
        raise HTTPException(status_code=500, detail="服务未初始化")
    item = annotation_service.save_review(
        item_id=item_id,
        reviewer=str(payload.get("reviewer", "")),
        status=str(payload.get("status", "reviewed")),
        boxes=list(payload.get("boxes") or []),
        review_note=str(payload.get("review_note", "")),
    )
    return item.to_dict()


@app.post("/api/annotations/projects/{project_id}/export")
async def export_annotation_project(project_id: str):
    if not annotation_service:
        raise HTTPException(status_code=500, detail="服务未初始化")
    try:
        return export_annotation_dataset(
            annotation_service=annotation_service,
            project_id=project_id,
            output_root=get_annotation_export_root(),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/system/visual-models")
async def get_visual_model_registry():
    return load_visual_model_registry(get_visual_model_registry_root())


@app.get("/api/system/visual-models/releases")
async def list_visual_model_release_records(model_name: str = "", stage: str = "", limit: int = 50):
    db = _require_db_service()
    records = db.list_visual_model_release_records(model_name=model_name, stage=stage, limit=limit)
    return {"items": [record.to_dict() for record in records]}


@app.get("/api/system/visual-models/shadow-runs")
async def list_visual_model_shadow_runs():
    return {"items": ShadowReleaseStore(get_shadow_release_output_root()).list()}


@app.post("/api/system/visual-models/shadow-runs")
async def start_visual_model_shadow_run(payload: dict):
    registry = load_visual_model_registry(get_visual_model_registry_root())
    models = registry.get("models") if isinstance(registry.get("models"), dict) else {}
    candidate = str(payload.get("candidate_model") or "").strip()
    reference = str(payload.get("reference_model") or registry.get("active_model") or "").strip()
    if candidate not in models:
        raise HTTPException(status_code=404, detail="candidate visual model is not registered")
    if reference not in models:
        raise HTTPException(status_code=404, detail="reference visual model is not registered")
    try:
        run = ShadowReleaseStore(get_shadow_release_output_root()).start(
            candidate_model=candidate,
            reference_model=reference,
            operator=str(payload.get("operator") or "api"),
            rollback_conditions=payload.get("rollback_conditions") if isinstance(payload.get("rollback_conditions"), dict) else {},
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    record_operation_audit(
        actor=str(payload.get("operator") or "api"),
        action="visual_model.shadow.start",
        resource_type="visual_model_shadow_run",
        resource_id=str(run.get("run_id") or ""),
        detail={"candidate_model": candidate, "reference_model": reference},
    )
    return run


@app.post("/api/system/visual-models/shadow-runs/{run_id}/observations")
async def record_visual_model_shadow_observations(run_id: str, payload: dict):
    try:
        run = ShadowReleaseStore(get_shadow_release_output_root()).record_observations(
            run_id,
            list(payload.get("observations") or []),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return run


@app.post("/api/system/visual-models/shadow-runs/{run_id}/complete")
async def complete_visual_model_shadow_run(run_id: str, payload: dict):
    try:
        run = ShadowReleaseStore(get_shadow_release_output_root()).complete(
            run_id,
            operator=str(payload.get("operator") or "api"),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    record_operation_audit(
        actor=str(payload.get("operator") or "api"),
        action="visual_model.shadow.complete",
        resource_type="visual_model_shadow_run",
        resource_id=run_id,
        detail={"validation": run.get("validation") or {}, "promotion_action": run.get("promotion_action")},
    )
    return run


@app.get("/api/system/production-release/readiness")
async def get_production_release_readiness(allow_pilot: bool = False):
    return collect_production_release_readiness(
        config_path=get_config_path(),
        registry_root=get_visual_model_registry_root(),
        require_production_stage=not allow_pilot,
    )


@app.post("/api/system/operations-acceptance/report")
async def generate_operations_acceptance_report_endpoint(payload: dict = Body(default={})):
    output_root = get_operations_acceptance_output_root()
    output_root.mkdir(parents=True, exist_ok=True)
    field_manifest = get_field_stability_manifest_path()
    if bool(payload.get("write_field_run_template", False)) and not field_manifest.exists():
        field_manifest.parent.mkdir(parents=True, exist_ok=True)
        field_manifest.write_text(json.dumps(field_run_manifest_template(), ensure_ascii=False, indent=2), encoding="utf-8")
    report = build_operations_acceptance_report(
        getattr(get_runtime_config(), "db_path", "data/monitor.db"),
        days=max(1, int(payload.get("days", 7) or 7)),
        field_run_manifest_path=str(payload.get("field_run_manifest") or field_manifest),
        shadow_report_path=str(payload.get("shadow_report") or (get_shadow_release_output_root() / "shadow-evaluation-report.json")),
    )
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%SZ")
    report_path = output_root / f"operations-acceptance-{stamp}.json"
    latest_path = output_root / "operations-acceptance-latest.json"
    content = json.dumps(report, ensure_ascii=False, indent=2)
    report_path.write_text(content, encoding="utf-8")
    latest_path.write_text(content, encoding="utf-8")
    report["artifacts"] = {"json_report_path": str(report_path), "latest_report_path": str(latest_path)}
    return report


@app.get("/api/system/operations-acceptance/field-run-template")
async def get_field_run_manifest_template():
    return field_run_manifest_template()


@app.post("/api/system/field-closure-pack")
async def generate_field_closure_pack_endpoint(payload: dict = Body(default={})):
    def load_payload(raw_path: str) -> dict:
        path = Path(raw_path)
        if not path.exists():
            return {}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        if isinstance(data, dict):
            data["source"] = str(path.resolve())
            return data
        return {}

    log_root = Path(get_runtime_config().log_path)
    pack = build_closure_pack(
        configuration_audit=load_payload(str(payload.get("configuration_audit") or (log_root / "field-configuration-audit" / "field-configuration-audit.json"))),
        validation_tasks=load_payload(str(payload.get("validation_tasks") or (log_root / "field-validation-tasks" / "field-validation-tasks-latest.json"))),
        monthly_report=load_payload(str(payload.get("monthly_report") or (log_root / "monthly-quality-report" / "monthly-monitoring-quality-latest.json"))),
        operations_report=load_payload(str(payload.get("operations_report") or (log_root / "operations-acceptance" / "operations-acceptance-latest.json"))),
        p1_tasks=load_payload(str(payload.get("p1_tasks") or (log_root / "p1-field-closure-tasks" / "p1-field-closure-tasks.json"))),
    )
    pack["artifacts"] = write_closure_pack(pack, get_field_closure_pack_output_root())
    return pack


@app.get("/api/system/field-closure-pack/latest")
async def get_latest_field_closure_pack_endpoint():
    path = get_field_closure_pack_output_root() / "field-closure-pack-latest.json"
    if not path.exists() or not path.is_file():
        raise HTTPException(status_code=404, detail="Field closure pack has not been generated")
    try:
        pack = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=500, detail="Field closure pack is unreadable") from exc
    if not isinstance(pack, dict):
        raise HTTPException(status_code=500, detail="Field closure pack is invalid")
    return pack


@app.post("/api/system/field-closure-pack/evidence")
async def upload_field_closure_evidence(payload: dict = Body(default={})):
    """Store field evidence without treating upload as acceptance or closure."""
    files = [item for item in list(payload.get("files") or []) if isinstance(item, dict)]
    if not files:
        raise HTTPException(status_code=400, detail="At least one field evidence file is required")
    if len(files) > FIELD_CLOSURE_EVIDENCE_MAX_FILES:
        raise HTTPException(status_code=400, detail=f"At most {FIELD_CLOSURE_EVIDENCE_MAX_FILES} evidence files are allowed")

    captured_by = str(payload.get("captured_by") or "").strip()
    captured_at = str(payload.get("captured_at") or "").strip()
    if not captured_by or not captured_at:
        raise HTTPException(status_code=400, detail="captured_by and captured_at are required for field evidence")
    try:
        datetime.fromisoformat(captured_at.replace("Z", "+00:00"))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="captured_at must be an ISO-8601 timestamp") from exc

    source = str(payload.get("source") or "").strip().lower()
    if source not in {"field", "field_capture"}:
        raise HTTPException(status_code=400, detail="source must be field or field_capture")

    evidence_root = get_field_closure_evidence_root()
    evidence_root.mkdir(parents=True, exist_ok=True)
    stored = []
    total_bytes = 0
    for item in files:
        raw_name = str(item.get("name") or "").strip()
        if not raw_name or Path(raw_name).name != raw_name:
            raise HTTPException(status_code=400, detail="Evidence filename must not contain a path")
        suffix = Path(raw_name).suffix.lower()
        if suffix not in FIELD_CLOSURE_EVIDENCE_SUFFIXES:
            raise HTTPException(status_code=400, detail=f"Unsupported evidence file type: {suffix or 'none'}")
        try:
            content = base64.b64decode(str(item.get("content_base64") or ""), validate=True)
        except (binascii.Error, ValueError, TypeError) as exc:
            raise HTTPException(status_code=400, detail=f"Invalid base64 evidence payload: {raw_name}") from exc
        if not content:
            raise HTTPException(status_code=400, detail=f"Evidence file is empty: {raw_name}")
        if len(content) > FIELD_CLOSURE_EVIDENCE_MAX_FILE_BYTES:
            raise HTTPException(status_code=400, detail=f"Evidence file exceeds {FIELD_CLOSURE_EVIDENCE_MAX_FILE_BYTES} bytes: {raw_name}")
        total_bytes += len(content)
        if total_bytes > FIELD_CLOSURE_EVIDENCE_MAX_FILES * FIELD_CLOSURE_EVIDENCE_MAX_FILE_BYTES:
            raise HTTPException(status_code=400, detail="Evidence upload exceeds the total size limit")

        safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", raw_name).strip("._") or f"evidence{suffix}"
        evidence_id = uuid.uuid4().hex
        target = evidence_root / f"{evidence_id}-{safe_name}"
        target.write_bytes(content)
        metadata = {
            "schema_version": "field-closure-evidence.v1",
            "evidence_id": evidence_id,
            "original_name": raw_name,
            "stored_path": str(target.resolve()),
            "content_type": str(item.get("content_type") or "").strip(),
            "size_bytes": len(content),
            "sha256": hashlib.sha256(content).hexdigest(),
            "source": source,
            "captured_by": captured_by,
            "captured_at": captured_at,
            "uploaded_at": datetime.now(UTC).isoformat(),
            "note": str(item.get("note") or "").strip(),
        }
        metadata_path = target.with_suffix(target.suffix + ".metadata.json")
        metadata_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
        stored.append({**metadata, "metadata_path": str(metadata_path.resolve()), "status": "uploaded_not_accepted"})
    return {"items": stored, "total": len(stored), "closure_state": "not_accepted"}


@app.post("/api/system/field-closure-pack/validate")
async def validate_field_closure_pack_endpoint(payload: dict = Body(default={})):
    def load_payload(raw_path: str, label: str) -> dict:
        path = Path(raw_path)
        if not path.exists() or not path.is_file():
            raise HTTPException(status_code=400, detail=f"{label} does not exist: {path}")
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise HTTPException(status_code=400, detail=f"{label} is not valid JSON: {path}") from exc
        if not isinstance(data, dict):
            raise HTTPException(status_code=400, detail=f"{label} must contain a JSON object")
        return data

    output_root = get_field_closure_pack_output_root()
    pack_path = Path(str(payload.get("pack_path") or (output_root / "field-closure-pack-latest.json")))
    pack = load_payload(str(pack_path), "field closure pack")
    submission = payload.get("submission")
    if not isinstance(submission, dict):
        submission_path = str(payload.get("submission_path") or "").strip()
        if not submission_path:
            raise HTTPException(status_code=400, detail="submission or submission_path is required")
        submission = load_payload(submission_path, "field closure submission")

    report = validate_closure_submission(pack, submission, project_root=Path.cwd())
    report["artifacts"] = write_closure_submission_validation(report, output_root / "validations")
    return report


def get_ops_health_summary_output_root() -> Path:
    return Path(get_runtime_config().log_path) / "ops-health-summary"


def get_ops_health_refresh_job_archive_output_root() -> Path:
    return Path(get_runtime_config().log_path) / "ops-health-refresh-jobs"


def get_background_task_archive_output_root() -> Path:
    return Path(get_runtime_config().log_path) / "background-task-archives"


def get_production_release_readiness_output_root() -> Path:
    return Path(get_runtime_config().log_path) / "production-release-readiness"


def get_indicator_calibration_output_root() -> Path:
    return Path(get_runtime_config().log_path) / "indicator-calibration"


def get_shadow_release_output_root() -> Path:
    return Path(get_runtime_config().log_path) / "shadow-release"


def get_operations_acceptance_output_root() -> Path:
    return Path(get_runtime_config().log_path) / "operations-acceptance"


def get_field_stability_manifest_path() -> Path:
    return Path(get_runtime_config().log_path) / "seven-day-stability" / "field-run-manifest.json"


def get_field_closure_pack_output_root() -> Path:
    return Path(get_runtime_config().log_path) / "field-closure-pack"


def get_field_closure_evidence_root() -> Path:
    return get_field_closure_pack_output_root() / "evidence"


def _tail_text(value: str, limit: int = 4000) -> str:
    text = str(value or "")
    if len(text) <= limit:
        return text
    return text[-limit:]


def _run_release_regression_for_ops_health() -> dict:
    project_root = Path(__file__).resolve().parent
    completed = subprocess.run(
        [sys.executable, "scripts/run_release_regression.py"],
        cwd=str(project_root),
        capture_output=True,
        text=True,
        timeout=1800,
        check=False,
    )
    result = {
        "returncode": completed.returncode,
        "stdout_tail": _tail_text(completed.stdout),
        "stderr_tail": _tail_text(completed.stderr),
    }
    if completed.returncode != 0:
        raise RuntimeError(f"Release regression failed with exit code {completed.returncode}.")
    return result


def _run_ops_health_refresh_profile(profile: str) -> dict:
    normalized_profile = str(profile or "light").strip().lower()
    if normalized_profile == "release-regression":
        return {"release_regression": _run_release_regression_for_ops_health()}
    if normalized_profile == "postgresql-cutover-drill":
        return {"postgresql_cutover_drill": _run_postgresql_cutover_drill_for_task()}
    if normalized_profile == "external-roi-replay":
        return {"external_roi_replay": _run_external_roi_replay_for_task()}
    if normalized_profile == "diagnostics-export":
        return {"diagnostics_export": _run_diagnostics_export_for_task()}
    if normalized_profile not in {"summary", "light", "full-regression"}:
        raise ValueError("Unsupported ops health refresh profile.")

    refresh: dict = {"profile": normalized_profile, "production_release_readiness": {}}
    if normalized_profile == "light":
        readiness = collect_production_release_readiness(
            config_path=get_config_path(),
            registry_root=get_visual_model_registry_root(),
            require_production_stage=True,
        )
        refresh["production_release_readiness"] = write_production_release_readiness_reports(
            readiness,
            get_production_release_readiness_output_root(),
        )
    elif normalized_profile == "full-regression":
        refresh["release_regression"] = _run_release_regression_for_ops_health()

    summary = collect_ops_health(Path(__file__).resolve().parent)
    summary["refresh"] = refresh
    summary["artifacts"] = write_ops_health_summary_report(summary, get_ops_health_summary_output_root())
    return summary


def _ops_health_refresh_job_from_record(record: OpsHealthRefreshJobRecord) -> dict:
    return record.to_dict()


def _ops_health_refresh_job_to_record(job: dict) -> OpsHealthRefreshJobRecord:
    return OpsHealthRefreshJobRecord.from_dict(job)


def _save_ops_health_refresh_job_state(job: dict) -> None:
    if db_service:
        db_service.save_ops_health_refresh_job(_ops_health_refresh_job_to_record(job))


def _get_persisted_ops_health_refresh_job(job_id: str) -> Optional[dict]:
    if db_service:
        try:
            record = db_service.get_background_task(job_id)
        except Exception:
            record = None
        if not record:
            record = db_service.get_ops_health_refresh_job(job_id)
        if record:
            return _ops_health_refresh_job_from_record(record)
    return None


def _list_persisted_ops_health_refresh_jobs(limit: int) -> list[dict]:
    if not db_service:
        return []
    try:
        records = db_service.list_background_tasks(limit=limit)
    except Exception:
        records = []
    if not records:
        records = db_service.list_ops_health_refresh_jobs(limit=limit)
    return [_ops_health_refresh_job_from_record(record) for record in records]


def _count_persisted_ops_health_refresh_jobs(profile: str, statuses: list[str]) -> int:
    if not db_service:
        return 0
    try:
        count = db_service.count_background_tasks(profile=profile, statuses=statuses or None)
    except Exception:
        count = 0
    if count:
        return count
    return db_service.count_ops_health_refresh_jobs(profile=profile, statuses=statuses or None)


def _background_execution_node() -> str:
    return str(os.environ.get("COMPUTERNAME") or os.environ.get("HOSTNAME") or "local").strip() or "local"


def _background_max_active_jobs() -> int:
    try:
        return max(1, min(int(os.environ.get("MONITOR_BACKGROUND_TASK_MAX_ACTIVE", "4") or 4), 64))
    except (TypeError, ValueError):
        logger.warning("Invalid MONITOR_BACKGROUND_TASK_MAX_ACTIVE; falling back to 4")
        return 4


def _background_worker_mode() -> bool:
    return str(os.environ.get("MONITOR_BACKGROUND_WORKER_MODE", "")).strip().lower() in {"1", "true", "yes", "on"}


def _claim_persisted_background_task(job_id: str, execution_node: str, lease_seconds: int) -> Optional[dict]:
    if not db_service:
        return None
    record = db_service.claim_background_task(
        job_id,
        execution_node=execution_node,
        lease_seconds=lease_seconds,
    )
    return _ops_health_refresh_job_from_record(record) if record else None


def _heartbeat_persisted_background_task(job: dict) -> Optional[dict]:
    if not db_service:
        return None
    record = db_service.heartbeat_background_task(
        str(job.get("id") or ""),
        execution_node=str(job.get("execution_node") or _background_execution_node()),
        lease_id=str(job.get("lease_id") or ""),
        lease_seconds=int(job.get("timeout_seconds") or 1800),
    )
    return _ops_health_refresh_job_from_record(record) if record else None


def _find_persisted_background_task_by_idempotency_key(key: str) -> Optional[dict]:
    if not db_service:
        return None
    record = db_service.find_background_task_by_idempotency_key(key)
    return _ops_health_refresh_job_from_record(record) if record else None


def _ops_health_job_runner() -> BackgroundJobRunner:
    return BackgroundJobRunner(
        memory_jobs=OPS_HEALTH_REFRESH_JOBS,
        save_job=_save_ops_health_refresh_job_state if db_service else None,
        get_job=_get_persisted_ops_health_refresh_job if db_service else None,
        list_jobs=_list_persisted_ops_health_refresh_jobs if db_service else None,
        count_jobs=_count_persisted_ops_health_refresh_jobs if db_service else None,
        claim_job=_claim_persisted_background_task if db_service else None,
        heartbeat_job=_heartbeat_persisted_background_task if db_service else None,
        find_by_idempotency_key=_find_persisted_background_task_by_idempotency_key if db_service else None,
        job_prefix="ops_refresh",
        job_limit=OPS_HEALTH_REFRESH_JOB_LIMIT,
        execution_node=_background_execution_node(),
        lease_seconds=1800,
        max_active_jobs=_background_max_active_jobs(),
    )


def _public_ops_health_refresh_job(job: dict) -> dict:
    return BackgroundJobRunner.public_job(job)


def _public_background_task(job: dict) -> dict:
    task_type_name = {
        "release-regression": "release_regression",
        "postgresql-cutover-drill": "postgresql_cutover_drill",
        "external-roi-replay": "external_roi_replay",
        "diagnostics-export": "diagnostics_export",
    }.get(str(job.get("profile") or "").strip().lower(), "ops_health_refresh")
    task_type = get_background_task_type(task_type_name)
    return build_background_task_item(
        job,
        task_type=task_type_name,
        display_name=task_type["display_name"],
    )


def _get_background_task(job_id: str) -> Optional[dict]:
    return _ops_health_job_runner().get_job(str(job_id or "").strip())


def _run_postgresql_cutover_drill_for_task() -> dict:
    runtime_config = get_runtime_config()
    database_url = str(
        getattr(runtime_config, "database_url", "")
        if str(getattr(runtime_config, "database_backend", "") or "").strip().lower() == "postgresql"
        else os.environ.get("MONITOR_POSTGRESQL_DATABASE_URL", "")
    ).strip()
    args = SimpleNamespace(
        project_root=str(Path(__file__).resolve().parent),
        sqlite_db=str(getattr(runtime_config, "db_path", "data/monitor.db") or "data/monitor.db"),
        config_path=str(get_config_path()),
        output_dir=str(Path(runtime_config.log_path) / "postgresql-cutover-drill"),
        work_dir="",
        database_url=database_url,
        use_local_postgresql=False,
        pg_bin="",
        pg_data_dir="",
        pg_port=0,
        keep_pg_data=False,
        tables=[],
        strict=False,
        skip_backup=False,
        dry_run_export_only=False,
    )
    return run_postgresql_cutover_drill(args)


def _run_external_roi_replay_for_task() -> dict:
    runtime_config = get_runtime_config()
    output_dir = get_external_roi_replay_output_root()
    report = run_external_roi_replay(
        SimpleNamespace(
            manifest=str(get_external_roi_replay_manifest_path()),
            output_dir=str(output_dir),
            service_url=str(os.environ.get("ROI_RECOGNITION_SERVICE_URL") or ""),
            timeout=3.0,
            start_service=False,
            visionos_service_dir="",
            port=0,
            per_sample=True,
            include_local=True,
        )
    )
    output = write_external_roi_replay_report(report, output_dir)
    return {**report, "artifacts": output, "log_path": str(Path(runtime_config.log_path))}


def _run_diagnostics_export_for_task() -> dict:
    if not db_service:
        raise RuntimeError("Database service is not initialized.")
    health_snapshot = asyncio.run(health_check())
    return build_diagnostics_bundle(
        system_config=get_runtime_config(),
        config_path=get_config_path(),
        output_root=get_diagnostics_output_root(),
        health_snapshot=health_snapshot,
        operations_snapshot=operations_service.build_overview() if operations_service else {},
        db=db_service,
        redaction="standard",
    )


def _record_ops_health_refresh_job_success(job: dict) -> None:
    result = job.get("result") if isinstance(job.get("result"), dict) else {}
    record_operation_audit(
        actor=str(job.get("actor") or "api"),
        action="system.ops_health.refresh_job",
        resource_type="ops_health_refresh_job",
        resource_id=str(job.get("id") or ""),
        detail={"profile": job.get("profile"), "status": "succeeded", "ready": bool(result.get("ready"))},
    )


def _record_ops_health_refresh_job_failure(job: dict) -> None:
    error = job.get("error") if isinstance(job.get("error"), dict) else {}
    record_operation_audit(
        actor=str(job.get("actor") or "api"),
        action="system.ops_health.refresh_job",
        resource_type="ops_health_refresh_job",
        resource_id=str(job.get("id") or ""),
        detail={"profile": job.get("profile"), "status": "failed", "error": str(error.get("message") or "")},
    )


def _record_ops_health_refresh_job_cancelled(job: dict) -> None:
    error = job.get("error") if isinstance(job.get("error"), dict) else {}
    record_operation_audit(
        actor=str(job.get("actor") or "api"),
        action="system.ops_health.refresh_job.cancel",
        resource_type="ops_health_refresh_job",
        resource_id=str(job.get("id") or ""),
        detail={"profile": job.get("profile"), "status": "cancelled", "reason": str(error.get("message") or "")},
    )


async def _execute_ops_health_refresh_job(job_id: str) -> None:
    await _ops_health_job_runner().execute_job(
        job_id=job_id,
        run_profile=_run_ops_health_refresh_profile,
        on_success=_record_ops_health_refresh_job_success,
        on_failure=_record_ops_health_refresh_job_failure,
        on_cancelled=_record_ops_health_refresh_job_cancelled,
    )


def _create_ops_health_refresh_job(
    profile: str,
    actor: str,
    *,
    parameters: Optional[dict] = None,
    idempotency_key: str = "",
) -> dict:
    normalized_profile = str(profile or "full-regression").strip().lower()
    task_type_name = {
        "release-regression": "release_regression",
        "postgresql-cutover-drill": "postgresql_cutover_drill",
        "external-roi-replay": "external_roi_replay",
        "diagnostics-export": "diagnostics_export",
    }.get(normalized_profile, "ops_health_refresh")
    normalized_idempotency_key = str(idempotency_key or "").strip()
    if normalized_idempotency_key:
        existing = _find_persisted_background_task_by_idempotency_key(normalized_idempotency_key)
        if existing:
            return existing
    try:
        job = _ops_health_job_runner().create_job(
            profile=normalized_profile,
            actor=actor,
            allowed_profiles={"summary", "light", "full-regression", "release-regression", "postgresql-cutover-drill", "external-roi-replay", "diagnostics-export"},
            exclusive_profiles={"full-regression", "release-regression", "postgresql-cutover-drill", "external-roi-replay", "diagnostics-export"},
            task_type=task_type_name,
            parameters=parameters or {},
            timeout_seconds=1800,
            execution_node=_background_execution_node(),
            idempotency_key=normalized_idempotency_key,
        )
    except ValueError:
        raise HTTPException(status_code=400, detail="Unsupported background task profile.")
    except BackgroundJobConflictError:
        raise HTTPException(status_code=409, detail="An exclusive background task with this profile is already running.")
    if not _background_worker_mode():
        asyncio.create_task(_execute_ops_health_refresh_job(str(job["id"])))
    return job


@app.get("/api/system/ops-health/summary")
async def get_ops_health_summary():
    payload = collect_ops_health(Path(__file__).resolve().parent)
    payload["artifacts"] = write_ops_health_summary_report(payload, get_ops_health_summary_output_root())
    return payload


@app.post("/api/system/ops-health/summary/refresh")
async def refresh_ops_health_summary(request: Request, payload: dict | None = Body(default=None)):
    profile = str((payload or {}).get("profile") or "light").strip().lower()
    if profile not in {"summary", "light"}:
        raise HTTPException(status_code=400, detail="Unsupported ops health refresh profile.")

    summary = _run_ops_health_refresh_profile(profile)
    record_operation_audit(
        actor=_request_operator(request),
        action="system.ops_health.refresh",
        resource_type="ops_health_summary",
        resource_id=str(summary["artifacts"].get("latest_json_report_path") or ""),
        detail={"profile": profile, "ready": bool(summary.get("ready"))},
    )
    return summary


@app.post("/api/system/ops-health/summary/refresh-jobs")
async def create_ops_health_summary_refresh_job(request: Request, payload: dict | None = Body(default=None)):
    body = payload or {}
    profile = str(body.get("profile") or "full-regression").strip().lower()
    parameters = body.get("parameters") if isinstance(body.get("parameters"), dict) else {}
    job = _create_ops_health_refresh_job(
        profile,
        _request_operator(request),
        parameters=parameters,
        idempotency_key=str(body.get("idempotency_key") or "").strip(),
    )
    return JSONResponse(status_code=202, content={"job": _public_ops_health_refresh_job(job)})


@app.get("/api/system/ops-health/summary/refresh-jobs")
async def list_ops_health_summary_refresh_jobs():
    jobs, total = _ops_health_job_runner().list_recent_jobs(limit=50)
    return {"items": [_public_ops_health_refresh_job(job) for job in jobs], "total": total}


@app.get("/api/system/ops-health/summary/refresh-jobs/{job_id}")
async def get_ops_health_summary_refresh_job(job_id: str):
    job = _ops_health_job_runner().get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Ops health refresh job not found.")
    return {"job": _public_ops_health_refresh_job(job)}


@app.get("/api/system/ops-health/summary/refresh-jobs/{job_id}/archive/download")
async def download_ops_health_summary_refresh_job_archive(job_id: str):
    job = _ops_health_job_runner().get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Ops health refresh job not found.")
    result = build_ops_health_refresh_job_archive(
        _public_ops_health_refresh_job(job),
        get_ops_health_refresh_job_archive_output_root(),
    )
    archive_path = Path(result["archive_path"])
    return FileResponse(
        archive_path,
        media_type="application/zip",
        filename=archive_path.name,
    )


@app.get("/api/system/tasks")
async def list_background_tasks(task_type: str = "", status: str = "", limit: int = 50):
    """List background tasks through a stable task-center contract."""

    jobs, _ = _ops_health_job_runner().list_recent_jobs(limit=max(1, min(int(limit or 50), 200)))
    normalized_type = str(task_type or "").strip().lower()
    normalized_status = str(status or "").strip().lower()
    items = [_public_background_task(job) for job in jobs]
    if normalized_type:
        items = [item for item in items if item.get("task_type") == normalized_type]
    if normalized_status:
        items = [item for item in items if item.get("status") == normalized_status]
    return {"items": items, "total": len(items)}


@app.post("/api/system/tasks")
async def create_background_task(request: Request, payload: dict | None = Body(default=None)):
    body = payload or {}
    requested_type = str(body.get("task_type") or "").strip().lower()
    task_type = get_background_task_type(requested_type)
    if task_type.get("state") != "available":
        raise HTTPException(status_code=400, detail="This background task type is not available yet.")
    profile_by_task_type = {
        "release_regression": "release-regression",
        "postgresql_cutover_drill": "postgresql-cutover-drill",
        "external_roi_replay": "external-roi-replay",
        "diagnostics_export": "diagnostics-export",
    }
    if requested_type not in profile_by_task_type:
        raise HTTPException(status_code=400, detail="Use the dedicated endpoint for this background task type.")
    parameters = body.get("parameters") if isinstance(body.get("parameters"), dict) else {}
    job = _create_ops_health_refresh_job(
        profile_by_task_type[requested_type],
        _request_operator(request),
        parameters=parameters,
        idempotency_key=str(body.get("idempotency_key") or "").strip(),
    )
    return JSONResponse(status_code=202, content={"task": _public_background_task(job)})


@app.get("/api/system/tasks/summary")
async def get_background_task_summary(limit: int = 200):
    jobs, _ = _ops_health_job_runner().list_recent_jobs(limit=max(1, min(int(limit or 200), 200)))
    items = [_public_background_task(job) for job in jobs]
    return summarize_background_tasks(items)


@app.get("/api/system/tasks/types")
async def get_background_task_types(include_planned: bool = True):
    return {"items": list_background_task_types(include_planned=include_planned)}


@app.get("/api/system/tasks/storage-health")
async def get_background_task_storage_health(request: Request, limit: int = 200):
    if not db_service:
        raise HTTPException(status_code=503, detail="Database service is not initialized.")
    result = db_service.inspect_background_task_mirror(limit=max(1, min(int(limit or 200), 1000)))
    result["can_repair"] = _request_role(request) == "admin"
    return result


@app.post("/api/system/tasks/storage-health/repair")
async def repair_background_task_storage(request: Request, payload: dict | None = Body(default=None)):
    if not db_service:
        raise HTTPException(status_code=503, detail="Database service is not initialized.")
    limit = max(1, min(int((payload or {}).get("limit") or 200), 1000))
    result = db_service.repair_background_task_mirror(limit=limit)
    record_operation_audit(
        actor=_request_operator(request),
        action="system.background_tasks.storage_repair",
        resource_type="background_tasks",
        resource_id="mirror",
        detail={"repair_count": result.get("repair_count", 0), "ready": bool(result.get("ready"))},
    )
    return result


@app.get("/api/system/tasks/workers")
async def list_background_task_workers(stale_after_seconds: int = 30):
    if not db_service:
        raise HTTPException(status_code=503, detail="Database service is not initialized.")
    items = db_service.list_background_worker_nodes(
        stale_after_seconds=max(5, min(int(stale_after_seconds or 30), 3600))
    )
    counts = {status: 0 for status in ("online", "stale", "offline")}
    for item in items:
        status = str(item.get("status") or "offline")
        counts[status] = counts.get(status, 0) + 1
    return {"items": items, "total": len(items), "counts": counts}


@app.get("/api/system/tasks/{task_id}")
async def get_background_task(task_id: str):
    job = _get_background_task(task_id)
    if not job:
        raise HTTPException(status_code=404, detail="Background task not found.")
    return {"task": _public_background_task(job)}


@app.get("/api/system/tasks/{task_id}/logs")
async def get_background_task_logs(task_id: str):
    job = _get_background_task(task_id)
    if not job:
        raise HTTPException(status_code=404, detail="Background task not found.")
    return {"task": _public_background_task(job), "logs": extract_background_task_logs(job)}


@app.get("/api/system/tasks/{task_id}/archive/download")
async def download_background_task_archive(task_id: str):
    job = _get_background_task(task_id)
    if not job:
        raise HTTPException(status_code=404, detail="Background task not found.")
    cleanup_background_job_archives(
        get_background_task_archive_output_root(),
        prefix="background-job-",
        max_count=50,
        max_age_days=30,
    )
    result = build_background_job_archive(
        _public_background_task(job),
        get_background_task_archive_output_root(),
        task_type=_public_background_task(job).get("task_type") or "background",
        archive_prefix="background-job",
    )
    archive_path = Path(result["archive_path"])
    return FileResponse(archive_path, media_type="application/zip", filename=archive_path.name)


@app.post("/api/system/tasks/{task_id}/cancel")
async def cancel_background_task(request: Request, task_id: str, payload: dict | None = Body(default=None)):
    reason = str((payload or {}).get("reason") or "Cancellation requested by operator.").strip()
    job = _ops_health_job_runner().cancel_job(task_id, reason=reason)
    if not job:
        raise HTTPException(status_code=404, detail="Background task not found.")
    record_operation_audit(
        actor=_request_operator(request),
        action="system.task.cancel_request",
        resource_type="background_task",
        resource_id=task_id,
        detail={"task_type": _public_background_task(job).get("task_type"), "profile": job.get("profile"), "status": job.get("status"), "reason": reason},
    )
    return {"task": _public_background_task(job)}


@app.post("/api/system/ops-health/summary/refresh-jobs/{job_id}/cancel")
async def cancel_ops_health_summary_refresh_job(request: Request, job_id: str, payload: dict | None = Body(default=None)):
    reason = str((payload or {}).get("reason") or "Cancellation requested by operator.").strip()
    job = _ops_health_job_runner().cancel_job(job_id, reason=reason)
    if not job:
        raise HTTPException(status_code=404, detail="Ops health refresh job not found.")
    record_operation_audit(
        actor=_request_operator(request),
        action="system.ops_health.refresh_job.cancel_request",
        resource_type="ops_health_refresh_job",
        resource_id=job_id,
        detail={"profile": job.get("profile"), "status": job.get("status"), "reason": reason},
    )
    return {"job": _public_ops_health_refresh_job(job)}


@app.post("/api/system/external-roi/replay-report")
async def create_external_roi_replay_report(payload: dict):
    output_dir = str(payload.get("output_dir") or get_external_roi_replay_output_root())
    try:
        report = run_external_roi_replay(
            SimpleNamespace(
                manifest=str(payload.get("manifest_path") or get_external_roi_replay_manifest_path()),
                output_dir=output_dir,
                service_url=str(payload.get("service_url") or os.environ.get("ROI_RECOGNITION_SERVICE_URL") or ""),
                timeout=float(payload.get("timeout") or 3.0),
                start_service=bool(payload.get("start_service", False)),
                visionos_service_dir=str(payload.get("visionos_service_dir") or ""),
                port=int(payload.get("port") or 0),
                per_sample=bool(payload.get("per_sample", True)),
                include_local=bool(payload.get("include_local", True)),
            )
        )
        output = write_external_roi_replay_report(report, output_dir)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {
        **report,
        "artifacts": output,
    }


@app.get("/api/system/external-roi/replay-report/download")
async def download_external_roi_replay_report():
    report_path = _latest_external_roi_replay_report_path()
    if report_path is None:
        raise HTTPException(status_code=404, detail="External ROI replay report not found")
    return FileResponse(
        report_path,
        media_type="application/json",
        filename=report_path.name,
    )


def get_production_release_evidence_output_root() -> Path:
    return Path(get_runtime_config().backup_path) / "production-release-evidence"


@app.post("/api/system/production-release/evidence-pack")
async def export_production_release_evidence_pack(allow_pilot: bool = False):
    result = collect_production_release_readiness(
        config_path=get_config_path(),
        registry_root=get_visual_model_registry_root(),
        require_production_stage=not allow_pilot,
    )
    return write_evidence_pack(result, get_production_release_evidence_output_root())


@app.get("/api/system/production-release/evidence-pack/download")
async def download_production_release_evidence_pack(allow_pilot: bool = False):
    result = await export_production_release_evidence_pack(allow_pilot=allow_pilot)
    archive_path = Path(result["archive_path"])
    return FileResponse(
        archive_path,
        media_type="application/zip",
        filename=archive_path.name,
    )


def _visual_model_supports_fire_smoke(labels: List[str]) -> bool:
    normalized_labels = set(normalize_detect_types(labels))
    return bool(normalized_labels & FIRE_SMOKE_VISUAL_LABELS)


def _apply_visual_model_to_config(model_name: str, selected: dict, stage: str) -> dict:
    if not config:
        raise HTTPException(status_code=500, detail="配置未初始化")
    config.visual_model_name = model_name
    config.visual_model_path = selected.get("model_path", "")
    config.visual_model_stage = stage
    config.visual_model_labels = list(selected.get("labels") or [])
    config.visual_model_metrics_path = selected.get("metrics_path", "")
    if config.visual_model_path:
        config.model_path = config.visual_model_path
    if config.visual_model_path and _visual_model_supports_fire_smoke(config.visual_model_labels):
        config.fire_smoke_model_path = config.visual_model_path
    config.save(get_config_path())
    return config.to_dict()


def _visual_model_gate_summary(entry: dict) -> str:
    gate = entry.get("registration_gate") if isinstance(entry, dict) else {}
    if isinstance(gate, dict):
        return str(gate.get("summary_text") or gate.get("status") or "").strip()
    return ""


def _record_visual_model_release(
    *,
    action: str,
    model_name: str,
    stage: str,
    previous_model_name: str,
    previous_stage: str,
    operator: str,
    selected: dict,
    rollback_source_model: str = "",
    detail: Optional[dict] = None,
) -> None:
    if not db_service:
        return
    db_service.save_visual_model_release_record(
        VisualModelReleaseRecord(
            action=action,
            model_name=model_name,
            stage=stage,
            previous_model_name=previous_model_name,
            previous_stage=previous_stage,
            operator=operator or "api",
            outcome="success",
            quality_gate_summary=_visual_model_gate_summary(selected),
            rollback_source_model=rollback_source_model,
            detail=detail or {},
        )
    )


@app.post("/api/system/visual-models/activate")
async def activate_visual_model(payload: dict):
    model_name = str(payload.get("model_name", "")).strip()
    stage = str(payload.get("stage", "")).strip() or None
    operator = str(payload.get("operator") or "api")
    if not model_name:
        raise HTTPException(status_code=400, detail="model_name is required")

    previous_registry = load_visual_model_registry(get_visual_model_registry_root())
    previous_model_name = str(previous_registry.get("active_model") or "").strip()
    previous_stage = str(previous_registry.get("active_stage") or "").strip()
    try:
        registry = set_active_visual_model(get_visual_model_registry_root(), model_name, stage=stage)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    selected = (registry.get("models") or {}).get(model_name)
    if not selected:
        raise HTTPException(status_code=404, detail="visual model is not registered")
    active_stage = registry.get("active_stage") or selected.get("stage", "")
    config_payload = _apply_visual_model_to_config(model_name, selected, active_stage)
    _record_visual_model_release(
        action="activate",
        model_name=model_name,
        stage=active_stage,
        previous_model_name=previous_model_name,
        previous_stage=previous_stage,
        operator=operator,
        selected=selected,
        detail={"requested_stage": stage or ""},
    )
    record_operation_audit(
        actor=operator,
        action="visual_model.activate",
        resource_type="visual_model",
        resource_id=model_name,
        detail={"active_stage": active_stage},
    )
    return {
        "active_model": model_name,
        "active_stage": active_stage,
        "active_entry": registry.get("active_entry"),
        "config": config_payload,
    }


@app.post("/api/system/visual-models/rollback")
async def rollback_active_visual_model(payload: Optional[dict] = Body(default=None)):
    payload = payload or {}
    previous_registry = load_visual_model_registry(get_visual_model_registry_root())
    previous_model_name = str(previous_registry.get("active_model") or "").strip()
    previous_stage = str(previous_registry.get("active_stage") or "").strip()
    rollback_target = ""
    history = previous_registry.get("activation_history") or []
    if history and isinstance(history[-1], dict):
        rollback_target = str(history[-1].get("model_name") or "").strip()
    try:
        registry = rollback_visual_model(get_visual_model_registry_root())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    active_model = registry.get("active_model", "")
    selected = registry.get("active_entry") or (registry.get("models") or {}).get(active_model)
    if not selected:
        raise HTTPException(status_code=404, detail="previous visual model is not registered")
    active_stage = registry.get("active_stage") or selected.get("stage", "")
    config_payload = _apply_visual_model_to_config(active_model, selected, active_stage)
    operator = str(payload.get("operator") or "api")
    _record_visual_model_release(
        action="rollback",
        model_name=active_model,
        stage=active_stage,
        previous_model_name=previous_model_name,
        previous_stage=previous_stage,
        operator=operator,
        selected=selected,
        rollback_source_model=rollback_target or active_model,
        detail={"from_model": previous_model_name, "from_stage": previous_stage},
    )
    record_operation_audit(
        actor=operator,
        action="visual_model.rollback",
        resource_type="visual_model",
        resource_id=active_model,
        detail={"active_stage": active_stage},
    )
    return {
        "active_model": active_model,
        "active_stage": active_stage,
        "active_entry": selected,
        "config": config_payload,
    }


# ==================== Copilot dry-run API ====================

@app.get("/api/copilot/templates")
async def list_copilot_templates():
    _ensure_copilot_enabled()
    return {
        "schema_version": "copilot.roi.v1",
        "settings": _copilot_runtime_settings(),
        "items": [
            {"text": "帮我监测配电房温度表，超过 35 度报警", "roi_type": "meter"},
            {"text": "监控水泵房压力表，低于 0.2MPa 报警", "roi_type": "meter"},
            {"text": "配电柜故障指示灯亮起时报警", "roi_type": "indicator"},
            {"text": "水泵控制柜手自动开关必须保持自动状态", "roi_type": "switch"},
            {"text": "电源指示灯熄灭超过 10 秒通知工程部", "roi_type": "indicator"},
            {"text": "发现水泵房地面积水超过 10 秒严重报警", "roi_type": "water_leak"},
        ],
    }


@app.post("/api/copilot/parse")
async def parse_copilot_request(payload: dict):
    _ensure_copilot_enabled()
    message = str(payload.get("message", "") or "").strip()
    if not message:
        raise HTTPException(status_code=400, detail="message is required")
    camera_id = str(payload.get("camera_id", "") or "").strip()
    return _get_copilot_service().parse(message, camera_id=camera_id)


@app.post("/api/copilot/execute")
async def execute_copilot_request(payload: dict, request: Request):
    _ensure_copilot_enabled()
    _ensure_copilot_persist_allowed(payload)
    message = str(payload.get("message", "") or "").strip()
    if not message:
        raise HTTPException(status_code=400, detail="message is required")
    payload = dict(payload)
    payload.setdefault("operator", _request_operator(request))
    try:
        return _get_copilot_service().execute(payload)
    except ValueError as exc:
        detail = exc.args[0] if exc.args and isinstance(exc.args[0], dict) else str(exc)
        raise HTTPException(status_code=400, detail=detail) from exc


@app.get("/api/copilot/snapshots")
async def get_copilot_snapshots(camera_id: str = ""):
    _ensure_copilot_enabled()
    return list_copilot_snapshots(get_runtime_config(), camera_id=camera_id)


@app.get("/api/copilot/llm/status")
async def get_copilot_llm_status():
    _ensure_copilot_enabled()
    return {
        "status": get_llm_adapter_status(get_runtime_config()),
        "contract": build_llm_system_contract(),
    }


@app.post("/api/copilot/workflows")
async def create_copilot_workflow_endpoint(payload: dict, request: Request):
    _ensure_copilot_enabled()
    if not camera_service:
        raise HTTPException(status_code=500, detail="服务未初始化")
    message = str(payload.get("message", "") or "").strip()
    if not message:
        raise HTTPException(status_code=400, detail="message is required")
    return create_copilot_workflow(
        get_runtime_config(),
        camera_service,
        message=message,
        camera_id=str(payload.get("camera_id", "") or "").strip(),
        operator=_request_operator(request),
    )


@app.get("/api/copilot/workflows")
async def get_copilot_workflows(camera_id: str = "", status: str = "", roi_type: str = ""):
    _ensure_copilot_enabled()
    return list_copilot_workflows(get_runtime_config(), camera_id=camera_id, status=status, roi_type=roi_type)


@app.get("/api/copilot/workflows/{workflow_id}")
async def get_copilot_workflow_detail(workflow_id: str):
    _ensure_copilot_enabled()
    try:
        return load_copilot_workflow(get_runtime_config(), workflow_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Copilot workflow not found.") from exc


@app.post("/api/copilot/workflows/{workflow_id}/actions/{action_key}")
async def record_copilot_workflow_action_endpoint(workflow_id: str, action_key: str, payload: dict, request: Request):
    _ensure_copilot_enabled()
    try:
        result_payload = payload.get("result") if isinstance(payload.get("result"), dict) else {}
        if action_key == "write_acceptance_report":
            if not camera_service:
                raise HTTPException(status_code=500, detail="服务未初始化")
            workflow = load_copilot_workflow(get_runtime_config(), workflow_id)
            if workflow.get("intent", {}).get("roi_type") != "water_leak":
                raise ValueError({
                    "code": "unsupported_workflow_acceptance_report",
                    "message": "Acceptance report generation is currently supported for water leak workflows only.",
                })
            camera_id = str(payload.get("camera_id") or workflow.get("camera_id") or "").strip()
            if not camera_id:
                raise ValueError({"code": "camera_id_required", "message": "camera_id is required."})
            commissioning_summary = camera_service.build_water_leak_commissioning_summary([camera_id])
            report = build_copilot_water_leak_acceptance_report(
                commissioning_summary=commissioning_summary,
                workflow=workflow,
                operator=_request_operator(request),
            )
            saved_report = camera_service.save_water_leak_acceptance_report(report)
            result_payload = {
                **result_payload,
                "report_id": saved_report.get("report_id"),
                "report_name": saved_report.get("report_name"),
                "overall_status": saved_report.get("overall_status"),
                "artifacts": saved_report.get("artifacts"),
            }
        return record_copilot_workflow_action(
            get_runtime_config(),
            workflow_id,
            action_key,
            status=str(payload.get("status", "done") or "done").strip(),
            operator=_request_operator(request),
            note=str(payload.get("note", "") or "").strip(),
            result=result_payload,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Copilot workflow not found.") from exc
    except ValueError as exc:
        detail = exc.args[0] if exc.args and isinstance(exc.args[0], dict) else str(exc)
        raise HTTPException(status_code=400, detail=detail) from exc


@app.post("/api/copilot/snapshots/{snapshot_id}/rollback")
async def rollback_copilot_snapshot_endpoint(snapshot_id: str, request: Request):
    _ensure_copilot_enabled()
    _ensure_copilot_persist_allowed({"enable_persist": True})
    if not camera_service:
        raise HTTPException(status_code=500, detail="服务未初始化")
    try:
        return rollback_copilot_snapshot(
            camera_service,
            get_runtime_config(),
            snapshot_id,
            operator=_request_operator(request),
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Copilot snapshot not found.") from exc
    except ValueError as exc:
        detail = exc.args[0] if exc.args and isinstance(exc.args[0], dict) else str(exc)
        raise HTTPException(status_code=400, detail=detail) from exc


@app.get("/api/roi-recognition-service/status")
async def get_roi_recognition_service_status():
    try:
        return _get_roi_recognition_client().status()
    except RuntimeError as exc:
        return {
            "ok": False,
            "configured": True,
            "message": str(exc),
        }


@app.post("/api/roi-recognition-service/preview")
async def preview_roi_recognition_service(payload: dict):
    roi_type = str(payload.get("roi_type") or payload.get("config", {}).get("type") or "").strip()
    try:
        return _get_roi_recognition_client().recognize(payload, roi_type=roi_type)
    except RuntimeError as exc:
        return {
            "ok": False,
            "configured": True,
            "message": str(exc),
        }


@app.post("/api/cameras/{camera_id}/roi-recognition-service/preview")
async def preview_camera_roi_recognition_service(camera_id: str, payload: dict):
    if not camera_service:
        raise HTTPException(status_code=500, detail="服务未初始化")
    camera = camera_service.get_camera(camera_id)
    if not camera:
        raise HTTPException(status_code=404, detail="camera not found")
    roi_type = str(payload.get("roi_type") or "").strip()
    roi_id = str(payload.get("roi_id") or "").strip()
    roi_config = _find_camera_roi_config(camera, roi_type, roi_id)
    if not roi_config:
        raise HTTPException(status_code=404, detail="roi not found")
    try:
        request_payload = build_roi_recognition_request(
            image_base64=str(payload.get("image_base64") or ""),
            roi_type=roi_type,
            roi_config=roi_config,
            overrides=payload.get("overrides") if isinstance(payload.get("overrides"), dict) else None,
        )
        return _get_roi_recognition_client().recognize(request_payload, roi_type=roi_type)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        return {
            "ok": False,
            "configured": True,
            "message": str(exc),
        }


@app.post("/api/cameras/{camera_id}/roi-recognition-service/preview-batch")
async def preview_camera_roi_recognition_service_batch(camera_id: str, payload: dict):
    if not camera_service:
        raise HTTPException(status_code=500, detail="服务未初始化")
    camera = camera_service.get_camera(camera_id)
    if not camera:
        raise HTTPException(status_code=404, detail="camera not found")
    image_base64 = str(payload.get("image_base64") or "")
    request_items = []
    for item in list(payload.get("items") or []):
        if not isinstance(item, dict):
            continue
        roi_type = str(item.get("roi_type") or "").strip()
        roi_id = str(item.get("roi_id") or "").strip()
        roi_config = _find_camera_roi_config(camera, roi_type, roi_id)
        if not roi_config:
            continue
        request_items.append({
            "image_base64": str(item.get("image_base64") or image_base64),
            "roi_type": roi_type,
            "roi_config": roi_config,
            "overrides": item.get("overrides") if isinstance(item.get("overrides"), dict) else None,
        })
    try:
        request_payload = build_roi_recognition_batch_request(request_items)
        return _get_roi_recognition_client().recognize(request_payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        return {
            "ok": False,
            "configured": True,
            "message": str(exc),
        }


# ==================== 鎺у埗鏌淩OI妯℃澘API ====================

@app.get("/api/cabinet-roi-templates")
async def list_cabinet_roi_templates(template_category: str = "", query: str = "", manufacturer: str = "",
                                     model: str = "", room_type: str = "", project_scope: str = ""):
    if not db_service:
        raise HTTPException(status_code=500, detail="服务未初始化")
    category = str(template_category or "").strip() or None
    return {"items": db_service.get_cabinet_roi_templates(
        template_category=category, query=query, manufacturer=manufacturer, model=model,
        room_type=room_type, project_scope=project_scope,
    )}


@app.post("/api/cabinet-roi-templates")
async def save_cabinet_roi_template(template: dict):
    if not db_service:
        raise HTTPException(status_code=500, detail="服务未初始化")
    try:
        return db_service.save_cabinet_roi_template(template)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.put("/api/cabinet-roi-templates/{template_id}")
async def update_cabinet_roi_template(template_id: str, patch: dict):
    if not db_service:
        raise HTTPException(status_code=500, detail="服务未初始化")
    try:
        updated = db_service.update_cabinet_roi_template_metadata(template_id, patch)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not updated:
        raise HTTPException(status_code=404, detail="Template not found")
    return updated


@app.delete("/api/cabinet-roi-templates/{template_id}")
async def delete_cabinet_roi_template(template_id: str):
    if not db_service:
        raise HTTPException(status_code=500, detail="服务未初始化")
    deleted = db_service.delete_cabinet_roi_template(template_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Template not found")
    return {"deleted": True, "id": template_id}


# ==================== 鎽勫儚澶碅PI ====================

@app.get("/api/cameras")
async def get_cameras(room: str = None):
    if not camera_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    cameras = camera_service.get_all_cameras(room=room)
    return [cam.to_dict() for cam in cameras]


@app.get("/api/cameras/{camera_id}")
async def get_camera(camera_id: str):
    if not camera_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    camera = camera_service.get_camera(camera_id)
    if not camera:
        raise HTTPException(status_code=404, detail="鎽勫儚澶翠笉瀛樺湪")
    return camera.to_dict()


@app.post("/api/cameras")
async def create_camera(camera_data: CameraCreateRequest):
    if not camera_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    camera_payload = camera_data.model_dump()
    
    camera = camera_service.create_camera(
        name=camera_payload.get("name", ""),
        ip=camera_payload.get("ip", ""),
        camera_type=CameraType(camera_payload.get("camera_type", "hikvision")),
        username=camera_payload.get("username", "admin"),
        password=camera_payload.get("password", ""),
        room=camera_payload.get("room", ""),
        location=camera_payload.get("location", ""),
        rtsp_url=camera_payload.get("rtsp_url", ""),
        config=camera_payload.get("config", {}) if isinstance(camera_payload.get("config"), dict) else {},
    )
    return camera.to_dict()


@app.post("/api/cameras/bulk/upsert")
async def bulk_upsert_cameras(payload: dict):
    if not camera_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    return camera_service.bulk_upsert(list(payload.get("items") or []))


@app.put("/api/cameras/{camera_id}")
async def update_camera(camera_id: str, camera_data: CameraUpdateRequest):
    if not camera_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    
    camera = camera_service.get_camera(camera_id)
    if not camera:
        raise HTTPException(status_code=404, detail="鎽勫儚澶翠笉瀛樺湪")
    
    try:
        camera_service.apply_camera_update(camera, camera_data.model_dump(exclude_unset=True))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    camera_service.update_camera(camera)
    payload = camera.to_dict()
    payload["runtime_sync"] = camera_service.sync_runtime_config(camera.id)
    return payload


@app.delete("/api/cameras/{camera_id}")
async def delete_camera(camera_id: str):
    if not camera_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    
    success = camera_service.delete_camera(camera_id)
    if not success:
        raise HTTPException(status_code=404, detail="鎽勫儚澶翠笉瀛樺湪")
    return {"message": "鍒犻櫎鎴愬姛"}


@app.post("/api/cameras/bulk/start")
async def bulk_start_camera_analysis(data: BulkCameraIdsRequest):
    if not camera_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    return camera_service.bulk_start_analysis(data.camera_ids)


@app.post("/api/cameras/{camera_id}/start")
async def start_camera_analysis(camera_id: str):
    if not camera_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    
    success = camera_service.start_analysis(camera_id)
    if not success:
        detail = camera_service.get_analysis_start_error(camera_id).get("message") or "启动失败"
        raise HTTPException(status_code=400, detail=detail)
    return {"message": "Analysis started"}


@app.post("/api/cameras/bulk/stop")
async def bulk_stop_camera_analysis(data: BulkCameraIdsRequest):
    if not camera_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    return camera_service.bulk_stop_analysis(data.camera_ids)


@app.post("/api/cameras/bulk/water-leak-baselines/capture")
async def bulk_capture_camera_water_leak_baselines(data: dict):
    if not camera_service:
        raise HTTPException(status_code=500, detail="服务未初始化")
    camera_ids = list(data.get("camera_ids") or [])
    operator = str(data.get("operator", "") or "").strip()
    return camera_service.bulk_capture_water_leak_baselines(camera_ids, operator=operator)


@app.post("/api/cameras/bulk/water-leak-baselines/clear")
async def bulk_clear_camera_water_leak_baselines(data: dict):
    if not camera_service:
        raise HTTPException(status_code=500, detail="服务未初始化")
    camera_ids = list(data.get("camera_ids") or [])
    operator = str(data.get("operator", "") or "").strip()
    return camera_service.bulk_clear_water_leak_baselines(camera_ids, operator=operator)


@app.post("/api/cameras/bulk/water-leak-commissioning-summary")
async def bulk_water_leak_commissioning_summary(data: dict):
    if not camera_service:
        raise HTTPException(status_code=500, detail="服务未初始化")
    camera_ids = list(data.get("camera_ids") or [])
    return camera_service.build_water_leak_commissioning_summary(camera_ids)


@app.post("/api/cameras/bulk/water-leak-acceptance-reports")
async def create_water_leak_acceptance_report(data: dict = Body(...)):
    if not camera_service:
        raise HTTPException(status_code=500, detail="服务未初始化")
    report = dict(data.get("report") or data)
    return camera_service.save_water_leak_acceptance_report(report)


@app.get("/api/cameras/bulk/water-leak-acceptance-reports")
async def list_water_leak_acceptance_reports():
    if not camera_service:
        raise HTTPException(status_code=500, detail="服务未初始化")
    return camera_service.list_water_leak_acceptance_reports()


@app.post("/api/cameras/bulk/water-leak-acceptance-reports/cleanup")
async def cleanup_water_leak_acceptance_reports(data: dict = Body(default={})):
    if not camera_service:
        raise HTTPException(status_code=500, detail="服务未初始化")
    return camera_service.cleanup_water_leak_acceptance_reports(
        retention_count=data.get("retention_count"),
        retention_days=data.get("retention_days"),
    )


@app.get("/api/cameras/bulk/water-leak-acceptance-reports/{report_id}")
async def get_water_leak_acceptance_report(report_id: str):
    if not camera_service:
        raise HTTPException(status_code=500, detail="服务未初始化")
    try:
        return camera_service.get_water_leak_acceptance_report(report_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.delete("/api/cameras/bulk/water-leak-acceptance-reports/{report_id}")
async def delete_water_leak_acceptance_report(report_id: str):
    if not camera_service:
        raise HTTPException(status_code=500, detail="服务未初始化")
    deleted = camera_service.delete_water_leak_acceptance_report(report_id)
    if not deleted:
        raise HTTPException(status_code=404, detail=report_id)
    return {"deleted": True, "report_id": report_id}


@app.get("/api/cameras/bulk/water-leak-acceptance-reports/{report_id}/download/{kind}")
async def download_water_leak_acceptance_report(report_id: str, kind: str):
    if not camera_service:
        raise HTTPException(status_code=500, detail="服务未初始化")

    media_types = {
        "json": "application/json",
        "markdown": "text/markdown; charset=utf-8",
        "md": "text/markdown; charset=utf-8",
        "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "pdf": "application/pdf",
    }

    try:
        path, normalized_kind = camera_service.resolve_water_leak_acceptance_report_artifact(report_id, kind)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"unsupported report artifact: {kind}") from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    return FileResponse(path, media_type=media_types.get(normalized_kind, "application/octet-stream"), filename=path.name)


@app.post("/api/cameras/{camera_id}/stop")
async def stop_camera_analysis(camera_id: str):
    if not camera_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    
    success = camera_service.stop_analysis(camera_id)
    if not success:
        raise HTTPException(status_code=400, detail="鍋滄澶辫触")
    return {"message": "Analysis stopped"}


@app.get("/api/cameras/{camera_id}/stats")
async def get_camera_stats(camera_id: str):
    if not camera_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    
    stats = camera_service.get_stats(camera_id)
    if not stats:
        raise HTTPException(status_code=404, detail="鎽勫儚澶翠笉瀛樺湪鎴栨湭鍚姩鍒嗘瀽")
    return stats


@app.get("/api/cameras/{camera_id}/roi-results")
async def get_camera_roi_results(camera_id: str):
    if not camera_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")

    camera = camera_service.get_camera(camera_id)
    if not camera:
        raise HTTPException(status_code=404, detail="鎽勫儚澶翠笉瀛樺湪")

    return {"items": camera_service.get_latest_roi_results(camera_id)}


def _point_verification_service():
    if not camera_service or not db_service:
        raise HTTPException(status_code=503, detail="服务未初始化")
    return RoiPointVerificationService(db_service, camera_service)


def _point_verification_call(method, *args, **kwargs):
    try:
        return getattr(_point_verification_service(), method)(*args, **kwargs)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/cameras/{camera_id}/point-verification/{kind}/{roi_id}")
def get_point_verification(camera_id: str, kind: str, roi_id: str):
    return _point_verification_call("status", camera_id, kind, roi_id)


@app.get("/api/cameras/{camera_id}/point-verification-summary")
def get_camera_point_verification_summary(camera_id: str):
    return _point_verification_call("camera_summary", camera_id)


@app.get("/api/cameras/{camera_id}/point-verification-report")
def download_camera_point_verification_report(camera_id: str):
    summary = _point_verification_call("camera_summary", camera_id, include_evidence=True)
    try:
        archive = build_roi_verification_archive(summary)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return Response(content=archive, media_type="application/zip", headers={
        "Content-Disposition": 'attachment; filename="cabinet-point-verification.zip"',
        "Cache-Control": "no-store",
    })


@app.post("/api/cameras/{camera_id}/point-verification/{kind}/{roi_id}/capture")
def capture_point_verification(camera_id: str, kind: str, roi_id: str, payload: dict):
    return _point_verification_call("capture", camera_id, kind, roi_id, payload.get("configuration_signature"))


@app.get("/api/cameras/{camera_id}/point-verification/{kind}/{roi_id}/evidence/{observation_id}")
def get_point_verification_evidence(camera_id: str, kind: str, roi_id: str, observation_id: str):
    return _point_verification_call("evidence", camera_id, kind, roi_id, observation_id)


@app.post("/api/cameras/{camera_id}/point-verification/{kind}/{roi_id}/calibration-draft")
def create_point_calibration_draft(camera_id: str, kind: str, roi_id: str):
    return _point_verification_call("calibration_draft", camera_id, kind, roi_id)


@app.post("/api/cameras/{camera_id}/point-verification/{kind}/{roi_id}/review/{observation_id}")
def review_point_verification(camera_id: str, kind: str, roi_id: str, observation_id: str, payload: dict, request: Request):
    return _point_verification_call("review", camera_id, kind, roi_id, observation_id, payload,
                                    operator=_request_operator(request) if get_runtime_config().auth_enabled else "")


@app.post("/api/cameras/{camera_id}/roi-preview")
async def start_camera_roi_preview(camera_id: str, payload: dict):
    if not camera_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    try:
        preview = camera_service.start_roi_preview(
            camera_id,
            payload.get("indicators") or [],
            payload.get("meters") or [],
            payload.get("switches") or [],
            payload.get("water_leak_rois") or [],
            duration_seconds=int(payload.get("duration_seconds", 90)),
        )
    except ValueError as exc:
        message = str(exc)
        raise HTTPException(status_code=404 if message == "camera not found" else 400, detail=message)
    return preview


@app.get("/api/cameras/{camera_id}/roi-preview")
async def get_camera_roi_preview(camera_id: str):
    if not camera_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    preview = camera_service.get_roi_preview(camera_id)
    return {"preview": preview}


@app.delete("/api/cameras/{camera_id}/roi-preview")
async def clear_camera_roi_preview(camera_id: str):
    if not camera_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    return {"cleared": camera_service.clear_roi_preview(camera_id)}


@app.post("/api/cameras/{camera_id}/roi-copy")
async def copy_camera_roi_profile(camera_id: str, payload: dict):
    if not camera_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    copied = camera_service.copy_roi_profile(camera_id, list(payload.get("target_ids") or []))
    return {"copied": copied}


@app.post("/api/cameras/{camera_id}/roi-alarm-rule-copy")
async def copy_camera_roi_alarm_rules(camera_id: str, payload: dict):
    if not camera_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    if not camera_service.get_camera(camera_id):
        raise HTTPException(status_code=404, detail="鎽勫儚澶翠笉瀛樺湪")
    return camera_service.copy_roi_alarm_rules(
        camera_id,
        list(payload.get("target_ids") or []),
        replace_existing=bool(payload.get("replace_existing", False)),
        roi_mappings=payload.get("roi_mappings") or {},
    )


@app.post("/api/cameras/{camera_id}/roi-alarm-rule-copy-preview")
async def preview_camera_roi_alarm_rule_copy(camera_id: str, payload: dict):
    if not camera_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    if not camera_service.get_camera(camera_id):
        raise HTTPException(status_code=404, detail="鎽勫儚澶翠笉瀛樺湪")
    return camera_service.copy_roi_alarm_rules(
        camera_id,
        list(payload.get("target_ids") or []),
        replace_existing=bool(payload.get("replace_existing", False)),
        dry_run=True,
        roi_mappings=payload.get("roi_mappings") or {},
    )


@app.get("/api/cameras/{camera_id}/snapshot")
async def get_camera_snapshot(camera_id: str):
    if not camera_service:
        raise HTTPException(status_code=404, detail="鎽勫儚澶翠笉瀛樺湪")

    payload = camera_service.get_snapshot_payload(camera_id)
    if not payload:
        raise HTTPException(status_code=404, detail="鎽勫儚澶翠笉瀛樺湪")
    return payload


@app.post("/api/cameras/{camera_id}/annotation-sample")
async def capture_camera_annotation_sample(camera_id: str, payload: dict):
    if not camera_service or not annotation_service:
        raise HTTPException(status_code=500, detail="服务未初始化")
    item = camera_service.capture_annotation_sample(
        camera_id=camera_id,
        annotation_service=annotation_service,
        project_id=str(payload.get("project_id", "")),
        filename=str(payload.get("filename", "")),
    )
    if not item:
        raise HTTPException(status_code=400, detail="无法获取可标注样本")
    return item.to_dict()


@app.post("/api/cameras/{camera_id}/indicators/{indicator_id}/calibration-proposals")
async def create_indicator_calibration_proposal(camera_id: str, indicator_id: str, payload: dict):
    if not camera_service:
        raise HTTPException(status_code=500, detail="服务未初始化")
    camera = camera_service.get_camera(camera_id)
    if not camera:
        raise HTTPException(status_code=404, detail="摄像机不存在")
    indicator = next((item for item in camera.indicators if str(item.id) == str(indicator_id)), None)
    if not indicator:
        raise HTTPException(status_code=404, detail="指示灯 ROI 不存在")
    samples = decode_indicator_samples(
        list(payload.get("samples") or []),
        roi={"x": indicator.x, "y": indicator.y, "width": indicator.width, "height": indicator.height},
    )
    result = suggest_indicator_calibration(samples)
    if result.get("ready") is not True:
        raise HTTPException(status_code=400, detail=result)
    try:
        record = IndicatorCalibrationStore(get_indicator_calibration_output_root()).create(
            camera_id=camera_id,
            indicator_id=indicator_id,
            operator=str(payload.get("operator") or ""),
            result=result,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    record_operation_audit(
        actor=str(payload.get("operator") or "api"),
        action="indicator.calibration.propose",
        resource_type="camera_indicator",
        resource_id=f"{camera_id}:{indicator_id}",
        detail={"proposal_id": record["proposal_id"], "sample_count": record["sample_count"]},
    )
    return record


@app.post("/api/cameras/{camera_id}/indicators/{indicator_id}/calibration-proposals/{proposal_id}/approve")
async def approve_indicator_calibration_proposal(camera_id: str, indicator_id: str, proposal_id: str, payload: dict):
    if not camera_service:
        raise HTTPException(status_code=500, detail="服务未初始化")
    camera = camera_service.get_camera(camera_id)
    if not camera:
        raise HTTPException(status_code=404, detail="摄像机不存在")
    indicator = next((item for item in camera.indicators if str(item.id) == str(indicator_id)), None)
    if not indicator:
        raise HTTPException(status_code=404, detail="指示灯 ROI 不存在")
    store = IndicatorCalibrationStore(get_indicator_calibration_output_root())
    try:
        record = store.get(proposal_id)
        if record.get("camera_id") != camera_id or record.get("indicator_id") != indicator_id:
            raise ValueError("calibration proposal does not belong to this indicator")
        record = store.approve(
            proposal_id,
            operator=str(payload.get("operator") or ""),
            replay_evidence=payload.get("replay_evidence") if isinstance(payload.get("replay_evidence"), dict) else {},
        )
        proposal = dict(record.get("proposal") or {})
        indicator.hsv_lower = list(proposal["hsv_lower"])
        indicator.hsv_upper = list(proposal["hsv_upper"])
        indicator.brightness_on_threshold = float(proposal["brightness_on_threshold"])
        indicator.brightness_off_threshold = float(proposal["brightness_off_threshold"])
        indicator.hsv_calibrated = True
        indicator.calibration_version = f"indicator-calibration:{proposal_id}"
        indicator.calibrated_at = str(record.get("approved_at") or datetime.now(UTC).isoformat())
        indicator.calibrated_by = str(record.get("approved_by") or payload.get("operator") or "")
        indicator.calibration_proposal_id = proposal_id
        indicator.calibration_replay_report_path = str((record.get("replay_evidence") or {}).get("report_path") or "")
        if not camera_service.update_camera(camera):
            raise ValueError("failed to persist indicator calibration")
        runtime_sync = camera_service.sync_runtime_config(camera.id)
        record = store.mark_applied(proposal_id)
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    record_operation_audit(
        actor=str(payload.get("operator") or "api"),
        action="indicator.calibration.apply",
        resource_type="camera_indicator",
        resource_id=f"{camera_id}:{indicator_id}",
        detail={"proposal_id": proposal_id, "replay_evidence": record.get("replay_evidence") or {}},
    )
    return {"proposal": record, "indicator": next(item for item in camera.to_dict()["indicators"] if item["id"] == indicator_id), "runtime_sync": runtime_sync}


@app.post("/api/cameras/{camera_id}/indicators")
async def update_camera_indicators(camera_id: str, indicators: list = Body(...)):
    if not camera_service:
        raise HTTPException(status_code=404, detail="鎽勫儚澶翠笉瀛樺湪")
    camera = camera_service.get_camera(camera_id)
    if not camera:
        raise HTTPException(status_code=404, detail="鎽勫儚澶翠笉瀛樺湪")
    if not isinstance(indicators, list):
        raise HTTPException(status_code=400, detail="鏃犳晥鐨勫弬鏁?")

    updated_rois = [r for r in camera.rois if r.type != "indicator"]
    updated_indicators = []
    for item in indicators:
        if not isinstance(item, dict):
            continue
        updated_rois.append(CameraROI(
            id=item.get("id", ""),
            name=item.get("name", ""),
            type="indicator",
            x=int(item.get("x", 0)),
            y=int(item.get("y", 0)),
            width=int(item.get("width", 0)),
            height=int(item.get("height", 0)),
            enabled=bool(item.get("enabled", True)),
            config={
                key: value
                for key, value in item.items()
                if key not in {"id", "name", "type", "x", "y", "width", "height", "enabled"}
            },
        ))
        updated_indicators.append(CameraIndicator(
            id=item.get("id", ""),
            name=item.get("name", ""),
            x=int(item.get("x", 0)),
            y=int(item.get("y", 0)),
            width=int(item.get("width", 0)),
            height=int(item.get("height", 0)),
            enabled=bool(item.get("enabled", True)),
            hsv_lower=item.get("hsv_lower", [0, 0, 0]),
            hsv_upper=item.get("hsv_upper", [179, 255, 255]),
            brightness_min=float(item.get("brightness_min", 0.0)),
            brightness_on_threshold=item.get("brightness_on_threshold"),
            brightness_off_threshold=item.get("brightness_off_threshold"),
            hsv_calibrated=bool(item.get("hsv_calibrated", False)),
            calibration_version=str(item.get("calibration_version", "") or ""),
            calibrated_at=str(item.get("calibrated_at", "") or ""),
            calibrated_by=str(item.get("calibrated_by", "") or ""),
            calibration_proposal_id=str(item.get("calibration_proposal_id", "") or ""),
            calibration_replay_report_path=str(item.get("calibration_replay_report_path", "") or ""),
            active_region_shape=str(item.get("active_region_shape", "ellipse") or "ellipse"),
            active_region_ratio=float(item.get("active_region_ratio", 0.8) or 0.8),
            blink_window_frames=max(2, int(item.get("blink_window_frames", 15) or 15)),
            abnormal_confirmation_frames=max(1, int(item.get("abnormal_confirmation_frames", 3) or 3)),
            quality_min_brightness=max(0.0, float(item.get("quality_min_brightness", 10.0) or 0.0)),
            quality_max_bright_ratio=min(1.0, max(0.0, float(item.get("quality_max_bright_ratio", 0.6) or 0.0))),
            quality_blur_threshold=max(0.0, float(item.get("quality_blur_threshold", 20.0) or 0.0)),
            min_roi_width_px=max(0, int(item.get("min_roi_width_px", 0) or 0)),
            min_roi_height_px=max(0, int(item.get("min_roi_height_px", 0) or 0)),
            closeup_required=bool(item.get("closeup_required", False)),
            dedicated_closeup_camera_id=str(item.get("dedicated_closeup_camera_id") or "").strip(),
            blink_enabled=bool(item.get("blink_enabled", False)),
            blink_min_hz=float(item.get("blink_min_hz", 0.0)),
            blink_max_hz=float(item.get("blink_max_hz", 0.0)),
            threshold_min=item.get("threshold_min"),
            threshold_max=item.get("threshold_max"),
            on_meaning=item.get("on_meaning", ""),
            off_meaning=item.get("off_meaning", ""),
            blink_meaning=item.get("blink_meaning", ""),
            normal_state=item.get("normal_state", ""),
            alarm_severity=item.get("alarm_severity", ""),
            motion_suppression_threshold=CameraService._coerce_optional_float(item.get("motion_suppression_threshold")),
            occlusion_edge_density_threshold=CameraService._coerce_optional_float(item.get("occlusion_edge_density_threshold")),
            alarm_rules=_copy_dict_list(item.get("alarm_rules")),
        ))

    camera.rois = updated_rois
    camera.indicators = updated_indicators
    camera_service.update_camera(camera)
    return {
        "updated": len(indicators),
        "runtime_sync": camera_service.sync_runtime_config(camera.id),
    }


@app.post("/api/cameras/{camera_id}/meters")
async def update_camera_meters(camera_id: str, meters: list = Body(...)):
    if not camera_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    camera = camera_service.get_camera(camera_id)
    if not camera:
        raise HTTPException(status_code=404, detail="鎽勫儚澶翠笉瀛樺湪")
    if not isinstance(meters, list):
        raise HTTPException(status_code=400, detail="鏃犳晥鐨勫弬鏁?")

    updated_rois = [r for r in camera.rois if r.type != "meter"]
    updated_meters = []
    for item in meters:
        if not isinstance(item, dict):
            continue
        try:
            validate_meter_sample_mapping(item)
            validate_meter_perspective(item)
            validate_digital_meter_fields(item)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        updated_rois.append(CameraROI(
            id=item.get("id", ""),
            name=item.get("name", ""),
            type="meter",
            x=int(item.get("x", 0)),
            y=int(item.get("y", 0)),
            width=int(item.get("width", 0)),
            height=int(item.get("height", 0)),
            enabled=bool(item.get("enabled", True)),
        ))
        updated_meters.append(CameraMeter(
            id=item.get("id", ""),
            name=item.get("name", ""),
            x=int(item.get("x", 0)),
            y=int(item.get("y", 0)),
            width=int(item.get("width", 0)),
            height=int(item.get("height", 0)),
            meter_type=item.get("meter_type", "analog"),
            enabled=bool(item.get("enabled", True)),
            scale_min=float(item.get("scale_min", 0.0)),
            scale_max=float(item.get("scale_max", 100.0)),
            threshold_min=item.get("threshold_min"),
            threshold_max=item.get("threshold_max"),
            unit=item.get("unit", ""),
            center_x=item.get("center_x"),
            center_y=item.get("center_y"),
            dial_radius=item.get("dial_radius"),
            angle_min=item.get("angle_min"),
            angle_max=item.get("angle_max"),
            normal_min=item.get("normal_min"),
            normal_max=item.get("normal_max"),
            warning_min=item.get("warning_min"),
            warning_max=item.get("warning_max"),
            needle_hsv_lower=list(item.get("needle_hsv_lower") or []),
            needle_hsv_upper=list(item.get("needle_hsv_upper") or []),
            pointer_backend=str(item.get("pointer_backend", "legacy_farthest_point") or "legacy_farthest_point"),
            pointer_min_confidence=CameraService._coerce_optional_float(item.get("pointer_min_confidence")),
            panel_detection_profile=str(item.get("panel_detection_profile", "") or ""),
            scale_calibration_enabled=bool(item.get("scale_calibration_enabled", False)),
            scale_calibration_mode=str(item.get("scale_calibration_mode", "major") or "major"),
            scale_major_divisions=int(item.get("scale_major_divisions", 0) or 0),
            scale_minor_per_major=int(item.get("scale_minor_per_major", 0) or 0),
            scale_value_per_major=float(item.get("scale_value_per_major", 0.0) or 0.0),
            angle_calibration_points=[
                dict(point)
                for point in (item.get("angle_calibration_points") or item.get("calibration_points") or [])
                if isinstance(point, dict)
            ],
            angle_calibration_origin=CameraService._coerce_optional_float(item.get("angle_calibration_origin")),
            angle_calibration_outside_policy=str(item.get("angle_calibration_outside_policy") or "clamp"),
            display_precision=int(item.get("display_precision", 0)),
            digital_decimal_places=int(item.get("digital_decimal_places", 0)),
            digital_scale=float(item.get("digital_scale", 1.0)),
            digital_offset=float(item.get("digital_offset", 0.0)),
            digital_polarity=str(item.get("digital_polarity", "auto") or "auto"),
            digital_min_digits=int(item.get("digital_min_digits", 0) or 0),
            digital_max_digits=int(item.get("digital_max_digits", 0) or 0),
            digital_value_min=item.get("digital_value_min"),
            digital_value_max=item.get("digital_value_max"),
            digital_require_decimal_point=bool(item.get("digital_require_decimal_point", False)),
            digital_forbid_decimal_point=bool(item.get("digital_forbid_decimal_point", False)),
            digital_forbidden_patterns=[str(pattern) for pattern in (item.get("digital_forbidden_patterns") or [])],
            digital_display_crop_required=bool(item.get("digital_display_crop_required", True)),
            digital_display_crop_x=float(item.get("digital_display_crop_x", 0.0) or 0.0),
            digital_display_crop_y=float(item.get("digital_display_crop_y", 0.0) or 0.0),
            digital_display_crop_width=float(item.get("digital_display_crop_width", 1.0) or 1.0),
            digital_display_crop_height=float(item.get("digital_display_crop_height", 1.0) or 1.0),
            meter_max_delta=item.get("meter_max_delta"),
            meter_max_change_ratio=item.get("meter_max_change_ratio"),
            meter_mad_multiplier=CameraService._coerce_optional_float(item.get("meter_mad_multiplier")),
            meter_mad_min_delta=CameraService._coerce_optional_float(item.get("meter_mad_min_delta")),
            meter_stability_window=int(item.get("meter_stability_window", 5) or 5),
            meter_hold_last_good_frames=int(3 if item.get("meter_hold_last_good_frames") is None else item["meter_hold_last_good_frames"]),
            perspective_points=[dict(point) for point in (item.get("perspective_points") or []) if isinstance(point, dict)],
            min_roi_width_px=int(item.get("min_roi_width_px", 0) or 0),
            min_roi_height_px=int(item.get("min_roi_height_px", 0) or 0),
            closeup_required=bool(item.get("closeup_required", False)),
            dedicated_closeup_camera_id=str(item.get("dedicated_closeup_camera_id", "") or ""),
            ocr_enabled=bool(item.get("ocr_enabled", False)),
            ocr_backend=str(item.get("ocr_backend", "opencv_digit") or "opencv_digit"),
            ocr_min_confidence=float(item.get("ocr_min_confidence", 0.75)),
            ocr_digits_only=bool(item.get("ocr_digits_only", True)),
            ocr_command=item.get("ocr_command", ""),
            ocr_timeout_seconds=float(item.get("ocr_timeout_seconds", 8.0)),
            sub_displays=[dict(display) for display in (item.get("sub_displays") or []) if isinstance(display, dict)],
            digital_meter_template_id=str(item.get("digital_meter_template_id", "") or ""),
            field_text_only=bool(item.get("field_text_only", False)),
            alarm_rules=_copy_dict_list(item.get("alarm_rules")),
        ))

    camera.rois = updated_rois
    camera.meters = updated_meters
    camera_service.update_camera(camera)
    return {
        "updated": len(meters),
        "runtime_sync": camera_service.sync_runtime_config(camera.id),
    }


@app.post("/api/cameras/{camera_id}/switches")
async def update_camera_switches(camera_id: str, switches: list = Body(...)):
    if not camera_service:
        raise HTTPException(status_code=500, detail="链路未初始化")
    camera = camera_service.get_camera(camera_id)
    if not camera:
        raise HTTPException(status_code=404, detail="摄像头不存在")
    if not isinstance(switches, list):
        raise HTTPException(status_code=400, detail="无效的参数")

    updated_rois = [r for r in camera.rois if r.type != "switch"]
    updated_switches = []
    for item in switches:
        if not isinstance(item, dict):
            continue
        updated_rois.append(CameraROI(
            id=item.get("id", ""),
            name=item.get("name", ""),
            type="switch",
            x=int(item.get("x", 0)),
            y=int(item.get("y", 0)),
            width=int(item.get("width", 0)),
            height=int(item.get("height", 0)),
            enabled=bool(item.get("enabled", True)),
        ))
        updated_switches.append(CameraSwitch(
            id=item.get("id", ""),
            name=item.get("name", ""),
            x=int(item.get("x", 0)),
            y=int(item.get("y", 0)),
            width=int(item.get("width", 0)),
            height=int(item.get("height", 0)),
            enabled=bool(item.get("enabled", True)),
            switch_type=item.get("switch_type", "selector"),
            detect_mode=item.get("detect_mode", "angle"),
            center_x=item.get("center_x"),
            center_y=item.get("center_y"),
            angle_min=item.get("angle_min"),
            angle_max=item.get("angle_max"),
            states=[dict(state) for state in (item.get("states") or []) if isinstance(state, dict)],
            normal_state=item.get("normal_state", ""),
            alarm_severity=item.get("alarm_severity", ""),
            label_hint=item.get("label_hint", ""),
            min_confidence=item.get("min_confidence"),
            min_confidence_margin=item.get("min_confidence_margin"),
            state_hold_seconds=float(item.get("state_hold_seconds", 0.0) or 0.0),
            state_confirmation_window=max(1, int(item.get("state_confirmation_window", 5) or 5)),
            state_confirmation_required=max(1, int(item.get("state_confirmation_required", 3) or 3)),
            electrical_sensor_id=str(item.get("electrical_sensor_id", "") or ""),
            electrical_state_map=dict(item.get("electrical_state_map") or {}),
            electrical_preferred=bool(item.get("electrical_preferred", True)),
            motion_suppression_threshold=CameraService._coerce_optional_float(item.get("motion_suppression_threshold")),
            occlusion_edge_density_threshold=CameraService._coerce_optional_float(item.get("occlusion_edge_density_threshold")),
            alarm_rules=_copy_dict_list(item.get("alarm_rules")),
        ))

    camera.rois = updated_rois
    camera.switches = updated_switches
    camera_service.update_camera(camera)
    return {
        "updated": len(switches),
        "runtime_sync": camera_service.sync_runtime_config(camera.id),
    }


@app.post("/api/cameras/{camera_id}/water-leak-rois")
async def update_camera_water_leak_rois(camera_id: str, water_leak_rois: list = Body(...)):
    if not camera_service:
        raise HTTPException(status_code=500, detail="服务未初始化")
    camera = camera_service.get_camera(camera_id)
    if not camera:
        raise HTTPException(status_code=404, detail="摄像头不存在")
    if not isinstance(water_leak_rois, list):
        raise HTTPException(status_code=400, detail="无效的参数")

    updated_rois = [r for r in camera.rois if r.type != "water_leak"]
    existing_water_rois = {
        str(getattr(item, "id", "")).strip(): item
        for item in camera.rois
        if getattr(item, "type", "") == "water_leak"
    }
    for item in water_leak_rois:
        if not isinstance(item, dict):
            continue
        roi_id = str(item.get("id", "")).strip()
        x = int(item.get("x", 0))
        y = int(item.get("y", 0))
        width = int(item.get("width", 0))
        height = int(item.get("height", 0))
        existing_roi = existing_water_rois.get(roi_id)
        preserved_baseline = {}
        if existing_roi:
            same_geometry = (
                int(getattr(existing_roi, "x", 0)) == x
                and int(getattr(existing_roi, "y", 0)) == y
                and int(getattr(existing_roi, "width", 0)) == width
                and int(getattr(existing_roi, "height", 0)) == height
            )
            if same_geometry:
                preserved_baseline = {
                    key: value
                    for key, value in dict(getattr(existing_roi, "config", {}) or {}).items()
                    if str(key).startswith("baseline_") and value not in (None, "")
                }
        restored_baseline = {}
        if bool(item.get("restore_baseline_metadata", False)):
            baseline_path = str(item.get("baseline_image_path", "") or "").strip()
            if baseline_path and Path(baseline_path).is_file():
                restored_baseline = {
                    "baseline_image_path": baseline_path,
                    "baseline_captured_at": str(item.get("baseline_captured_at", "") or "").strip(),
                }
                baseline_audit = item.get("baseline_audit")
                if isinstance(baseline_audit, list):
                    restored_baseline["baseline_audit"] = baseline_audit[-10:]
        updated_rois.append(
            CameraROI(
                id=roi_id,
                name=item.get("name", ""),
                type="water_leak",
                x=x,
                y=y,
                width=width,
                height=height,
                enabled=bool(item.get("enabled", True)),
                config={
                    "diff_threshold": int(item.get("diff_threshold", DEFAULT_WATER_LEAK_DIFF_THRESHOLD)),
                    "change_ratio_threshold": float(
                        item.get("change_ratio_threshold", DEFAULT_WATER_LEAK_CHANGE_RATIO_THRESHOLD)
                    ),
                    "alarm_severity": item.get("alarm_severity", "warning"),
                    **preserved_baseline,
                    **restored_baseline,
                },
            )
        )

    camera.rois = updated_rois
    camera_service.update_camera(camera)
    return {
        "updated": len(water_leak_rois),
        "runtime_sync": camera_service.sync_runtime_config(camera.id),
    }


@app.post("/api/cameras/{camera_id}/water-leak-rois/{roi_id}/baseline")
async def capture_camera_water_leak_baseline(camera_id: str, roi_id: str):
    if not camera_service:
        raise HTTPException(status_code=500, detail="服务未初始化")
    try:
        return camera_service.capture_water_leak_baseline(camera_id, roi_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.delete("/api/cameras/{camera_id}/water-leak-rois/{roi_id}/baseline")
async def clear_camera_water_leak_baseline(camera_id: str, roi_id: str):
    if not camera_service:
        raise HTTPException(status_code=500, detail="服务未初始化")
    try:
        return camera_service.clear_water_leak_baseline(camera_id, roi_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


# ==================== Audio source API ====================

def _audio_source_payload(source):
    payload = source.to_dict()
    if audio_source_service:
        payload["monitoring"] = audio_source_service.get_monitoring_status(source.id)
        if not payload["monitoring"].get("score_available"):
            payload["current_score"] = None
    return payload


def _sensor_payload(sensor):
    payload = sensor.to_dict()
    if gateway_service and str(getattr(sensor, "gateway_id", "") or "").strip():
        mapping = gateway_service.find_modbus_sensor_mapping(payload["gateway_id"], sensor)
        if mapping:
            payload["modbus_mapping"] = {
                "register": mapping.get("register", ""),
                "quantity": mapping.get("quantity", 1),
                "data_type": mapping.get("data_type", "uint16"),
                "word_order": mapping.get("word_order", "big"),
                "byte_order": mapping.get("byte_order", "big"),
                "scale": mapping.get("scale", 1.0),
                "offset": mapping.get("offset", 0.0),
                "precision": mapping.get("precision"),
            }
    return payload


@app.get("/api/audio-sources")
async def get_audio_sources(room: str = None):
    if not audio_source_service:
        raise HTTPException(status_code=500, detail="service not initialized")
    return [_audio_source_payload(source) for source in audio_source_service.get_all_audio_sources(room=room)]


@app.post("/api/audio-sources/offline-samples/generate")
async def generate_audio_source_offline_samples(payload: dict = Body(default={})):
    try:
        output_dir = Path(str(payload.get("output_dir") or "samples/audio-offline"))
        seconds = max(1, int(payload.get("seconds", 3) or 3))
        samples = generate_audio_offline_samples(output_dir, seconds=seconds)
        return {
            "output_dir": str(output_dir),
            "samples": samples,
            "normal_files": [item["path"] for item in samples if item.get("label") == "normal"],
            "abnormal_file": next((item["path"] for item in samples if item.get("label") == "abnormal"), ""),
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/audio-sources/{source_id}")
async def get_audio_source(source_id: str):
    if not audio_source_service:
        raise HTTPException(status_code=500, detail="service not initialized")
    source = audio_source_service.get_audio_source(source_id)
    if not source:
        raise HTTPException(status_code=404, detail="Audio source not found")
    return _audio_source_payload(source)


@app.post("/api/audio-sources")
async def create_audio_source(source_data: dict):
    if not audio_source_service:
        raise HTTPException(status_code=500, detail="service not initialized")
    try:
        source = audio_source_service.create_audio_source(
            name=source_data.get("name", ""),
            source_kind=source_data.get("source_kind", "rtsp"),
            stream_url=source_data.get("stream_url", ""),
            room=source_data.get("room", ""),
            location=source_data.get("location", ""),
            linked_camera_id=source_data.get("linked_camera_id", ""),
            is_enabled=source_data.get("is_enabled", True),
            sample_rate=source_data.get("sample_rate", 16000),
            channel_count=source_data.get("channel_count", 1),
            maintenance_suppressed_until=source_data.get("maintenance_suppressed_until"),
            notes=source_data.get("notes", ""),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _audio_source_payload(source)


@app.put("/api/audio-sources/{source_id}")
async def update_audio_source(source_id: str, source_data: dict):
    if not audio_source_service:
        raise HTTPException(status_code=500, detail="service not initialized")
    try:
        source = audio_source_service.update_audio_source(source_id, source_data)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not source:
        raise HTTPException(status_code=404, detail="Audio source not found")
    return _audio_source_payload(source)


@app.delete("/api/audio-sources/{source_id}")
async def delete_audio_source(source_id: str):
    if not audio_source_service:
        raise HTTPException(status_code=500, detail="service not initialized")
    if not audio_source_service.delete_audio_source(source_id):
        raise HTTPException(status_code=404, detail="Audio source not found")
    return {"deleted": True, "id": source_id}


@app.post("/api/audio-sources/{source_id}/test-stream")
async def test_audio_source_stream(source_id: str, payload: dict = Body(default={})):
    if not audio_source_service:
        raise HTTPException(status_code=500, detail="service not initialized")
    try:
        return audio_source_service.test_stream(
            source_id,
            execute=bool(payload.get("execute", False)),
            timeout_seconds=int(payload.get("timeout_seconds", 8) or 8),
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/audio-sources/{source_id}/baseline-profile")
async def update_audio_source_baseline_profile(source_id: str, payload: dict):
    if not audio_source_service:
        raise HTTPException(status_code=500, detail="service not initialized")
    try:
        audio_source_service.update_baseline_profile(
            source_id,
            list(payload.get("features") or []),
            threshold_sigma=float(payload.get("threshold_sigma", 3.0) or 3.0),
            operating_condition=str(payload.get("operating_condition", "") or ""),
            confirmed_normal=bool(payload.get("confirmed_normal", False)),
            coverage_tags=list(payload.get("coverage_tags") or []),
            enforce_field_coverage=bool(payload.get("enforce_field_coverage", True)),
            required_operating_conditions=payload.get("required_operating_conditions"),
            capture_duration_seconds=int(payload.get("capture_duration_seconds", 0) or 0),
        )
        source = audio_source_service.get_audio_source(source_id)
        return _audio_source_payload(source) if source else {}
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/audio-sources/{source_id}/baseline-capture")
def capture_audio_source_baseline(source_id: str, payload: dict = Body(default={})):
    if not audio_source_service:
        raise HTTPException(status_code=500, detail="service not initialized")
    try:
        audio_source_service.capture_baseline_profile(
            source_id,
            duration_seconds=int(payload.get("duration_seconds", 1800) or 1800),
            window_seconds=float(payload.get("window_seconds", 1.0) or 1.0),
            threshold_sigma=float(payload.get("threshold_sigma", 3.0) or 3.0),
            min_samples=int(payload.get("min_samples", 1500) or 1500),
            timeout_seconds=int(payload.get("timeout_seconds", 1820) or 1820),
            confirmed_normal=bool(payload.get("confirmed_normal", False)),
            operating_condition=str(payload.get("operating_condition", "") or ""),
            coverage_tags=list(payload.get("coverage_tags") or []),
            enforce_field_coverage=bool(payload.get("enforce_field_coverage", True)),
            required_operating_conditions=payload.get("required_operating_conditions"),
        )
        source = audio_source_service.get_audio_source(source_id)
        return _audio_source_payload(source) if source else {}
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.get("/api/audio-sources/{source_id}/normal-recordings")
async def list_audio_normal_recordings(source_id: str):
    if not audio_source_service:
        raise HTTPException(status_code=500, detail="service not initialized")
    try:
        return audio_source_service.list_normal_recordings(source_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/audio-sources/{source_id}/normal-recordings/{recording_id}/audio")
async def get_audio_normal_recording(source_id: str, recording_id: str):
    if not audio_source_service:
        raise HTTPException(status_code=500, detail="service not initialized")
    try:
        path = audio_source_service.get_normal_recording_path(source_id, recording_id)
        return FileResponse(path, media_type="audio/wav", filename=path.name)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post("/api/audio-sources/{source_id}/autoencoder/train")
async def train_audio_source_autoencoder(source_id: str, payload: dict = Body(default={})):
    if not audio_source_service:
        raise HTTPException(status_code=500, detail="service not initialized")
    try:
        audio_source_service.train_autoencoder_model(
            source_id,
            duration_seconds=int(payload.get("duration_seconds", 60) or 60),
            timeout_seconds=int(payload.get("timeout_seconds", 80) or 80),
            threshold_sigma=float(payload.get("threshold_sigma", 3.0) or 3.0),
            latent_dim=int(payload.get("latent_dim", 8) or 8),
        )
        source = audio_source_service.get_audio_source(source_id)
        return _audio_source_payload(source) if source else {}
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post("/api/audio-sources/{source_id}/autoencoder/train-files")
async def train_audio_source_autoencoder_from_files(source_id: str, payload: dict = Body(default={})):
    if not audio_source_service:
        raise HTTPException(status_code=500, detail="service not initialized")
    try:
        audio_source_service.train_autoencoder_model_from_files(
            source_id,
            list(payload.get("files") or []),
            threshold_sigma=float(payload.get("threshold_sigma", 3.0) or 3.0),
            latent_dim=int(payload.get("latent_dim", 8) or 8),
        )
        source = audio_source_service.get_audio_source(source_id)
        return _audio_source_payload(source) if source else {}
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post("/api/audio-sources/{source_id}/autoencoder/score-file")
async def score_audio_source_autoencoder_file(source_id: str, payload: dict = Body(default={})):
    if not audio_source_service:
        raise HTTPException(status_code=500, detail="service not initialized")
    try:
        return audio_source_service.score_autoencoder_file(
            source_id,
            str(payload.get("file_path") or ""),
            allow_alarm=bool(payload.get("allow_alarm", False)),
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post("/api/audio-sources/{source_id}/monitoring/start")
async def start_audio_source_monitoring(source_id: str, payload: dict = Body(default={})):
    if not audio_source_service:
        raise HTTPException(status_code=500, detail="service not initialized")
    try:
        return audio_source_service.start_monitoring(
            source_id,
            interval_seconds=int(payload.get("interval_seconds", 5) or 5),
            sample_seconds=int(payload.get("sample_seconds", 1) or 1),
            operating_condition=str(payload.get("operating_condition", "") or ""),
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post("/api/audio-sources/{source_id}/monitoring/stop")
async def stop_audio_source_monitoring(source_id: str):
    if not audio_source_service:
        raise HTTPException(status_code=500, detail="service not initialized")
    try:
        return audio_source_service.stop_monitoring(source_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/audio-sources/{source_id}/score")
async def report_audio_source_score(source_id: str, payload: dict):
    if not audio_source_service:
        raise HTTPException(status_code=500, detail="service not initialized")
    try:
        return audio_source_service.record_score(
            source_id,
            score=payload.get("score"),
            features=payload.get("features") if isinstance(payload.get("features"), dict) else None,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# ==================== 浼犳劅鍣ˋPI ====================

@app.get("/api/sensors")
async def get_sensors(room: str = None, gateway_id: str = None):
    if not sensor_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    sensors = sensor_service.get_all_sensors(room=room, gateway_id=gateway_id)
    return [_sensor_payload(sensor) for sensor in sensors]


@app.get("/api/gateways")
async def get_gateways():
    if not gateway_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    return [gateway.to_dict() for gateway in gateway_service.get_all_gateways()]


@app.get("/api/gateways/{gateway_id}")
async def get_gateway(gateway_id: str):
    if not gateway_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    gateway = gateway_service.get_gateway(gateway_id)
    if not gateway:
        raise HTTPException(status_code=404, detail="Gateway not found")
    return {
        **gateway.to_dict(),
        "poll_event_summary": gateway_service.get_poll_event_summary(gateway_id),
    }


@app.get("/api/gateway-protocols")
async def get_gateway_protocols():
    return {"items": gateway_adapter_registry.list_descriptors()}


@app.post("/api/system/gateway-protocols/reload")
async def reload_gateway_protocols():
    items = gateway_adapter_registry.reload()
    return {
        "reloaded": True,
        "items": items,
        "summary": {
            "count": len(items),
            "loaded_keys": [str(item.get("key") or "") for item in items],
        },
    }


def _get_gateway_protocol_plugin_dir() -> str:
    return str(os.environ.get("MONITOR_GATEWAY_PROTOCOL_PLUGIN_DIR", "") or "").strip()


def _collect_gateway_protocol_plugin_validation() -> dict:
    plugin_dir = _get_gateway_protocol_plugin_dir()
    if not plugin_dir:
        return {
            "configured": False,
            "ok": False,
            "plugin_dir": "",
            "manifest_count": 0,
            "runtime_loading_enabled": False,
            "descriptors": [],
            "manifests": [],
            "errors": [{"manifest": "", "error": "MONITOR_GATEWAY_PROTOCOL_PLUGIN_DIR is not configured."}],
            "checked_at": datetime.now().isoformat(),
        }
    try:
        result = validate_gateway_protocol_plugin_package(plugin_dir)
    except Exception as exc:
        result = {
            "ok": False,
            "plugin_dir": plugin_dir,
            "manifest_count": 0,
            "runtime_loading_enabled": str(os.environ.get("MONITOR_GATEWAY_PROTOCOL_PLUGIN_ALLOW_CODE", "")).strip().lower()
            in {"1", "true", "yes", "on"},
            "descriptors": [],
            "manifests": [],
            "errors": [{"manifest": "", "error": str(exc)}],
        }
    result["configured"] = True
    result["checked_at"] = datetime.now().isoformat()
    return result


@app.get("/api/system/gateway-protocols/validation")
async def validate_gateway_protocols():
    return _collect_gateway_protocol_plugin_validation()


@app.get("/api/system/gateway-protocols/validation/download")
async def download_gateway_protocol_validation():
    result = _collect_gateway_protocol_plugin_validation()
    filename = f"gateway-protocol-validation-{datetime.now().strftime('%Y%m%d-%H%M%S')}.json"
    return Response(
        content=json.dumps(result, ensure_ascii=False, indent=2),
        media_type="application/json; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.post("/api/gateways")
async def create_gateway(gateway_data: dict):
    if not gateway_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    gateway = gateway_service.create_gateway(
        name=gateway_data.get("name", ""),
        device_type=gateway_data.get("device_type", "lora"),
        protocol_type=gateway_data.get("protocol_type", "http-json"),
        protocol_config=dict(gateway_data.get("protocol_config") or {}),
        ip=gateway_data.get("ip", ""),
        mac=gateway_data.get("mac", ""),
        room=gateway_data.get("room", ""),
    )
    return gateway.to_dict()


@app.put("/api/gateways/{gateway_id}")
async def update_gateway(gateway_id: str, gateway_data: dict):
    if not gateway_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    gateway = gateway_service.get_gateway(gateway_id)
    if not gateway:
        raise HTTPException(status_code=404, detail="Gateway not found")
    for key, value in gateway_data.items():
        if hasattr(gateway, key):
            setattr(gateway, key, value)
    gateway_service.update_gateway(gateway)
    return gateway.to_dict()


@app.delete("/api/gateways/{gateway_id}")
async def delete_gateway(gateway_id: str):
    if not gateway_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    success = gateway_service.delete_gateway(gateway_id)
    if not success:
        raise HTTPException(status_code=404, detail="Gateway not found")
    return {"message": "删除成功"}


@app.post("/api/gateways/{gateway_id}/heartbeat")
async def heartbeat_gateway(gateway_id: str, data: dict):
    if not gateway_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    gateway = gateway_service.heartbeat(gateway_id)
    if not gateway:
        raise HTTPException(status_code=404, detail="Gateway not found")
    return gateway.to_dict()


@app.post("/api/gateways/{gateway_id}/test-connection")
async def test_gateway_connection(gateway_id: str):
    if not gateway_service:
        raise HTTPException(status_code=500, detail="链服务未初始化")
    try:
        result = gateway_service.test_connection(gateway_id)
    except KeyError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if not result:
        raise HTTPException(status_code=404, detail="Gateway not found")
    return result


@app.post("/api/gateways/{gateway_id}/ingest")
async def ingest_gateway_payload(gateway_id: str, payload: dict):
    if not gateway_service or not sensor_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    try:
        result = gateway_service.ingest(gateway_id, payload, sensor_service=sensor_service)
    except KeyError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if not result:
        raise HTTPException(status_code=404, detail="Gateway not found")
    return result


@app.post("/api/gateways/{gateway_id}/poll")
async def poll_gateway(gateway_id: str):
    if not gateway_service:
        raise HTTPException(status_code=500, detail="链服务未初始化")
    try:
        result = gateway_service.poll_gateway(gateway_id)
    except (GatewayPollingUnsupportedError, KeyError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if not result:
        raise HTTPException(status_code=404, detail="Gateway not found")
    return result


@app.get("/api/gateways/{gateway_id}/poll-events")
async def get_gateway_poll_events(
    gateway_id: str,
    page: int = 1,
    page_size: int = 20,
    event_type: str = "",
    status: str = "",
    time_from: str = "",
    time_to: str = "",
):
    if not gateway_service:
        raise HTTPException(status_code=500, detail="链服务未初始化")
    gateway = gateway_service.get_gateway(gateway_id)
    if not gateway:
        raise HTTPException(status_code=404, detail="Gateway not found")
    return gateway_service.get_poll_events(
        gateway_id,
        page=page,
        page_size=page_size,
        event_type=event_type or None,
        status=status or None,
        time_from=time_from or None,
        time_to=time_to or None,
    )


@app.get("/api/sensors/{sensor_id}")
async def get_sensor(sensor_id: str):
    if not sensor_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    sensor = sensor_service.get_sensor(sensor_id)
    if not sensor:
        raise HTTPException(status_code=404, detail="浼犳劅鍣ㄤ笉瀛樺湪")
    return _sensor_payload(sensor)


@app.post("/api/sensors")
async def create_sensor(sensor_data: dict):
    if not sensor_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    if not gateway_service:
        raise HTTPException(status_code=500, detail="Gateway service not initialized")
    
    gateway_ref = str(sensor_data.get("gateway_id", "") or "").strip()
    resolved_gateway = gateway_service.resolve_gateway_reference(gateway_ref) if gateway_ref else None
    if gateway_ref and resolved_gateway is None:
        raise HTTPException(status_code=400, detail="Gateway not found")

    try:
        calibrated_at = (
            datetime.fromisoformat(str(sensor_data["calibrated_at"]))
            if sensor_data.get("calibrated_at")
            else None
        )
        calibration_interval_days = max(1, int(sensor_data.get("calibration_interval_days", 365) or 365))
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="Invalid sensor calibration schedule") from exc

    sensor = sensor_service.create_sensor(
        name=sensor_data.get("name", ""),
        sensor_type=SensorType(sensor_data.get("sensor_type", "other")),
        device_serial=sensor_data.get("device_serial", ""),
        room=sensor_data.get("room", ""),
        location=sensor_data.get("location", ""),
        unit=sensor_data.get("unit", ""),
        warning_low=sensor_data.get("warning_low"),
        warning_high=sensor_data.get("warning_high"),
        critical_low=sensor_data.get("critical_low"),
        critical_high=sensor_data.get("critical_high"),
        confirmation_samples_override=sensor_data.get("confirmation_samples_override"),
        recovery_samples_override=sensor_data.get("recovery_samples_override"),
        hysteresis_override=sensor_data.get("hysteresis_override"),
        max_change_per_minute_override=sensor_data.get("max_change_per_minute_override"),
        physical_min_value=sensor_data.get("physical_min_value"),
        physical_max_value=sensor_data.get("physical_max_value"),
        calibration_scale=sensor_data.get("calibration_scale", 1.0),
        calibration_offset=sensor_data.get("calibration_offset", 0.0),
        calibration_version=sensor_data.get("calibration_version", ""),
        calibrated_at=calibrated_at,
        calibration_interval_days=calibration_interval_days,
        register_mapping_quality=sensor_data.get("register_mapping_quality", "not_applicable"),
        gateway_id=resolved_gateway.id if resolved_gateway else ""
    )
    modbus_mapping = dict(sensor_data.get("modbus_mapping") or {})
    if modbus_mapping and sensor.gateway_id:
        try:
            gateway_service.sync_modbus_sensor_mapping(sensor.gateway_id, sensor, modbus_mapping)
        except ValueError as exc:
            sensor_service.delete_sensor(sensor.id)
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _sensor_payload(sensor)


@app.post("/api/sensors/bulk/upsert")
async def bulk_upsert_sensors(payload: dict):
    if not sensor_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    return sensor_service.bulk_upsert(list(payload.get("items") or []))


@app.put("/api/sensors/{sensor_id}")
async def update_sensor(sensor_id: str, sensor_data: dict):
    if not sensor_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    if not gateway_service:
        raise HTTPException(status_code=500, detail="Gateway service not initialized")
    
    sensor = sensor_service.get_sensor(sensor_id)
    if not sensor:
        raise HTTPException(status_code=404, detail="浼犳劅鍣ㄤ笉瀛樺湪")

    gateway_ref = str(sensor_data.get("gateway_id", getattr(sensor, "gateway_id", "")) or "").strip()
    resolved_gateway = gateway_service.resolve_gateway_reference(gateway_ref) if gateway_ref else None
    if gateway_ref and resolved_gateway is None:
        raise HTTPException(status_code=400, detail="Gateway not found")

    previous_gateway_id = str(getattr(sensor, "gateway_id", "") or "").strip()
    previous_mapping = (
        gateway_service.find_modbus_sensor_mapping(previous_gateway_id, sensor)
        if previous_gateway_id
        else None
    )
    previous_calibration = {
        key: getattr(sensor, key)
        for key in (
            "physical_min_value", "physical_max_value", "calibration_scale",
            "calibration_offset", "calibration_version", "calibrated_at",
            "calibration_interval_days", "register_mapping_quality",
        )
    }
    for key, value in sensor_data.items():
        if key == "sensor_type":
            setattr(sensor, key, SensorType(value))
            continue
        if key == "gateway_id":
            setattr(sensor, key, resolved_gateway.id if resolved_gateway else "")
            continue
        if key == "calibrated_at":
            try:
                setattr(sensor, key, datetime.fromisoformat(str(value)) if value else None)
            except (TypeError, ValueError) as exc:
                raise HTTPException(status_code=400, detail="Invalid sensor calibrated_at") from exc
            continue
        if key == "calibration_interval_days":
            try:
                setattr(sensor, key, max(1, int(value or 365)))
            except (TypeError, ValueError) as exc:
                raise HTTPException(status_code=400, detail="Invalid sensor calibration_interval_days") from exc
            continue
        if hasattr(sensor, key):
            setattr(sensor, key, value)

    modbus_mapping = dict(sensor_data.get("modbus_mapping") or {})
    if previous_gateway_id and previous_gateway_id != str(getattr(sensor, "gateway_id", "") or "").strip():
        gateway_service.remove_modbus_sensor_mapping(previous_gateway_id, sensor)

    if modbus_mapping and sensor.gateway_id:
        try:
            gateway_service.sync_modbus_sensor_mapping(sensor.gateway_id, sensor, modbus_mapping)
        except ValueError as exc:
            sensor.gateway_id = previous_gateway_id
            if previous_mapping and previous_gateway_id:
                gateway_service.sync_modbus_sensor_mapping(previous_gateway_id, sensor, previous_mapping)
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    sensor_service.update_sensor(sensor)
    updated_calibration = {
        key: getattr(sensor, key)
        for key in previous_calibration
    }
    if previous_calibration != updated_calibration:
        record_operation_audit(
            action="sensor.calibration.update",
            resource_type="sensor",
            resource_id=sensor.id,
            detail={"before": previous_calibration, "after": updated_calibration},
        )
    return _sensor_payload(sensor)


@app.delete("/api/sensors/{sensor_id}")
async def delete_sensor(sensor_id: str):
    if not sensor_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")

    sensor = sensor_service.get_sensor(sensor_id)
    if sensor and gateway_service and str(getattr(sensor, "gateway_id", "") or "").strip():
        gateway_service.remove_modbus_sensor_mapping(sensor.gateway_id, sensor)

    success = sensor_service.delete_sensor(sensor_id)
    if not success:
        raise HTTPException(status_code=404, detail="浼犳劅鍣ㄤ笉瀛樺湪")
    return {"message": "鍒犻櫎鎴愬姛"}


@app.post("/api/sensors/{sensor_id}/report")
async def report_sensor_value(sensor_id: str, data: dict):
    if not sensor_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")

    if not sensor_service.get_sensor(sensor_id):
        raise HTTPException(status_code=404, detail="浼犳劅鍣ㄤ笉瀛樺湪")
    
    value = data.get("value")
    if value is None:
        raise HTTPException(status_code=400, detail="缂哄皯value鍙傛暟")

    reported_at = data.get("timestamp") or data.get("reported_at")
    try:
        timestamp = datetime.fromisoformat(str(reported_at)) if reported_at else None
        result = sensor_service.report_value(
            sensor_id,
            float(value),
            timestamp=timestamp,
            quality=str(data.get("quality") or "good"),
            raw_value=data.get("raw_value"),
            quality_reason=str(data.get("quality_reason") or ""),
            converted_value=data.get("converted_value"),
            calibrated_value=data.get("calibrated_value"),
            calibration_version=str(data.get("calibration_version") or ""),
            source_quality=str(data.get("source_quality") or ""),
        )
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"alarm": result}


@app.get("/api/sensors/{sensor_id}/history")
async def get_sensor_history(sensor_id: str, hours: int = 24, limit: int = 1000):
    if not sensor_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    
    history = sensor_service.get_history(sensor_id, hours=hours, limit=limit)
    return [data.to_dict() for data in history]


@app.get("/api/sensors/{sensor_id}/stats")
async def get_sensor_stats(sensor_id: str, hours: int = 24):
    if not sensor_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    
    stats = sensor_service.get_sensor_stats(sensor_id, hours=hours)
    return stats


@app.post("/api/sensors/bulk/thresholds")
async def bulk_update_sensor_thresholds(payload: dict):
    if not sensor_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    return sensor_service.bulk_update_thresholds(
        list(payload.get("sensor_ids") or []),
        dict(payload.get("patch") or {}),
    )


# ==================== 鎶ヨAPI ====================

@app.get("/api/alarms")
async def get_alarms(
    status: str = None,
    room: str = None,
    source_type: str = None,
    limit: int = 100,
    offset: int = 0
):
    if not alarm_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    
    from backend.models.alarm import AlarmStatus
    alarm_status = AlarmStatus(status) if status else None
    
    alarms = alarm_service.get_alarms(
        status=alarm_status,
        limit=limit,
        offset=offset,
        room=room,
        source_type=source_type,
    )
    total = alarm_service.get_alarm_count(
        status=alarm_status,
        room=room,
        source_type=source_type,
    )
    items = alarm_service.get_alarms_with_workflow(
        status=alarm_status,
        limit=limit,
        offset=offset,
        room=room,
        source_type=source_type,
    )
    return {
        "items": [_attach_alarm_media_urls(dict(item)) for item in items],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@app.get("/api/alarms/active")
async def get_active_alarms():
    if not alarm_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    
    alarms = alarm_service.get_active_alarms()
    return [_attach_alarm_media_urls(alarm.to_dict()) for alarm in alarms]


@app.get("/api/alarms/pending")
async def get_pending_alarms():
    if not alarm_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    
    alarms = alarm_service.get_pending_alarms()
    return [_attach_alarm_media_urls(alarm.to_dict()) for alarm in alarms]


@app.get("/api/alarms/sla/summary")
async def get_alarm_sla_summary(due_soon_minutes: int = 15, sample_limit: int = 5):
    if not alarm_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")

    summary = alarm_service.get_sla_summary(
        due_soon_minutes=due_soon_minutes,
        sample_limit=sample_limit,
    )
    summary["overdue_items"] = [_attach_alarm_media_urls(dict(item)) for item in summary.get("overdue_items", [])]
    summary["due_soon_items"] = [_attach_alarm_media_urls(dict(item)) for item in summary.get("due_soon_items", [])]
    summary["unassigned_items"] = [_attach_alarm_media_urls(dict(item)) for item in summary.get("unassigned_items", [])]
    summary["priority_items"] = [_attach_alarm_media_urls(dict(item)) for item in summary.get("priority_items", [])]
    return summary


@app.get("/api/alarms/note-templates")
async def get_alarm_note_templates():
    runtime_config = get_runtime_config()
    return {"items": list(runtime_config.alarm_note_templates)}


@app.put("/api/alarms/note-templates")
async def update_alarm_note_templates(payload: dict):
    global config
    runtime_config = get_runtime_config()
    runtime_config.alarm_note_templates = [dict(item) for item in (payload.get("items") or [])]
    runtime_config.save(get_config_path())
    config = runtime_config
    if operations_service:
        operations_service.system_config = runtime_config
    return {"items": runtime_config.alarm_note_templates}


@app.get("/api/alarms/review-queue")
async def get_alarm_review_queue(days: int = 30, limit: int = 100):
    if not alarm_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    queue = alarm_service.get_review_queue(days=days, limit=limit)
    queue["items"] = [_attach_alarm_media_urls(dict(item)) for item in queue.get("items", [])]
    return queue


@app.get("/api/alarms/{alarm_id}")
async def get_alarm(alarm_id: str):
    if not alarm_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    
    alarm = alarm_service.get_alarm(alarm_id)
    if not alarm:
        raise HTTPException(status_code=404, detail="Alarm not found")
    return _attach_alarm_media_urls(alarm.to_dict())


@app.get("/api/alarms/{alarm_id}/detail")
async def get_alarm_detail(alarm_id: str):
    if not alarm_service or not db_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")

    alarm = alarm_service.get_alarm(alarm_id)
    if not alarm:
        raise HTTPException(status_code=404, detail="Alarm not found")

    alarm_payload = alarm.to_dict()
    workflow = alarm.data.get("workflow") if isinstance(alarm.data, dict) else {}
    if isinstance(workflow, dict):
        alarm_payload["workflow"] = dict(workflow)
    alarm_payload = _attach_alarm_media_urls(alarm_payload)

    work_order = db_service.get_work_order_by_alarm(alarm_id)
    notifications = db_service.list_notification_events(alarm_id=alarm_id)
    return {
        "alarm": alarm_payload,
        "work_order": work_order.to_dict() if work_order else None,
        "notifications": [item.to_dict() for item in notifications],
    }


@app.get("/api/alarms/{alarm_id}/image")
async def get_alarm_image(alarm_id: str):
    if not alarm_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")

    alarm = alarm_service.get_alarm(alarm_id)
    if not alarm:
        raise HTTPException(status_code=404, detail="Alarm not found")

    snapshot_path = ""
    if isinstance(alarm.data, dict):
        snapshot_path = str(alarm.data.get("snapshot_path", "")).strip()
    if not snapshot_path:
        raise HTTPException(status_code=404, detail="Alarm snapshot not found")

    image_path = Path(snapshot_path)
    if not image_path.exists():
        raise HTTPException(status_code=404, detail="Alarm snapshot not found")

    return FileResponse(image_path, media_type="image/jpeg", filename=image_path.name)


@app.get("/api/alarms/{alarm_id}/audio")
async def get_alarm_audio(alarm_id: str):
    if not alarm_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")

    alarm = alarm_service.get_alarm(alarm_id)
    if not alarm:
        raise HTTPException(status_code=404, detail="Alarm not found")

    audio_path = ""
    if isinstance(alarm.data, dict):
        audio_path = str(alarm.data.get("audio_clip_path", "")).strip()
    if not audio_path:
        raise HTTPException(status_code=404, detail="Alarm audio clip not found")

    clip_path = Path(audio_path)
    if not clip_path.exists() or not clip_path.is_file():
        raise HTTPException(status_code=404, detail="Alarm audio clip not found")

    return FileResponse(clip_path, media_type="audio/wav", filename=clip_path.name)


@app.post("/api/alarms/{alarm_id}/handle")
async def handle_alarm(alarm_id: str, data: dict):
    if not alarm_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    
    handler = data.get("handler", "")
    success = alarm_service.start_handle(alarm_id, handler)
    if not success:
        raise HTTPException(status_code=404, detail="Alarm not found")
    return {"message": "澶勭悊鎴愬姛"}


@app.post("/api/alarms/{alarm_id}/assign")
async def assign_alarm_endpoint(alarm_id: str, data: dict):
    if not alarm_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    success = alarm_service.assign_alarm(
        alarm_id,
        assignee=data.get("assignee", ""),
        assigned_by=data.get("assigned_by", ""),
        due_minutes=int(data.get("due_minutes", getattr(config, "alarm_ack_timeout_minutes", 30))),
    )
    if not success:
        raise HTTPException(status_code=404, detail="Alarm not found")
    return {"message": "Alarm assigned"}


@app.post("/api/alarms/{alarm_id}/escalate")
async def escalate_alarm_endpoint(alarm_id: str, data: dict):
    if not alarm_service or not alarm_delivery_service or not db_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")

    alarm = alarm_service.get_alarm(alarm_id)
    if not alarm:
        raise HTTPException(status_code=404, detail="Alarm not found")

    rule, contacts = alarm_delivery_service.resolve_dispatch(alarm)
    if not contacts:
        raise HTTPException(status_code=400, detail="No escalation contact configured")

    current_work_order = db_service.get_work_order_by_alarm(alarm_id)
    current_assignee = str(
        (current_work_order.assignee_id if current_work_order else "") or getattr(alarm, "handler", "") or ""
    ).strip()
    contact = next((item for item in contacts if str(item.get("id", "")).strip() != current_assignee), contacts[0])
    assignee_id = str(contact.get("id", "")).strip()
    assignee_name = str(contact.get("name", "")).strip()
    if not assignee_id:
        raise HTTPException(status_code=400, detail="Escalation contact is missing an id")

    due_minutes = int((rule or {}).get("due_minutes") or getattr(config, "alarm_ack_timeout_minutes", 30) or 30)
    assigned_by = str(data.get("assigned_by") or "system").strip() or "system"
    if not alarm_service.assign_alarm(alarm_id, assignee=assignee_id, assigned_by=assigned_by, due_minutes=due_minutes):
        raise HTTPException(status_code=404, detail="Alarm not found")

    if alarm_delivery_service.work_order_service:
        alarm_delivery_service.work_order_service.reassign_for_alarm(
            alarm,
            assignee_id=assignee_id,
            assignee_name=assignee_name,
            assigned_by=assigned_by,
            due_minutes=due_minutes,
        )

    return {
        "message": "Alarm escalated",
        "assignee_id": assignee_id,
        "assignee_name": assignee_name,
        "due_minutes": due_minutes,
        "rule_id": str((rule or {}).get("id", "")),
    }


@app.post("/api/alarms/{alarm_id}/note-template")
async def apply_alarm_note_template_endpoint(alarm_id: str, data: dict):
    if not alarm_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    success = alarm_service.apply_note_template(
        alarm_id,
        template_key=data.get("template_key", ""),
        note=data.get("note", ""),
    )
    if not success:
        raise HTTPException(status_code=404, detail="Alarm not found")
    return {"message": "Alarm note template applied"}


@app.post("/api/alarms/{alarm_id}/evidence")
async def add_alarm_evidence(alarm_id: str, data: dict):
    if not alarm_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    evidence = alarm_service.add_evidence(
        alarm_id,
        evidence_type=data.get("type", ""),
        label=data.get("label", ""),
        uri=data.get("uri", ""),
        note=data.get("note", ""),
        captured_by=data.get("captured_by", ""),
        metadata=data.get("metadata", {}),
    )
    if evidence is None:
        raise HTTPException(status_code=404, detail="Alarm not found")
    return {"message": "Alarm evidence recorded", "evidence": evidence}


@app.post("/api/alarms/{alarm_id}/notifications/{event_id}/retry")
async def retry_alarm_notification(alarm_id: str, event_id: str):
    if not alarm_service or not db_service or not alarm_delivery_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")

    alarm = alarm_service.get_alarm(alarm_id)
    if not alarm:
        raise HTTPException(status_code=404, detail="Alarm not found")
    event = db_service.get_notification_event(event_id)
    if not event or event.alarm_id != alarm_id:
        raise HTTPException(status_code=404, detail="Notification event not found")

    retried = alarm_delivery_service.retry_notification_event(event_id)
    if not retried:
        raise HTTPException(status_code=404, detail="Notification event not found")
    return {
        "message": "Notification retry completed",
        "notification": retried.to_dict(),
    }


@app.post("/api/alarms/{alarm_id}/review")
async def review_alarm(alarm_id: str, data: dict):
    if not alarm_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")

    try:
        success = alarm_service.review_alarm(
            alarm_id,
            reviewer=data.get("reviewer", ""),
            reason=data.get("reason", ""),
            note=data.get("note", ""),
            classification=data.get("classification", "false_positive"),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not success:
        raise HTTPException(status_code=404, detail="Alarm not found")
    annotation_candidate = None
    if annotation_service:
        alarm = alarm_service.get_alarm(alarm_id)
        alarm_data = dict(getattr(alarm, "data", {}) or {}) if alarm else {}
        snapshot_path = str(alarm_data.get("snapshot_path") or "").strip()
        camera_id = ""
        if alarm and str(getattr(alarm, "source_type", "")).strip().lower() == "camera":
            camera_id = str(getattr(alarm, "source_id", "") or "").strip()
        camera_id = camera_id or str(alarm_data.get("linked_camera_id") or alarm_data.get("camera_id") or "").strip()
        if snapshot_path and camera_id:
            try:
                item, created = annotation_service.enqueue_alarm_review_snapshot(
                    alarm_id=alarm_id,
                    camera_id=camera_id,
                    snapshot_path=snapshot_path,
                )
            except OSError:
                item, created = None, False
            if item:
                annotation_candidate = {
                    "item_id": item.id,
                    "project_id": item.project_id,
                    "created": created,
                    "status": item.status,
                }
    return {
        "message": "Alarm reviewed",
        "classification": data.get("classification", "false_positive"),
        "annotation_candidate": annotation_candidate,
    }


@app.post("/api/alarms/{alarm_id}/resolve")
async def resolve_alarm(alarm_id: str, data: dict):
    if not alarm_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    
    handler = data.get("handler", "")
    note = data.get("note", "")
    success = alarm_service.resolve_alarm(alarm_id, handler, note)
    if not success:
        raise HTTPException(status_code=404, detail="Alarm not found")
    return {"message": "瑙ｅ喅鎴愬姛"}


@app.post("/api/alarms/{alarm_id}/close")
async def close_alarm(alarm_id: str):
    if not alarm_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    
    success = alarm_service.close_alarm(alarm_id)
    if not success:
        raise HTTPException(status_code=404, detail="Alarm not found")
    return {"message": "鍏抽棴鎴愬姛"}


@app.post("/api/alarms/{alarm_id}/ignore")
async def ignore_alarm(alarm_id: str):
    if not alarm_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    
    success = alarm_service.ignore_alarm(alarm_id)
    if not success:
        raise HTTPException(status_code=404, detail="Alarm not found")
    return {"message": "蹇界暐鎴愬姛"}


@app.get("/api/alarms/stats/summary")
async def get_alarm_stats(days: int = 30):
    if not alarm_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    
    stats = alarm_service.get_stats(days=days)
    return stats


def _audit_event_filter_kwargs(
    actor: str = "",
    action: str = "",
    outcome: str = "",
    resource_type: str = "",
    resource_id: str = "",
    date_from: str = "",
    date_to: str = "",
) -> dict:
    return {
        "actor": actor.strip(),
        "action": action.strip(),
        "outcome": outcome.strip(),
        "resource_type": resource_type.strip(),
        "resource_id": resource_id.strip(),
        "date_from": date_from.strip(),
        "date_to": date_to.strip(),
    }


@app.get("/api/system/audit-events")
async def list_audit_events(
    actor: str = "",
    action: str = "",
    outcome: str = "",
    resource_type: str = "",
    resource_id: str = "",
    date_from: str = "",
    date_to: str = "",
    limit: int = 100,
    offset: int = 0,
):
    if not db_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")

    filters = _audit_event_filter_kwargs(
        actor=actor,
        action=action,
        outcome=outcome,
        resource_type=resource_type,
        resource_id=resource_id,
        date_from=date_from,
        date_to=date_to,
    )
    events = db_service.list_audit_events(
        **filters,
        limit=limit,
        offset=offset,
    )
    total = db_service.count_audit_events(**filters)
    return {
        "items": [event.to_dict() for event in events],
        "total": total,
        "limit": limit,
        "offset": offset,
        "filters": filters,
    }


@app.get("/api/system/audit-events/export")
async def export_audit_events(
    actor: str = "",
    action: str = "",
    outcome: str = "",
    resource_type: str = "",
    resource_id: str = "",
    date_from: str = "",
    date_to: str = "",
    limit: int = 1000,
):
    if not db_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")

    filters = _audit_event_filter_kwargs(
        actor=actor,
        action=action,
        outcome=outcome,
        resource_type=resource_type,
        resource_id=resource_id,
        date_from=date_from,
        date_to=date_to,
    )
    events = db_service.list_audit_events(**filters, limit=min(max(1, int(limit or 1000)), 10000), offset=0)
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["id", "created_at", "actor", "action", "outcome", "resource_type", "resource_id", "detail"])
    for event in events:
        writer.writerow(
            [
                event.id,
                event.created_at.isoformat(),
                event.actor,
                event.action,
                event.outcome,
                event.resource_type,
                event.resource_id,
                json.dumps(event.detail or {}, ensure_ascii=False),
            ]
        )
    filename = f"audit-events-{datetime.now().strftime('%Y%m%d-%H%M%S')}.csv"
    return Response(
        content=output.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ==================== 璇煶API ====================

def _voice_status_payload():
    return {
        "target": "host_tts",
        "camera_delivery_supported": False,
        "status": voice_service.get_status(),
    }

@app.post("/api/voice/speak")
async def speak_text(data: dict):
    if not voice_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    
    text = data.get("text", "")
    if not text:
        raise HTTPException(status_code=400, detail="缂哄皯text鍙傛暟")
    
    voice_service.speak(text)
    return {"message": "鎾斁鎴愬姛"}


@app.post("/api/voice/test")
async def test_voice():
    if not voice_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")

    try:
        voice_service.test()
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    return {
        "message": "Voice test played on the local host TTS output.",
        **_voice_status_payload(),
    }


@app.get("/api/voice/status")
async def get_voice_status():
    if not voice_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")

    return _voice_status_payload()


# ==================== WebSocket ====================


manager = ConnectionManager()


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    runtime_config = get_runtime_config()
    if runtime_config.auth_enabled:
        username = get_authenticated_username(
            websocket.cookies.get(SESSION_COOKIE_NAME, ""),
            runtime_config.session_secret,
        )
        if not username:
            await websocket.close(code=4401)
            return
    await manager.connect(websocket)
    try:
        while True:
            data = await websocket.receive_text()
            if data.lower() == "ping":
                await websocket.send_json({"type": "pong"})
    except WebSocketDisconnect:
        manager.disconnect(websocket)


def main():
    config_path = get_config_path()
    runtime_config = load_runtime_config(config_path)
    ensure_runtime_directories(runtime_config, config_path)
    configure_application_logging(
        log_dir=runtime_config.log_path,
        level=runtime_config.log_level,
        max_mb=runtime_config.log_max_mb,
        backup_count=runtime_config.log_backup_count,
        structured=runtime_config.structured_logging_enabled,
    )

    host = os.environ.get("MONITOR_HOST", runtime_config.host)
    port = int(os.environ.get("MONITOR_PORT", str(runtime_config.port)))
    reload_enabled = runtime_config.debug and os.environ.get("MONITOR_ALLOW_RELOAD") == "1"
    target = "main:app" if reload_enabled else app

    logger.info("=" * 50)
    logger.info("Monitoring system v1.0.0")
    logger.info("Starting server on %s:%s", host, port)
    logger.info("=" * 50)

    uvicorn.run(
        target,
        host=host,
        port=port,
        reload=reload_enabled,
        log_level=str(runtime_config.log_level).lower(),
        log_config=None,
    )


if __name__ == "__main__":
    main()
