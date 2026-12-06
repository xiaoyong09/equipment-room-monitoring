"""
Service layer exports.

Keep package import lightweight so readiness checks and offline bootstrap code
can import focused services without pulling camera/OpenCV dependencies.
"""

from __future__ import annotations

from importlib import import_module

__all__ = [
    "DatabaseService",
    "AlarmService",
    "AlarmDeliveryService",
    "AlarmSnapshotService",
    "CameraService",
    "SensorService",
    "VoiceService",
    "WorkOrderService",
]

_EXPORT_MAP = {
    "DatabaseService": (".database", "DatabaseService"),
    "AlarmService": (".alarm_service", "AlarmService"),
    "AlarmDeliveryService": (".alarm_delivery_service", "AlarmDeliveryService"),
    "AlarmSnapshotService": (".alarm_snapshot_service", "AlarmSnapshotService"),
    "CameraService": (".camera_service", "CameraService"),
    "SensorService": (".sensor_service", "SensorService"),
    "VoiceService": (".voice_service", "VoiceService"),
    "WorkOrderService": (".work_order_service", "WorkOrderService"),
}


def __getattr__(name: str):
    if name not in _EXPORT_MAP:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

    module_name, attr_name = _EXPORT_MAP[name]
    module = import_module(module_name, __name__)
    value = getattr(module, attr_name)
    globals()[name] = value
    return value
