"""AI model center helpers for LLM config, copywriting, and runtime status."""

from __future__ import annotations

import ctypes
import os
import platform
import subprocess
import time
from typing import Any, Dict


DEFAULT_INFERENCE_POLICY = {
    "local_visual_model": {
        "enabled": True,
        "role": "fire_smoke_and_local_roi",
        "fallback": "external_roi_service",
    },
    "external_roi_service": {
        "enabled": True,
        "role": "roi_preview_and_batch_compare",
        "fallback": "local_visual_model",
    },
    "llm_service": {
        "enabled": False,
        "role": "copilot_parse_and_copywriting",
        "fallback": "rule_based_copilot",
    },
}


def _text(value: Any) -> str:
    return str(value or "").strip()


def public_llm_config(config: Any) -> Dict[str, Any]:
    return {
        "enabled": bool(getattr(config, "llm_enabled", False)),
        "provider": _text(getattr(config, "llm_provider", "")),
        "model": _text(getattr(config, "llm_model", "")),
        "api_key_set": bool(_text(getattr(config, "llm_api_key", ""))),
        "local_model_url": _text(getattr(config, "llm_local_model_url", "")),
        "parse_enabled": bool(getattr(config, "llm_parse_enabled", False)),
        "copywriting_enabled": bool(getattr(config, "llm_copywriting_enabled", True)),
        "timeout_seconds": float(getattr(config, "llm_timeout_seconds", 8.0) or 8.0),
        "direct_persistence_allowed": False,
        "status": _llm_status(config),
    }


def merged_inference_policy(config: Any) -> Dict[str, Any]:
    policy = {
        key: dict(value)
        for key, value in DEFAULT_INFERENCE_POLICY.items()
    }
    configured = getattr(config, "inference_policy", {}) or {}
    for key, value in dict(configured).items():
        if isinstance(value, dict):
            policy.setdefault(key, {})
            policy[key].update(value)
    policy["llm_service"]["enabled"] = bool(getattr(config, "llm_enabled", False))
    return policy


def _llm_status(config: Any) -> Dict[str, Any]:
    enabled = bool(getattr(config, "llm_enabled", False))
    provider = _text(getattr(config, "llm_provider", ""))
    model = _text(getattr(config, "llm_model", ""))
    url = _text(getattr(config, "llm_local_model_url", ""))
    configured = bool(enabled and provider and model and (url or _text(getattr(config, "llm_api_key", ""))))
    return {
        "configured": configured,
        "ready": configured,
        "mode": "optional_with_rule_based_fallback" if enabled else "disabled",
        "reason": "" if configured else "LLM provider/model and credential or local URL are not fully configured.",
    }


def build_copywriting(kind: str, context: Dict[str, Any], config: Any) -> Dict[str, Any]:
    started = time.perf_counter()
    normalized_kind = _text(kind) or "alarm_notification"
    payload = dict(context or {})
    subject = _text(payload.get("subject")) or _text(payload.get("alarm_type")) or "设备异常"
    room = _text(payload.get("room")) or "现场机房"
    severity = _text(payload.get("severity")) or "warning"
    action = _text(payload.get("action")) or "请现场人员复核并记录处置结果"

    templates = {
        "alarm_notification": f"{room}发生{subject}，级别为{severity}。{action}。",
        "acceptance_summary": f"本次现场复测围绕{room}的{subject}开展，自动化结果需与现场人工确认项一并归档。",
        "remediation_advice": f"建议先核对{room}的设备状态、网络链路和识别配置，再复测{subject}并补充截图证据。",
        "retest_instruction": f"请按现场复测流程检查{room}：确认画面/点表/报警/通知链路，完成{subject}复测后填写结论。",
    }
    content = templates.get(normalized_kind, templates["alarm_notification"])
    return {
        "kind": normalized_kind,
        "content": content,
        "source": "template_fallback",
        "llm_enabled": bool(getattr(config, "llm_enabled", False)),
        "requires_manual_review": True,
        "latency_ms": round((time.perf_counter() - started) * 1000, 3),
    }


def collect_compute_status(config: Any, *, queue_length: int = 0, model_loaded: bool = False) -> Dict[str, Any]:
    return {
        "host": {
            "platform": platform.platform(),
            "cpu_load_percent": _cpu_load_percent(),
            "memory": _memory_status(),
        },
        "gpu": _gpu_status(),
        "inference": {
            "queue_length": int(queue_length or 0),
            "model_loaded": bool(model_loaded),
            "active_visual_model": _text(getattr(config, "visual_model_name", "")),
            "visual_model_stage": _text(getattr(config, "visual_model_stage", "")),
            "llm": public_llm_config(config),
            "policy": merged_inference_policy(config),
        },
    }


def _cpu_load_percent() -> Any:
    if os.name == "nt":
        try:
            result = subprocess.run(
                ["wmic", "cpu", "get", "loadpercentage", "/value"],
                capture_output=True,
                text=True,
                timeout=2,
                check=False,
            )
            for line in result.stdout.splitlines():
                if line.lower().startswith("loadpercentage="):
                    return int(line.split("=", 1)[1].strip())
        except Exception:
            return None
    try:
        load1, _, _ = os.getloadavg()
        cpu_count = max(1, os.cpu_count() or 1)
        return round(min(100.0, load1 / cpu_count * 100), 1)
    except Exception:
        return None


def _memory_status() -> Dict[str, Any]:
    if os.name != "nt":
        return {"available": None, "total": None, "used_percent": None}

    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [
            ("dwLength", ctypes.c_ulong),
            ("dwMemoryLoad", ctypes.c_ulong),
            ("ullTotalPhys", ctypes.c_ulonglong),
            ("ullAvailPhys", ctypes.c_ulonglong),
            ("ullTotalPageFile", ctypes.c_ulonglong),
            ("ullAvailPageFile", ctypes.c_ulonglong),
            ("ullTotalVirtual", ctypes.c_ulonglong),
            ("ullAvailVirtual", ctypes.c_ulonglong),
            ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
        ]

    try:
        status = MEMORYSTATUSEX()
        status.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
        return {
            "available": int(status.ullAvailPhys),
            "total": int(status.ullTotalPhys),
            "used_percent": int(status.dwMemoryLoad),
        }
    except Exception:
        return {"available": None, "total": None, "used_percent": None}


def _gpu_status() -> Dict[str, Any]:
    try:
        import torch  # type: ignore

        available = bool(torch.cuda.is_available())
        return {
            "available": available,
            "device_count": int(torch.cuda.device_count()) if available else 0,
            "devices": [
                {"index": index, "name": torch.cuda.get_device_name(index)}
                for index in range(torch.cuda.device_count())
            ] if available else [],
        }
    except Exception:
        return {"available": False, "device_count": 0, "devices": [], "reason": "torch cuda status unavailable"}
