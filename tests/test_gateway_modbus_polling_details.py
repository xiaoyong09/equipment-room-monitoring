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
        {"unit_id": 1, "start_address": 0, "quantity": 2, "register_keys": ["40001", "40002"]},
        {"unit_id": 1, "start_address": 4, "quantity": 2, "register_keys": ["40005", "40006"]},
        {"unit_id": 1, "start_address": 9, "quantity": 1, "register_keys": ["40010"]},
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
        {"unit_id": 1, "start_address": 0, "quantity": 3, "register_keys": ["40001", "40002", "40003"]},
        {"unit_id": 1, "start_address": 9, "quantity": 2, "register_keys": ["40010", "40011"]},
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

    monkeypatch.setattr(
        adapter,
        "_read_register_values_with_details",
        lambda gateway: (
            {"40001": 16840, "40002": 0, "40003": 7},
            {"batch_count": 1, "successful_batch_count": 1, "failed_batch_count": 0, "failed_unit_ids": [], "batch_errors": []},
        ),
    )

    result = adapter.poll(gateway)

    assert result["summary"]["register_count"] == 3
    assert result["summary"]["decoded_item_count"] == 2
    assert result["summary"]["batch_count"] == 1


def test_modbus_poll_keeps_healthy_slave_when_another_slave_times_out(monkeypatch):
    adapter = ModbusTcpGatewayAdapter()
    gateway = SensorGateway(
        id="gw-partial",
        name="gw-partial",
        device_type="modbus",
        protocol_type="modbus-tcp",
        protocol_config={
            "retry_attempts": 2,
            "register_map": [
                {"register": "40001", "unit_id": 1, "device_serial": "healthy"},
                {"register": "40001", "unit_id": 8, "device_serial": "offline"},
            ],
        },
    )
    calls = []

    def fake_read_batch(host, port, unit_id, batch, timeout_seconds):
        calls.append(unit_id)
        if unit_id == 8:
            raise TimeoutError("timed out")
        return {"40001": 240}

    monkeypatch.setattr(adapter, "_read_batch", fake_read_batch)
    result = adapter.poll(gateway)

    assert calls == [1, 8, 8]
    assert [item["device_serial"] for item in result["sensors"]] == ["healthy"]
    assert result["summary"]["status"] == "partial"
    assert result["summary"]["successful_batch_count"] == 1
    assert result["summary"]["failed_unit_ids"] == [8]
    assert result["summary"]["batch_errors"][0]["error_kind"] == "TimeoutError"


def test_modbus_poll_returns_structured_error_when_all_slaves_fail(monkeypatch):
    adapter = ModbusTcpGatewayAdapter()
    gateway = SensorGateway(
        id="gw-error",
        name="gw-error",
        device_type="modbus",
        protocol_type="modbus-tcp",
        protocol_config={"register_map": [{"register": "40001", "unit_id": 8}]},
    )
    monkeypatch.setattr(adapter, "_read_batch", lambda *_args, **_kwargs: (_ for _ in ()).throw(TimeoutError("timed out")))

    result = adapter.poll(gateway)

    assert result["sensors"] == []
    assert result["summary"]["status"] == "error"
    assert result["summary"]["failed_unit_ids"] == [8]


def test_modbus_adapter_reads_registers_per_slave_and_qualifies_duplicate_addresses(monkeypatch):
    adapter = ModbusTcpGatewayAdapter()
    gateway = SensorGateway(
        id="gw-multi-slave",
        name="gw-multi-slave",
        device_type="modbus",
        protocol_type="modbus-tcp",
        ip="192.168.1.30",
        protocol_config={
            "unit_id": 1,
            "register_map": [
                {"register": "40001", "unit_id": 1, "device_serial": "temp"},
                {"register": "40001", "unit_id": 2, "device_serial": "humidity"},
            ],
        },
    )
    calls = []

    def fake_read_batch(host, port, unit_id, batch, timeout_seconds):
        calls.append((unit_id, batch["start_address"]))
        return {"40001": 210 if unit_id == 1 else 650}

    monkeypatch.setattr(adapter, "_read_batch", fake_read_batch)
    registers = adapter._read_register_values(gateway)
    parsed = adapter.ingest(gateway, {"registers": registers})

    assert calls == [(1, 0), (2, 0)]
    assert registers["unit:1:40001"] == 210
    assert registers["unit:2:40001"] == 650
    assert [item["value"] for item in parsed["sensors"]] == [210, 650]
