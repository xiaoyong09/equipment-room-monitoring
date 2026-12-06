"""Copilot helpers for natural-language ROI configuration previews."""

from .execution_service import CopilotExecutionService
from .intent_parser import parse_copilot_message
from .plan_builder import build_copilot_plan
from .safety import validate_execute_safety
from .apply_service import build_append_only_after_state, build_camera_roi_snapshot
from .persist_service import persist_prepared_apply

__all__ = [
    "CopilotExecutionService",
    "build_append_only_after_state",
    "build_copilot_plan",
    "build_camera_roi_snapshot",
    "persist_prepared_apply",
    "parse_copilot_message",
    "validate_execute_safety",
]
