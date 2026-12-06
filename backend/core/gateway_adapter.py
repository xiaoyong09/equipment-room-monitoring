"""
Gateway protocol adapter registry.
"""

from __future__ import annotations

from dataclasses import dataclass
import importlib.util
import json
import os
from pathlib import Path
import socket
import struct
import time
from typing import Any, Dict, List, Optional


@dataclass
class GatewayAdapterDescriptor:
    key: str
    label: str
    description: str
    config_template: dict
    polling_supported: bool = False
    polling_hint: str = ""
    plugin_name: str = "builtin"
    implementation_status: str = "active"
    enabled: bool = True
    runtime_loaded: bool = False
    adapter_file: str = ""


class BaseGatewayAdapter:
    descriptor: GatewayAdapterDescriptor

    def supports_polling(self) -> bool:
        return bool(getattr(self.descriptor, "polling_supported", False))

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
        polling_supported=False,
        runtime_loaded=True,
        polling_hint="当前协议为被动上报，不支持主动轮询。",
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
                    "unit_id": 1,
                    "quantity": 2,
                    "data_type": "float32",
                    "word_order": "big",
                    "scale": 1.0,
                    "precision": 1,
                }
            ],
        },
        polling_supported=True,
        runtime_loaded=True,
        polling_hint="支持主动轮询。",
    )

    def ingest(self, gateway, payload: dict) -> dict:
        registers = {str(key).strip(): value for key, value in dict(payload.get("registers") or {}).items()}
        protocol_config = gateway.protocol_config or {}
        default_unit_id = int(protocol_config.get("unit_id", 1))
        register_map = list(protocol_config.get("register_map") or [])
        unit_ids_by_register: Dict[str, set[int]] = {}
        for mapped_item in register_map:
            mapped_unit_id = int(mapped_item.get("unit_id", default_unit_id))
            for register_key in self._expand_register_keys(mapped_item):
                unit_ids_by_register.setdefault(register_key, set()).add(mapped_unit_id)
        sensors = []

        for item in register_map:
            unit_id = int(item.get("unit_id", default_unit_id))
            register_keys = self._expand_register_keys(item)
            require_qualified = any(len(unit_ids_by_register.get(key, ())) > 1 for key in register_keys)
            value = self._decode_sensor_value(
                registers,
                item,
                unit_id=unit_id,
                require_qualified=require_qualified,
            )
            if value is None:
                continue

            if require_qualified:
                register_keys = [f"unit:{unit_id}:{key}" for key in register_keys]
            raw_values = [registers.get(key) for key in register_keys]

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
                    # Multi-register values have no single scalar raw reading. Keep the
                    # decoded value as provenance while the register mapping remains auditable.
                    "raw_value": raw_values[0] if len(raw_values) == 1 else value,
                    "converted_value": value,
                    "source_quality": "verified",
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

    def _decode_sensor_value(
        self,
        registers: Dict[str, int],
        item: dict,
        unit_id: Optional[int] = None,
        require_qualified: bool = False,
    ):
        register_keys = self._expand_register_keys(item)
        if unit_id is not None:
            qualified = [f"unit:{int(unit_id)}:{key}" for key in register_keys]
            if require_qualified or all(key in registers for key in qualified):
                register_keys = qualified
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
        default_unit_id = int((gateway.protocol_config or {}).get("unit_id", 1))
        registers_by_unit: Dict[int, Dict[str, int]] = {}
        for item in register_map:
            unit_id = int(item.get("unit_id", default_unit_id))
            if not 0 <= unit_id <= 255:
                raise ValueError(f"Invalid Modbus unit_id: {unit_id}")
            registers = registers_by_unit.setdefault(unit_id, {})
            for register_key in self._expand_register_keys(item):
                if register_key:
                    registers[register_key] = self._register_to_address(register_key)

        if not registers_by_unit:
            return []

        batches = []
        for unit_id, register_addresses in sorted(registers_by_unit.items()):
            normalized = sorted(register_addresses.items(), key=lambda item: item[1])
            current_keys = [normalized[0][0]]
            current_start = normalized[0][1]
            current_end = normalized[0][1]

            for register_key, address in normalized[1:]:
                if address <= current_end + 1:
                    if register_key not in current_keys:
                        current_keys.append(register_key)
                    current_end = max(current_end, address)
                    continue

                batches.append({
                    "unit_id": unit_id,
                    "start_address": current_start,
                    "quantity": current_end - current_start + 1,
                    "register_keys": list(current_keys),
                })
                current_keys = [register_key]
                current_start = address
                current_end = address

            batches.append({
                "unit_id": unit_id,
                "start_address": current_start,
                "quantity": current_end - current_start + 1,
                "register_keys": list(current_keys),
            })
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

    def _read_register_values_with_details(self, gateway) -> tuple[dict, dict]:
        batches = self._build_read_batches(gateway)
        if not batches:
            return {}, {
                "batch_count": 0,
                "successful_batch_count": 0,
                "failed_batch_count": 0,
                "failed_unit_ids": [],
                "batch_errors": [],
            }

        host = gateway.ip or (gateway.protocol_config or {}).get("host", "")
        port = int((gateway.protocol_config or {}).get("port", 502))
        timeout_seconds = float((gateway.protocol_config or {}).get("timeout_seconds", 3.0))
        retry_attempts = max(1, int((gateway.protocol_config or {}).get("retry_attempts", 1)))
        unit_ids_by_register: Dict[str, set[int]] = {}
        for batch in batches:
            for register_key in batch["register_keys"]:
                unit_ids_by_register.setdefault(register_key, set()).add(int(batch["unit_id"]))

        values = {}
        batch_errors = []
        successful_batch_count = 0
        for batch in batches:
            attempts = 0
            last_error = None
            while attempts < retry_attempts:
                try:
                    unit_id = int(batch["unit_id"])
                    batch_values = self._read_batch(host, port, unit_id, batch, timeout_seconds)
                    for register_key, value in batch_values.items():
                        if len(unit_ids_by_register.get(register_key, ())) > 1:
                            values[f"unit:{unit_id}:{register_key}"] = value
                        values.setdefault(register_key, value)
                    successful_batch_count += 1
                    break
                except Exception as exc:
                    last_error = exc
                    attempts += 1
                    if attempts >= retry_attempts:
                        batch_errors.append(
                            {
                                "unit_id": int(batch["unit_id"]),
                                "start_address": int(batch["start_address"]),
                                "quantity": int(batch["quantity"]),
                                "register_keys": list(batch["register_keys"]),
                                "attempts": attempts,
                                "error_kind": exc.__class__.__name__,
                                "message": str(exc),
                            }
                        )
        return values, {
            "batch_count": len(batches),
            "successful_batch_count": successful_batch_count,
            "failed_batch_count": len(batch_errors),
            "failed_unit_ids": sorted({int(item["unit_id"]) for item in batch_errors}),
            "batch_errors": batch_errors,
        }

    def _read_register_values(self, gateway) -> dict:
        values, _details = self._read_register_values_with_details(gateway)
        return values

    def poll(self, gateway) -> dict:
        started_at = time.perf_counter()
        registers, read_details = self._read_register_values_with_details(gateway)
        parsed = self.ingest(gateway, {"registers": registers})
        if read_details["failed_batch_count"]:
            poll_status = "partial" if read_details["successful_batch_count"] else "error"
        else:
            poll_status = "success"
        return {
            "reported_at": None,
            "registers": registers,
            "sensors": parsed.get("sensors", []),
            "summary": {
                "register_count": len(registers),
                "decoded_item_count": len(parsed.get("sensors", [])),
                **read_details,
                "status": poll_status,
                "duration_ms": round((time.perf_counter() - started_at) * 1000, 2),
            },
        }

    def test_connection(self, gateway) -> dict:
        result = self.poll(gateway)
        summary = dict(result.get("summary") or {})
        successful = int(summary.get("successful_batch_count", 0) or 0)
        failed = int(summary.get("failed_batch_count", 0) or 0)
        if successful:
            detail = "Connected with partial Modbus availability." if failed else "Connected and read all Modbus request batches."
            return {"ok": True, "detail": detail, "summary": summary}
        detail = "; ".join(str(item.get("message") or "read failed") for item in summary.get("batch_errors", []))
        return {"ok": False, "detail": detail or "No Modbus data was returned.", "summary": summary}


