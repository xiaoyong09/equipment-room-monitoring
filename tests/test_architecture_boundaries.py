from backend.models.camera import Camera, CameraROI
from backend.models.config import SystemConfig
from backend.services.database import DatabaseService
import subprocess
import sys
from pathlib import Path


def test_health_router_exposes_application_health_routes():
    from backend.api.routers.health import health_check, readiness_check, router

    paths = {route.path for route in router.routes}

    assert "/api/health" in paths
    assert "/api/health/ready" in paths
    assert callable(health_check)
    assert callable(readiness_check)


def test_health_router_uses_running_main_module_when_started_as_script(monkeypatch):
    import types

    import backend.api.routers.health as health_router

    running_main = types.SimpleNamespace(app=object(), config=object())
    monkeypatch.setitem(health_router.sys.modules, "__main__", running_main)

    assert health_router._app_module() is running_main


def test_realtime_module_builds_events_and_keeps_connections():
    from backend.api.realtime import ConnectionManager, build_alarm_event, build_camera_roi_update_event

    class Alarm:
        def to_dict(self):
            return {"id": "alarm-1"}

    manager = ConnectionManager()

    assert manager.active_connections == []
    assert build_alarm_event("created", Alarm()) == {
        "type": "alarm_created",
        "alarm": {"id": "alarm-1"},
    }
    assert build_camera_roi_update_event("cam-1", [{"roi_id": "roi-1"}]) == {
        "type": "camera_roi_update",
        "camera_id": "cam-1",
        "items": [{"roi_id": "roi-1"}],
    }


def test_camera_runtime_config_builder_collects_roi_runtime_configuration(tmp_path):
    from backend.services.camera_runtime import CameraRuntimeConfigBuilder

    camera = Camera(
        id="cam-1",
        name="Camera",
        ip="192.0.2.10",
        rtsp_url="rtsp://192.0.2.10/live",
        rois=[
            CameraROI(id="detect", name="Detect", type="detection", x=1, y=2, width=30, height=40),
            CameraROI(
                id="water-1",
                name="Water",
                type="water_leak",
                x=5,
                y=6,
                width=7,
                height=8,
                config={"baseline_image_path": str(tmp_path / "baseline.png")},
            ),
        ],
    )

    config = CameraRuntimeConfigBuilder(SystemConfig(model_path="model.pt", use_gpu=False)).build(camera)

    assert config["model_path"] == "model.pt"
    assert config["roi_x1"] == 1
    assert config["roi_y2"] == 42
    assert config["water_leak_rois"][0]["id"] == "water-1"
    assert config["water_leak_rois"][0]["baseline_image_path"].endswith("baseline.png")


def test_database_service_exposes_entity_repositories(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))

    assert db.cameras.get_all() == []
    assert db.sensors.get_all() == []
    assert db.alarms.get_all(limit=1) == []


def test_distribution_module_import_does_not_require_cv2():
    project_root = Path(__file__).resolve().parents[1]
    command = "\n".join(
        [
            "import builtins",
            "real_import = builtins.__import__",
            "def guarded_import(name, globals=None, locals=None, fromlist=(), level=0):",
            "    if name == 'cv2' or name.startswith('cv2.'):",
            "        raise ModuleNotFoundError('cv2 blocked by test')",
            "    return real_import(name, globals, locals, fromlist, level)",
            "builtins.__import__ = guarded_import",
            "import backend.core.distribution",
            "print('ok')",
        ]
    )

    result = subprocess.run(
        [sys.executable, "-c", command],
        cwd=project_root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.strip() == "ok"


def test_deployment_module_import_does_not_require_cv2():
    project_root = Path(__file__).resolve().parents[1]
    command = "\n".join(
        [
            "import builtins",
            "real_import = builtins.__import__",
            "def guarded_import(name, globals=None, locals=None, fromlist=(), level=0):",
            "    if name == 'cv2' or name.startswith('cv2.'):",
            "        raise ModuleNotFoundError('cv2 blocked by test')",
            "    return real_import(name, globals, locals, fromlist, level)",
            "builtins.__import__ = guarded_import",
            "import backend.core.deployment",
            "print('ok')",
        ]
    )

    result = subprocess.run(
        [sys.executable, "-c", command],
        cwd=project_root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.strip() == "ok"


def test_deployment_module_import_does_not_require_numpy():
    project_root = Path(__file__).resolve().parents[1]
    command = "\n".join(
        [
            "import builtins",
            "real_import = builtins.__import__",
            "def guarded_import(name, globals=None, locals=None, fromlist=(), level=0):",
            "    if name == 'numpy' or name.startswith('numpy.'):",
            "        raise ModuleNotFoundError('numpy blocked by test')",
            "    return real_import(name, globals, locals, fromlist, level)",
            "builtins.__import__ = guarded_import",
            "import backend.core.deployment",
            "print('ok')",
        ]
    )

    result = subprocess.run(
        [sys.executable, "-c", command],
        cwd=project_root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.strip() == "ok"
