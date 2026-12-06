"""Disabled-by-default LLM boundary for Copilot ROI planning.

The adapter intentionally does not call any external model. It documents and
validates the only shape a future LLM may return before the normal dry-run,
diff, safety, and apply pipeline handles it.
"""

from __future__ import annotations

import json
import os
from typing import Any, Dict

from .schemas import SCHEMA_VERSION


ALLOWED_LLM_ROI_TYPES = {"meter", "indicator", "switch", "water_leak"}


def get_llm_adapter_status(config: Any = None) -> Dict[str, Any]:
    provider = str(
        getattr(config, "llm_provider", "")
        or os.environ.get("COPILOT_LLM_PROVIDER", "")
        or ""
    ).strip()
    model = str(
        getattr(config, "llm_model", "")
        or os.environ.get("COPILOT_LLM_MODEL", "")
        or ""
    ).strip()
    enabled = bool(getattr(config, "llm_enabled", False)) if config is not None else bool(provider and model)
    return {
        "enabled": bool(enabled and provider and model),
        "provider": provider,
        "model": model,
        "mode": "structured_dry_run_only",
        "direct_persistence_allowed": False,
        "required_schema_version": SCHEMA_VERSION,
        "parse_enabled": bool(getattr(config, "llm_parse_enabled", False)) if config is not None else False,
        "fallback": "rule_based_parser",
    }


def build_llm_system_contract() -> Dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "allowed_roi_types": sorted(ALLOWED_LLM_ROI_TYPES),
        "output_contract": {
            "schema_version": SCHEMA_VERSION,
            "intent": {},
            "plan": {
                "status": "ready|needs_input",
                "payload": {
                    "indicators": [],
                    "meters": [],
                    "switches": [],
                    "water_leak_rois": [],
                },
                "warnings": [],
                "missing_inputs": [],
            },
        },
        "forbidden_actions": [
            "write_database",
            "modify_camera_credentials",
            "start_or_stop_runtime",
            "create_alarm",
            "delete_existing_roi",
        ],
    }


def validate_llm_roi_response(raw_payload: Any) -> Dict[str, Any]:
    if isinstance(raw_payload, str):
        payload = json.loads(raw_payload)
    else:
        payload = dict(raw_payload or {})

    errors = []
    if payload.get("schema_version") != SCHEMA_VERSION:
        errors.append({"code": "schema_version_mismatch", "message": "LLM response schema_version is invalid."})
    plan = payload.get("plan")
    if not isinstance(plan, dict):
        errors.append({"code": "plan_required", "message": "LLM response requires a plan object."})
        plan = {}
    payload_section = plan.get("payload")
    if not isinstance(payload_section, dict):
        errors.append({"code": "payload_required", "message": "LLM plan requires a payload object."})
        payload_section = {}

    for collection, roi_type in {
        "indicators": "indicator",
        "meters": "meter",
        "switches": "switch",
        "water_leak_rois": "water_leak",
    }.items():
        values = payload_section.get(collection, [])
        if values is None:
            continue
        if not isinstance(values, list):
            errors.append({"code": "collection_must_be_list", "collection": collection})
            continue
        for item in values:
            if not isinstance(item, dict):
                errors.append({"code": "roi_item_must_be_object", "collection": collection})
                continue
            declared_type = str(item.get("type") or roi_type).strip()
            if declared_type not in ALLOWED_LLM_ROI_TYPES:
                errors.append({"code": "unsupported_roi_type", "roi_type": declared_type})

    return {
        "ok": not errors,
        "errors": errors,
        "normalized": payload if not errors else None,
        "status": get_llm_adapter_status(),
    }


def choose_parser_mode(config: Any = None) -> Dict[str, Any]:
    status = get_llm_adapter_status(config)
    if status["enabled"] and status.get("parse_enabled"):
        return {
            "mode": "llm_optional",
            "active_source": "rule_based_fallback",
            "llm_available": True,
            "dry_run_preserved": True,
            "diff_required": True,
            "manual_confirmation_required": True,
        }
    return {
        "mode": "rule_based",
        "active_source": "rule_based",
        "llm_available": bool(status["enabled"]),
        "dry_run_preserved": True,
        "diff_required": True,
        "manual_confirmation_required": True,
    }
