"""Small schema helpers for Copilot dry-run responses."""

from __future__ import annotations

import hashlib
import json
from typing import Any, Dict


SCHEMA_VERSION = "copilot.roi.v1"


def build_apply_token(intent: Dict[str, Any], plan: Dict[str, Any]) -> str:
    token_payload = {
        "schema_version": SCHEMA_VERSION,
        "message": intent.get("message", ""),
        "camera_id": intent.get("camera_id", ""),
        "payload": plan.get("payload", {}),
    }
    raw = json.dumps(token_payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def response_envelope(
    *,
    intent: Dict[str, Any],
    plan: Dict[str, Any],
    dry_run: bool,
    diff_preview: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    default_diff = {
        "append": [],
        "skip": [],
        "replace": [],
        "conflicts": [],
        "impact_summary": {
            "append_count": 0,
            "skip_count": 0,
            "replace_count": 0,
            "conflict_count": 0,
            "blocking_count": 0,
            "requires_confirmation_count": 0,
            "existing_active_rule_count": 0,
            "will_append": False,
            "will_skip_existing": False,
            "has_blocking_conflicts": False,
            "requires_replace_confirmation": False,
        },
    }
    return {
        "schema_version": SCHEMA_VERSION,
        "dry_run": bool(dry_run),
        "intent": intent,
        "plan": plan,
        "apply_token": build_apply_token(intent, plan),
        "diff_preview": diff_preview or default_diff,
        "will_write": False,
    }
