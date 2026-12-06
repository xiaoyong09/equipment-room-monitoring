"""Reusable background job runner for API-triggered operational tasks."""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timezone
from typing import Callable, Iterable, Optional


ACTIVE_JOB_STATUSES = {"queued", "running", "cancelling"}
TERMINAL_JOB_STATUSES = {"succeeded", "failed", "cancelled"}


class BackgroundJobConflictError(RuntimeError):
    """Raised when an exclusive background job is already active."""


def utc_timestamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


class BackgroundJobRunner:
    def __init__(
        self,
        *,
        memory_jobs: dict[str, dict],
        save_job: Optional[Callable[[dict], None]] = None,
        get_job: Optional[Callable[[str], Optional[dict]]] = None,
        list_jobs: Optional[Callable[[int], list[dict]]] = None,
        count_jobs: Optional[Callable[[str, list[str]], int]] = None,
        claim_job: Optional[Callable[[str, str, int], Optional[dict]]] = None,
        heartbeat_job: Optional[Callable[[dict], Optional[dict]]] = None,
        find_by_idempotency_key: Optional[Callable[[str], Optional[dict]]] = None,
        job_prefix: str = "job",
        job_limit: int = 20,
        now: Callable[[], str] = utc_timestamp,
        execution_node: str = "",
        lease_seconds: int = 1800,
        max_active_jobs: int = 0,
    ):
        self.memory_jobs = memory_jobs
        self.save_job = save_job
        self.get_persisted_job = get_job
        self.list_persisted_jobs = list_jobs
        self.count_persisted_jobs = count_jobs
        self.claim_persisted_job = claim_job
        self.heartbeat_persisted_job = heartbeat_job
        self.find_persisted_by_idempotency_key = find_by_idempotency_key
        self.job_prefix = job_prefix
        self.job_limit = int(job_limit or 20)
        self.now = now
        self.execution_node = str(execution_node or "").strip()
        self.lease_seconds = max(5, int(lease_seconds or 1800))
        self.max_active_jobs = max(0, int(max_active_jobs or 0))

    @staticmethod
    def public_job(job: dict) -> dict:
        return {
            "id": job.get("id"),
            "profile": job.get("profile"),
            "task_type": job.get("task_type"),
            "status": job.get("status"),
            "actor": job.get("actor"),
            "parameters": job.get("parameters") or {},
            "progress": float(job.get("progress") or 0),
            "retry_count": int(job.get("retry_count") or 0),
            "execution_node": job.get("execution_node") or "",
            "timeout_seconds": int(job.get("timeout_seconds") or 0),
            "idempotency_key": job.get("idempotency_key") or "",
            "lease_expires_at": job.get("lease_expires_at"),
            "last_heartbeat_at": job.get("last_heartbeat_at"),
            "lease_active": bool(job.get("lease_id") and job.get("lease_expires_at")),
            "created_at": job.get("created_at"),
            "started_at": job.get("started_at"),
            "finished_at": job.get("finished_at"),
            "result": job.get("result") or None,
            "error": job.get("error") or None,
        }

    def get_job(self, job_id: str) -> Optional[dict]:
        if job_id in self.memory_jobs:
            return self.memory_jobs[job_id]
        if self.get_persisted_job:
            return self.get_persisted_job(job_id)
        return None

    def list_recent_jobs(self, limit: int = 50) -> tuple[list[dict], int]:
        if self.list_persisted_jobs and self.count_persisted_jobs:
            jobs = self.list_persisted_jobs(limit)
            total = self.count_persisted_jobs("", [])
            return jobs, total
        jobs = sorted(
            self.memory_jobs.values(),
            key=lambda item: str(item.get("created_at") or ""),
            reverse=True,
        )
        return jobs[: max(1, int(limit or 50))], len(jobs)

    def count_active(self, profile: str) -> int:
        active_statuses = sorted(ACTIVE_JOB_STATUSES)
        if self.count_persisted_jobs:
            return self.count_persisted_jobs(profile, active_statuses)
        return sum(
            1
            for job in self.memory_jobs.values()
            if (not profile or job.get("profile") == profile) and job.get("status") in ACTIVE_JOB_STATUSES
        )

    def create_job(
        self,
        *,
        profile: str,
        actor: str,
        allowed_profiles: Iterable[str],
        exclusive_profiles: Iterable[str] = (),
        task_type: str = "",
        parameters: Optional[dict] = None,
        timeout_seconds: int = 0,
        execution_node: str = "",
        idempotency_key: str = "",
    ) -> dict:
        normalized_profile = str(profile or "").strip().lower()
        allowed = {str(item).strip().lower() for item in allowed_profiles if str(item).strip()}
        exclusive = {str(item).strip().lower() for item in exclusive_profiles if str(item).strip()}
        if normalized_profile not in allowed:
            raise ValueError("Unsupported background job profile.")
        normalized_idempotency_key = str(idempotency_key or "").strip()
        if normalized_idempotency_key and self.find_persisted_by_idempotency_key:
            existing = self.find_persisted_by_idempotency_key(normalized_idempotency_key)
            if existing:
                return existing
        if self.max_active_jobs and self.count_active("") >= self.max_active_jobs:
            raise BackgroundJobConflictError("Background task capacity is exhausted.")
        if normalized_profile in exclusive and self.count_active(normalized_profile) > 0:
            raise BackgroundJobConflictError(f"An exclusive {normalized_profile} background job is already running.")

        job = {
            "id": f"{self.job_prefix}_{uuid.uuid4().hex}",
            "profile": normalized_profile,
            "task_type": str(task_type or "").strip(),
            "status": "queued",
            "actor": actor or "api",
            "parameters": dict(parameters or {}),
            "progress": 0.0,
            "retry_count": 0,
            "execution_node": str(execution_node or "").strip(),
            "timeout_seconds": max(0, int(timeout_seconds or 0)),
            "idempotency_key": normalized_idempotency_key,
            "lease_id": "",
            "lease_expires_at": None,
            "last_heartbeat_at": None,
            "created_at": self.now(),
            "started_at": None,
            "finished_at": None,
            "result": {},
            "error": {},
        }
        self.memory_jobs[job["id"]] = job
        self._save(job)
        self._trim_memory_jobs()
        return job

    def cancel_job(self, job_id: str, *, reason: str = "Cancellation requested.") -> Optional[dict]:
        job = self.get_job(job_id)
        if not job:
            return None

        status = str(job.get("status") or "").strip().lower()
        if status in TERMINAL_JOB_STATUSES:
            return job

        if status == "queued":
            job["status"] = "cancelled"
            job["finished_at"] = self.now()
        else:
            job["status"] = "cancelling"
        job["error"] = {
            "message": reason,
            "cancel_requested": True,
        }
        self.memory_jobs[job_id] = job
        self._save(job)
        return job

    async def execute_job(
        self,
        *,
        job_id: str,
        run_profile: Callable[[str], dict],
        on_success: Optional[Callable[[dict], None]] = None,
        on_failure: Optional[Callable[[dict], None]] = None,
        on_cancelled: Optional[Callable[[dict], None]] = None,
    ) -> None:
        job = self.get_job(job_id)
        if not job:
            return
        if self.claim_persisted_job:
            claimed = await asyncio.to_thread(
                self.claim_persisted_job,
                job_id,
                self.execution_node or str(job.get("execution_node") or "local"),
                self.lease_seconds,
            )
            if not claimed:
                return
            job = claimed
            self.memory_jobs[job_id] = job
            if str(job.get("status") or "") in TERMINAL_JOB_STATUSES:
                return
        if str(job.get("status") or "") == "cancelled":
            self.memory_jobs[job_id] = job
            self._save(job)
            if on_cancelled:
                on_cancelled(job)
            return
        job["status"] = "running"
        job["started_at"] = self.now()
        job["error"] = {}
        self._save(job)
        heartbeat_task = None
        if self.heartbeat_persisted_job and job.get("lease_id"):
            heartbeat_task = asyncio.create_task(self._heartbeat_loop(job_id))
        try:
            result = await asyncio.to_thread(run_profile, str(job.get("profile") or ""))
            if str(job.get("status") or "") == "cancelling":
                job["status"] = "cancelled"
                job["result"] = result
                job.setdefault("error", {})
                job["error"] = {
                    **(job.get("error") if isinstance(job.get("error"), dict) else {}),
                    "message": "Cancellation requested; job finished after the request.",
                    "cancel_requested": True,
                }
                if on_cancelled:
                    on_cancelled(job)
            else:
                job["status"] = "succeeded"
                job["result"] = result
                job["error"] = {}
                if on_success:
                    on_success(job)
        except Exception as exc:
            job["status"] = "cancelled" if str(job.get("status") or "") == "cancelling" else "failed"
            job["result"] = {}
            job["error"] = {"message": str(exc)}
            if job["status"] == "cancelled" and on_cancelled:
                on_cancelled(job)
            elif on_failure:
                on_failure(job)
        finally:
            if heartbeat_task:
                heartbeat_task.cancel()
                try:
                    await heartbeat_task
                except asyncio.CancelledError:
                    pass
            job["finished_at"] = self.now()
            job["lease_id"] = ""
            job["lease_expires_at"] = None
            self.memory_jobs[job_id] = job
            self._save(job)

    async def _heartbeat_loop(self, job_id: str) -> None:
        interval = max(1, min(self.lease_seconds // 3, 30))
        while True:
            await asyncio.sleep(interval)
            job = self.get_job(job_id)
            if not job or str(job.get("status") or "") in TERMINAL_JOB_STATUSES:
                return
            refreshed = await asyncio.to_thread(self.heartbeat_persisted_job, job)
            if refreshed:
                self.memory_jobs[job_id] = refreshed

    def _save(self, job: dict) -> None:
        if self.save_job:
            self.save_job(job)

    def _trim_memory_jobs(self) -> None:
        if len(self.memory_jobs) <= self.job_limit:
            return
        ordered = sorted(
            self.memory_jobs.values(),
            key=lambda item: str(item.get("created_at") or ""),
            reverse=True,
        )
        keep_ids = {str(item.get("id")) for item in ordered[: self.job_limit]}
        for job_id in list(self.memory_jobs.keys()):
            if job_id not in keep_ids:
                self.memory_jobs.pop(job_id, None)