class PreviewOnlyGatewayAdapter(BaseGatewayAdapter):
    descriptor = GatewayAdapterDescriptor(
        key="preview-only",
        label="Preview Only",
        description="Protocol placeholder for roadmap selection before active integration is implemented.",
        config_template={
            "host": "",
            "port": 0,
            "notes": "Roadmap placeholder only.",
        },
        polling_supported=False,
        polling_hint="This protocol is available for planning only and does not yet support polling.",
        implementation_status="preview",
    )

    def ingest(self, gateway, payload: dict) -> dict:
        raise NotImplementedError("Preview-only protocol does not support ingest.")

    def poll(self, gateway) -> dict:
        raise NotImplementedError("Preview-only protocol does not support polling.")

    def test_connection(self, gateway) -> dict:
        return {"ok": False, "detail": "Protocol is available as a roadmap placeholder only."}


class MqttGatewayAdapter(PreviewOnlyGatewayAdapter):
    descriptor = GatewayAdapterDescriptor(
        key="mqtt",
        label="MQTT",
        description="Roadmap adapter for broker-based telemetry ingestion and sensor fan-in.",
        config_template={
            "broker_url": "mqtt://127.0.0.1:1883",
            "client_id": "monitor-gateway-01",
            "topic_prefix": "monitor/gateways/<gateway_id>",
            "username": "",
            "password": "",
        },
        polling_supported=False,
        polling_hint="MQTT gateways are event-driven in this release plan and do not yet poll actively.",
    )


