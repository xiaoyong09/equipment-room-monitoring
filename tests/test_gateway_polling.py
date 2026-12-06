from datetime import datetime

from backend.services.gateway_service import GatewayService
from backend.services.sensor_service import SensorService
from backend.services.database import DatabaseService
from backend.services.alarm_service import AlarmService
from backend.models.config import SystemConfig
from backend.core.gateway_adapter import ModbusTcpGatewayAdapter


def test_gateway_poll_endpoint_reads_modbus_values(client, monkeypatch):
    gateway_response = client.post("/api/gateways", json={
        "name": "Modbus Poll Gateway",
        "device_type": "modbus",
        "protocol_type": "modbus-tcp",
        "ip": "192.168.1.30",
        "protocol_config": {
            "register_map": [
                {
                    "device_serial": "MODBUS-TEMP-2",
                    "name": "Modbus Poll 温度",
                    "sensor_type": "temperature",
                    "register": "40001",
                    "scale": 0.1
                }
            ]
        }
    })
    assert gateway_response.status_code == 200
    gateway_id = gateway_response.json()["id"]

    monkeypatch.setattr(
        ModbusTcpGatewayAdapter,
        "_read_register_values_with_details",
        lambda self, gateway: (
            {"40001": 261},
            {
                "batch_count": 1,
                "successful_batch_count": 1,
                "failed_batch_count": 0,
                "failed_unit_ids": [],
                "batch_errors": [],
            },
        ),
    )

    poll_response = client.post(f"/api/gateways/{gateway_id}/poll")
    assert poll_response.status_code == 200
    payload = poll_response.json()
    assert payload["processed"]["sensor_reports"] == 1

    sensors = client.get("/api/sensors", params={"gateway_id": gateway_id}).json()
    assert len(sensors) == 1
    assert sensors[0]["current_value"] == 26.1


def test_gateway_poll_endpoint_rejects_http_json_gateways(client):
    gateway_response = client.post("/api/gateways", json={
        "name": "Passive HTTP Gateway",
        "device_type": "lora",
        "protocol_type": "http-json",
        "room": "A01"
    })
    assert gateway_response.status_code == 200
    gateway_id = gateway_response.json()["id"]

    poll_response = client.post(f"/api/gateways/{gateway_id}/poll")

    assert poll_response.status_code == 400
    assert "主动轮询" in poll_response.json()["detail"]


def test_gateway_service_poll_due_gateways_updates_registered_modbus_gateways(monkeypatch, tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    alarm_service = AlarmService(db)
    config = SystemConfig(
        db_path=str(tmp_path / "monitor.db"),
        model_path=str(tmp_path / "model.pt"),
        enable_voice=False,
        enable_push=False,
        gateway_poll_interval_seconds=1,
    )
    sensor_service = SensorService(db, alarm_service, system_config=config)
    gateway_service = GatewayService(db, sensor_service=sensor_service)
    gateway = gateway_service.create_gateway(
        name="poll-gw",
        device_type="modbus",
        protocol_type="modbus-tcp",
        ip="192.168.1.31",
        protocol_config={
            "register_map": [
                {
                    "device_serial": "MODBUS-TEMP-3",
                    "name": "Modbus Poll 3",
                    "sensor_type": "temperature",
                    "register": "40001",
                    "scale": 0.1
                }
            ]
        }
    )

    monkeypatch.setattr(
        ModbusTcpGatewayAdapter,
        "_read_register_values_with_details",
        lambda self, gw: (
            {"40001": 245},
            {
                "batch_count": 1,
                "successful_batch_count": 1,
                "failed_batch_count": 0,
                "failed_unit_ids": [],
                "batch_errors": [],
            },
        ),
    )

    result = gateway_service.poll_due_gateways()
    sensors = db.get_all_sensors(gateway_id=gateway.id)

    assert result["polled"] == 1
    assert len(sensors) == 1
    assert sensors[0].current_value == 24.5


def test_gateway_service_poll_due_gateways_skips_protocols_without_polling(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    alarm_service = AlarmService(db)
    config = SystemConfig(
        db_path=str(tmp_path / "monitor.db"),
        model_path=str(tmp_path / "model.pt"),
        enable_voice=False,
        enable_push=False,
        gateway_poll_interval_seconds=1,
    )
    sensor_service = SensorService(db, alarm_service, system_config=config)
    gateway_service = GatewayService(db, sensor_service=sensor_service)
    gateway_service.create_gateway(
        name="http-passive-gw",
        device_type="lora",
        protocol_type="http-json",
        room="A01",
    )

    result = gateway_service.poll_due_gateways()

    assert result["polled"] == 0


def test_gateway_poll_marks_zero_sensor_reports_as_data_not_ready(monkeypatch, tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    alarm_service = AlarmService(db)
    config = SystemConfig(
        db_path=str(tmp_path / "monitor.db"),
        model_path=str(tmp_path / "model.pt"),
        enable_voice=False,
        enable_push=False,
    )
    sensor_service = SensorService(db, alarm_service, system_config=config)
    gateway_service = GatewayService(db, sensor_service=sensor_service, system_config=config)
    gateway = gateway_service.create_gateway(
        name="modbus-zero",
        device_type="modbus",
        protocol_type="modbus-tcp",
        ip="192.168.1.40",
        protocol_config={
            "register_map": [
                {
                    "device_serial": "MODBUS-TEMP-ZERO",
                    "name": "Modbus Zero",
                    "sensor_type": "temperature",
                    "register": "40001",
                }
            ]
        },
    )

    monkeypatch.setattr(
        ModbusTcpGatewayAdapter,
        "_read_register_values_with_details",
        lambda self, gw: (
            {},
            {
                "batch_count": 1,
                "successful_batch_count": 1,
                "failed_batch_count": 0,
                "failed_unit_ids": [],
                "batch_errors": [],
            },
        ),
    )

    result = gateway_service.poll_gateway(gateway.id, sensor_service=sensor_service)
    stored_gateway = db.get_gateway(gateway.id)

    assert result["processed"]["sensor_reports"] == 0
    assert result["data_ready"] is False
    assert result["data_ready_code"] == "zero_sensor_reports"
    assert stored_gateway.last_poll_status == "warning"
    assert "0 sensor reports" in stored_gateway.last_poll_message
