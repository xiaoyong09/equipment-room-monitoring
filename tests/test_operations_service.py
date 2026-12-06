from datetime import datetime, timedelta
from pathlib import Path

import main
from backend.models.alarm import AlarmStatus, AlarmType
from backend.models.camera import Camera, CameraROI, CameraStatus
from backend.models.config import SystemConfig
from backend.models.sensor import SensorStatus, SensorType
from backend.services.alarm_service import AlarmService
from backend.services.camera_service import CameraService
from backend.services.database import DatabaseService
from backend.services.gateway_service import GatewayService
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


def test_operations_cycle_runs_health_checks_when_gateway_polling_raises(tmp_path, monkeypatch):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    alarm_service = AlarmService(db)
    config = SystemConfig(backup_path=str(tmp_path / "backups"), enable_voice=False, enable_push=False)
    camera_service = CameraService(db, alarm_service, system_config=config)
    sensor_service = SensorService(db, alarm_service, system_config=config)

    class FailingGatewayService:
        def poll_due_gateways(self):
            raise TimeoutError("one gateway timed out")

    service = OperationsService(
        db=db,
        alarm_service=alarm_service,
        camera_service=camera_service,
        sensor_service=sensor_service,
        gateway_service=FailingGatewayService(),
        system_config=config,
    )
    calls = []
    monkeypatch.setattr(service, "run_checks", lambda: calls.append("checked") or 0)

    service._run_cycle()

    assert calls == ["checked"]


def test_operations_service_deduplicates_and_resolves_sensor_offline_alarm(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    alarm_service = AlarmService(db)
    alarm_service.start()
    config = SystemConfig(
        db_path=str(tmp_path / "monitor.db"),
        model_path=str(tmp_path / "model.pt"),
        sensor_offline_after_seconds=1,
        alarm_cooldown=0,
        disk_free_warning_gb=-1.0,
        enable_voice=False,
        enable_push=False,
    )
    Path(config.model_path).write_bytes(b"model")
    camera_service = CameraService(db, alarm_service, system_config=config)
    sensor_service = SensorService(db, alarm_service, system_config=config)
    sensor = sensor_service.create_sensor(
        name="recovering-sensor",
        sensor_type=SensorType.TEMPERATURE,
        device_serial="RECOVERING-001",
        unit="C",
    )
    sensor.last_value_time = datetime.now() - timedelta(seconds=10)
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

    service.run_checks()
    assert wait_for(lambda: len([item for item in db.get_alarms(limit=20) if item.alarm_type == AlarmType.SENSOR_OFFLINE]) == 1)
    service.run_checks()
    assert wait_for(lambda: len([item for item in db.get_alarms(limit=20) if item.alarm_type == AlarmType.SENSOR_OFFLINE]) == 1)

    sensor_service.report_value(sensor.id, 22.0)
    service.run_checks()

    assert wait_for(
        lambda: all(
            item.status == AlarmStatus.RESOLVED
            for item in db.get_alarms(limit=20)
            if item.alarm_type == AlarmType.SENSOR_OFFLINE
        )
    )
    alarm_service.stop()


def test_operations_service_deduplicates_unresolved_service_anomaly_alarms(tmp_path):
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
        alarm_cooldown=0,
        disk_free_warning_gb=-1.0,
    )
    camera_service = CameraService(db, alarm_service, system_config=config)
    sensor_service = SensorService(db, alarm_service, system_config=config)
    service = OperationsService(
        db=db,
        alarm_service=alarm_service,
        camera_service=camera_service,
        sensor_service=sensor_service,
        system_config=config,
        service_started_at=datetime.now() - timedelta(minutes=10),
    )

    assert service.run_checks() >= 1
    assert wait_for(lambda: len([alarm for alarm in db.get_alarms(limit=20) if alarm.alarm_type == AlarmType.SERVICE_ANOMALY]) == 1)

    assert service.run_checks() >= 0
    assert wait_for(lambda: len([alarm for alarm in db.get_alarms(limit=20) if alarm.alarm_type == AlarmType.SERVICE_ANOMALY]) == 1)

    alarms = [alarm for alarm in db.get_alarms(limit=20) if alarm.alarm_type == AlarmType.SERVICE_ANOMALY]
    assert len(alarms) == 1

    alarm_service.stop()


