from datetime import UTC, datetime, timedelta
import sqlite3

import main
from backend.models.ops_health import OpsHealthRefreshJobRecord
from backend.services.database import DatabaseService


def test_ops_health_refresh_jobs_persist_and_filter_by_status(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    running = OpsHealthRefreshJobRecord(
        id="ops-job-running",
        profile="full-regression",
        status="running",
        actor="admin",
        started_at=datetime.now(),
    )
    done = OpsHealthRefreshJobRecord(
        id="ops-job-done",
        profile="light",
        task_type="release_regression",
        status="succeeded",
        actor="admin",
        parameters={"source": "test"},
        progress=1.0,
        retry_count=2,
        execution_node="node-a",
        timeout_seconds=1800,
        idempotency_key="release-test-1",
        result={"ready": True},
        finished_at=datetime.now(),
    )

    assert db.save_ops_health_refresh_job(running) is True
    assert db.save_ops_health_refresh_job(done) is True

    restored = db.get_ops_health_refresh_job("ops-job-done")
    active = db.list_ops_health_refresh_jobs(profile="full-regression", statuses=["queued", "running"])

    assert restored is not None
    assert restored.result["ready"] is True
    assert restored.task_type == "release_regression"
    assert restored.parameters["source"] == "test"
    assert restored.progress == 1.0
    assert restored.retry_count == 2
    assert restored.execution_node == "node-a"
    assert restored.timeout_seconds == 1800
    assert restored.idempotency_key == "release-test-1"
    assert [job.id for job in active] == ["ops-job-running"]
    assert db.count_ops_health_refresh_jobs(profile="full-regression", statuses=["queued", "running"]) == 1

    generic = db.get_background_task("ops-job-done")
    generic_active = db.list_background_tasks(profile="full-regression", statuses=["queued", "running"])
    assert generic is not None
    assert generic.task_type == "release_regression"
    assert generic.result["ready"] is True
    assert [job.id for job in generic_active] == ["ops-job-running"]
    assert db.count_background_tasks(profile="full-regression", statuses=["queued", "running"]) == 1

    with sqlite3.connect(tmp_path / "monitor.db") as connection:
        assert connection.execute("SELECT COUNT(*) FROM background_tasks").fetchone()[0] == 2


def test_mark_interrupted_ops_health_refresh_jobs_only_closes_active_jobs(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    db.save_ops_health_refresh_job(OpsHealthRefreshJobRecord(id="ops-job-queued", status="queued"))
    db.save_ops_health_refresh_job(OpsHealthRefreshJobRecord(id="ops-job-running", status="running"))
    db.save_ops_health_refresh_job(OpsHealthRefreshJobRecord(id="ops-job-done", status="succeeded", result={"ready": True}))

    count = db.mark_interrupted_ops_health_refresh_jobs("restart")

    queued = db.get_ops_health_refresh_job("ops-job-queued")
    running = db.get_ops_health_refresh_job("ops-job-running")
    done = db.get_ops_health_refresh_job("ops-job-done")
    assert count == 2
    assert queued.status == "failed"
    assert queued.error["message"] == "restart"
    assert running.status == "failed"
    assert running.finished_at is not None
    assert done.status == "succeeded"
    assert done.result["ready"] is True


def test_existing_ops_health_job_table_gets_generic_task_columns(tmp_path):
    db_path = tmp_path / "legacy.db"
    with sqlite3.connect(db_path) as connection:
        connection.execute(
            """
            CREATE TABLE ops_health_refresh_jobs (
                id TEXT PRIMARY KEY,
                profile TEXT NOT NULL,
                status TEXT NOT NULL,
                actor TEXT DEFAULT 'api',
                result TEXT DEFAULT '{}',
                error TEXT DEFAULT '{}',
                created_at TEXT NOT NULL,
                started_at TEXT DEFAULT '',
                finished_at TEXT DEFAULT ''
            )
            """
        )
        connection.execute(
            """
            INSERT INTO ops_health_refresh_jobs
            (id, profile, status, actor, result, error, created_at, started_at, finished_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("legacy-task", "release-regression", "succeeded", "admin", '{"ready": true}', "{}", datetime.now().isoformat(), "", ""),
        )

    db = DatabaseService(str(db_path))
    with sqlite3.connect(db_path) as connection:
        columns = {row[1] for row in connection.execute("PRAGMA table_info(ops_health_refresh_jobs)")}
        generic_columns = {row[1] for row in connection.execute("PRAGMA table_info(background_tasks)")}
        generic_row = connection.execute("SELECT id, task_type, result FROM background_tasks WHERE id = ?", ("legacy-task",)).fetchone()

    assert {"task_type", "parameters", "progress", "retry_count", "execution_node", "timeout_seconds", "idempotency_key", "lease_id", "lease_expires_at", "last_heartbeat_at"}.issubset(columns)
    assert {"task_type", "parameters", "progress", "retry_count", "execution_node", "timeout_seconds", "idempotency_key", "lease_id", "lease_expires_at", "last_heartbeat_at"}.issubset(generic_columns)
    assert generic_row[0] == "legacy-task"
    assert generic_row[1] == "release_regression"
    assert '"ready": true' in generic_row[2]
    assert db.get_background_task("legacy-task").task_type == "release_regression"


def test_save_ops_health_refresh_job_keeps_legacy_and_generic_rows_in_sync(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    record = OpsHealthRefreshJobRecord(id="sync-task", status="running", progress=0.4, result={"step": 2})

    assert db.save_ops_health_refresh_job(record) is True
    record.status = "succeeded"
    record.progress = 1.0
    record.result = {"ready": True}
    assert db.save_ops_health_refresh_job(record) is True

    legacy = db.get_ops_health_refresh_job("sync-task")
    generic = db.get_background_task("sync-task")
    assert legacy.to_dict() == generic.to_dict()


def test_background_task_mirror_inspection_and_repair(tmp_path):
    db_path = tmp_path / "monitor.db"
    db = DatabaseService(str(db_path))
    record = OpsHealthRefreshJobRecord(id="mirror-task", status="succeeded", result={"ready": True})
    assert db.save_ops_health_refresh_job(record) is True

    with sqlite3.connect(db_path) as connection:
        connection.execute("DELETE FROM background_tasks WHERE id = ?", (record.id,))

    before = db.inspect_background_task_mirror()
    assert before["ready"] is False
    assert before["missing_in_generic"] == [record.id]
    assert before["difference_count"] == 1

    repaired = db.repair_background_task_mirror()
    assert repaired["repaired"] == [record.id]
    assert repaired["after"]["ready"] is True


def test_background_task_lease_claim_heartbeat_and_reclaim(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    record = OpsHealthRefreshJobRecord(id="lease-task", status="queued", timeout_seconds=60)
    assert db.save_ops_health_refresh_job(record) is True

    claimed = db.claim_background_task("lease-task", execution_node="node-a", lease_seconds=30)
    assert claimed is not None
    assert claimed.status == "running"
    assert claimed.execution_node == "node-a"
    assert claimed.lease_id
    assert claimed.lease_expires_at is not None
    assert db.claim_background_task("lease-task", execution_node="node-b", lease_seconds=30) is None

    heartbeat = db.heartbeat_background_task(
        "lease-task",
        execution_node="node-a",
        lease_id=claimed.lease_id,
        lease_seconds=30,
    )
    assert heartbeat is not None
    assert heartbeat.last_heartbeat_at is not None
    assert db.heartbeat_background_task("lease-task", execution_node="node-b", lease_id=claimed.lease_id) is None

    heartbeat.lease_expires_at = datetime.now(UTC) - timedelta(seconds=1)
    assert db.save_ops_health_refresh_job(heartbeat) is True
    assert db.reclaim_expired_background_tasks() == 1
    reclaimed = db.get_background_task("lease-task")
    assert reclaimed.status == "queued"
    assert reclaimed.retry_count == 1
    assert reclaimed.lease_id == ""
    assert reclaimed.error["lease_reclaimed"] is True


def test_main_task_projection_prefers_generic_background_task_store(monkeypatch):
    record = OpsHealthRefreshJobRecord(
        id="generic-only",
        profile="release-regression",
        task_type="release_regression",
        status="succeeded",
        result={"ready": True},
    )

    class GenericTaskStore:
        def get_background_task(self, task_id):
            assert task_id == "generic-only"
            return record

        def get_ops_health_refresh_job(self, _task_id):
            raise AssertionError("legacy task store should not be read when generic data exists")

        def list_background_tasks(self, **_kwargs):
            return [record]

        def list_ops_health_refresh_jobs(self, **_kwargs):
            raise AssertionError("legacy task list should not be read when generic data exists")

        def count_background_tasks(self, **_kwargs):
            return 1

        def count_ops_health_refresh_jobs(self, **_kwargs):
            raise AssertionError("legacy task count should not be read when generic data exists")

    monkeypatch.setattr(main, "db_service", GenericTaskStore())

    assert main._get_persisted_ops_health_refresh_job("generic-only")["task_type"] == "release_regression"
    assert [item["id"] for item in main._list_persisted_ops_health_refresh_jobs(10)] == ["generic-only"]
    assert main._count_persisted_ops_health_refresh_jobs("release-regression", ["succeeded"]) == 1
