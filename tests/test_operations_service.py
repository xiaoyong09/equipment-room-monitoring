from datetime import datetime, timedelta
from pathlib import Path

import main
from backend.models.alarm import AlarmType
from backend.models.camera import Camera, CameraStatus
from backend.models.config import SystemConfig
from backend.models.sensor import SensorStatus, SensorType
from backend.services.alarm_service import AlarmService
from backend.services.camera_service import CameraService
from backend.services.database import DatabaseService
from backend.services.operations_service import OperationsService
from backend.services.sensor_service import SensorService
from tests.conftest import wait_for


def test_operations_overview_includes_runtime_health_and_storage(tmp_path):
    db_path = tmp_path / "monitor.db"
    model_path = tmp_path / "model.pt"
    model_path.write_bytes(b"model")

    db = DatabaseService(str(db_path))
    alarm_service = AlarmService(db)
    config = SystemConfig(
        db_path=str(db_path),
        model_path=str(model_path),
        use_gpu=False,
        enable_voice=False,
        enable_push=False,
    )
    camera_service = CameraService(db, alarm_service, system_config=config)
    sensor_service = SensorService(db, alarm_service, system_config=config)

    camera = camera_service.create_camera(
        name="cam-a",
        ip="192.0.2.10",
        room="A01",
        location="rack-1",
        rtsp_url="rtsp://192.0.2.10/live",
    )
    sensor = sensor_service.create_sensor(
        name="temp-a",
        sensor_type=SensorType.TEMPERATURE,
        device_serial="TEMP-001",
        room="A01",
        location="rack-1",
        unit="℃",
    )
    sensor_service.report_value(sensor.id, 25.0, timestamp=datetime.now() - timedelta(minutes=1))

    fake_processor = type(
        "FakeProcessor",
        (),
        {
            "get_stats": lambda self: {
                "frames_read": 120,
                "frames_analyzed": 12,
                "alerts_triggered": 1,
                "uptime": 360,
                "last_frame_at": (datetime.now() - timedelta(seconds=2)).isoformat(),
                "last_analyze_at": (datetime.now() - timedelta(seconds=4)).isoformat(),
                "last_successful_read_at": (datetime.now() - timedelta(seconds=2)).isoformat(),
            }
        },
    )()
    camera_service._processors[camera.id] = fake_processor
    camera.status = CameraStatus.ANALYZING
    db.save_camera(camera)

    service = OperationsService(
        db=db,
        alarm_service=alarm_service,
        camera_service=camera_service,
        sensor_service=sensor_service,
        system_config=config,
        service_started_at=datetime.now() - timedelta(hours=2),
    )

    overview = service.build_overview()

    assert overview["service"]["uptime_seconds"] >= 7200 - 5
    assert overview["storage"]["free_bytes"] > 0
    assert overview["cameras"][0]["last_frame_at"] is not None
    assert overview["cameras"][0]["last_analyze_at"] is not None
    assert overview["sensors"][0]["last_value_time"] is not None


