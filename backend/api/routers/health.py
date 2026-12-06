"""Health and readiness API routes."""

import sys

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from backend.core.deployment import collect_delivery_readiness

router = APIRouter()


def _app_module():
    main_module = sys.modules.get("__main__")
    if main_module is not None and hasattr(main_module, "app") and hasattr(main_module, "config"):
        return main_module

    import main

    return main


@router.get("/api/health")
async def health_check():
    app_main = _app_module()
    readiness = collect_delivery_readiness(app_main.config, app_main.get_config_path())
    return {
        "status": "healthy",
        "services": {
            "database": bool(app_main.db_service),
            "alarm": bool(app_main.alarm_service),
            "camera": bool(app_main.camera_service),
            "sensor": bool(app_main.sensor_service),
            "audio": bool(getattr(app_main, "audio_source_service", None)),
            "voice": bool(app_main.voice_service),
            "push": bool(app_main.push_service),
            "operations": bool(app_main.operations_service),
        },
        "capabilities": {
            "monitoring_only": True,
            "control_enabled": False,
            "control_capabilities": [],
        },
        "delivery": {
            "ready": readiness["ready"],
            "issue_count": len(readiness["issues"]),
        },
    }


@router.get("/api/health/ready")
async def readiness_check():
    app_main = _app_module()
    readiness = collect_delivery_readiness(app_main.config, app_main.get_config_path())
    readiness = dict(readiness)
    readiness["capabilities"] = {
        "monitoring_only": True,
        "control_enabled": False,
        "control_capabilities": [],
    }
    readiness["services"] = {
        "database": bool(app_main.db_service),
        "alarm": bool(app_main.alarm_service),
        "camera": bool(app_main.camera_service),
        "sensor": bool(app_main.sensor_service),
        "audio": bool(getattr(app_main, "audio_source_service", None)),
        "voice": bool(app_main.voice_service),
        "push": bool(app_main.push_service),
        "operations": bool(app_main.operations_service),
    }
    return JSONResponse(
        content=readiness,
        status_code=200 if readiness["ready"] else 503,
    )
