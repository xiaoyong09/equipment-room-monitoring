import json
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


def test_gateway_protocol_catalog_reports_polling_capability(client):
    response = client.get("/api/gateway-protocols")
    assert response.status_code == 200

    items = {item["key"]: item for item in response.json()["items"]}

    assert items["http-json"]["polling_supported"] is False
    assert items["modbus-tcp"]["polling_supported"] is True
    assert items["mqtt"]["polling_supported"] is False
    assert items["snmp"]["polling_supported"] is False
    assert items["bacnet"]["polling_supported"] is False


def test_gateway_protocol_reload_endpoint_refreshes_descriptor_catalog(client, tmp_path, monkeypatch):
    from backend.core.gateway_adapter import gateway_adapter_registry

    plugin_dir = tmp_path / "gateway-plugins"
    plugin_dir.mkdir()
    (plugin_dir / "field-protocol.json").write_text(
        json.dumps(
            {
                "key": "field-protocol",
                "label": "Field Protocol",
                "description": "Field gateway protocol package.",
                "config_template": {"host": "127.0.0.1"},
                "enabled": True,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("MONITOR_GATEWAY_PROTOCOL_PLUGIN_DIR", str(plugin_dir))

    try:
        response = client.post("/api/system/gateway-protocols/reload")

        assert response.status_code == 200
        body = response.json()
        assert body["reloaded"] is True
        assert body["summary"]["count"] >= 6
        assert "field-protocol" in body["summary"]["loaded_keys"]

        catalog = client.get("/api/gateway-protocols")
        items = {item["key"]: item for item in catalog.json()["items"]}
        assert items["field-protocol"]["label"] == "Field Protocol"
        assert items["field-protocol"]["runtime_loaded"] is False
    finally:
        gateway_adapter_registry.reload("")


def test_gateway_protocol_validation_endpoint_reports_plugin_package(client, tmp_path, monkeypatch):
    plugin_dir = tmp_path / "gateway-plugins"
    plugin_dir.mkdir()
    (plugin_dir / "field-protocol.json").write_text(
        json.dumps(
            {
                "key": "field-protocol",
                "label": "Field Protocol",
                "description": "Field gateway protocol package.",
                "config_template": {"host": "127.0.0.1"},
                "enabled": True,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("MONITOR_GATEWAY_PROTOCOL_PLUGIN_DIR", str(plugin_dir))

    response = client.get("/api/system/gateway-protocols/validation")

    assert response.status_code == 200
    body = response.json()
    assert body["configured"] is True
    assert body["ok"] is True
    assert body["plugin_dir"] == str(plugin_dir.resolve())
    assert body["manifest_count"] == 1
    assert body["manifests"][0]["key"] == "field-protocol"


def test_gateway_protocol_validation_download_returns_json_report(client, tmp_path, monkeypatch):
    plugin_dir = tmp_path / "gateway-plugins"
    plugin_dir.mkdir()
    (plugin_dir / "broken.json").write_text(json.dumps({"key": "broken"}), encoding="utf-8")
    monkeypatch.setenv("MONITOR_GATEWAY_PROTOCOL_PLUGIN_DIR", str(plugin_dir))

    response = client.get("/api/system/gateway-protocols/validation/download")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    assert "attachment" in response.headers["content-disposition"]
    body = response.json()
    assert body["configured"] is True
    assert body["ok"] is False
    assert body["errors"][0]["manifest"] == "broken.json"


def test_gateway_protocol_validation_endpoint_reports_missing_configuration(client, monkeypatch):
    monkeypatch.delenv("MONITOR_GATEWAY_PROTOCOL_PLUGIN_DIR", raising=False)

    response = client.get("/api/system/gateway-protocols/validation")

    assert response.status_code == 200
    body = response.json()
    assert body["configured"] is False
    assert body["ok"] is False
    assert "not configured" in body["errors"][0]["error"]


def test_create_sensor_with_modbus_mapping_updates_gateway_register_map(client):
    gateway_response = client.post("/api/gateways", json={
        "name": "Modbus Gateway",
        "device_type": "modbus",
        "protocol_type": "modbus-tcp",
        "ip": "192.168.1.40",
        "protocol_config": {
            "register_map": []
        }
    })
    assert gateway_response.status_code == 200
    gateway_id = gateway_response.json()["id"]

    response = client.post("/api/sensors", json={
        "name": "Supply Temperature",
        "sensor_type": "temperature",
        "device_serial": "MODBUS-TEMP-NEW",
        "gateway_id": gateway_id,
        "unit": "C",
        "room": "A01",
        "location": "Cabinet A",
        "modbus_mapping": {
            "register": "40011",
            "quantity": 2,
            "data_type": "float32",
            "word_order": "big",
            "byte_order": "big",
            "scale": 0.1,
            "precision": 1
        }
    })

    assert response.status_code == 200
    created = response.json()
    assert created["device_serial"] == "MODBUS-TEMP-NEW"

    gateway = client.get(f"/api/gateways/{gateway_id}").json()
    register_map = gateway["protocol_config"]["register_map"]

    assert len(register_map) == 1
    assert register_map[0]["device_serial"] == "MODBUS-TEMP-NEW"
    assert register_map[0]["register"] == "40011"
    assert register_map[0]["data_type"] == "float32"
    assert created["modbus_mapping"]["register"] == "40011"
    assert created["modbus_mapping"]["data_type"] == "float32"


def test_system_assets_endpoint_builds_room_hierarchy(client):
    camera_response = client.post("/api/cameras", json={"name": "cam-asset", "ip": "192.0.2.10", "room": "A01", "floor": "1F"})
    assert camera_response.status_code == 200

    sensor_response = client.post("/api/sensors", json={
        "name": "asset-sensor",
        "sensor_type": "temperature",
        "device_serial": "ASSET-SENSOR-1",
        "room": "A01",
        "location": "rack-1",
    })
    assert sensor_response.status_code == 200

    gateway_response = client.post("/api/gateways", json={
        "name": "asset-gateway",
        "device_type": "lora",
        "protocol_type": "http-json",
        "room": "A01",
    })
    assert gateway_response.status_code == 200

    response = client.get("/api/system/assets")
    assert response.status_code == 200
    body = response.json()

    assert body["summary"]["room_count"] >= 1
    site = body["sites"][0]
    room = next(item for item in site["rooms"] if item["room_name"] == "A01")
    assert room["camera_count"] >= 1
    assert room["sensor_count"] >= 1
    assert room["gateway_count"] >= 1


def test_create_sensor_accepts_gateway_ip_and_returns_mapping_payload(client):
    gateway_response = client.post("/api/gateways", json={
        "name": "Field Gateway 01",
        "device_type": "modbus",
        "protocol_type": "modbus-tcp",
        "ip": "192.168.2.39",
        "protocol_config": {
            "register_map": []
        }
    })
    assert gateway_response.status_code == 200

    response = client.post("/api/sensors", json={
        "name": "1号点位温度",
        "sensor_type": "temperature",
        "device_serial": "temp_humi_01_temp",
        "gateway_id": "192.168.2.39",
        "unit": "℃",
        "room": "A01",
        "location": "cabinet-1",
        "modbus_mapping": {
            "register": "40001",
            "quantity": 1,
            "data_type": "int16",
            "scale": 0.1,
            "precision": 1
        }
    })

    assert response.status_code == 200
    created = response.json()
    assert created["gateway_id"] == gateway_response.json()["id"]
    assert created["modbus_mapping"]["register"] == "40001"
    assert created["modbus_mapping"]["scale"] == 0.1


def test_update_sensor_modbus_mapping_rewrites_gateway_register_map(client):
    gateway_response = client.post("/api/gateways", json={
        "name": "Modbus Gateway",
        "device_type": "modbus",
        "protocol_type": "modbus-tcp",
        "ip": "192.168.1.41",
        "protocol_config": {
            "register_map": []
        }
    })
    assert gateway_response.status_code == 200
    gateway_id = gateway_response.json()["id"]

    sensor_response = client.post("/api/sensors", json={
        "name": "Supply Temperature",
        "sensor_type": "temperature",
        "device_serial": "MODBUS-TEMP-EDIT",
        "gateway_id": gateway_id,
        "unit": "℃",
        "room": "A01",
        "location": "Cabinet A",
        "modbus_mapping": {
            "register": "40011",
            "quantity": 1,
            "data_type": "int16",
            "scale": 0.1,
            "precision": 1
        }
    })
    assert sensor_response.status_code == 200
    sensor_id = sensor_response.json()["id"]

    update_response = client.put(f"/api/sensors/{sensor_id}", json={
        "name": "Supply Temperature",
        "sensor_type": "temperature",
        "device_serial": "MODBUS-TEMP-EDIT",
        "gateway_id": "Modbus Gateway",
        "modbus_mapping": {
            "register": "40021",
            "quantity": 2,
            "data_type": "float32",
            "word_order": "little",
            "byte_order": "little",
            "scale": 0.01,
            "precision": 2
        }
    })

    assert update_response.status_code == 200
    updated = update_response.json()
    assert updated["modbus_mapping"]["register"] == "40021"
    assert updated["modbus_mapping"]["data_type"] == "float32"

    gateway = client.get(f"/api/gateways/{gateway_id}").json()
    register_map = gateway["protocol_config"]["register_map"]
    assert len(register_map) == 1
    assert register_map[0]["device_serial"] == "MODBUS-TEMP-EDIT"
    assert register_map[0]["register"] == "40021"
    assert register_map[0]["quantity"] == 2
    assert register_map[0]["word_order"] == "little"
    assert register_map[0]["byte_order"] == "little"


def test_delete_sensor_removes_gateway_register_map_entry(client):
    gateway_response = client.post("/api/gateways", json={
        "name": "Delete Mapping Gateway",
        "device_type": "modbus",
        "protocol_type": "modbus-tcp",
        "ip": "192.168.1.42",
        "protocol_config": {
            "register_map": []
        }
    })
    assert gateway_response.status_code == 200
    gateway_id = gateway_response.json()["id"]

    sensor_response = client.post("/api/sensors", json={
        "name": "Return Temperature",
        "sensor_type": "temperature",
        "device_serial": "MODBUS-TEMP-DELETE",
        "gateway_id": gateway_id,
        "unit": "℃",
        "room": "A01",
        "location": "Cabinet B",
        "modbus_mapping": {
            "register": "40031",
            "quantity": 1,
            "data_type": "int16",
            "scale": 0.1,
            "precision": 1
        }
    })
    assert sensor_response.status_code == 200
    sensor_id = sensor_response.json()["id"]

    delete_response = client.delete(f"/api/sensors/{sensor_id}")
    assert delete_response.status_code == 200

    gateway = client.get(f"/api/gateways/{gateway_id}").json()
    assert gateway["protocol_config"]["register_map"] == []


def test_update_temperature_mapping_does_not_overwrite_humidity_mapping_when_device_serial_is_shared(client):
    gateway_response = client.post("/api/gateways", json={
        "name": "Temp/Humi Shared Gateway",
        "device_type": "modbus",
        "protocol_type": "modbus-tcp",
        "ip": "192.168.1.52",
        "protocol_config": {
            "register_map": []
        }
    })
    assert gateway_response.status_code == 200
    gateway_id = gateway_response.json()["id"]

    temperature_response = client.post("/api/sensors", json={
        "name": "温度",
        "sensor_type": "temperature",
        "device_serial": "TEMP_HUMI_SHARED",
        "gateway_id": gateway_id,
        "modbus_mapping": {
            "register": "40001",
            "quantity": 1,
            "data_type": "int16",
            "scale": 0.1,
            "precision": 1
        }
    })
    assert temperature_response.status_code == 200
    temperature_id = temperature_response.json()["id"]

    humidity_response = client.post("/api/sensors", json={
        "name": "湿度",
        "sensor_type": "humidity",
        "device_serial": "TEMP_HUMI_SHARED",
        "gateway_id": gateway_id,
        "modbus_mapping": {
            "register": "40002",
            "quantity": 1,
            "data_type": "int16",
            "scale": 0.1,
            "precision": 1
        }
    })
    assert humidity_response.status_code == 200
    humidity_id = humidity_response.json()["id"]

    update_response = client.put(f"/api/sensors/{temperature_id}", json={
        "modbus_mapping": {
            "register": "40011",
            "quantity": 1,
            "data_type": "int16",
            "scale": 0.1,
            "precision": 1
        }
    })
    assert update_response.status_code == 200

    gateway = client.get(f"/api/gateways/{gateway_id}").json()
    register_map = gateway["protocol_config"]["register_map"]
    assert len(register_map) == 2

    by_sensor_key = {item["sensor_key"]: item for item in register_map}
    assert by_sensor_key[temperature_id]["register"] == "40011"
    assert by_sensor_key[humidity_id]["register"] == "40002"


def test_gateway_protocol_registry_loads_enabled_manifest_plugins(tmp_path):
    from backend.core.gateway_adapter import GatewayAdapterRegistry

    plugin_dir = tmp_path / "plugins"
    plugin_dir.mkdir(parents=True)
    (plugin_dir / "bacnet-field.json").write_text(
        json.dumps(
            {
                "key": "bacnet-field",
                "label": "BACnet Field",
                "description": "Field manifest plugin",
                "config_template": {"host": "192.168.1.60"},
                "polling_supported": True,
                "polling_hint": "Use field polling",
                "plugin_name": "field-pack",
                "implementation_status": "active",
                "enabled": True,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (plugin_dir / "disabled.json").write_text(
        json.dumps(
            {
                "key": "disabled-protocol",
                "label": "Disabled",
                "enabled": False,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    registry = GatewayAdapterRegistry(plugin_dir=plugin_dir)
    descriptors = {item["key"]: item for item in registry.list_descriptors()}

    assert descriptors["bacnet-field"]["plugin_name"] == "field-pack"
    assert descriptors["bacnet-field"]["implementation_status"] == "active"
    assert descriptors["bacnet-field"]["polling_supported"] is True
    assert descriptors["bacnet-field"]["runtime_loaded"] is False
    assert "disabled-protocol" not in descriptors


def test_gateway_protocol_registry_can_load_runtime_adapter_plugins(tmp_path, monkeypatch):
    from backend.core.gateway_adapter import GatewayAdapterRegistry

    plugin_dir = tmp_path / "plugins"
    plugin_dir.mkdir(parents=True)
    (plugin_dir / "runtime_adapter.py").write_text(
        """
from backend.core.gateway_adapter import BaseGatewayAdapter, GatewayAdapterDescriptor


class RuntimeGatewayAdapter(BaseGatewayAdapter):
    descriptor = GatewayAdapterDescriptor(
        key="placeholder",
        label="Placeholder",
        description="placeholder",
        config_template={},
        polling_supported=False,
    )

    def ingest(self, gateway, payload):
        return {"sensors": payload.get("sensors", [])}

    def poll(self, gateway):
        return {"sensors": []}

    def test_connection(self, gateway):
        return {"ok": True, "detail": "runtime plugin loaded"}
""",
        encoding="utf-8",
    )
    (plugin_dir / "runtime-demo.json").write_text(
        json.dumps(
            {
                "key": "runtime-demo",
                "label": "Runtime Demo",
                "description": "Runtime adapter manifest",
                "config_template": {"endpoint": "demo"},
                "polling_supported": True,
                "polling_hint": "Runtime polling",
                "plugin_name": "runtime-pack",
                "implementation_status": "active",
                "enabled": True,
                "adapter_file": "runtime_adapter.py",
                "adapter_class": "RuntimeGatewayAdapter",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("MONITOR_GATEWAY_PROTOCOL_PLUGIN_ALLOW_CODE", "1")

    registry = GatewayAdapterRegistry(plugin_dir=plugin_dir)
    descriptor = {item["key"]: item for item in registry.list_descriptors()}["runtime-demo"]
    adapter = registry.get("runtime-demo")

    assert descriptor["plugin_name"] == "runtime-pack"
    assert descriptor["runtime_loaded"] is True
    assert descriptor["adapter_file"] == "runtime_adapter.py"
    assert adapter.test_connection(None)["ok"] is True
