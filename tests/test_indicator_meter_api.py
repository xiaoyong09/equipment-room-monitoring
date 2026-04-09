import os
import tempfile

from fastapi.testclient import TestClient

import main as main_module
from backend.models.config import SystemConfig
from backend.services.alarm_service import AlarmService
from backend.services.camera_service import CameraService
from backend.services.database import DatabaseService


def test_indicator_config_endpoint_exists():
    with tempfile.TemporaryDirectory() as temp_dir:
        os.environ["MONITOR_CONFIG_PATH"] = os.path.join(temp_dir, "system.json")
        db_path = os.path.join(temp_dir, "monitor.db")
        db = DatabaseService(db_path)
        alarm_service = AlarmService(db)
        system_config = SystemConfig.load(os.environ["MONITOR_CONFIG_PATH"])
        main_module.db_service = db
        main_module.alarm_service = alarm_service
        main_module.camera_service = CameraService(db, alarm_service, system_config=system_config)
        main_module.config = system_config
        client = TestClient(main_module.app)
        created = client.post("/api/cameras", json={"name": "cam", "ip": "1.1.1.1"})
        assert created.status_code == 200
        camera_id = created.json()["id"]

        resp = client.post(f"/api/cameras/{camera_id}/indicators", json=[{
            "id": "i1",
            "name": "ROI 1",
            "x": 1,
            "y": 2,
            "width": 3,
            "height": 4,
            "threshold_min": 0,
            "threshold_max": 1
        }])
        assert resp.status_code == 200

        fetched = client.get(f"/api/cameras/{camera_id}")
        assert fetched.status_code == 200
        body = fetched.json()
        assert len(body.get("indicators", [])) == 1


def test_camera_roi_results_endpoint_returns_latest_processor_results_and_caches_them():
    with tempfile.TemporaryDirectory() as temp_dir:
        os.environ["MONITOR_CONFIG_PATH"] = os.path.join(temp_dir, "system.json")
        db_path = os.path.join(temp_dir, "monitor.db")
        db = DatabaseService(db_path)
        alarm_service = AlarmService(db)
        system_config = SystemConfig.load(os.environ["MONITOR_CONFIG_PATH"])
        main_module.db_service = db
        main_module.alarm_service = alarm_service
        main_module.camera_service = CameraService(db, alarm_service, system_config=system_config)
        main_module.config = system_config
        client = TestClient(main_module.app)

        created = client.post("/api/cameras", json={"name": "cam", "ip": "1.1.1.1"})
        assert created.status_code == 200
        camera_id = created.json()["id"]

        fake_processor = type(
            "FakeProcessor",
            (),
            {
                "get_latest_roi_results": lambda self: [
                    {
                        "roi_id": "roi-1",
                        "roi_name": "Indicator 1",
                        "roi_type": "indicator",
                        "value": 1.0,
                        "severity": "warning",
                    }
                ]
            },
        )()
        main_module.camera_service._processors[camera_id] = fake_processor

        resp = client.get(f"/api/cameras/{camera_id}/roi-results")
        assert resp.status_code == 200
        assert resp.json() == {
            "items": [
                {
                    "roi_id": "roi-1",
                    "roi_name": "Indicator 1",
                    "roi_type": "indicator",
                    "value": 1.0,
                    "severity": "warning",
                }
            ]
        }

        main_module.camera_service._processors.pop(camera_id, None)
        cached = client.get(f"/api/cameras/{camera_id}/roi-results")
        assert cached.status_code == 200
        assert cached.json() == {
            "items": [
                {
                    "roi_id": "roi-1",
                    "roi_name": "Indicator 1",
                    "roi_type": "indicator",
                    "value": 1.0,
                    "severity": "warning",
                }
            ]
        }
