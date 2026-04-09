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
        if not hasattr(adapter, "poll"):
            raise KeyError(f"Protocol does not support polling: {gateway.protocol_type}")
        service = sensor_service or self.sensor_service
        if service is None:
            raise RuntimeError("sensor_service is required for gateway polling")
        try:
            payload = adapter.poll(gateway)
            result = self.ingest(gateway_id, payload, sensor_service=service)
            gateway = self.db.get_gateway(gateway_id)
            gateway.last_poll_at = datetime.now()
            gateway.last_poll_status = "success"
            summary = dict(payload.get("summary") or {})
            gateway.last_poll_message = f"Processed {result['processed']['sensor_reports']} sensor reports."
            gateway.consecutive_poll_failures = 0
            self.db.save_gateway(gateway)
            self.db.save_gateway_poll_event(
                gateway.id,
                event_type="poll",
                status="success",
                message=gateway.last_poll_message,
                payload={
                    **result,
                    "summary": summary,
                },
            )
            return {
                **result,
                "summary": summary,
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
        for gateway in self.get_all_gateways():
            adapter = gateway_adapter_registry.get(gateway.protocol_type)
            if not hasattr(adapter, "poll"):
                continue
            interval = max(
                1,
                int((gateway.protocol_config or {}).get("poll_interval_seconds", getattr(self.system_config, "gateway_poll_interval_seconds", 30))),
            )
            last_polled = self._last_poll_at.get(gateway.id, 0.0)
            if time.time() - last_polled < interval:
                continue
            self.poll_gateway(gateway.id, sensor_service=service)
            self._last_poll_at[gateway.id] = time.time()
            polled += 1
        return {"polled": polled}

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
                sensor_service.report_value(sensor.id, float(item["value"]), timestamp=gateway.last_seen)
            processed += 1

        return {
            "gateway": gateway.to_dict(),
            "processed": {
                "sensor_reports": processed,
            },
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
