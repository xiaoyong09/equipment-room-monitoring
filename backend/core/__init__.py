"""
Core module exports.

Keep package import lightweight so delivery and bootstrap scripts can import
configuration helpers without pulling in OpenCV-backed runtime modules.
"""

from __future__ import annotations

from importlib import import_module

__all__ = [
    "VideoProcessor",
    "AIEngine",
    "MotionDetector",
    "ROIManager",
    "HikvisionAdapter",
    "EzvizAdapter",
    "StreamFactory",
]

_EXPORT_MAP = {
    "VideoProcessor": (".video_processor", "VideoProcessor"),
    "AIEngine": (".video_processor", "AIEngine"),
    "MotionDetector": (".motion_detector", "MotionDetector"),
    "ROIManager": (".roi_manager", "ROIManager"),
    "HikvisionAdapter": (".stream_adapter", "HikvisionAdapter"),
    "EzvizAdapter": (".stream_adapter", "EzvizAdapter"),
    "StreamFactory": (".stream_adapter", "StreamFactory"),
}


def __getattr__(name: str):
    if name not in _EXPORT_MAP:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

    module_name, attr_name = _EXPORT_MAP[name]
    module = import_module(module_name, __name__)
    value = getattr(module, attr_name)
    globals()[name] = value
    return value
