from datetime import datetime

from backend.core.gateway_adapter import HttpJsonGatewayAdapter, ModbusTcpGatewayAdapter


def test_gateway_protocol_catalog_includes_templates(client):
    response = client.get("/api/gateway-protocols")
    assert response.status_code == 200
    items = response.json()["items"]
    http_json = next(item for item in items if item["key"] == "http-json")
    modbus = next(item for item in items if item["key"] == "modbus-tcp")

    assert "config_template" in http_json
    assert "config_template" in modbus
    assert "register_map" in modbus["config_template"]


def test_gateway_connection_test_endpoint_uses_adapter(monkeypatch, client):
    gateway_response = client.post("/api/gateways", json={
        "name": "Modbus Test Gateway",
        "device_type": "modbus",
        "protocol_type": "modbus-tcp",
        "ip": "192.168.1.40"
    })
    assert gateway_response.status_code == 200
    gateway_id = gateway_response.json()["id"]

    monkeypatch.setattr(ModbusTcpGatewayAdapter, "test_connection", lambda self, gateway: {"ok": True, "detail": "connected"})

    response = client.post(f"/api/gateways/{gateway_id}/test-connection")
    assert response.status_code == 200
    assert response.json()["ok"] is True
    assert response.json()["detail"] == "connected"

    detail_response = client.get(f"/api/gateways/{gateway_id}")
    assert detail_response.status_code == 200
    detail = detail_response.json()
    assert detail["last_connection_test_at"] is not None
    assert detail["last_connection_test_status"] == "success"
    assert detail["last_connection_test_message"] == "connected"


def test_gateway_poll_endpoint_persists_last_poll_result(monkeypatch, client):
    gateway_response = client.post("/api/gateways", json={
        "name": "Modbus Poll Result Gateway",
        "device_type": "modbus",
        "protocol_type": "modbus-tcp",
        "ip": "192.168.1.41",
        "protocol_config": {
            "register_map": [
                {
                    "device_serial": "MODBUS-POLL-1",
                    "name": "Poll Sensor",
                    "sensor_type": "temperature",
                    "register": "40001",
                    "scale": 0.1
                }
            ]
        }
    })
    gateway_id = gateway_response.json()["id"]

    monkeypatch.setattr(ModbusTcpGatewayAdapter, "_read_register_values", lambda self, gateway: {"40001": 315})

    response = client.post(f"/api/gateways/{gateway_id}/poll")
    assert response.status_code == 200

    gateways = client.get("/api/gateways").json()
    gateway = next(item for item in gateways if item["id"] == gateway_id)
    assert gateway["last_poll_at"] is not None
    assert gateway["last_poll_status"] == "success"
    assert gateway["last_poll_message"]
