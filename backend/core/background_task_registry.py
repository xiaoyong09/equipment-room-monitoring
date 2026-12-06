"""Registry of supported and planned background task types."""

from __future__ import annotations

from copy import deepcopy


_TASK_TYPES = (
    {
        "task_type": "ops_health_refresh",
        "display_name": "运维健康巡检",
        "state": "available",
        "source": "ops_health_refresh_jobs",
        "capabilities": ["list", "detail", "logs", "cancel", "archive", "summary"],
    },
    {
        "task_type": "release_regression",
        "display_name": "发布回归",
        "state": "available",
        "source": "scripts/run_release_regression.py",
        "capabilities": ["list", "detail", "logs", "archive", "summary"],
    },
    {
        "task_type": "postgresql_cutover_drill",
        "display_name": "PostgreSQL 切换演练",
        "state": "available",
        "source": "scripts/drill_postgresql_cutover.py",
        "capabilities": ["list", "detail", "logs", "archive", "summary"],
    },
    {
        "task_type": "external_roi_replay",
        "display_name": "外部 ROI 回放",
        "state": "available",
        "source": "scripts/replay_external_roi_service_samples.py",
        "capabilities": ["list", "detail", "logs", "archive", "summary"],
    },
    {
        "task_type": "diagnostics_export",
        "display_name": "现场诊断包",
        "state": "available",
        "source": "backend.core.diagnostics",
        "capabilities": ["list", "detail", "logs", "archive", "summary"],
    },
)


def list_background_task_types(*, include_planned: bool = True) -> list[dict]:
    rows = [item for item in _TASK_TYPES if include_planned or item["state"] == "available"]
    return deepcopy(rows)


def get_background_task_type(task_type: str) -> dict:
    normalized = str(task_type or "").strip().lower()
    for item in _TASK_TYPES:
        if item["task_type"] == normalized:
            return deepcopy(item)
    return {
        "task_type": normalized or "background",
        "display_name": normalized or "后台任务",
        "state": "unknown",
        "source": "",
        "capabilities": ["list", "detail"],
    }
