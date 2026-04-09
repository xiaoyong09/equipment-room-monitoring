from datetime import datetime


def test_gateway_http_json_ingest_updates_gateway_and_sensor(client):
    gateway_response = client.post("/api/gateways", json={
        "name": "网关HTTP",
        "device_type": "lora",
        "protocol_type": "http-json",
        "room": "A01"
    })
    assert gateway_response.status_code == 200
    gateway_id = gateway_response.json()["id"]

    ingest_response = client.post(f"/api/gateways/{gateway_id}/ingest", json={
        "reported_at": datetime.now().isoformat(),
        "sensors": [
            {
                "device_serial": "TEMP-JSON-1",
                "name": "温度传感器JSON",
                "sensor_type": "temperature",
                "room": "A01",
                "location": "rack-1",
                "unit": "℃",
                "value": 26.5
            }
        ]
    })

    assert ingest_response.status_code == 200
    body = ingest_response.json()
    assert body["gateway"]["id"] == gateway_id
    assert body["processed"]["sensor_reports"] == 1

    gateways = client.get("/api/gateways").json()
    sensors = client.get("/api/sensors", params={"gateway_id": gateway_id}).json()

    assert gateways[0]["last_seen"] is not None
    assert len(sensors) == 1
    assert sensors[0]["current_value"] == 26.5


def test_gateway_protocol_catalog_endpoint_exists(client):
    response = client.get("/api/gateway-protocols")
    assert response.status_code == 200
    body = response.json()
    assert any(item["key"] == "http-json" for item in body["items"])
