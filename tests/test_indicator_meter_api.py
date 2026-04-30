import os
import tempfile

import cv2
import numpy as np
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


def test_switch_config_endpoint_and_roi_preview_include_switches():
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

        updated = client.put(
            f"/api/cameras/{camera_id}",
            json={
                "config": {
                    "scene_name": "A01进线柜",
                    "cabinet_name": "1号低压进线柜",
                    "primary_task": "cabinet-status",
                    "scene_notes": "聚焦转换开关",
                }
            },
        )
        assert updated.status_code == 200

        resp = client.post(
            f"/api/cameras/{camera_id}/switches",
            json=[
                {
                    "id": "s1",
                    "name": "转换开关",
                    "x": 11,
                    "y": 12,
                    "width": 13,
                    "height": 14,
                    "switch_type": "selector",
                    "detect_mode": "angle",
                    "states": [
                        {"code": "auto", "label": "自动", "angle": 90.0},
                        {"code": "manual", "label": "手动", "angle": 270.0},
                    ],
                    "normal_state": "auto",
                    "label_hint": "自动/手动",
                }
            ],
        )
        assert resp.status_code == 200

        fetched = client.get(f"/api/cameras/{camera_id}")
        assert fetched.status_code == 200
        body = fetched.json()
        assert body["config"]["scene_name"] == "A01进线柜"
        assert len(body.get("switches", [])) == 1
        assert body["switches"][0]["switch_type"] == "selector"

        preview = client.post(
            f"/api/cameras/{camera_id}/roi-preview",
            json={
                "indicators": [],
                "meters": [],
                "switches": [
                    {
                        "id": "draft-switch-1",
                        "name": "草稿开关",
                        "x": 21,
                        "y": 22,
                        "width": 23,
                        "height": 24,
                        "switch_type": "breaker",
                        "detect_mode": "endpoint",
                        "states": [
                            {"code": "on", "label": "合", "y": 0.1},
                            {"code": "off", "label": "分", "y": 0.9},
                        ],
                    }
                ],
            },
        )
        assert preview.status_code == 200
        assert preview.json()["switches"][0]["detect_mode"] == "endpoint"


def test_water_leak_roi_endpoint_persists_and_hot_applies_runtime():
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
        camera = main_module.camera_service.get_camera(camera_id)

        fake_processor = type(
            "FakeProcessor",
            (),
            {
                "config": type(
                    "Config",
                    (),
                    {
                        "stream_url": camera.get_stream_url(use_sub=True),
                        "use_sub_stream": True,
                    },
                )(),
                "model": object(),
                "fire_smoke_model": None,
                "updated": [],
                "update_config": lambda self, **kwargs: self.updated.append(kwargs),
            },
        )()
        main_module.camera_service._processors[camera_id] = fake_processor

        response = client.post(
            f"/api/cameras/{camera_id}/water-leak-rois",
            json=[
                {
                    "id": "water-1",
                    "name": "Pump Floor",
                    "x": 10,
                    "y": 20,
                    "width": 30,
                    "height": 40,
                    "diff_threshold": 18,
                    "change_ratio_threshold": 0.25,
                    "alarm_severity": "critical",
                }
            ],
        )

        assert response.status_code == 200
        assert response.json()["runtime_sync"]["applied"] is True
        assert response.json()["runtime_sync"]["restart_required"] is False

        fetched = client.get(f"/api/cameras/{camera_id}")
        assert fetched.status_code == 200
        water_rois = [item for item in fetched.json().get("rois", []) if item.get("type") == "water_leak"]
        assert len(water_rois) == 1
        assert water_rois[0]["config"]["change_ratio_threshold"] == 0.25
        assert fake_processor.updated[-1]["water_leak_rois"][0]["diff_threshold"] == 18