def test_operations_overview_does_not_mark_heartbeat_only_sensor_as_offline_risk(tmp_path):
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
        sensor_offline_after_seconds=300,
        gateway_offline_after_seconds=300,
    )
    sensor_service = SensorService(db, alarm_service, system_config=config)
    gateway_service = GatewayService(db, sensor_service=sensor_service, system_config=config)

    gateway = gateway_service.create_gateway(
        name="gw-heartbeat-only",
        device_type="modbus",
        protocol_type="modbus-tcp",
        ip="192.168.1.41",
        room="A01",
    )
    gateway.status = "online"
    gateway.last_seen = datetime.now()
    gateway.last_poll_at = datetime.now()
    gateway.last_poll_status = "warning"
    gateway.last_poll_message = "Processed 0 sensor reports."
    db.save_gateway(gateway)

    sensor = sensor_service.create_sensor(
        name="temp-heartbeat-only",
        sensor_type=SensorType.TEMPERATURE,
        device_serial="TEMP-HEARTBEAT-ONLY",
        room="A01",
        location="rack-3",
        unit="C",
        gateway_id=gateway.id,
    )

    service = OperationsService(
        db=db,
        alarm_service=alarm_service,
        camera_service=CameraService(db, alarm_service, system_config=config),
        sensor_service=sensor_service,
        gateway_service=gateway_service,
        system_config=config,
    )

    overview = service.build_overview()
    sensor_entry = next(item for item in overview["sensors"] if item["id"] == sensor.id)

    assert sensor_entry["is_offline_risk"] is False
    assert sensor_entry["offline_risk_code"] == "commissioning"


def test_operations_overview_endpoint_returns_payload(client):
    response = client.get("/api/operations/overview")
    assert response.status_code == 200
    body = response.json()
    assert "service" in body
    assert "storage" in body
    assert "cameras" in body
    assert "sensors" in body


def test_water_acceptance_overview_prefers_file_missing_baseline_for_remediation_target(tmp_path):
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

    missing_camera = camera_service.create_camera(
        name="pump-missing",
        ip="192.0.2.41",
        room="pump-room-a",
        location="north",
        rtsp_url="rtsp://192.0.2.41/live",
        config={"detect_types": ["water_leak"]},
    )
    file_missing_camera = camera_service.create_camera(
        name="pump-file-missing",
        ip="192.0.2.42",
        room="pump-room-a",
        location="center",
        rtsp_url="rtsp://192.0.2.42/live",
        config={"detect_types": ["water_leak"]},
    )
    no_roi_camera = camera_service.create_camera(
        name="pump-no-roi",
        ip="192.0.2.43",
        room="pump-room-a",
        location="south",
        rtsp_url="rtsp://192.0.2.43/live",
        config={"detect_types": ["water_leak"]},
    )

    missing_camera.rois = [
        CameraROI(
            id="water-missing",
            name="Drain Missing",
            type="water_leak",
            x=10,
            y=20,
            width=40,
            height=50,
            enabled=True,
            config={"diff_threshold": 20, "change_ratio_threshold": 0.12, "alarm_severity": "warning"},
        )
    ]
    camera_service.update_camera(missing_camera)

    file_missing_camera.rois = [
        CameraROI(
            id="water-file-missing",
            name="Drain File Missing",
            type="water_leak",
            x=15,
            y=25,
            width=45,
            height=55,
            enabled=True,
            config={
                "diff_threshold": 18,
                "change_ratio_threshold": 0.2,
                "alarm_severity": "critical",
                "baseline_image_path": str(tmp_path / "missing-baseline.png"),
                "baseline_captured_at": "2026-04-30T08:00:00",
            },
        )
    ]
    camera_service.update_camera(file_missing_camera)

    service = OperationsService(
        db=db,
        alarm_service=alarm_service,
        camera_service=camera_service,
        sensor_service=sensor_service,
        system_config=config,
        service_started_at=datetime.now() - timedelta(minutes=5),
    )

    overview = service.build_overview()
    room_entry = overview["water_acceptance"]["rooms"][0]

    assert room_entry["room_name"] == "pump-room-a"
    assert room_entry["acceptance_state"] == "baseline_pending"
    assert room_entry["remediation_target"] == {
        "camera_id": file_missing_camera.id,
        "camera_name": "pump-file-missing",
        "roi_id": "water-file-missing",
        "roi_name": "Drain File Missing",
        "roi_type": "water_leak",
        "issue_code": "baseline_file_missing",
        "issue_label": "基线文件缺失",
        "room_name": "pump-room-a",
    }
    assert room_entry["remediation_targets"] == [
        {
            "camera_id": file_missing_camera.id,
            "camera_name": "pump-file-missing",
            "roi_id": "water-file-missing",
            "roi_name": "Drain File Missing",
            "roi_type": "water_leak",
            "issue_code": "baseline_file_missing",
            "issue_label": "基线文件缺失",
            "room_name": "pump-room-a",
        },
        {
            "camera_id": missing_camera.id,
            "camera_name": "pump-missing",
            "roi_id": "water-missing",
            "roi_name": "Drain Missing",
            "roi_type": "water_leak",
            "issue_code": "baseline_missing",
            "issue_label": "待采集基线",
            "room_name": "pump-room-a",
        },
        {
            "camera_id": no_roi_camera.id,
            "camera_name": "pump-no-roi",
            "roi_id": "",
            "roi_name": "",
            "roi_type": "water_leak",
            "issue_code": "no_roi",
            "issue_label": "未配置积水 ROI",
            "room_name": "pump-room-a",
        },
    ]


