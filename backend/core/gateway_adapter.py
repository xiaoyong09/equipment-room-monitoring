"""
Gateway protocol adapter registry.
"""

from __future__ import annotations

from dataclasses import dataclass
import socket
import struct
import time
from typing import Dict, List


@dataclass
class GatewayAdapterDescriptor:
    key: str
    label: str
    description: str
    config_template: dict


class BaseGatewayAdapter:
    descriptor: GatewayAdapterDescriptor

    def ingest(self, gateway, payload: dict) -> dict:
        raise NotImplementedError

    def poll(self, gateway) -> dict:
        raise NotImplementedError

    def test_connection(self, gateway) -> dict:
        raise NotImplementedError


class HttpJsonGatewayAdapter(BaseGatewayAdapter):
    descriptor = GatewayAdapterDescriptor(
        key="http-json",
        label="HTTP JSON",
        description="Use a JSON payload with gateway heartbeat and sensor reports.",
        config_template={
            "endpoint": "/api/gateways/<gateway_id>/ingest",
            "payload_example": {
                "reported_at": "2026-01-01T00:00:00",
                "sensors": [],
            },
        },
    )

    def ingest(self, gateway, payload: dict) -> dict:
        sensors = list(payload.get("sensors") or [])
        return {
            "reported_at": payload.get("reported_at"),
            "sensors": sensors,
        }

    def test_connection(self, gateway) -> dict:
        return {"ok": True, "detail": "HTTP JSON gateway accepts inbound reports; no outbound connection check required."}


