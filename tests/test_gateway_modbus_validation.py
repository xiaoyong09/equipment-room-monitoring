from backend.core.gateway_adapter import ModbusTcpGatewayAdapter
from backend.models.sensor import SensorGateway


def test_modbus_read_batch_validates_byte_count(monkeypatch):
    adapter = ModbusTcpGatewayAdapter()
    gateway = SensorGateway(
        id="gw-byte",
        name="gw-byte",
        device_type="modbus",
        protocol_type="modbus-tcp",
        ip="192.168.1.70",
        protocol_config={"unit_id": 1},
    )
    batch = {"start_address": 0, "quantity": 2, "register_keys": ["40001", "40002"]}

    class FakeSocket:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def sendall(self, payload):
            return None

        def recv(self, size):
            return b"\x00\x01\x00\x00\x00\x05\x01\x03\x02\x00\x7b"

    monkeypatch.setattr("backend.core.gateway_adapter.socket.create_connection", lambda *args, **kwargs: FakeSocket())

    try:
        adapter._read_batch(gateway.ip, 502, 1, batch, 3.0)
        raised = False
    except ValueError as exc:
        raised = "byte count" in str(exc).lower()

    assert raised is True


def test_modbus_read_batch_validates_exception_function_code(monkeypatch):
    adapter = ModbusTcpGatewayAdapter()
    batch = {"start_address": 0, "quantity": 1, "register_keys": ["40001"]}

    class FakeSocket:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def sendall(self, payload):
            return None

        def recv(self, size):
            return b"\x00\x01\x00\x00\x00\x03\x01\x83\x02"

    monkeypatch.setattr("backend.core.gateway_adapter.socket.create_connection", lambda *args, **kwargs: FakeSocket())

    try:
        adapter._read_batch("192.168.1.70", 502, 1, batch, 3.0)
        raised = False
    except ValueError as exc:
        raised = "exception code" in str(exc).lower()

    assert raised is True


def test_modbus_read_batch_validates_transaction_id(monkeypatch):
    adapter = ModbusTcpGatewayAdapter()
    batch = {"start_address": 0, "quantity": 1, "register_keys": ["40001"]}

    class FakeSocket:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def sendall(self, payload):
            return None

        def recv(self, size):
            return b"\x00\x02\x00\x00\x00\x05\x01\x03\x02\x00\x7b"

    monkeypatch.setattr("backend.core.gateway_adapter.socket.create_connection", lambda *args, **kwargs: FakeSocket())

    try:
        adapter._read_batch("192.168.1.70", 502, 1, batch, 3.0)
        raised = False
    except ValueError as exc:
        raised = "transaction" in str(exc).lower()

    assert raised is True


def test_modbus_read_batch_validates_incomplete_payload(monkeypatch):
    adapter = ModbusTcpGatewayAdapter()
    batch = {"start_address": 0, "quantity": 2, "register_keys": ["40001", "40002"]}

    class FakeSocket:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def sendall(self, payload):
            return None

        def recv(self, size):
            return b"\x00\x01\x00\x00\x00\x07\x01\x03\x04\x00\x7b"

    monkeypatch.setattr("backend.core.gateway_adapter.socket.create_connection", lambda *args, **kwargs: FakeSocket())

    try:
        adapter._read_batch("192.168.1.70", 502, 1, batch, 3.0)
        raised = False
    except ValueError as exc:
        raised = "incomplete" in str(exc).lower()

    assert raised is True
