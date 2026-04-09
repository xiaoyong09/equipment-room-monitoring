from datetime import datetime, timedelta

import main


def test_gateway_crud_and_heartbeat_endpoint(client):
    create_response = client.post("/api/gateways", json={
        "name": "网关A",
        "device_type": "lora",
        "ip": "192.168.1.20",
        "room": "A01"
    })
    assert create_response.status_code == 200
    gateway_id = create_response.json()["id"]

    heartbeat_response = client.post(f"/api/gateways/{gateway_id}/heartbeat", json={})
    assert heartbeat_response.status_code == 200

    list_response = client.get("/api/gateways")
    assert list_response.status_code == 200
    gateways = list_response.json()
    assert len(gateways) == 1
    assert gateways[0]["id"] == gateway_id
    assert gateways[0]["last_seen"] is not None


def test_operations_overview_uses_registered_gateway_last_seen(client):
    gateway_response = client.post("/api/gateways", json={
        "name": "网关B",
        "device_type": "lora",
        "ip": "192.168.1.21",
        "room": "A02"
    })
    assert gateway_response.status_code == 200
    gateway_id = gateway_response.json()["id"]

    gateway = main.gateway_service.get_gateway(gateway_id)
    gateway.last_seen = datetime.now() - timedelta(seconds=10)
    main.gateway_service.update_gateway(gateway)

    overview = client.get("/api/operations/overview")
    assert overview.status_code == 200
    body = overview.json()
    assert any(item["id"] == gateway_id for item in body["gateways"])
