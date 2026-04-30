"""Monitoring system FastAPI application."""

import asyncio
import logging
import os
import sys
from contextlib import asynccontextmanager
from datetime import datetime
import secrets
from pathlib import Path
from typing import List, Optional

from fastapi import Body, FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
import uvicorn

# 娣诲姞椤圭洰鏍圭洰褰曞埌Python璺緞
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from backend.services.database import DatabaseService
from backend.services.alarm_service import AlarmService
from backend.services.alarm_delivery_service import AlarmDeliveryService
from backend.services.alarm_snapshot_service import AlarmSnapshotService
from backend.services.annotation_service import AnnotationService
from backend.services.camera_service import CameraService
from backend.core.gateway_adapter import gateway_adapter_registry
from backend.services.gateway_service import GatewayService
from backend.services.operations_service import OperationsService
from backend.services.push_service import PushService
from backend.services.work_order_service import WorkOrderService
from backend.core.deployment import (
    collect_delivery_readiness,
    ensure_runtime_directories,
    resolve_frontend_path,
)
from backend.core.annotation_export import export_annotation_dataset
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
from backend.core.security import (
    DEFAULT_PASSWORD_HASH,
    DEFAULT_SESSION_SECRET,
    SESSION_COOKIE_NAME,
    apply_security_headers,
    build_unauthorized_response,
    create_session_token,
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
    merge_camera_config_patch,
)
from backend.models.sensor import SensorType


# 鍏ㄥ眬鏈嶅姟瀹炰緥
db_service: Optional[DatabaseService] = None
alarm_service: Optional[AlarmService] = None
annotation_service: Optional[AnnotationService] = None
camera_service: Optional[CameraService] = None
sensor_service: Optional[SensorService] = None
gateway_service: Optional[GatewayService] = None
voice_service: Optional[VoiceService] = None
push_service: Optional[PushService] = None
alarm_delivery_service: Optional[AlarmDeliveryService] = None
operations_service: Optional[OperationsService] = None
config: Optional[SystemConfig] = None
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
            return candidate.parent / "registry"
    return (Path(get_config_path()).resolve().parent.parent / "assets" / "models" / "registry").resolve()


def build_alarm_event(event_type: str, alarm) -> dict:
    return {
        "type": f"alarm_{event_type}",
        "alarm": alarm.to_dict(),
    }


def build_camera_roi_update_event(camera_id: str, items: List[dict]) -> dict:
    return {
        "type": "camera_roi_update",
        "camera_id": camera_id,
        "items": items,
    }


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
                    alarm_delivery_service.sync_alarm_status(alarm)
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
            if event_type == "created" and voice_service:
                try:
                    voice_service.speak_alarm(alarm.alarm_type.value)
                except Exception:
                    logger.exception("Failed to queue voice notification")
            if push_service:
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
    global db_service, alarm_service, annotation_service, camera_service, sensor_service, gateway_service, voice_service, push_service, alarm_delivery_service, operations_service, config
    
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
    )
    # Initialize services after logging is configured.
    db_service = DatabaseService(config.db_path)

    alarm_service = AlarmService(db_service)
    annotation_service = AnnotationService(db_service)
    camera_service = CameraService(db_service, alarm_service, system_config=config)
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
    operations_service.start()
    logger.info("Services initialized")

    yield
    logger.info("Shutting down services")

    if camera_service:
        camera_service.shutdown()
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


@app.get("/api/health")
async def health_check():
    return {
        "status": "healthy",
        "services": {
            "database": bool(db_service),
            "alarm": bool(alarm_service),
            "camera": bool(camera_service),
            "sensor": bool(sensor_service),
            "voice": bool(voice_service),
            "push": bool(push_service),
            "operations": bool(operations_service),
        },
        "delivery": {
            "ready": collect_delivery_readiness(config, get_config_path())["ready"],
            "issue_count": len(collect_delivery_readiness(config, get_config_path())["issues"]),
        },
    }


@app.get("/api/health/ready")
async def readiness_check():
    readiness = collect_delivery_readiness(config, get_config_path())
    return JSONResponse(
        content=readiness,
        status_code=200 if readiness["ready"] else 503,
    )


@app.get("/api/operations/overview")
async def get_operations_overview():
    if not operations_service:
        raise HTTPException(status_code=500, detail="服务未初始化")
    return operations_service.build_overview()


