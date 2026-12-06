from backend.core.gateway_adapter import ModbusTcpGatewayAdapter


def test_gateway_poll_history_endpoint_returns_recent_events(monkeypatch, client):
    gateway_response = client.post("/api/gateways", json={
        "name": "History Gateway",
        "device_type": "modbus",
        "protocol_type": "modbus-tcp",
        "ip": "192.168.1.60",
        "protocol_config": {
            "register_map": [
                {
                    "device_serial": "MODBUS-HIST-1",
                    "name": "History Sensor",
                    "sensor_type": "temperature",
                    "register": "40001",
                    "scale": 0.1
                }
            ]
        }
    })
    gateway_id = gateway_response.json()["id"]

    monkeypatch.setattr(
        ModbusTcpGatewayAdapter,
        "_read_register_values_with_details",
        lambda self, gateway: (
            {"40001": 278},
            {
                "batch_count": 1,
                "successful_batch_count": 1,
                "failed_batch_count": 0,
                "failed_unit_ids": [],
                "batch_errors": [],
            },
        ),
    )

    client.post(f"/api/gateways/{gateway_id}/poll")
    history_response = client.get(f"/api/gateways/{gateway_id}/poll-events")

    assert history_response.status_code == 200
    items = history_response.json()["items"]
    assert len(items) >= 1
    assert items[0]["event_type"] == "poll"
    assert items[0]["status"] == "success"


def test_gateway_connection_test_persists_history_event(monkeypatch, client):
    gateway_response = client.post("/api/gateways", json={
        "name": "Test History Gateway",
        "device_type": "modbus",
        "protocol_type": "modbus-tcp",
        "ip": "192.168.1.61"
    })
    gateway_id = gateway_response.json()["id"]

    monkeypatch.setattr(ModbusTcpGatewayAdapter, "test_connection", lambda self, gateway: {"ok": False, "detail": "timeout"})

    client.post(f"/api/gateways/{gateway_id}/test-connection")
    history_response = client.get(f"/api/gateways/{gateway_id}/poll-events")

    assert history_response.status_code == 200
    items = history_response.json()["items"]
    assert len(items) >= 1
    assert items[0]["event_type"] == "connection_test"
    assert items[0]["status"] == "error"
    assert items[0]["message"] == "timeout"


def test_gateway_poll_history_supports_pagination_and_filters(monkeypatch, client):
    gateway_response = client.post("/api/gateways", json={
        "name": "Filter Gateway",
        "device_type": "modbus",
        "protocol_type": "modbus-tcp",
        "ip": "192.168.1.62",
        "protocol_config": {
            "register_map": [
                {
                    "device_serial": "MODBUS-FILTER-1",
                    "name": "Filter Sensor",
                    "sensor_type": "temperature",
                    "register": "40001",
                    "scale": 0.1
                }
            ]
        }
    })
    gateway_id = gateway_response.json()["id"]

    monkeypatch.setattr(
        ModbusTcpGatewayAdapter,
        "_read_register_values_with_details",
        lambda self, gateway: (
            {"40001": 278},
            {
                "batch_count": 1,
                "successful_batch_count": 1,
                "failed_batch_count": 0,
                "failed_unit_ids": [],
                "batch_errors": [],
            },
        ),
    )
    monkeypatch.setattr(ModbusTcpGatewayAdapter, "test_connection", lambda self, gateway: {"ok": False, "detail": "timeout"})

    client.post(f"/api/gateways/{gateway_id}/poll")
    client.post(f"/api/gateways/{gateway_id}/test-connection")

    filtered = client.get(
        f"/api/gateways/{gateway_id}/poll-events",
        params={"page": 1, "page_size": 1, "status": "error", "event_type": "connection_test"},
    )

    assert filtered.status_code == 200
    body = filtered.json()
    assert body["total"] == 1
    assert body["page"] == 1
    assert body["page_size"] == 1
    assert len(body["items"]) == 1
    assert body["items"][0]["event_type"] == "connection_test"
    assert body["items"][0]["status"] == "error"