class SnmpGatewayAdapter(PreviewOnlyGatewayAdapter):
    descriptor = GatewayAdapterDescriptor(
        key="snmp",
        label="SNMP",
        description="Roadmap adapter for SNMP polling of UPS, power, and network devices.",
        config_template={
            "host": "192.168.1.50",
            "port": 161,
            "community": "public",
            "version": "2c",
            "poll_interval_seconds": 60,
            "oids": [],
        },
        polling_supported=False,
        polling_hint="SNMP polling is planned but not yet wired into the runtime.",
    )


class BacnetGatewayAdapter(PreviewOnlyGatewayAdapter):
    descriptor = GatewayAdapterDescriptor(
        key="bacnet",
        label="BACnet",
        description="Roadmap adapter for building automation and HVAC integration.",
        config_template={
            "host": "192.168.1.60",
            "port": 47808,
            "device_instance": 1001,
            "poll_interval_seconds": 60,
            "objects": [],
        },
        polling_supported=False,
        polling_hint="BACnet integration is planned for future platformization work.",
    )


class ManifestGatewayAdapter(PreviewOnlyGatewayAdapter):
    def __init__(self, descriptor: GatewayAdapterDescriptor):
        self.descriptor = descriptor


GATEWAY_PLUGIN_REQUIRED_FIELDS = {"key", "label", "description", "config_template", "enabled"}


def _truthy_env(value: str) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


def _load_gateway_plugin_manifest(path: Path) -> Optional[GatewayAdapterDescriptor]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None

    key = str(data.get("key") or "").strip().lower()
    label = str(data.get("label") or key).strip()
    if not key:
        return None

    return GatewayAdapterDescriptor(
        key=key,
        label=label,
        description=str(data.get("description") or "").strip(),
        config_template=dict(data.get("config_template") or {}),
        polling_supported=bool(data.get("polling_supported", False)),
        polling_hint=str(data.get("polling_hint") or "").strip(),
        plugin_name=str(data.get("plugin_name") or path.stem).strip(),
        implementation_status=str(data.get("implementation_status") or "preview").strip(),
        enabled=bool(data.get("enabled", True)),
        runtime_loaded=False,
        adapter_file=str(data.get("adapter_file") or "").strip(),
    )


def _load_manifest_runtime_adapter(path: Path, descriptor: GatewayAdapterDescriptor) -> Optional[BaseGatewayAdapter]:
    if not _truthy_env(os.environ.get("MONITOR_GATEWAY_PROTOCOL_PLUGIN_ALLOW_CODE", "")):
        return None

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None

    adapter_file = str(data.get("adapter_file") or "").strip()
    adapter_class = str(data.get("adapter_class") or "").strip()
    if not adapter_file or not adapter_class:
        return None

    adapter_path = (path.parent / adapter_file).resolve()
    plugin_root = path.parent.resolve()
    try:
        adapter_path.relative_to(plugin_root)
    except ValueError:
        return None
    if not adapter_path.exists() or adapter_path.suffix != ".py":
        return None

    module_name = f"monitor_gateway_plugin_{descriptor.key.replace('-', '_')}"
    spec = importlib.util.spec_from_file_location(module_name, adapter_path)
    if not spec or not spec.loader:
        return None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    adapter_cls = getattr(module, adapter_class)
    adapter = adapter_cls()
    if not isinstance(adapter, BaseGatewayAdapter):
        return None
    adapter.descriptor.key = descriptor.key
    adapter.descriptor.label = descriptor.label
    adapter.descriptor.description = descriptor.description
    adapter.descriptor.config_template = descriptor.config_template
    adapter.descriptor.polling_supported = descriptor.polling_supported
    adapter.descriptor.polling_hint = descriptor.polling_hint
    adapter.descriptor.plugin_name = descriptor.plugin_name
    adapter.descriptor.implementation_status = descriptor.implementation_status or adapter.descriptor.implementation_status
    adapter.descriptor.enabled = descriptor.enabled
    adapter.descriptor.adapter_file = adapter_file
    adapter.descriptor.runtime_loaded = True
    return adapter