def test_operations_service_creates_offline_and_system_alarms(tmp_path):
    db_path = tmp_path / "monitor.db"
    model_path = tmp_path / "missing-model.pt"
    db = DatabaseService(str(db_path))
    alarm_service = AlarmService(db)
    alarm_service.start()
    config = SystemConfig(
        db_path=str(db_path),
        model_path=str(model_path),
        use_gpu=False,
        enable_voice=False,
        enable_push=False,
        camera_offline_after_seconds=5,
        sensor_offline_after_seconds=5,
        gateway_offline_after_seconds=5,
        disk_free_warning_gb=1024.0,
    )
    camera_service = CameraService(db, alarm_service, system_config=config)
    sensor_service = SensorService(db, alarm_service, system_config=config)

    camera = camera_service.create_camera(
        name="cam-offline",
        ip="192.0.2.11",
        room="A01",
        location="rack-1",
        rtsp_url="rtsp://192.0.2.11/live",
    )
    camera.status = CameraStatus.ANALYZING
    db.save_camera(camera)

    fake_processor = type(
        "FakeProcessor",
        (),
        {
            "get_stats": lambda self: {
                "frames_read": 10,
                "frames_analyzed": 1,
                "alerts_triggered": 0,
                "uptime": 60,
                "last_frame_at": (datetime.now() - timedelta(seconds=20)).isoformat(),
                "last_analyze_at": (datetime.now() - timedelta(seconds=20)).isoformat(),
                "last_successful_read_at": (datetime.now() - timedelta(seconds=20)).isoformat(),
            }
        },
    )()
    camera_service._processors[camera.id] = fake_processor

    sensor = sensor_service.create_sensor(
        name="temp-offline",
        sensor_type=SensorType.TEMPERATURE,
        device_serial="TEMP-002",
        room="A01",
        location="rack-2",
        unit="℃",
        gateway_id="gw-a",
    )
    sensor.last_value_time = datetime.now() - timedelta(seconds=20)
    sensor.status = SensorStatus.ONLINE
    db.save_sensor(sensor)

    service = OperationsService(
        db=db,
        alarm_service=alarm_service,
        camera_service=camera_service,
        sensor_service=sensor_service,
        system_config=config,
        service_started_at=datetime.now() - timedelta(minutes=10),
    )

    created = service.run_checks()

    assert created >= 4
    alarms = []

    def alarms_created():
        nonlocal alarms
        alarms = db.get_alarms(limit=20)
        return len(alarms) >= 4

    assert wait_for(alarms_created)
    alarm_types = {alarm.alarm_type for alarm in alarms}
    assert AlarmType.CAMERA_OFFLINE in alarm_types
    assert AlarmType.SENSOR_OFFLINE in alarm_types
    assert AlarmType.GATEWAY_OFFLINE in alarm_types
    assert AlarmType.DISK_LOW in alarm_types or AlarmType.SERVICE_ANOMALY in alarm_types

    alarm_service.stop()


def test_operations_overview_endpoint_returns_payload(client):
    response = client.get("/api/operations/overview")
    assert response.status_code == 200
    body = response.json()
    assert "service" in body
    assert "storage" in body
    assert "cameras" in body
    assert "sensors" in body


def test_operations_overview_includes_camera_offline_risk_reason(tmp_path):
    db_path = tmp_path / "monitor.db"
    model_path = tmp_path / "model.pt"
    model_path.write_bytes(b"model")

    db = DatabaseService(str(db_path))
    alarm_service = AlarmService(db)
    config = SystemConfig(
        db_path=str(db_path),
        model_path=str(model_path),
        use_gpu=False,
        enable_voice=False,
        enable_push=False,
        camera_offline_after_seconds=5,
    )
    camera_service = CameraService(db, alarm_service, system_config=config)
    sensor_service = SensorService(db, alarm_service, system_config=config)

    camera = camera_service.create_camera(
        name="cam-risk",
        ip="192.0.2.21",
        room="A01",
        location="rack-3",
        rtsp_url="rtsp://192.0.2.21/live",
    )
    camera.status = CameraStatus.ANALYZING
    db.save_camera(camera)

    fake_processor = type(
        "FakeProcessor",
        (),
        {
            "get_stats": lambda self: {
                "frames_read": 5,
                "frames_analyzed": 1,
                "alerts_triggered": 0,
                "uptime": 60,
                "last_frame_at": (datetime.now() - timedelta(seconds=20)).isoformat(),
                "last_analyze_at": (datetime.now() - timedelta(seconds=12)).isoformat(),
                "last_successful_read_at": (datetime.now() - timedelta(seconds=20)).isoformat(),
            }
        },
    )()
    camera_service._processors[camera.id] = fake_processor

    service = OperationsService(
        db=db,
        alarm_service=alarm_service,
        camera_service=camera_service,
        sensor_service=sensor_service,
        system_config=config,
        service_started_at=datetime.now() - timedelta(minutes=10),
    )

    overview = service.build_overview()

    assert overview["cameras"][0]["is_offline_risk"] is True
    assert overview["cameras"][0]["offline_risk_code"] == "stale_frame"
    assert overview["cameras"][0]["offline_risk_reason"] == "最后一帧距今超过 5 秒"
