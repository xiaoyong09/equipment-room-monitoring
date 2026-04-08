"""Monitoring system FastAPI application."""

import asyncio
import logging
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import List, Optional

from fastapi import Body, FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
import uvicorn

# 娣诲姞椤圭洰鏍圭洰褰曞埌Python璺緞
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from backend.services.database import DatabaseService
from backend.services.alarm_service import AlarmService
from backend.services.camera_service import CameraService
from backend.core.deployment import (
    collect_delivery_readiness,
    ensure_runtime_directories,
    resolve_frontend_path,
)
from backend.core.logging_config import configure_application_logging
from backend.core.security import (
    SESSION_COOKIE_NAME,
    apply_security_headers,
    build_unauthorized_response,
    create_session_token,
    get_authenticated_username,
    is_protected_http_path,
    verify_password,
)
from backend.services.sensor_service import SensorService
from backend.services.voice_service import VoiceService
from backend.models.config import SystemConfig
from backend.models.camera import CameraConfig, CameraIndicator, CameraMeter, CameraROI, CameraType
from backend.models.sensor import SensorType


# 鍏ㄥ眬鏈嶅姟瀹炰緥
db_service: Optional[DatabaseService] = None
alarm_service: Optional[AlarmService] = None
camera_service: Optional[CameraService] = None
sensor_service: Optional[SensorService] = None
voice_service: Optional[VoiceService] = None
config: Optional[SystemConfig] = None
logger = logging.getLogger("monitoring.main")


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
            try:
                future = asyncio.run_coroutine_threadsafe(
                    manager.broadcast(build_alarm_event(event_type, alarm)),
                    loop
                )
                future.add_done_callback(lambda f: f.exception())
            except Exception:
                logger.exception("Failed to broadcast alarm event")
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
    global db_service, alarm_service, camera_service, sensor_service, voice_service, config
    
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
    camera_service = CameraService(db_service, alarm_service, system_config=config)
    sensor_service = SensorService(db_service, alarm_service)
    voice_service = VoiceService(
        enabled=config.enable_voice and config.tts_enabled,
        volume=config.voice_volume,
    )
    reconciled_camera_count = camera_service.reconcile_runtime_state()
    if reconciled_camera_count:
        logger.info("Reconciled %s stale camera runtime states", reconciled_camera_count)
    
    # 鍚姩鏈嶅姟
    alarm_service.start()
    register_alarm_event_handlers(alarm_service, asyncio.get_running_loop())
    register_camera_roi_event_handlers(camera_service, asyncio.get_running_loop())
    voice_service.start()
    logger.info("Services initialized")

    yield
    logger.info("Shutting down services")

    if camera_service:
        camera_service.shutdown()
    if alarm_service:
        alarm_service.stop()
    if voice_service:
        voice_service.stop()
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
    
    for key, value in config_data.items():
        if hasattr(config, key):
            setattr(config, key, value)
    
    config.save("./config/system.json")
    return config.to_dict()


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
        rtsp_url=camera_data.get("rtsp_url", "")
    )
    return camera.to_dict()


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
            for config_key, config_value in value.items():
                if hasattr(current_config, config_key):
                    setattr(current_config, config_key, config_value)
            camera.config = current_config
            continue

        if hasattr(camera, key):
            setattr(camera, key, value)
    
    camera_service.update_camera(camera)
    return camera.to_dict()


@app.delete("/api/cameras/{camera_id}")
async def delete_camera(camera_id: str):
    if not camera_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    
    success = camera_service.delete_camera(camera_id)
    if not success:
        raise HTTPException(status_code=404, detail="鎽勫儚澶翠笉瀛樺湪")
    return {"message": "鍒犻櫎鎴愬姛"}


@app.post("/api/cameras/{camera_id}/start")
async def start_camera_analysis(camera_id: str):
    if not camera_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    
    success = camera_service.start_analysis(camera_id)
    if not success:
        raise HTTPException(status_code=400, detail="鍚姩澶辫触")
    return {"message": "Analysis started"}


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


@app.get("/api/cameras/{camera_id}/snapshot")
async def get_camera_snapshot(camera_id: str):
    if not camera_service:
        raise HTTPException(status_code=404, detail="鎽勫儚澶翠笉瀛樺湪")
    
    snapshot = camera_service.capture_snapshot(camera_id)
    if not snapshot:
        raise HTTPException(status_code=404, detail="鏃犳硶鑾峰彇蹇収")
    return {"image": snapshot}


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
        ))

    camera.rois = updated_rois
    camera.indicators = updated_indicators
    camera_service.update_camera(camera)
    return {"updated": len(indicators)}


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
        ))

    camera.rois = updated_rois
    camera.meters = updated_meters
    camera_service.update_camera(camera)
    return {"updated": len(meters)}


# ==================== 浼犳劅鍣ˋPI ====================

@app.get("/api/sensors")
async def get_sensors(room: str = None, gateway_id: str = None):
    if not sensor_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    sensors = sensor_service.get_all_sensors(room=room, gateway_id=gateway_id)
    return [sensor.to_dict() for sensor in sensors]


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
        "items": [alarm.to_dict() for alarm in alarms],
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


@app.get("/api/alarms/{alarm_id}")
async def get_alarm(alarm_id: str):
    if not alarm_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    
    alarm = alarm_service.get_alarm(alarm_id)
    if not alarm:
        raise HTTPException(status_code=404, detail="Alarm not found")
    return alarm.to_dict()


@app.post("/api/alarms/{alarm_id}/handle")
async def handle_alarm(alarm_id: str, data: dict):
    if not alarm_service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")
    
    handler = data.get("handler", "")
    success = alarm_service.start_handle(alarm_id, handler)
    if not success:
        raise HTTPException(status_code=404, detail="Alarm not found")
    return {"message": "澶勭悊鎴愬姛"}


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
