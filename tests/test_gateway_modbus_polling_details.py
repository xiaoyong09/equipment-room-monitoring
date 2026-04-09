from backend.core.gateway_adapter import ModbusTcpGatewayAdapter
from backend.models.sensor import SensorGateway


def test_modbus_adapter_groups_contiguous_register_reads():
    adapter = ModbusTcpGatewayAdapter()
    gateway = SensorGateway(
        id="gw-1",
        name="gw",
        device_type="modbus",
        protocol_type="modbus-tcp",
        protocol_config={
            "register_map": [
                {"register": "40001"},
                {"register": "40002"},
                {"register": "40005"},
                {"register": "40006"},
                {"register": "40010"},
            ]
        },
    )

    batches = adapter._build_read_batches(gateway)

    assert batches == [
        {"start_address": 0, "quantity": 2, "register_keys": ["40001", "40002"]},
        {"start_address": 4, "quantity": 2, "register_keys": ["40005", "40006"]},
        {"start_address": 9, "quantity": 1, "register_keys": ["40010"]},
    ]


def test_modbus_adapter_builds_batches_from_multi_register_definitions():
    adapter = ModbusTcpGatewayAdapter()
    gateway = SensorGateway(
        id="gw-combo",
        name="gw-combo",
        device_type="modbus",
        protocol_type="modbus-tcp",
        protocol_config={
            "register_map": [
                {"register": "40001", "quantity": 2, "data_type": "float32"},
                {"register": "40003"},
                {"registers": ["40010", "40011"], "data_type": "uint32"},
            ]
        },
    )

    batches = adapter._build_read_batches(gateway)

    assert batches == [
        {"start_address": 0, "quantity": 3, "register_keys": ["40001", "40002", "40003"]},
        {"start_address": 9, "quantity": 2, "register_keys": ["40010", "40011"]},
    ]


def test_modbus_adapter_retries_batch_reads(monkeypatch):
    adapter = ModbusTcpGatewayAdapter()
    gateway = SensorGateway(
        id="gw-2",
        name="gw2",
        device_type="modbus",
        protocol_type="modbus-tcp",
        protocol_config={
            "register_map": [
                {"register": "40001"},
                {"register": "40002"},
            ],
            "retry_attempts": 2,
        },
    )

    calls = {"count": 0}

    def fake_read_batch(host, port, unit_id, batch, timeout_seconds):
        calls["count"] += 1
        if calls["count"] == 1:
            raise TimeoutError("temporary timeout")
        return {"40001": 123, "40002": 456}

    monkeypatch.setattr(adapter, "_read_batch", fake_read_batch)
    values = adapter._read_register_values(gateway)

    assert calls["count"] == 2
    assert values == {"40001": 123, "40002": 456}


def test_modbus_poll_returns_summary_metadata(monkeypatch):
    adapter = ModbusTcpGatewayAdapter()
    gateway = SensorGateway(
        id="gw-summary",
        name="gw-summary",
        device_type="modbus",
        protocol_type="modbus-tcp",
        protocol_config={
            "register_map": [
                {"register": "40001", "quantity": 2, "data_type": "float32"},
                {"register": "40003", "data_type": "uint16"},
            ]
        },
    )

    monkeypatch.setattr(adapter, "_read_register_values", lambda gateway: {"40001": 16840, "40002": 0, "40003": 7})

    result = adapter.poll(gateway)

    assert result["summary"]["register_count"] == 3
    assert result["summary"]["decoded_item_count"] == 2
    assert result["summary"]["batch_count"] == 1