def test_water_leak_baseline_capture_persists_file_and_runtime_sync():
    with tempfile.TemporaryDirectory() as temp_dir:
        os.environ["MONITOR_CONFIG_PATH"] = os.path.join(temp_dir, "system.json")
        db_path = os.path.join(temp_dir, "monitor.db")
        db = DatabaseService(db_path)
        alarm_service = AlarmService(db)
        system_config = SystemConfig.load(os.environ["MONITOR_CONFIG_PATH"])
        system_config.backup_path = os.path.join(temp_dir, "backups")
        main_module.db_service = db
        main_module.alarm_service = alarm_service
        main_module.camera_service = CameraService(db, alarm_service, system_config=system_config)
        main_module.config = system_config
        client = TestClient(main_module.app)

        created = client.post("/api/cameras", json={"name": "cam", "ip": "1.1.1.1"})
        assert created.status_code == 200
        camera_id = created.json()["id"]
        camera = main_module.camera_service.get_camera(camera_id)

        fake_processor = type(
            "FakeProcessor",
            (),
            {
                "config": type(
                    "Config",
                    (),
                    {
                        "stream_url": camera.get_stream_url(use_sub=True),
                        "use_sub_stream": True,
                    },
                )(),
                "model": object(),
                "fire_smoke_model": None,
                "updated": [],
                "update_config": lambda self, **kwargs: self.updated.append(kwargs),
            },
        )()
        main_module.camera_service._processors[camera_id] = fake_processor

        setup_response = client.post(
            f"/api/cameras/{camera_id}/water-leak-rois",
            json=[
                {
                    "id": "water-1",
                    "name": "Pump Floor",
                    "x": 0,
                    "y": 0,
                    "width": 20,
                    "height": 20,
                    "diff_threshold": 18,
                    "change_ratio_threshold": 0.25,
                    "alarm_severity": "critical",
                }
            ],
        )
        assert setup_response.status_code == 200

        frame = np.zeros((20, 20, 3), dtype=np.uint8)
        ok, encoded = cv2.imencode(".jpg", frame)
        assert ok is True
        snapshot = encoded.tobytes()
        import base64

        main_module.camera_service.capture_snapshot = lambda _camera_id: base64.b64encode(snapshot).decode("ascii")

        response = client.post(f"/api/cameras/{camera_id}/water-leak-rois/water-1/baseline")

        assert response.status_code == 200
        assert response.json()["runtime_sync"]["applied"] is True
        assert response.json()["runtime_sync"]["restart_required"] is False

        fetched = client.get(f"/api/cameras/{camera_id}")
        assert fetched.status_code == 200
        water_roi = next(item for item in fetched.json().get("rois", []) if item.get("id") == "water-1")
        baseline_path = water_roi["config"]["baseline_image_path"]
        assert os.path.exists(baseline_path)
        assert water_roi["config"]["baseline_captured_at"]
        assert fake_processor.updated[-1]["water_leak_rois"][0]["baseline_image_path"] == baseline_path


def test_water_leak_roi_update_preserves_existing_baseline_metadata():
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

        camera = main_module.camera_service.get_camera(camera_id)
        camera.rois = [
            main_module.CameraROI(
                id="water-1",
                name="Pump Floor",
                type="water_leak",
                x=10,
                y=20,
                width=30,
                height=40,
                enabled=True,
                config={
                    "diff_threshold": 18,
                    "change_ratio_threshold": 0.25,
                    "alarm_severity": "critical",
                    "baseline_image_path": os.path.join(temp_dir, "baseline.png"),
                    "baseline_captured_at": "2026-04-29T10:30:00",
                },
            )
        ]
        main_module.camera_service.update_camera(camera)

        response = client.post(
            f"/api/cameras/{camera_id}/water-leak-rois",
            json=[
                {
                    "id": "water-1",
                    "name": "Pump Floor",
                    "x": 10,
                    "y": 20,
                    "width": 30,
                    "height": 40,
                    "diff_threshold": 22,
                    "change_ratio_threshold": 0.35,
                    "alarm_severity": "warning",
                }
            ],
        )

        assert response.status_code == 200

        fetched = client.get(f"/api/cameras/{camera_id}")
        assert fetched.status_code == 200
        water_roi = next(item for item in fetched.json().get("rois", []) if item.get("id") == "water-1")
        assert water_roi["config"]["baseline_image_path"].endswith("baseline.png")
        assert water_roi["config"]["baseline_captured_at"] == "2026-04-29T10:30:00"
        assert water_roi["config"]["diff_threshold"] == 22


