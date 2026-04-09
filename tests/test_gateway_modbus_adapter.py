from datetime import datetime
import struct

from backend.core.gateway_adapter import ModbusTcpGatewayAdapter
from backend.models.sensor import SensorGateway


def test_gateway_protocol_catalog_includes_modbus_tcp(client):
    response = client.get("/api/gateway-protocols")
    assert response.status_code == 200
    items = response.json()["items"]
    assert any(item["key"] == "modbus-tcp" for item in items)


def test_gateway_modbus_tcp_ingest_maps_registers_to_sensor_values(client):
    gateway_response = client.post("/api/gateways", json={
        "name": "Modbus Gateway",
        "device_type": "modbus",
        "protocol_type": "modbus-tcp",
        "protocol_config": {
            "register_map": [
                {
                    "device_serial": "MODBUS-TEMP-1",
                    "name": "Modbus 温度",
                    "sensor_type": "temperature",
                    "room": "A01",
                    "location": "rack-1",
                    "unit": "℃",
                    "register": "40001",
                    "scale": 0.1
                }
            ]
        }
    })
    assert gateway_response.status_code == 200
    gateway_id = gateway_response.json()["id"]

    ingest_response = client.post(f"/api/gateways/{gateway_id}/ingest", json={
        "reported_at": datetime.now().isoformat(),
        "registers": {
            "40001": 253
        }
    })

    assert ingest_response.status_code == 200
    body = ingest_response.json()
    assert body["processed"]["sensor_reports"] == 1

    sensors = client.get("/api/sensors", params={"gateway_id": gateway_id}).json()
    assert len(sensors) == 1
    assert sensors[0]["device_serial"] == "MODBUS-TEMP-1"
    assert sensors[0]["current_value"] == 25.3


def test_modbus_tcp_ingest_supports_float32_with_register_combination():
    adapter = ModbusTcpGatewayAdapter()
    encoded = struct.pack(">f", 25.5)
    high_word, low_word = struct.unpack(">HH", encoded)
    gateway = SensorGateway(
        id="gw-float",
        name="gw-float",
        device_type="modbus",
        protocol_type="modbus-tcp",
        protocol_config={
            "register_map": [
                {
                    "device_serial": "MODBUS-FLOAT-1",
                    "name": "Float Sensor",
                    "sensor_type": "temperature",
                    "registers": ["40001", "40002"],
                    "data_type": "float32",
                    "precision": 2,
                }
            ]
        },
    )

    parsed = adapter.ingest(gateway, {"registers": {"40001": high_word, "40002": low_word}})

    assert parsed["sensors"][0]["value"] == 25.5


def test_modbus_tcp_ingest_supports_word_swapped_float32():
    adapter = ModbusTcpGatewayAdapter()
    encoded = struct.pack(">f", 12.25)
    high_word, low_word = struct.unpack(">HH", encoded)
    gateway = SensorGateway(
        id="gw-swap",
        name="gw-swap",
        device_type="modbus",
        protocol_type="modbus-tcp",
        protocol_config={
            "register_map": [
                {
                    "device_serial": "MODBUS-SWAP-1",
                    "name": "Swap Sensor",
                    "sensor_type": "temperature",
                    "register": "40001",
                    "quantity": 2,
                    "data_type": "float32",
                    "word_order": "little",
                    "precision": 2,
                }
            ]
        },
    )

    parsed = adapter.ingest(gateway, {"registers": {"40001": low_word, "40002": high_word}})

    assert parsed["sensors"][0]["value"] == 12.25
