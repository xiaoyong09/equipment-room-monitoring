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

    monkeypatch.setattr(ModbusTcpGatewayAdapter, "_read_register_values", lambda self, gateway: {"40001": 261})

    poll_response = client.post(f"/api/gateways/{gateway_id}/poll")
    assert poll_response.status_code == 200
    payload = poll_response.json()
    assert payload["processed"]["sensor_reports"] == 1

    sensors = client.get("/api/sensors", params={"gateway_id": gateway_id}).json()
    assert len(sensors) == 1
    assert sensors[0]["current_value"] == 26.1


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

    monkeypatch.setattr(ModbusTcpGatewayAdapter, "_read_register_values", lambda self, gw: {"40001": 245})

    result = gateway_service.poll_due_gateways()
    sensors = db.get_all_sensors(gateway_id=gateway.id)

    assert result["polled"] == 1
    assert len(sensors) == 1
    assert sensors[0].current_value == 24.5