def test_water_acceptance_overview_marks_report_refresh_needed_after_room_activity(tmp_path):
    db_path = tmp_path / "monitor.db"
    model_path = tmp_path / "model.pt"
    log_path = tmp_path / "logs"
    model_path.write_bytes(b"model")

    db = DatabaseService(str(db_path))
    alarm_service = AlarmService(db)
    config = SystemConfig(
        db_path=str(db_path),
        model_path=str(model_path),
        log_path=str(log_path),
        use_gpu=False,
        enable_voice=False,
        enable_push=False,
    )
    camera_service = CameraService(db, alarm_service, system_config=config)
    sensor_service = SensorService(db, alarm_service, system_config=config)

    baseline_path = tmp_path / "baseline.png"
    baseline_path.write_bytes(b"baseline")
    baseline_captured_at = (datetime.now() - timedelta(minutes=10)).isoformat()
    camera = camera_service.create_camera(
        name="pump-ready",
        ip="192.0.2.51",
        room="pump-room-b",
        location="north",
        rtsp_url="rtsp://192.0.2.51/live",
        config={"detect_types": ["water_leak"]},
    )
    camera.rois = [
        CameraROI(
            id="water-ready",
            name="Drain Ready",
            type="water_leak",
            x=10,
            y=20,
            width=40,
            height=50,
            enabled=True,
                config={
                    "diff_threshold": 20,
                    "change_ratio_threshold": 0.12,
                    "alarm_severity": "warning",
                    "baseline_image_path": str(baseline_path),
                    "baseline_captured_at": baseline_captured_at,
                },
            )
        ]
    camera_service.update_camera(camera)

    saved_report = camera_service.save_water_leak_acceptance_report(
        {
            "report_type": "water_leak_acceptance",
            "checked_at": "2026-04-30T08:10:00",
            "overall_status": "pass",
            "metadata": {
                "report_name": "pump-room-b-pass",
                "room_name": "pump-room-b",
                "operator": "field-user",
                "reviewer": "qa-user",
                "notes": "",
            },
            "summary": {
                "selected_camera_count": 1,
                "total_roi_count": 1,
                "captured_roi_count": 1,
                "pending_roi_count": 0,
                "file_missing_count": 0,
                "disabled_roi_count": 0,
                "no_roi_camera_count": 0,
            },
            "commissioning_summary": {
                "requested": 1,
                "processed": 1,
                "failed": 0,
                "items": [],
            },
            "checklist": [
                {"id": "dry_baseline", "label": "Dry baseline captured", "status": "pass", "note": ""},
                {"id": "wet_alarm", "label": "Wet sample alarm verified", "status": "pass", "note": ""},
                {"id": "dry_recovery", "label": "Dry recovery verified", "status": "pass", "note": ""},
            ],
        }
    )
    assert saved_report["overall_status"] == "pass"

    refreshed_camera = camera_service.get_camera(camera.id)
    refreshed_camera.rois = [
        CameraROI(
            id="water-ready",
            name="Drain Ready",
            type="water_leak",
            x=10,
            y=20,
            width=40,
            height=50,
            enabled=True,
            config={
                "diff_threshold": 24,
                "change_ratio_threshold": 0.12,
                "alarm_severity": "warning",
                "baseline_image_path": str(baseline_path),
                "baseline_captured_at": baseline_captured_at,
            },
        )
    ]
    camera_service.update_camera(refreshed_camera)

    service = OperationsService(
        db=db,
        alarm_service=alarm_service,
        camera_service=camera_service,
        sensor_service=sensor_service,
        system_config=config,
        service_started_at=datetime.now() - timedelta(minutes=5),
    )

    overview = service.build_overview()
    room_entry = overview["water_acceptance"]["rooms"][0]

    assert overview["water_acceptance"]["summary"]["report_stale_count"] == 1
    assert room_entry["room_name"] == "pump-room-b"
    assert room_entry["report_status"] == "pass"
    assert room_entry["acceptance_state"] == "pass"
    assert room_entry["report_freshness"] == "stale"
    assert room_entry["report_needs_refresh"] is True
    assert room_entry["latest_room_activity_at"]
    assert room_entry["latest_saved_at"]