class ModbusTcpGatewayAdapter(BaseGatewayAdapter):
    descriptor = GatewayAdapterDescriptor(
        key="modbus-tcp",
        label="Modbus TCP",
        description="Map Modbus registers to sensor reports using gateway protocol_config.register_map.",
        config_template={
            "host": "192.168.1.30",
            "port": 502,
            "unit_id": 1,
            "poll_interval_seconds": 30,
            "retry_attempts": 2,
            "timeout_seconds": 3.0,
            "register_map": [
                {
                    "device_serial": "MODBUS-TEMP-1",
                    "name": "Modbus Temperature",
                    "sensor_type": "temperature",
                    "register": "40001",
                    "quantity": 2,
                    "data_type": "float32",
                    "word_order": "big",
                    "scale": 1.0,
                    "precision": 1,
                }
            ],
        },
    )

    def ingest(self, gateway, payload: dict) -> dict:
        registers = {str(key).strip(): value for key, value in dict(payload.get("registers") or {}).items()}
        register_map = list((gateway.protocol_config or {}).get("register_map") or [])
        sensors = []

        for item in register_map:
            value = self._decode_sensor_value(registers, item)
            if value is None:
                continue

            sensors.append(
                {
                    "device_serial": item.get("device_serial", self._default_register_label(item)),
                    "name": item.get("name", item.get("device_serial", self._default_register_label(item))),
                    "sensor_type": item.get("sensor_type", "other"),
                    "room": item.get("room", gateway.room),
                    "location": item.get("location", ""),
                    "unit": item.get("unit", ""),
                    "warning_low": item.get("warning_low"),
                    "warning_high": item.get("warning_high"),
                    "critical_low": item.get("critical_low"),
                    "critical_high": item.get("critical_high"),
                    "value": value,
                }
            )

        return {
            "reported_at": payload.get("reported_at"),
            "sensors": sensors,
        }

    @staticmethod
    def _register_to_address(register_key: str) -> int:
        return int(register_key) - 40001 if register_key.isdigit() and int(register_key) >= 40001 else int(register_key)

    @staticmethod
    def _swap_word_bytes(word: int) -> int:
        value = int(word) & 0xFFFF
        return ((value & 0xFF) << 8) | ((value >> 8) & 0xFF)

    def _expand_register_keys(self, item: dict) -> List[str]:
        explicit_keys = [str(value).strip() for value in list(item.get("registers") or []) if str(value).strip()]
        if explicit_keys:
            return explicit_keys

        register_key = str(item.get("register", "")).strip()
        if not register_key:
            return []

        quantity = max(1, int(item.get("quantity", 1) or 1))
        if register_key.isdigit():
            start_key = int(register_key)
            return [str(start_key + index) for index in range(quantity)]
        return [register_key]

    def _default_register_label(self, item: dict) -> str:
        register_keys = self._expand_register_keys(item)
        if not register_keys:
            return ""
        if len(register_keys) == 1:
            return register_keys[0]
        return ",".join(register_keys)

    def _decode_sensor_value(self, registers: Dict[str, int], item: dict):
        register_keys = self._expand_register_keys(item)
        if not register_keys or any(key not in registers for key in register_keys):
            return None

        words = [int(registers[key]) & 0xFFFF for key in register_keys]
        if str(item.get("word_order", "big")).lower() in {"little", "reverse", "swapped"}:
            words = list(reversed(words))
        if str(item.get("byte_order", "big")).lower() in {"little", "swap"}:
            words = [self._swap_word_bytes(word) for word in words]

        data_type = str(item.get("data_type", "uint16")).lower()
        if data_type == "uint16":
            value = int(words[0])
        elif data_type == "int16":
            value = struct.unpack(">h", struct.pack(">H", words[0]))[0]
        elif data_type == "uint32":
            if len(words) < 2:
                return None
            value = struct.unpack(">I", struct.pack(">HH", words[0], words[1]))[0]
        elif data_type == "int32":
            if len(words) < 2:
                return None
            value = struct.unpack(">i", struct.pack(">HH", words[0], words[1]))[0]
        elif data_type == "float32":
            if len(words) < 2:
                return None
            value = struct.unpack(">f", struct.pack(">HH", words[0], words[1]))[0]
        else:
            value = int(words[0])

        scale = float(item.get("scale", 1.0) or 1.0)
        offset = float(item.get("offset", 0.0) or 0.0)
        normalized = float(value) * scale + offset
        precision = item.get("precision")
        if precision is not None:
            return round(float(normalized), int(precision))
        if data_type.startswith("float") or scale != 1.0 or offset != 0.0:
            return float(normalized)
        return int(normalized)

    def _build_read_batches(self, gateway) -> List[dict]:
        register_map = list((gateway.protocol_config or {}).get("register_map") or [])
        normalized = sorted(
            {
                register_key: self._register_to_address(register_key)
                for item in register_map
                for register_key in self._expand_register_keys(item)
                if register_key
            }.items(),
            key=lambda item: item[1],
        )

        if not normalized:
            return []

        batches = []
        current_keys = [normalized[0][0]]
        current_start = normalized[0][1]
        current_end = normalized[0][1]

        for register_key, address in normalized[1:]:
            if address <= current_end + 1:
                if register_key not in current_keys:
                    current_keys.append(register_key)
                current_end = max(current_end, address)
                continue

            batches.append(
                {
                    "start_address": current_start,
                    "quantity": current_end - current_start + 1,
                    "register_keys": list(current_keys),
                }
            )
            current_keys = [register_key]
            current_start = address
            current_end = address

        batches.append(
            {
                "start_address": current_start,
                "quantity": current_end - current_start + 1,
                "register_keys": list(current_keys),
            }
        )
        return batches

    def _read_batch(self, host: str, port: int, unit_id: int, batch: dict, timeout_seconds: float) -> dict:
        values = {}
        with socket.create_connection((host, port), timeout=timeout_seconds) as conn:
            transaction_id = 1
            request_pdu = struct.pack(">BHH", 3, batch["start_address"], batch["quantity"])
            request_mbap = struct.pack(">HHHB", transaction_id, 0, len(request_pdu) + 1, unit_id)
            conn.sendall(request_mbap + request_pdu)
            response = conn.recv(2048)
            if len(response) < 9:
                raise ValueError("Incomplete Modbus response header")

            response_transaction_id, protocol_id, response_length, response_unit_id = struct.unpack(">HHHB", response[:7])
            if response_transaction_id != transaction_id:
                raise ValueError(f"Transaction ID mismatch: expected {transaction_id}, got {response_transaction_id}")
            if protocol_id != 0:
                raise ValueError(f"Unexpected Modbus protocol ID: {protocol_id}")
            if response_unit_id != unit_id:
                raise ValueError(f"Unexpected Modbus unit ID: expected {unit_id}, got {response_unit_id}")
            if len(response) < response_length + 6:
                raise ValueError("Incomplete Modbus payload")

            function_code = response[7]
            if function_code & 0x80:
                exception_code = response[8] if len(response) > 8 else None
                raise ValueError(f"Modbus exception code: {exception_code}")
            if function_code != 3:
                raise ValueError(f"Unexpected Modbus function code: {function_code}")

            byte_count = response[8]
            expected_byte_count = batch["quantity"] * 2
            if byte_count != expected_byte_count:
                raise ValueError(f"Invalid byte count: expected {expected_byte_count}, got {byte_count}")

            payload = response[9:9 + byte_count]
            if len(payload) != byte_count:
                raise ValueError("Incomplete Modbus payload")

            for register_key in batch["register_keys"]:
                register_address = self._register_to_address(register_key)
                offset = (register_address - batch["start_address"]) * 2
                if offset + 2 > len(payload):
                    raise ValueError("Incomplete Modbus payload")
                values[register_key] = struct.unpack(">H", payload[offset:offset + 2])[0]
        return values

    def _read_register_values(self, gateway) -> dict:
        batches = self._build_read_batches(gateway)
        if not batches:
            return {}

        host = gateway.ip or (gateway.protocol_config or {}).get("host", "")
        port = int((gateway.protocol_config or {}).get("port", 502))
        unit_id = int((gateway.protocol_config or {}).get("unit_id", 1))
        timeout_seconds = float((gateway.protocol_config or {}).get("timeout_seconds", 3.0))
        retry_attempts = max(1, int((gateway.protocol_config or {}).get("retry_attempts", 1)))

        values = {}
        for batch in batches:
            attempts = 0
            while attempts < retry_attempts:
                try:
                    values.update(self._read_batch(host, port, unit_id, batch, timeout_seconds))
                    break
                except Exception:
                    attempts += 1
                    if attempts >= retry_attempts:
                        raise
        return values

    def poll(self, gateway) -> dict:
        started_at = time.perf_counter()
        registers = self._read_register_values(gateway)
        parsed = self.ingest(gateway, {"registers": registers})
        return {
            "reported_at": None,
            "registers": registers,
            "sensors": parsed.get("sensors", []),
            "summary": {
                "register_count": len(registers),
                "decoded_item_count": len(parsed.get("sensors", [])),
                "batch_count": len(self._build_read_batches(gateway)),
                "duration_ms": round((time.perf_counter() - started_at) * 1000, 2),
            },
        }

    def test_connection(self, gateway) -> dict:
        try:
            result = self.poll(gateway)
            return {"ok": True, "detail": "Connected and read at least one Modbus request cycle.", "summary": result.get("summary", {})}
        except Exception as exc:
            return {"ok": False, "detail": str(exc)}


class GatewayAdapterRegistry:
    def __init__(self):
        self._adapters: Dict[str, BaseGatewayAdapter] = {
            "http-json": HttpJsonGatewayAdapter(),
            "modbus-tcp": ModbusTcpGatewayAdapter(),
        }

    def list_descriptors(self) -> List[dict]:
        return [adapter.descriptor.__dict__ for adapter in self._adapters.values()]

    def get(self, key: str) -> BaseGatewayAdapter:
        normalized = str(key or "").strip().lower()
        if normalized not in self._adapters:
            raise KeyError(f"Unsupported gateway protocol: {key}")
        return self._adapters[normalized]


gateway_adapter_registry = GatewayAdapterRegistry()