def test_water_leak_baseline_clear_removes_file_and_metadata():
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
        camera = main_module.camera_service.get_camera(camera_id)

        baseline_path = os.path.join(temp_dir, "baseline.png")
        assert cv2.imwrite(baseline_path, np.zeros((10, 10), dtype=np.uint8))
        camera.rois = [
            main_module.CameraROI(
                id="water-1",
                name="Pump Floor",
                type="water_leak",
                x=10,
                y=20,
                width=30,
                height=40,
                enabled=True,
                config={
                    "diff_threshold": 18,
                    "change_ratio_threshold": 0.25,
                    "alarm_severity": "critical",
                    "baseline_image_path": baseline_path,
                    "baseline_captured_at": "2026-04-29T10:30:00",
                },
            )
        ]
        main_module.camera_service.update_camera(camera)

        fake_processor = type(
            "FakeProcessor",
            (),
            {
                "config": type(
                    "Config",
                    (),
                    {
                        "stream_url": camera.get_stream_url(use_sub=True),
                        "use_sub_stream": True,
                    },
                )(),
                "model": object(),
                "fire_smoke_model": None,
                "updated": [],
                "update_config": lambda self, **kwargs: self.updated.append(kwargs),
            },
        )()
        main_module.camera_service._processors[camera_id] = fake_processor

        response = client.delete(f"/api/cameras/{camera_id}/water-leak-rois/water-1/baseline")

        assert response.status_code == 200
        assert response.json()["runtime_sync"]["applied"] is True
        assert response.json()["runtime_sync"]["restart_required"] is False
        assert os.path.exists(baseline_path) is False

        fetched = client.get(f"/api/cameras/{camera_id}")
        assert fetched.status_code == 200
        water_roi = next(item for item in fetched.json().get("rois", []) if item.get("id") == "water-1")
        assert "baseline_image_path" not in water_roi["config"]
        assert "baseline_captured_at" not in water_roi["config"]
        assert fake_processor.updated[-1]["water_leak_rois"][0]["baseline_image_path"] == ""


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


def test_bulk_water_leak_baseline_capture_endpoint_captures_all_selected_cameras():
    with tempfile.TemporaryDirectory() as temp_dir:
        os.environ["MONITOR_CONFIG_PATH"] = os.path.join(temp_dir, "system.json")
        db_path = os.path.join(temp_dir, "monitor.db")
        db = DatabaseService(db_path)
        alarm_service = AlarmService(db)
        system_config = SystemConfig.load(os.environ["MONITOR_CONFIG_PATH"])
        system_config.backup_path = os.path.join(temp_dir, "backups")
        main_module.db_service = db
        main_module.alarm_service = alarm_service
        main_module.camera_service = CameraService(db, alarm_service, system_config=system_config)
        main_module.config = system_config
        client = TestClient(main_module.app)

        created_a = client.post("/api/cameras", json={"name": "cam-a", "ip": "1.1.1.1"})
        created_b = client.post("/api/cameras", json={"name": "cam-b", "ip": "1.1.1.2"})
        assert created_a.status_code == 200
        assert created_b.status_code == 200
        camera_a_id = created_a.json()["id"]
        camera_b_id = created_b.json()["id"]

        camera_a = main_module.camera_service.get_camera(camera_a_id)
        camera_a.rois = [
            main_module.CameraROI(
                id="water-1",
                name="Pump Floor A",
                type="water_leak",
                x=0,
                y=0,
                width=20,
                height=20,
                enabled=True,
                config={"diff_threshold": 18, "change_ratio_threshold": 0.25, "alarm_severity": "critical"},
            ),
            main_module.CameraROI(
                id="water-2",
                name="Pump Floor B",
                type="water_leak",
                x=5,
                y=5,
                width=20,
                height=20,
                enabled=True,
                config={"diff_threshold": 22, "change_ratio_threshold": 0.35, "alarm_severity": "warning"},
            ),
        ]
        main_module.camera_service.update_camera(camera_a)

        frame = np.zeros((40, 40, 3), dtype=np.uint8)
        ok, encoded = cv2.imencode(".jpg", frame)
        assert ok is True
        import base64

        snapshot = base64.b64encode(encoded.tobytes()).decode("ascii")
        main_module.camera_service.capture_snapshot = lambda _camera_id: snapshot

        response = client.post(
            "/api/cameras/bulk/water-leak-baselines/capture",
            json={"camera_ids": [camera_a_id, camera_b_id], "operator": "field-user"},
        )

        assert response.status_code == 200
        body = response.json()
        assert body["requested"] == 2
        assert body["processed"] == 1
        assert body["failed"] == 1
        assert body["items"][0]["captured"] == 2
        assert body["items"][0]["operator"] == "field-user"
        assert body["items"][1]["status"] == "failed"
        assert body["items"][1]["reason"] == "no water leak rois configured"

        fetched = client.get(f"/api/cameras/{camera_a_id}")
        assert fetched.status_code == 200
        water_rois = sorted(
            [item for item in fetched.json().get("rois", []) if item.get("type") == "water_leak"],
            key=lambda item: item["id"],
        )
        assert len(water_rois) == 2
        for item in water_rois:
            assert os.path.exists(item["config"]["baseline_image_path"])
            assert item["config"]["baseline_captured_at"]
            assert item["config"]["baseline_audit"][-1]["action"] == "capture"
            assert item["config"]["baseline_audit"][-1]["operator"] == "field-user"


