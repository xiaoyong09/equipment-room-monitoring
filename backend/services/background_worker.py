"""Independent worker loop for persisted background tasks."""

from __future__ import annotations

import asyncio
import os
import socket
from typing import Callable, Optional

from backend.models.ops_health import OpsHealthRefreshJobRecord
from backend.services.background_jobs import BackgroundJobRunner


class BackgroundWorker:
    def __init__(
        self,
        *,
        db,
        execute_profile: Callable[[str], dict],
        node_id: str,
        poll_seconds: float = 2.0,
        batch_size: int = 1,
        profile: str = "",
        on_success: Optional[Callable[[dict], None]] = None,
        on_failure: Optional[Callable[[dict], None]] = None,
        on_cancelled: Optional[Callable[[dict], None]] = None,
        version: str = "",
    ):
        self.db = db
        self.execute_profile = execute_profile
        self.node_id = str(node_id or "local").strip() or "local"
        self.poll_seconds = max(0.1, float(poll_seconds or 2.0))
        self.batch_size = max(1, min(int(batch_size or 1), 16))
        self.profile = str(profile or "").strip().lower()
        self.on_success = on_success
        self.on_failure = on_failure
        self.on_cancelled = on_cancelled
        self.version = str(version or "").strip()
        self.stop_event = asyncio.Event()

    def register(self, *, metadata: Optional[dict] = None) -> Optional[dict]:
        method = getattr(self.db, "save_background_worker_node", None)
        if not method:
            return None
        return method(
            self.node_id,
            status="online",
            host=socket.gethostname(),
            process_id=os.getpid(),
            version=self.version,
            metadata=metadata or {},
        )

    async def run_once(self) -> dict:
        heartbeat = getattr(self.db, "heartbeat_background_worker_node", None)
        if heartbeat:
            await asyncio.to_thread(heartbeat, self.node_id)
        reclaimed = await asyncio.to_thread(self.db.reclaim_expired_background_tasks)
        tasks = await asyncio.to_thread(
            self.db.list_background_tasks,
            profile=self.profile,
            statuses=["queued"],
            limit=self.batch_size,
        )
        executed = []
        skipped = []
        for task in tasks:
            claimed = await asyncio.to_thread(
                self.db.claim_background_task,
                task.id,
                execution_node=self.node_id,
                lease_seconds=max(5, int(task.timeout_seconds or 1800)),
            )
            if not claimed:
                skipped.append(task.id)
                continue
            memory_jobs = {claimed.id: claimed.to_dict()}
            runner = BackgroundJobRunner(
                memory_jobs=memory_jobs,
                save_job=self._save_job,
                heartbeat_job=self._heartbeat_job,
                execution_node=self.node_id,
                lease_seconds=max(5, int(claimed.timeout_seconds or 1800)),
            )
            await runner.execute_job(
                job_id=claimed.id,
                run_profile=self.execute_profile,
                on_success=self.on_success,
                on_failure=self.on_failure,
                on_cancelled=self.on_cancelled,
            )
            executed.append(claimed.id)
            if heartbeat:
                await asyncio.to_thread(heartbeat, self.node_id, last_task_at=claimed.id)
        return {
            "node_id": self.node_id,
            "reclaimed": int(reclaimed or 0),
            "claimed": len(executed),
            "executed": executed,
            "skipped": skipped,
        }

    async def run_forever(self) -> None:
        while not self.stop_event.is_set():
            await self.run_once()
            try:
                await asyncio.wait_for(self.stop_event.wait(), timeout=self.poll_seconds)
            except asyncio.TimeoutError:
                continue

    def stop(self) -> None:
        self.stop_event.set()
        method = getattr(self.db, "stop_background_worker_node", None)
        if method:
            method(self.node_id)

    def _save_job(self, job: dict) -> None:
        self.db.save_ops_health_refresh_job(OpsHealthRefreshJobRecord.from_dict(job))

    def _heartbeat_job(self, job: dict) -> Optional[dict]:
        record = self.db.heartbeat_background_task(
            str(job.get("id") or ""),
            execution_node=self.node_id,
            lease_id=str(job.get("lease_id") or ""),
            lease_seconds=int(job.get("timeout_seconds") or 1800),
        )
        return record.to_dict() if record else None
