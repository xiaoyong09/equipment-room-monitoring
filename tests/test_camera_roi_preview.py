import tempfile

import main as main_module
from fastapi.testclient import TestClient
from backend.models.config import SystemConfig
from backend.services.alarm_service import AlarmService
from backend.services.camera_service import CameraService
from backend.services.database import DatabaseService


def test_roi_preview_updates_runtime_without_persisting_camera():
    with tempfile.TemporaryDirectory() as temp_dir:
        db = DatabaseService(f"{temp_dir}/monitor.db")
        alarm_service = AlarmService(db)
        camera_service = CameraService(db, alarm_service, system_config=SystemConfig())

        camera = camera_service.create_camera(name="cam", ip="1.1.1.1", rtsp_url="rtsp://1.1.1.1/live")
        fake_processor = type(
            "FakeProcessor",
            (),
            {
                "updated": [],
                "update_config": lambda self, **kwargs: self.updated.append(kwargs),
            },
        )()
        camera_service._processors[camera.id] = fake_processor

        payload = {
            "indicators": [{"id": "i1", "name": "Indicator 1", "x": 1, "y": 2, "width": 3, "height": 4}],
            "meters": [{"id": "m1", "name": "Meter 1", "x": 5, "y": 6, "width": 7, "height": 8, "meter_type": "analog"}],
            "duration_seconds": 90,
        }

        result = camera_service.start_roi_preview(camera.id, payload["indicators"], payload["meters"], duration_seconds=90)
        stored = camera_service.get_camera(camera.id)

        assert result["preview_active"] is True
        assert stored.indicators == []
        assert stored.meters == []
        assert fake_processor.updated[-1]["indicators"][0]["id"] == "i1"
        assert fake_processor.updated[-1]["meters"][0]["id"] == "m1"


def test_roi_preview_requires_rtsp_url():
    with tempfile.TemporaryDirectory() as temp_dir:
        db = DatabaseService(f"{temp_dir}/monitor.db")
        alarm_service = AlarmService(db)
        camera_service = CameraService(db, alarm_service, system_config=SystemConfig())

        camera = camera_service.create_camera(name="cam", ip="1.1.1.1", rtsp_url="rtsp://1.1.1.1/live")
        camera.rtsp_url = ""
        camera_service.update_camera(camera)

        try:
            camera_service.start_roi_preview(
                camera.id,
                indicators=[{"id": "i1", "name": "Indicator 1", "x": 1, "y": 2, "width": 3, "height": 4}],
                meters=[],
            )
            assert False, "start_roi_preview should reject cameras without rtsp_url"
        except ValueError as exc:
            assert str(exc) == "camera rtsp_url is empty"


def test_roi_preview_requires_any_roi_payload():
    with tempfile.TemporaryDirectory() as temp_dir:
        db = DatabaseService(f"{temp_dir}/monitor.db")
        alarm_service = AlarmService(db)
        camera_service = CameraService(db, alarm_service, system_config=SystemConfig())

        camera = camera_service.create_camera(name="cam", ip="1.1.1.1", rtsp_url="rtsp://1.1.1.1/live")

        try:
            camera_service.start_roi_preview(camera.id, indicators=[], meters=[])
            assert False, "start_roi_preview should reject empty payload"
        except ValueError as exc:
            assert str(exc) == "no roi payload provided for preview"


def test_roi_preview_updates_runtime_with_water_leak_rois_without_persisting_camera():
    with tempfile.TemporaryDirectory() as temp_dir:
        db = DatabaseService(f"{temp_dir}/monitor.db")
        alarm_service = AlarmService(db)
        camera_service = CameraService(db, alarm_service, system_config=SystemConfig())

        camera = camera_service.create_camera(name="cam", ip="1.1.1.1", rtsp_url="rtsp://1.1.1.1/live")
        fake_processor = type(
            "FakeProcessor",
            (),
            {
                "updated": [],
                "update_config": lambda self, **kwargs: self.updated.append(kwargs),
            },
        )()
        camera_service._processors[camera.id] = fake_processor

        result = camera_service.start_roi_preview(
            camera.id,
            indicators=[],
            meters=[],
            switches=[],
            water_leak_rois=[
                {
                    "id": "water-1",
                    "name": "Floor ROI",
                    "x": 11,
                    "y": 12,
                    "width": 13,
                    "height": 14,
                    "diff_threshold": 20,
                    "change_ratio_threshold": 0.3,
                }
            ],
            duration_seconds=90,
        )
        stored = camera_service.get_camera(camera.id)

        assert result["preview_active"] is True
        assert all(item.type != "water_leak" for item in stored.rois)
        assert fake_processor.updated[-1]["water_leak_rois"][0]["change_ratio_threshold"] == 0.3


def test_roi_copy_persists_source_to_targets():
    with tempfile.TemporaryDirectory() as temp_dir:
        db = DatabaseService(f"{temp_dir}/monitor.db")
        alarm_service = AlarmService(db)
        camera_service = CameraService(db, alarm_service, system_config=SystemConfig())

        source = camera_service.create_camera(name="source", ip="1.1.1.1", rtsp_url="rtsp://1.1.1.1/live")
        target = camera_service.create_camera(name="target", ip="1.1.1.2", rtsp_url="rtsp://1.1.1.2/live")

        source.indicators = [{"id": "i1", "name": "Indicator 1", "x": 1, "y": 2, "width": 3, "height": 4}]
        source.meters = [{"id": "m1", "name": "Meter 1", "x": 5, "y": 6, "width": 7, "height": 8, "meter_type": "analog"}]
        camera_service.update_camera(source)

        copied = camera_service.copy_roi_profile(source.id, [target.id])
        refreshed = camera_service.get_camera(target.id)

        assert copied == 1
        assert len(refreshed.indicators) == 1
        assert len(refreshed.meters) == 1


def test_bulk_camera_actions_endpoints_exist():
    with tempfile.TemporaryDirectory() as temp_dir:
        db = DatabaseService(f"{temp_dir}/monitor.db")
        alarm_service = AlarmService(db)
        system_config = SystemConfig()
        main_module.db_service = db
        main_module.alarm_service = alarm_service
        main_module.camera_service = CameraService(db, alarm_service, system_config=system_config)
        main_module.config = system_config
        client = TestClient(main_module.app)

        created = client.post("/api/cameras", json={"name": "cam", "ip": "1.1.1.1"})
        assert created.status_code == 200
        camera_id = created.json()["id"]

        start_resp = client.post("/api/cameras/bulk/start", json={"camera_ids": [camera_id]})
        stop_resp = client.post("/api/cameras/bulk/stop", json={"camera_ids": [camera_id]})

        assert start_resp.status_code == 200
        assert stop_resp.status_code == 200

        main_module.db_service = None
        main_module.alarm_service = None
        main_module.camera_service = None
        main_module.config = None
