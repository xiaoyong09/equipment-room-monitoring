"""
Gateway service.
"""

from __future__ import annotations

import uuid
from datetime import datetime
import time
from typing import List, Optional

from ..core.gateway_adapter import gateway_adapter_registry
from ..models.config import SystemConfig
from ..models.sensor import Sensor, SensorType
from ..models.sensor import SensorGateway
from .database import DatabaseService


class GatewayPollingUnsupportedError(ValueError):
    """Raised when a gateway protocol does not implement active polling."""


class GatewayService:
    def __init__(self, db: DatabaseService, sensor_service=None, system_config: Optional[SystemConfig] = None):
        self.db = db
        self.sensor_service = sensor_service
        self.system_config = system_config or SystemConfig()
        self._last_poll_at = {}

    def create_gateway(
        self,
        name: str,
        device_type: str = "lora",
        protocol_type: str = "http-json",
        protocol_config: Optional[dict] = None,
        ip: str = "",
        mac: str = "",
        room: str = "",
    ) -> SensorGateway:
        gateway = SensorGateway(
            id=str(uuid.uuid4()),
            name=name,
            device_type=device_type,
            protocol_type=protocol_type,
            protocol_config=dict(protocol_config or {}),
            ip=ip,
            mac=mac,
            room=room,
            status="offline",
            created_at=datetime.now(),
        )
        self.db.save_gateway(gateway)
        return gateway

    def get_gateway(self, gateway_id: str) -> Optional[SensorGateway]:
        return self.db.get_gateway(gateway_id)

    def get_all_gateways(self) -> List[SensorGateway]:
        return self.db.get_all_gateways()

    def update_gateway(self, gateway: SensorGateway) -> bool:
        return self.db.save_gateway(gateway)

    def delete_gateway(self, gateway_id: str) -> bool:
        return self.db.delete_gateway(gateway_id)

    def resolve_gateway_reference(self, gateway_ref: str) -> Optional[SensorGateway]:
        normalized = str(gateway_ref or "").strip()
        if not normalized:
            return None

        gateway = self.db.get_gateway(normalized)
        if gateway:
            return gateway

        normalized_lower = normalized.lower()
        for item in self.get_all_gateways():
            if str(getattr(item, "ip", "") or "").strip() == normalized:
                return item
            if str(getattr(item, "name", "") or "").strip().lower() == normalized_lower:
                return item
        return None

    @staticmethod
    def _sensor_mapping_device_serial(sensor: Sensor) -> str:
        return str(sensor.device_serial or sensor.id).strip()

    @staticmethod
    def _sensor_mapping_key(sensor: Sensor) -> str:
        explicit_key = str(getattr(sensor, "id", "") or "").strip()
        if explicit_key:
            return explicit_key
        return GatewayService._sensor_mapping_device_serial(sensor)

    @classmethod
    def _mapping_matches_sensor(cls, item: dict, sensor: Sensor) -> bool:
        if not isinstance(item, dict):
            return False
        mapping_key = str(item.get("sensor_key", "") or "").strip()
        if mapping_key:
            return mapping_key == cls._sensor_mapping_key(sensor)
        return str(item.get("device_serial", "") or "").strip() == cls._sensor_mapping_device_serial(sensor)

    def sync_modbus_sensor_mapping(self, gateway_id: str, sensor: Sensor, mapping: dict) -> dict:
        gateway = self.db.get_gateway(gateway_id)
        if not gateway:
            raise ValueError("Gateway not found")
        if str(getattr(gateway, "protocol_type", "") or "").strip().lower() != "modbus-tcp":
            raise ValueError("Only modbus-tcp gateways support register_map sensor mapping")

        normalized_mapping = self._normalize_modbus_mapping(sensor, mapping, gateway)
        protocol_config = dict(gateway.protocol_config or {})
        register_map = list(protocol_config.get("register_map") or [])

        sensor_key = normalized_mapping["sensor_key"]
        register_map = [
            item for item in register_map
            if not self._mapping_matches_sensor(item, sensor)
        ]
        register_map.append(normalized_mapping)
        protocol_config["register_map"] = register_map
        gateway.protocol_config = protocol_config
        self.db.save_gateway(gateway)
        return normalized_mapping

    def find_modbus_sensor_mapping(self, gateway_id: str, sensor: Sensor) -> Optional[dict]:
        gateway = self.db.get_gateway(gateway_id)
        if not gateway:
            return None
        if str(getattr(gateway, "protocol_type", "") or "").strip().lower() != "modbus-tcp":
            return None
        register_map = list((gateway.protocol_config or {}).get("register_map") or [])
        for item in register_map:
            if self._mapping_matches_sensor(item, sensor):
                return dict(item)
        return None

    def remove_modbus_sensor_mapping(self, gateway_id: str, sensor: Sensor) -> bool:
        gateway = self.db.get_gateway(gateway_id)
        if not gateway:
            return False
        if str(getattr(gateway, "protocol_type", "") or "").strip().lower() != "modbus-tcp":
            return False

        protocol_config = dict(gateway.protocol_config or {})
        register_map = list(protocol_config.get("register_map") or [])
        filtered = [
            item for item in register_map
            if not self._mapping_matches_sensor(item, sensor)
        ]
        if len(filtered) == len(register_map):
            return False
        protocol_config["register_map"] = filtered
        gateway.protocol_config = protocol_config
        self.db.save_gateway(gateway)
        return True

    def heartbeat(self, gateway_id: str) -> Optional[SensorGateway]:
        gateway = self.db.get_gateway(gateway_id)
        if not gateway:
            return None
        gateway.last_seen = datetime.now()
        gateway.status = "online"
        self.db.save_gateway(gateway)
        return gateway

    def list_protocols(self) -> List[dict]:
        return gateway_adapter_registry.list_descriptors()

    def test_connection(self, gateway_id: str) -> Optional[dict]:
        gateway = self.db.get_gateway(gateway_id)
        if not gateway:
            return None
        adapter = gateway_adapter_registry.get(gateway.protocol_type)
        result = adapter.test_connection(gateway)
        gateway.last_connection_test_at = datetime.now()
        gateway.last_connection_test_status = "success" if result.get("ok") else "error"
        gateway.last_connection_test_message = result.get("detail", "")
        self.db.save_gateway(gateway)
        self.db.save_gateway_poll_event(
            gateway.id,
            event_type="connection_test",
            status=gateway.last_connection_test_status,
            message=gateway.last_connection_test_message,
            payload=result,
        )
        return result

    def poll_gateway(self, gateway_id: str, sensor_service=None) -> Optional[dict]:
        gateway = self.db.get_gateway(gateway_id)
        if not gateway:
            return None
        adapter = gateway_adapter_registry.get(gateway.protocol_type)
        if not adapter.supports_polling():
            detail = getattr(getattr(adapter, "descriptor", None), "polling_hint", "") or "当前协议不支持主动轮询。"
            raise GatewayPollingUnsupportedError(detail)
        service = sensor_service or self.sensor_service
        if service is None:
            raise RuntimeError("sensor_service is required for gateway polling")
        try:
            payload = adapter.poll(gateway)
            summary = dict(payload.get("summary") or {})
            batch_status = str(summary.get("status") or "success").strip().lower()
            if batch_status == "error":
                result = {"processed": {"sensor_reports": 0}}
            else:
                result = self.ingest(gateway_id, payload, sensor_service=service)
            gateway = self.db.get_gateway(gateway_id)
            gateway.last_poll_at = datetime.now()
            processed_reports = int((result.get("processed") or {}).get("sensor_reports", 0) or 0)
            data_ready = processed_reports > 0
            if batch_status == "partial":
                data_ready_code = "partial_ready" if data_ready else "partial_zero_sensor_reports"
                gateway.last_poll_status = "partial"
            elif batch_status == "error":
                data_ready_code = "all_batches_failed"
                gateway.last_poll_status = "error"
            else:
                data_ready_code = "ready" if data_ready else "zero_sensor_reports"
                gateway.last_poll_status = "success" if data_ready else "warning"
            failed_units = list(summary.get("failed_unit_ids") or [])
            gateway.last_poll_message = (
                f"Processed {processed_reports} sensor reports; failed units: {failed_units}."
                if failed_units
                else f"Processed {processed_reports} sensor reports."
            )
            gateway.consecutive_poll_failures = (
                int(getattr(gateway, "consecutive_poll_failures", 0) or 0) + 1
                if batch_status == "error"
                else 0
            )
            self.db.save_gateway(gateway)
            self.db.save_gateway_poll_event(
                gateway.id,
                event_type="poll",
                status=gateway.last_poll_status,
                message=gateway.last_poll_message,
                payload={
                    **result,
                    "summary": summary,
                    "data_ready": data_ready,
                    "data_ready_code": data_ready_code,
                },
            )
            return {
                **result,
                "summary": summary,
                "data_ready": data_ready,
                "data_ready_code": data_ready_code,
            }
        except Exception as exc:
            gateway.last_poll_at = datetime.now()
            gateway.last_poll_status = "error"
            gateway.last_poll_message = str(exc)
            gateway.consecutive_poll_failures = int(getattr(gateway, "consecutive_poll_failures", 0) or 0) + 1
            self.db.save_gateway(gateway)
            self.db.save_gateway_poll_event(
                gateway.id,
                event_type="poll",
                status="error",
                message=gateway.last_poll_message,
                payload={"error_kind": exc.__class__.__name__},
            )
            raise

    def poll_due_gateways(self, sensor_service=None) -> dict:
        service = sensor_service or self.sensor_service
        if service is None:
            raise RuntimeError("sensor_service is required for gateway polling")
        polled = 0
        failed = 0
        errors = []
        for gateway in self.get_all_gateways():
            adapter = gateway_adapter_registry.get(gateway.protocol_type)
            if not adapter.supports_polling():
                continue
            interval = max(
                1,
                int((gateway.protocol_config or {}).get("poll_interval_seconds", getattr(self.system_config, "gateway_poll_interval_seconds", 30))),
            )
            last_polled = self._last_poll_at.get(gateway.id, 0.0)
            if time.time() - last_polled < interval:
                continue
            try:
                result = self.poll_gateway(gateway.id, sensor_service=service)
                if str(((result or {}).get("summary") or {}).get("status") or "") == "error":
                    failed += 1
                else:
                    polled += 1
            except Exception as exc:
                failed += 1
                errors.append({"gateway_id": gateway.id, "error_kind": exc.__class__.__name__, "message": str(exc)})
            finally:
                self._last_poll_at[gateway.id] = time.time()
        return {"polled": polled, "failed": failed, "errors": errors}

    def ingest(self, gateway_id: str, payload: dict, sensor_service) -> Optional[dict]:
        gateway = self.db.get_gateway(gateway_id)
        if not gateway:
            return None

        adapter = gateway_adapter_registry.get(gateway.protocol_type)
        parsed = adapter.ingest(gateway, payload)

        gateway.last_seen = datetime.now()
        gateway.status = "online"
        self.db.save_gateway(gateway)

        processed = 0
        for item in parsed.get("sensors", []):
            serial = str(item.get("device_serial", "")).strip()
            if not serial:
                continue
            sensor = self.db.get_sensor_by_device_serial(serial)
            if sensor is None:
                sensor = sensor_service.create_sensor(
                    name=item.get("name", serial),
                    sensor_type=SensorType(item.get("sensor_type", SensorType.OTHER.value)),
                    device_serial=serial,
                    room=item.get("room", gateway.room),
                    location=item.get("location", ""),
                    unit=item.get("unit", ""),
                    warning_low=item.get("warning_low"),
                    warning_high=item.get("warning_high"),
                    critical_low=item.get("critical_low"),
                    critical_high=item.get("critical_high"),
                    gateway_id=gateway.id,
                )
            else:
                sensor.gateway_id = gateway.id
                self.db.save_sensor(sensor)

            if item.get("value") is not None:
                sensor_service.report_value(
                    sensor.id,
                    float(item["value"]),
                    timestamp=gateway.last_seen,
                    quality=str(item.get("quality") or "good"),
                    raw_value=item.get("raw_value", item["value"]),
                    quality_reason=str(item.get("quality_reason") or ""),
                    converted_value=item.get("converted_value", item["value"]),
                    calibrated_value=item.get("calibrated_value"),
                    calibration_version=str(item.get("calibration_version") or ""),
                    source_quality=str(item.get("source_quality") or ""),
                )
            processed += 1

        return {
            "gateway": gateway.to_dict(),
            "processed": {
                "sensor_reports": processed,
            },
        }

    @staticmethod
    def _normalize_modbus_mapping(sensor: Sensor, mapping: dict, gateway: SensorGateway) -> dict:
        register = str((mapping or {}).get("register", "")).strip()
        if not register:
            raise ValueError("modbus_mapping.register is required")

        quantity = max(1, int((mapping or {}).get("quantity", 1) or 1))
        precision = (mapping or {}).get("precision")
        return {
            "sensor_key": GatewayService._sensor_mapping_key(sensor),
            "device_serial": GatewayService._sensor_mapping_device_serial(sensor),
            "name": str(sensor.name or sensor.device_serial or sensor.id).strip(),
            "sensor_type": str(getattr(sensor.sensor_type, "value", sensor.sensor_type) or "other"),
            "register": register,
            "quantity": quantity,
            "data_type": str((mapping or {}).get("data_type", "uint16") or "uint16").strip(),
            "word_order": str((mapping or {}).get("word_order", "big") or "big").strip(),
            "byte_order": str((mapping or {}).get("byte_order", "big") or "big").strip(),
            "scale": float((mapping or {}).get("scale", 1.0) or 1.0),
            "offset": float((mapping or {}).get("offset", 0.0) or 0.0),
            "precision": None if precision in (None, "") else int(precision),
            "unit": str(sensor.unit or "").strip(),
            "room": str(sensor.room or gateway.room or "").strip(),
            "location": str(sensor.location or "").strip(),
            "warning_low": sensor.warning_low,
            "warning_high": sensor.warning_high,
            "critical_low": sensor.critical_low,
            "critical_high": sensor.critical_high,
        }

    def get_poll_events(
        self,
        gateway_id: str,
        page: int = 1,
        page_size: int = 20,
        event_type: Optional[str] = None,
        status: Optional[str] = None,
        time_from: Optional[str] = None,
        time_to: Optional[str] = None,
    ) -> dict:
        return self.db.get_gateway_poll_events(
            gateway_id,
            page=page,
            page_size=page_size,
            event_type=event_type,
            status=status,
            time_from=time_from,
            time_to=time_to,
        )

    def get_poll_event_summary(self, gateway_id: str) -> dict:
        return self.db.get_gateway_poll_event_summary(gateway_id)