def validate_gateway_protocol_plugin_package(package_dir: str | Path) -> dict[str, Any]:
    root = Path(package_dir).resolve()
    if not root.exists() or not root.is_dir():
        raise FileNotFoundError(f"Plugin directory not found: {root}")

    manifests = []
    errors = []
    for manifest_path in sorted(root.glob("*.json")):
        try:
            payload = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            errors.append({"manifest": manifest_path.name, "error": str(exc)})
            continue
        if not isinstance(payload, dict):
            errors.append({"manifest": manifest_path.name, "error": "manifest must be a JSON object"})
            continue

        missing = sorted(field for field in GATEWAY_PLUGIN_REQUIRED_FIELDS if field not in payload)
        if missing:
            errors.append({"manifest": manifest_path.name, "error": f"missing fields: {', '.join(missing)}"})
            continue

        adapter_file = str(payload.get("adapter_file") or "").strip()
        if adapter_file:
            adapter_path = (manifest_path.parent / adapter_file).resolve()
            try:
                adapter_path.relative_to(root)
            except ValueError:
                errors.append({"manifest": manifest_path.name, "error": "adapter_file must stay within the plugin directory"})
                continue
            if not adapter_path.exists():
                errors.append({"manifest": manifest_path.name, "error": f"adapter file missing: {adapter_file}"})
                continue
            if adapter_path.suffix != ".py":
                errors.append({"manifest": manifest_path.name, "error": "adapter_file must point to a .py file"})
                continue

        manifests.append(
            {
                "manifest": manifest_path.name,
                "key": str(payload.get("key") or "").strip(),
                "runtime_requested": bool(adapter_file and payload.get("adapter_class")),
            }
        )

    registry = GatewayAdapterRegistry(plugin_dir=root)
    descriptors = registry.list_descriptors()
    return {
        "ok": len(errors) == 0,
        "plugin_dir": str(root),
        "manifest_count": len(manifests),
        "runtime_loading_enabled": _truthy_env(os.environ.get("MONITOR_GATEWAY_PROTOCOL_PLUGIN_ALLOW_CODE", "")),
        "descriptors": descriptors,
        "manifests": manifests,
        "errors": errors,
    }


class GatewayAdapterRegistry:
    def __init__(self, plugin_dir: str | Path | None = None):
        self._plugin_dir = plugin_dir or os.environ.get("MONITOR_GATEWAY_PROTOCOL_PLUGIN_DIR", "")
        self._adapters: Dict[str, BaseGatewayAdapter] = {}
        self.reload(self._plugin_dir)

    @staticmethod
    def _build_builtin_adapters() -> Dict[str, BaseGatewayAdapter]:
        return {
            "http-json": HttpJsonGatewayAdapter(),
            "modbus-tcp": ModbusTcpGatewayAdapter(),
            "mqtt": MqttGatewayAdapter(),
            "snmp": SnmpGatewayAdapter(),
            "bacnet": BacnetGatewayAdapter(),
        }

    def register(self, adapter: BaseGatewayAdapter) -> None:
        descriptor = adapter.descriptor
        key = str(descriptor.key or "").strip().lower()
        if not key:
            raise ValueError("gateway protocol key is required")
        if not descriptor.enabled:
            return
        self._adapters[key] = adapter

    def reload(self, plugin_dir: str | Path | None = None) -> List[dict]:
        if plugin_dir is not None:
            self._plugin_dir = plugin_dir
        self._adapters = self._build_builtin_adapters()
        self._load_manifest_plugins(self._plugin_dir or os.environ.get("MONITOR_GATEWAY_PROTOCOL_PLUGIN_DIR", ""))
        return self.list_descriptors()

    def _load_manifest_plugins(self, plugin_dir: str | Path) -> None:
        root = Path(plugin_dir) if plugin_dir else None
        if not root or not root.exists() or not root.is_dir():
            return
        for path in sorted(root.glob("*.json")):
            descriptor = _load_gateway_plugin_manifest(path)
            if descriptor and descriptor.enabled:
                self.register(_load_manifest_runtime_adapter(path, descriptor) or ManifestGatewayAdapter(descriptor))

    def list_descriptors(self) -> List[dict]:
        return [adapter.descriptor.__dict__ for adapter in self._adapters.values()]

    def get(self, key: str) -> BaseGatewayAdapter:
        normalized = str(key or "").strip().lower()
        if normalized not in self._adapters:
            raise KeyError(f"Unsupported gateway protocol: {key}")
        return self._adapters[normalized]


gateway_adapter_registry = GatewayAdapterRegistry()
