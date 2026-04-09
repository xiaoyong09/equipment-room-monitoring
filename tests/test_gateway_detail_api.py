def test_gateway_detail_endpoint_returns_poll_metadata(client, monkeypatch):
    gateway_response = client.post("/api/gateways", json={
        "name": "Modbus Detail Gateway",
        "device_type": "modbus",
        "protocol_type": "modbus-tcp",
        "ip": "192.168.1.50",
        "protocol_config": {
            "register_map": [
                {
                    "device_serial": "MODBUS-DETAIL-1",
                    "name": "Detail Sensor",
                    "sensor_type": "temperature",
                    "register": "40001",
                    "scale": 0.1
                }
            ]
        }
    })
    gateway_id = gateway_response.json()["id"]

    from backend.core.gateway_adapter import ModbusTcpGatewayAdapter
    monkeypatch.setattr(ModbusTcpGatewayAdapter, "_read_register_values", lambda self, gateway: {"40001": 300})

    client.post(f"/api/gateways/{gateway_id}/poll")
    detail_response = client.get(f"/api/gateways/{gateway_id}")

    assert detail_response.status_code == 200
    body = detail_response.json()
    assert body["last_poll_at"] is not None
    assert body["last_poll_status"] == "success"
    assert body["last_poll_message"]
    assert body["consecutive_poll_failures"] == 0


def test_gateway_detail_endpoint_returns_poll_event_summary(client, monkeypatch):
    gateway_response = client.post("/api/gateways", json={
        "name": "Gateway Summary",
        "device_type": "modbus",
        "protocol_type": "modbus-tcp",
        "ip": "192.168.1.51",
        "protocol_config": {
            "register_map": [
                {
                    "device_serial": "MODBUS-SUMMARY-1",
                    "name": "Summary Sensor",
                    "sensor_type": "temperature",
                    "register": "40001",
                    "scale": 0.1
                }
            ]
        }
    })
    gateway_id = gateway_response.json()["id"]

    from backend.core.gateway_adapter import ModbusTcpGatewayAdapter
    monkeypatch.setattr(ModbusTcpGatewayAdapter, "_read_register_values", lambda self, gateway: {"40001": 300})
    monkeypatch.setattr(ModbusTcpGatewayAdapter, "test_connection", lambda self, gateway: {"ok": False, "detail": "timeout"})

    client.post(f"/api/gateways/{gateway_id}/poll")
    client.post(f"/api/gateways/{gateway_id}/test-connection")

    detail_response = client.get(f"/api/gateways/{gateway_id}")

    assert detail_response.status_code == 200
    body = detail_response.json()
    assert body["poll_event_summary"]["total"] >= 2
    assert body["poll_event_summary"]["success"] >= 1
    assert body["poll_event_summary"]["error"] >= 1