@app.get("/api/auth/me")
async def auth_me(request: Request):
    runtime_config = get_runtime_config()
    if not runtime_config.auth_enabled:
        return {"auth_enabled": False, "authenticated": True, "username": None}

    username = get_authenticated_username(
        request.cookies.get(SESSION_COOKIE_NAME, ""),
        runtime_config.session_secret,
    )
    return {
        "auth_enabled": True,
        "authenticated": bool(username),
        "username": username,
    }


@app.post("/api/auth/login")
async def auth_login(request: Request, credentials: dict):
    runtime_config = get_runtime_config()
    if not runtime_config.auth_enabled:
        return {"auth_enabled": False, "authenticated": True, "username": None}

    username = str(credentials.get("username", ""))
    password = str(credentials.get("password", ""))
    if username != runtime_config.auth_username or not verify_password(password, runtime_config.auth_password_hash):
        raise HTTPException(status_code=401, detail="Invalid credentials")

    token = create_session_token(
        username=username,
        secret=runtime_config.session_secret,
        ttl_minutes=runtime_config.session_ttl_minutes,
    )
    response = JSONResponse(
        content={
            "auth_enabled": True,
            "authenticated": True,
            "username": username,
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
    return config.to_dict()


@app.put("/api/config")
async def update_config(config_data: dict):
    global config
    if not config:
        raise HTTPException(status_code=500, detail="閰嶇疆鏈垵濮嬪寲")

    merged_config = config.to_dict()
    for key, value in config_data.items():
        if hasattr(config, key):
            merged_config[key] = value

    try:
        next_config = SystemConfig.from_dict(merged_config)
        validate_alarm_delivery_config(next_config.alarm_contacts, next_config.alarm_dispatch_rules)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    config = next_config
    config.save(get_config_path())
    if camera_service:
        camera_service.system_config = config
    if sensor_service:
        sensor_service.system_config = config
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
    return config.to_dict()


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
    return _startup_wizard_status(runtime_config)


def get_diagnostics_output_root() -> Path:
    return Path(get_runtime_config().backup_path) / "diagnostics"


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
    config.save(get_config_path())
    return config.to_dict()


@app.post("/api/system/visual-models/activate")
async def activate_visual_model(payload: dict):
    model_name = str(payload.get("model_name", "")).strip()
    stage = str(payload.get("stage", "")).strip() or None
    if not model_name:
        raise HTTPException(status_code=400, detail="model_name is required")

    try:
        registry = set_active_visual_model(get_visual_model_registry_root(), model_name, stage=stage)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    selected = (registry.get("models") or {}).get(model_name)
    if not selected:
        raise HTTPException(status_code=404, detail="visual model is not registered")
    active_stage = registry.get("active_stage") or selected.get("stage", "")
    config_payload = _apply_visual_model_to_config(model_name, selected, active_stage)
    return {
        "active_model": model_name,
        "active_stage": active_stage,
        "active_entry": registry.get("active_entry"),
        "config": config_payload,
    }


@app.post("/api/system/visual-models/rollback")
async def rollback_active_visual_model():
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
    return {
        "active_model": active_model,
        "active_stage": active_stage,
        "active_entry": selected,
        "config": config_payload,
    }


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
async def create_camera(camera_data: dict):
    if not camera_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    
    camera = camera_service.create_camera(
        name=camera_data.get("name", ""),
        ip=camera_data.get("ip", ""),
        camera_type=CameraType(camera_data.get("camera_type", "hikvision")),
        username=camera_data.get("username", "admin"),
        password=camera_data.get("password", ""),
        room=camera_data.get("room", ""),
        location=camera_data.get("location", ""),
        rtsp_url=camera_data.get("rtsp_url", ""),
        config=camera_data.get("config", {}) if isinstance(camera_data.get("config"), dict) else {},
    )
    return camera.to_dict()


@app.post("/api/cameras/bulk/upsert")
async def bulk_upsert_cameras(payload: dict):
    if not camera_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    return camera_service.bulk_upsert(list(payload.get("items") or []))


@app.put("/api/cameras/{camera_id}")
async def update_camera(camera_id: str, camera_data: dict):
    if not camera_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    
    camera = camera_service.get_camera(camera_id)
    if not camera:
        raise HTTPException(status_code=404, detail="鎽勫儚澶翠笉瀛樺湪")
    
    for key, value in camera_data.items():
        if key == "config" and isinstance(value, dict):
            current_config = camera.config if isinstance(camera.config, CameraConfig) else CameraConfig()
            camera.config = merge_camera_config_patch(current_config, value)
            continue

        if hasattr(camera, key):
            setattr(camera, key, value)
    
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
async def bulk_start_camera_analysis(data: dict):
    if not camera_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    camera_ids = list(data.get("camera_ids") or [])
    return camera_service.bulk_start_analysis(camera_ids)


@app.post("/api/cameras/{camera_id}/start")
async def start_camera_analysis(camera_id: str):
    if not camera_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    
    success = camera_service.start_analysis(camera_id)
    if not success:
        raise HTTPException(status_code=400, detail="鍚姩澶辫触")
    return {"message": "Analysis started"}


@app.post("/api/cameras/bulk/stop")
async def bulk_stop_camera_analysis(data: dict):
    if not camera_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    camera_ids = list(data.get("camera_ids") or [])
    return camera_service.bulk_stop_analysis(camera_ids)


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
        raise HTTPException(status_code=404, detail=str(exc))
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
            angle_min=item.get("angle_min"),
            angle_max=item.get("angle_max"),
            normal_min=item.get("normal_min"),
            normal_max=item.get("normal_max"),
            warning_min=item.get("warning_min"),
            warning_max=item.get("warning_max"),
            needle_hsv_lower=list(item.get("needle_hsv_lower") or []),
            needle_hsv_upper=list(item.get("needle_hsv_upper") or []),
            display_precision=int(item.get("display_precision", 0)),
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
                    "diff_threshold": int(item.get("diff_threshold", 20)),
                    "change_ratio_threshold": float(item.get("change_ratio_threshold", 0.12)),
                    "alarm_severity": item.get("alarm_severity", "warning"),
                    **preserved_baseline,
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


# ==================== 浼犳劅鍣ˋPI ====================

@app.get("/api/sensors")
async def get_sensors(room: str = None, gateway_id: str = None):
    if not sensor_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    sensors = sensor_service.get_all_sensors(room=room, gateway_id=gateway_id)
    return [sensor.to_dict() for sensor in sensors]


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
    except KeyError as exc:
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
    return sensor.to_dict()


@app.post("/api/sensors")
async def create_sensor(sensor_data: dict):
    if not sensor_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    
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
        gateway_id=sensor_data.get("gateway_id", "")
    )
    return sensor.to_dict()


@app.post("/api/sensors/bulk/upsert")
async def bulk_upsert_sensors(payload: dict):
    if not sensor_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    return sensor_service.bulk_upsert(list(payload.get("items") or []))


@app.put("/api/sensors/{sensor_id}")
async def update_sensor(sensor_id: str, sensor_data: dict):
    if not sensor_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    
    sensor = sensor_service.get_sensor(sensor_id)
    if not sensor:
        raise HTTPException(status_code=404, detail="浼犳劅鍣ㄤ笉瀛樺湪")
    
    for key, value in sensor_data.items():
        if hasattr(sensor, key):
            setattr(sensor, key, value)
    
    sensor_service.update_sensor(sensor)
    return sensor.to_dict()


@app.delete("/api/sensors/{sensor_id}")
async def delete_sensor(sensor_id: str):
    if not sensor_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    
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
    
    result = sensor_service.report_value(sensor_id, float(value))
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
    return {
        "items": alarm_service.get_alarms_with_workflow(
            status=alarm_status,
            limit=limit,
            offset=offset,
            room=room,
            source_type=source_type,
        ),
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@app.get("/api/alarms/active")
async def get_active_alarms():
    if not alarm_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    
    alarms = alarm_service.get_active_alarms()
    return [alarm.to_dict() for alarm in alarms]


@app.get("/api/alarms/pending")
async def get_pending_alarms():
    if not alarm_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    
    alarms = alarm_service.get_pending_alarms()
    return [alarm.to_dict() for alarm in alarms]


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


@app.get("/api/alarms/{alarm_id}")
async def get_alarm(alarm_id: str):
    if not alarm_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    
    alarm = alarm_service.get_alarm(alarm_id)
    if not alarm:
        raise HTTPException(status_code=404, detail="Alarm not found")
    return alarm.to_dict()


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


# ==================== 璇煶API ====================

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
    
    voice_service.test()
    return {"message": "Voice test played"}


# ==================== WebSocket ====================

class ConnectionManager:
    
    def __init__(self):
        self.active_connections: List[WebSocket] = []
    
    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.append(websocket)
    
    def disconnect(self, websocket: WebSocket):
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)
    
    async def broadcast(self, message: dict):
        disconnected = []
        for connection in self.active_connections:
            try:
                await connection.send_json(message)
            except Exception:
                disconnected.append(connection)

        for connection in disconnected:
            self.disconnect(connection)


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
