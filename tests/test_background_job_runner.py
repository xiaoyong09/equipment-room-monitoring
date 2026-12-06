import asyncio
import threading
import time

import pytest

from backend.services.background_jobs import BackgroundJobConflictError, BackgroundJobRunner


def test_background_job_runner_creates_persists_and_lists_jobs():
    saved = []
    runner = BackgroundJobRunner(
        memory_jobs={},
        save_job=lambda job: saved.append(dict(job)),
        job_prefix="test_job",
        now=lambda: "2026-07-13T00:00:00Z",
    )

    job = runner.create_job(
        profile="summary",
        actor="admin",
        allowed_profiles={"summary", "full-regression"},
    )
    jobs, total = runner.list_recent_jobs()

    assert job["id"].startswith("test_job_")
    assert job["status"] == "queued"
    assert job["actor"] == "admin"
    assert saved[-1]["id"] == job["id"]
    assert total == 1
    assert jobs[0]["id"] == job["id"]


def test_background_job_runner_rejects_unknown_and_exclusive_active_profile():
    runner = BackgroundJobRunner(memory_jobs={}, job_prefix="test_job")
    with pytest.raises(ValueError):
        runner.create_job(profile="unknown", actor="admin", allowed_profiles={"summary"})

    runner.create_job(
        profile="full-regression",
        actor="admin",
        allowed_profiles={"full-regression"},
        exclusive_profiles={"full-regression"},
    )

    with pytest.raises(BackgroundJobConflictError):
        runner.create_job(
            profile="full-regression",
            actor="admin",
            allowed_profiles={"full-regression"},
            exclusive_profiles={"full-regression"},
        )


def test_background_job_runner_executes_success_and_failure_callbacks():
    events = []
    runner = BackgroundJobRunner(memory_jobs={}, job_prefix="test_job")
    success = runner.create_job(profile="summary", actor="admin", allowed_profiles={"summary", "light"})
    failure = runner.create_job(profile="light", actor="admin", allowed_profiles={"summary", "light"})

    def run_profile(profile):
        if profile == "light":
            raise RuntimeError("boom")
        return {"profile": profile, "ready": True}

    asyncio.run(
        runner.execute_job(
            job_id=success["id"],
            run_profile=run_profile,
            on_success=lambda job: events.append(("success", job["id"])),
            on_failure=lambda job: events.append(("failure", job["id"])),
        )
    )
    asyncio.run(
        runner.execute_job(
            job_id=failure["id"],
            run_profile=run_profile,
            on_success=lambda job: events.append(("success", job["id"])),
            on_failure=lambda job: events.append(("failure", job["id"])),
        )
    )

    assert runner.get_job(success["id"])["status"] == "succeeded"
    assert runner.get_job(success["id"])["result"]["ready"] is True
    assert runner.get_job(failure["id"])["status"] == "failed"
    assert runner.get_job(failure["id"])["error"]["message"] == "boom"
    assert ("success", success["id"]) in events
    assert ("failure", failure["id"]) in events


def test_background_job_runner_trims_old_memory_jobs():
    counter = {"value": 0}

    def now():
        counter["value"] += 1
        return f"2026-07-13T00:00:{counter['value']:02d}Z"

    memory_jobs = {}
    runner = BackgroundJobRunner(memory_jobs=memory_jobs, job_prefix="test_job", job_limit=2, now=now)
    first = runner.create_job(profile="summary", actor="admin", allowed_profiles={"summary"})
    second = runner.create_job(profile="summary", actor="admin", allowed_profiles={"summary"})
    third = runner.create_job(profile="summary", actor="admin", allowed_profiles={"summary"})

    assert first["id"] not in memory_jobs
    assert second["id"] in memory_jobs
    assert third["id"] in memory_jobs


def test_background_job_runner_cancels_queued_job_before_execution():
    events = []
    runner = BackgroundJobRunner(memory_jobs={}, job_prefix="test_job")
    job = runner.create_job(profile="summary", actor="admin", allowed_profiles={"summary"})

    cancelled = runner.cancel_job(job["id"], reason="not needed")
    asyncio.run(
        runner.execute_job(
            job_id=job["id"],
            run_profile=lambda profile: {"profile": profile},
            on_cancelled=lambda item: events.append(("cancelled", item["id"])),
        )
    )

    assert cancelled["status"] == "cancelled"
    assert runner.get_job(job["id"])["status"] == "cancelled"
    assert runner.get_job(job["id"])["error"]["message"] == "not needed"
    assert ("cancelled", job["id"]) in events


def test_background_job_runner_marks_running_job_cancelled_after_work_finishes():
    started = threading.Event()
    release = threading.Event()
    events = []
    runner = BackgroundJobRunner(memory_jobs={}, job_prefix="test_job")
    job = runner.create_job(profile="summary", actor="admin", allowed_profiles={"summary"})

    def run_profile(profile):
        started.set()
        release.wait(timeout=2)
        return {"profile": profile, "ready": True}

    async def run_and_cancel():
        task = asyncio.create_task(
            runner.execute_job(
                job_id=job["id"],
                run_profile=run_profile,
                on_cancelled=lambda item: events.append(("cancelled", item["id"])),
            )
        )
        while not started.is_set():
            await asyncio.sleep(0.01)
        cancelling = runner.cancel_job(job["id"], reason="operator stop")
        assert cancelling["status"] == "cancelling"
        release.set()
        await task

    asyncio.run(run_and_cancel())

    restored = runner.get_job(job["id"])
    assert restored["status"] == "cancelled"
    assert restored["result"]["ready"] is True
    assert restored["error"]["cancel_requested"] is True
    assert ("cancelled", job["id"]) in events


def test_background_job_runner_reuses_idempotency_key_and_renews_lease():
    persisted = {}
    heartbeat_calls = []

    def claim(job_id, node, lease_seconds):
        job = dict(persisted[job_id])
        job.update({"status": "running", "execution_node": node, "lease_id": "lease-1", "lease_expires_at": "future"})
        return job

    def heartbeat(job):
        heartbeat_calls.append(job["id"])
        refreshed = dict(job)
        refreshed["last_heartbeat_at"] = "heartbeat"
        return refreshed

    existing = {"id": "existing", "status": "succeeded", "idempotency_key": "same-key"}
    runner = BackgroundJobRunner(
        memory_jobs={},
        job_prefix="test_job",
        find_by_idempotency_key=lambda key: existing if key == "same-key" else None,
        claim_job=claim,
        heartbeat_job=heartbeat,
        execution_node="node-a",
        lease_seconds=5,
    )
    reused = runner.create_job(profile="summary", actor="admin", allowed_profiles={"summary"}, idempotency_key="same-key")
    assert reused is existing

    job = runner.create_job(profile="summary", actor="admin", allowed_profiles={"summary"}, idempotency_key="new-key")
    persisted[job["id"]] = dict(job)
    asyncio.run(
        runner.execute_job(
            job_id=job["id"],
            run_profile=lambda _profile: (time.sleep(1.2) or {"ready": True}),
        )
    )
    assert heartbeat_calls == [job["id"]]
    assert runner.get_job(job["id"])["status"] == "succeeded"


def test_background_job_runner_enforces_global_active_capacity():
    runner = BackgroundJobRunner(memory_jobs={}, job_prefix="test_job", max_active_jobs=1)
    runner.create_job(profile="summary", actor="admin", allowed_profiles={"summary", "light"})

    with pytest.raises(BackgroundJobConflictError, match="capacity"):
        runner.create_job(profile="light", actor="admin", allowed_profiles={"summary", "light"})
