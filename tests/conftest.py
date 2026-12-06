import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import main
from backend.core.test_runtime import configure_test_temp_environment
from backend.models.config import SystemConfig

configure_test_temp_environment(PROJECT_ROOT)


@pytest.fixture
def test_config(tmp_path, monkeypatch):
    db_path = tmp_path / "monitor.db"
    model_path = tmp_path / "missing-model.pt"
    config_path = tmp_path / "system.json"
    config = SystemConfig(
        db_path=str(db_path),
        model_path=str(model_path),
        log_path=str(tmp_path / "logs"),
        backup_path=str(tmp_path / "backups"),
        use_gpu=False,
        enable_voice=False,
        enable_push=False,
        alarm_cooldown=1,
    )
    config.save(str(config_path))

    monkeypatch.setattr(main.SystemConfig, "load", classmethod(lambda cls, filepath: config))
    monkeypatch.setenv("MONITOR_CONFIG_PATH", str(config_path))

    yield config

    main.db_service = None
    main.alarm_service = None
    main.annotation_service = None
    main.camera_service = None
    main.audio_source_service = None
    main.sensor_service = None
    main.voice_service = None
    main.push_service = None
    main.alarm_delivery_service = None
    main.operations_service = None
    main.config = None
    main.manager.active_connections.clear()


@pytest.fixture
def client(test_config):
    with TestClient(main.app) as test_client:
        yield test_client


def wait_for(predicate, timeout=2.0, interval=0.05):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(interval)
    return False