def test_bulk_water_leak_baseline_clear_endpoint_clears_selected_cameras():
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
        baseline_path = os.path.join(temp_dir, "baseline.png")
        assert cv2.imwrite(baseline_path, np.zeros((10, 10), dtype=np.uint8))

        camera = main_module.camera_service.get_camera(camera_id)
        camera.rois = [
            main_module.CameraROI(
                id="water-1",
                name="Pump Floor",
                type="water_leak",
                x=10,
                y=20,
                width=30,
                height=40,
                enabled=True,
                config={
                    "diff_threshold": 18,
                    "change_ratio_threshold": 0.25,
                    "alarm_severity": "critical",
                    "baseline_image_path": baseline_path,
                    "baseline_captured_at": "2026-04-29T10:30:00",
                    "baseline_audit": [
                        {"action": "capture", "at": "2026-04-29T10:30:00", "operator": "field-user", "status": "success"}
                    ],
                },
            )
        ]
        main_module.camera_service.update_camera(camera)

        response = client.post(
            "/api/cameras/bulk/water-leak-baselines/clear",
            json={"camera_ids": [camera_id, "missing-camera"], "operator": "ops-user"},
        )

        assert response.status_code == 200
        body = response.json()
        assert body["requested"] == 2
        assert body["processed"] == 1
        assert body["failed"] == 1
        assert body["items"][0]["cleared"] == 1
        assert body["items"][0]["operator"] == "ops-user"
        assert body["items"][1]["status"] == "failed"
        assert body["items"][1]["reason"] == "camera not found"
        assert os.path.exists(baseline_path) is False

        fetched = client.get(f"/api/cameras/{camera_id}")
        assert fetched.status_code == 200
        water_roi = next(item for item in fetched.json().get("rois", []) if item.get("id") == "water-1")
        assert "baseline_image_path" not in water_roi["config"]
        assert "baseline_captured_at" not in water_roi["config"]
        assert water_roi["config"]["baseline_audit"][-1]["action"] == "clear"
        assert water_roi["config"]["baseline_audit"][-1]["operator"] == "ops-user"


def test_bulk_water_leak_commissioning_summary_endpoint_returns_roi_statuses():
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

        created_ready = client.post("/api/cameras", json={"name": "ready-cam", "ip": "1.1.1.1", "room": "pump"})
        created_pending = client.post("/api/cameras", json={"name": "pending-cam", "ip": "1.1.1.2", "room": "pump"})
        assert created_ready.status_code == 200
        assert created_pending.status_code == 200
        ready_id = created_ready.json()["id"]
        pending_id = created_pending.json()["id"]

        ready_baseline = os.path.join(temp_dir, "ready-baseline.png")
        assert cv2.imwrite(ready_baseline, np.zeros((10, 10), dtype=np.uint8))

        ready_camera = main_module.camera_service.get_camera(ready_id)
        ready_camera.rois = [
            main_module.CameraROI(
                id="water-ready",
                name="Ready ROI",
                type="water_leak",
                x=10,
                y=20,
                width=30,
                height=40,
                enabled=True,
                config={
                    "diff_threshold": 18,
                    "change_ratio_threshold": 0.25,
                    "alarm_severity": "critical",
                    "baseline_image_path": ready_baseline,
                    "baseline_captured_at": "2026-04-29T10:30:00",
                    "baseline_audit": [
                        {"action": "capture", "at": "2026-04-29T10:30:00", "operator": "field-user", "status": "success"}
                    ],
                },
            )
        ]
        main_module.camera_service.update_camera(ready_camera)

        pending_camera = main_module.camera_service.get_camera(pending_id)
        pending_camera.rois = [
            main_module.CameraROI(
                id="water-pending",
                name="Pending ROI",
                type="water_leak",
                x=1,
                y=2,
                width=3,
                height=4,
                enabled=True,
                config={
                    "diff_threshold": 20,
                    "change_ratio_threshold": 0.12,
                    "alarm_severity": "warning",
                },
            )
        ]
        main_module.camera_service.update_camera(pending_camera)

        response = client.post(
            "/api/cameras/bulk/water-leak-commissioning-summary",
            json={"camera_ids": [ready_id, pending_id]},
        )

        assert response.status_code == 200
        body = response.json()
        assert body["requested"] == 2
        assert body["processed"] == 2
        assert body["failed"] == 0
        assert body["items"][0]["ready_roi_count"] == 1
        assert body["items"][0]["pending_roi_count"] == 0
        assert body["items"][0]["rois"][0]["baseline_status"] == "captured"
        assert body["items"][0]["rois"][0]["last_audit"]["action"] == "capture"
        assert body["items"][1]["ready_roi_count"] == 0
        assert body["items"][1]["pending_roi_count"] == 1
        assert body["items"][1]["rois"][0]["baseline_status"] == "missing"
