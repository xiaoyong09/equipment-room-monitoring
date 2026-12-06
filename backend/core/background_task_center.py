"""Shared projections and log helpers for background operational tasks."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Iterable

from backend.services.background_jobs import ACTIVE_JOB_STATUSES, BackgroundJobRunner


def build_background_task_item(
    job: dict,
    *,
    task_type: str,
    display_name: str = "",
    archive_available: bool = True,
) -> dict:
    """Expose a stable task-center shape while preserving the job payload."""

    item = BackgroundJobRunner.public_job(job)
    item.update(
        {
            "task_type": str(task_type or "background").strip() or "background",
            "display_name": str(display_name or task_type or "Background task").strip(),
            "archive_available": bool(archive_available),
            "can_cancel": str(job.get("status") or "").strip().lower() in ACTIVE_JOB_STATUSES,
            "duration_seconds": _duration_seconds(job),
        }
    )
    return item


def _parse_datetime(value: Any) -> datetime | None:
    if not value:
        return None
    if isinstance(value, datetime):
        parsed = value
    else:
        try:
            parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError:
            return None
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed


def _duration_seconds(job: dict) -> float | None:
    started = _parse_datetime(job.get("started_at"))
    if not started:
        return None
    finished = _parse_datetime(job.get("finished_at")) or datetime.now(UTC)
    return max(0.0, round((finished - started).total_seconds(), 3))


def summarize_background_tasks(items: Iterable[dict]) -> dict:
    """Aggregate task-center items for queue and reliability dashboards."""

    rows = [item for item in items if isinstance(item, dict)]
    counts = {status: 0 for status in ("queued", "running", "cancelling", "succeeded", "failed", "cancelled")}
    type_counts: dict[str, int] = {}
    node_counts: dict[str, int] = {}
    durations = []
    retry_total = 0
    lease_expired = 0
    oldest_queued_seconds = None
    now = datetime.now(UTC)
    for item in rows:
        status = str(item.get("status") or "unknown").strip().lower()
        counts[status] = counts.get(status, 0) + 1
        task_type = str(item.get("task_type") or "background").strip() or "background"
        type_counts[task_type] = type_counts.get(task_type, 0) + 1
        node = str(item.get("execution_node") or "unassigned").strip() or "unassigned"
        node_counts[node] = node_counts.get(node, 0) + 1
        retry_total += int(item.get("retry_count") or 0)
        lease_expires_at = _parse_datetime(item.get("lease_expires_at"))
        if status in ACTIVE_JOB_STATUSES and lease_expires_at and lease_expires_at < now:
            lease_expired += 1
        if status == "queued":
            created_at = _parse_datetime(item.get("created_at"))
            if created_at:
                age = max(0.0, round((now - created_at).total_seconds(), 3))
                oldest_queued_seconds = max(oldest_queued_seconds or 0.0, age)
        duration = item.get("duration_seconds")
        if isinstance(duration, (int, float)):
            durations.append(float(duration))

    completed = counts["succeeded"] + counts["failed"] + counts["cancelled"]
    success_rate = counts["succeeded"] / completed if completed else None
    return {
        "total": len(rows),
        "active": counts["queued"] + counts["running"] + counts["cancelling"],
        "counts": counts,
        "type_counts": type_counts,
        "execution_node_counts": node_counts,
        "queue_depth": counts["queued"],
        "retry_total": retry_total,
        "lease_expired": lease_expired,
        "oldest_queued_seconds": oldest_queued_seconds,
        "completed": completed,
        "success_rate": round(success_rate, 4) if success_rate is not None else None,
        "average_duration_seconds": round(sum(durations) / len(durations), 3) if durations else None,
    }


def extract_background_task_logs(job: dict, *, limit: int = 4000) -> dict:
    """Return bounded stdout/stderr tails from a task result without exposing paths."""

    result = job.get("result") if isinstance(job.get("result"), dict) else {}
    refresh = result.get("refresh") if isinstance(result.get("refresh"), dict) else {}
    regression = result.get("release_regression") if isinstance(result.get("release_regression"), dict) else {}
    if not regression:
        regression = refresh.get("release_regression") if isinstance(refresh.get("release_regression"), dict) else {}
    error = job.get("error") if isinstance(job.get("error"), dict) else {}

    def bounded(value: Any) -> str:
        text = str(value or "")
        return text if len(text) <= limit else text[-limit:]

    return {
        "stdout_tail": bounded(regression.get("stdout_tail")),
        "stderr_tail": bounded(regression.get("stderr_tail")),
        "error_message": bounded(error.get("message")),
        "available": bool(regression.get("stdout_tail") or regression.get("stderr_tail") or error.get("message")),
    }