def test_operations_overview_grants_commissioning_grace_to_new_offline_camera(tmp_path):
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

    camera_service.create_camera(
        name="cam-commissioning",
        ip="192.0.2.22",
        room="A02",
        location="new-rack",
        rtsp_url="rtsp://192.0.2.22/live",
    )

    service = OperationsService(
        db=db,
        alarm_service=alarm_service,
        camera_service=camera_service,
        sensor_service=sensor_service,
        system_config=config,
        service_started_at=datetime.now() - timedelta(minutes=2),
    )

    overview = service.build_overview()

    assert overview["cameras"][0]["status"] == "offline"
    assert overview["cameras"][0]["is_offline_risk"] is False
    assert overview["cameras"][0]["offline_risk_code"] == "commissioning"


def test_operations_overview_grants_commissioning_grace_to_heartbeat_gateway_sensor(tmp_path):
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
        sensor_offline_after_seconds=5,
        gateway_offline_after_seconds=5,
    )
    camera_service = CameraService(db, alarm_service, system_config=config)
    sensor_service = SensorService(db, alarm_service, system_config=config)
    gateway_service = GatewayService(db, sensor_service=sensor_service, system_config=config)

    gateway = gateway_service.create_gateway(
        name="field-http-gateway",
        device_type="lora",
        protocol_type="http-json",
        room="A02",
    )
    gateway_service.heartbeat(gateway.id)
    sensor_service.create_sensor(
        name="temp-commissioning",
        sensor_type=SensorType.TEMPERATURE,
        device_serial="TEMP-COMMISSIONING",
        room="A02",
        location="rack-1",
        unit="C",
        gateway_id=gateway.id,
    )

    service = OperationsService(
        db=db,
        alarm_service=alarm_service,
        camera_service=camera_service,
        sensor_service=sensor_service,
        gateway_service=gateway_service,
        system_config=config,
        service_started_at=datetime.now() - timedelta(minutes=2),
    )

    overview = service.build_overview()

    assert overview["sensors"][0]["status"] == "offline"
    assert overview["sensors"][0]["is_offline_risk"] is False
    assert overview["gateways"][0]["is_offline_risk"] is False
    assert overview["offline_risks"]["sensor_count"] == 0
    assert overview["offline_risks"]["gateway_count"] == 0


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
