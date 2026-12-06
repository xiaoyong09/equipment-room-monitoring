"""Copilot execution facade.

By default this service prepares a non-persistent apply report. Persistence is
available only behind the explicit enable_persist request flag.
"""

from __future__ import annotations

from typing import Any, Dict

from .apply_service import build_append_only_after_state
from .audit_service import append_copilot_audit_event, create_copilot_snapshot
from .diff_builder import build_diff_preview
from .intent_parser import parse_copilot_message
from .llm_adapter import choose_parser_mode
from .plan_builder import build_copilot_plan
from .persist_service import persist_prepared_apply
from .schemas import response_envelope
from .safety import validate_execute_safety


class CopilotExecutionService:
    def __init__(self, camera_service=None, system_config=None):
        self.camera_service = camera_service
        self.system_config = system_config

    def parse(self, message: str, *, camera_id: str = "") -> Dict[str, Any]:
        intent = parse_copilot_message(message, camera_id=camera_id)
        intent["parser"] = choose_parser_mode(self.system_config)
        plan = build_copilot_plan(intent, self.camera_service)
        diff_preview = build_diff_preview(plan, self.camera_service)
        return response_envelope(intent=intent, plan=plan, dry_run=True, diff_preview=diff_preview)

    def execute(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        dry_run = bool(payload.get("dry_run", True))
        message = str(payload.get("message") or "")
        camera_id = str(payload.get("camera_id") or "")
        if dry_run:
            return self.parse(message, camera_id=camera_id)

        intent = parse_copilot_message(message, camera_id=camera_id)
        intent["parser"] = choose_parser_mode(self.system_config)
        plan = build_copilot_plan(intent, self.camera_service)
        diff_preview = build_diff_preview(plan, self.camera_service)
        safety = validate_execute_safety(payload, intent=intent, plan=plan, diff_preview=diff_preview)
        if not safety["ok"]:
            raise ValueError({"message": "Copilot execute safety validation failed.", "safety": safety})

        camera = self.camera_service.get_camera(camera_id) if self.camera_service else None
        prepared_apply = build_append_only_after_state(camera, plan)
        response = {
            **response_envelope(intent=intent, plan=plan, dry_run=False, diff_preview=diff_preview),
            "prepared_apply": prepared_apply,
            "safety": safety,
            "will_write": bool(payload.get("enable_persist", False)),
            "persist_enabled": bool(payload.get("enable_persist", False)),
            "message": "Prepared apply report generated. Persistence is disabled.",
        }
        if not payload.get("enable_persist", False):
            response["will_write"] = False
            return response

        audit_metadata = {
            "operator": payload.get("operator", ""),
            "message": message,
            "apply_token": payload.get("apply_token", ""),
        }
        snapshot = None
        if self.system_config is not None:
            snapshot = create_copilot_snapshot(self.system_config, prepared_apply, metadata=audit_metadata)
            response["rollback_snapshot"] = snapshot
        try:
            response["persist_result"] = persist_prepared_apply(self.camera_service, prepared_apply)
            if self.system_config is not None:
                response["audit_event"] = append_copilot_audit_event(self.system_config, {
                    "event_type": "execute",
                    "status": "success",
                    "snapshot_id": (snapshot or {}).get("snapshot_id", ""),
                    "camera_id": camera_id,
                    "operator": payload.get("operator", ""),
                    "message": message,
                    "apply_token": payload.get("apply_token", ""),
                    "diff_preview": diff_preview,
                    "applied_changes": prepared_apply.get("applied_changes") or [],
                    "skipped_changes": prepared_apply.get("skipped_changes") or [],
                })
        except Exception as exc:
            if self.system_config is not None:
                append_copilot_audit_event(self.system_config, {
                    "event_type": "execute",
                    "status": "failed",
                    "snapshot_id": (snapshot or {}).get("snapshot_id", ""),
                    "camera_id": camera_id,
                    "operator": payload.get("operator", ""),
                    "message": message,
                    "apply_token": payload.get("apply_token", ""),
                    "diff_preview": diff_preview,
                    "error": str(exc),
                })
            raise
        response["message"] = "Prepared apply report persisted."
        return response
