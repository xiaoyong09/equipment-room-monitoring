import asyncio

from backend.models.ops_health import OpsHealthRefreshJobRecord
from backend.services.background_worker import BackgroundWorker
from backend.services.database import DatabaseService
from scripts.run_background_worker import parse_args


def test_background_worker_claims_and_executes_persisted_task(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    db.save_ops_health_refresh_job(
        OpsHealthRefreshJobRecord(
            id="worker-task",
            profile="summary",
            task_type="ops_health_refresh",
            status="queued",
            timeout_seconds=30,
        )
    )

    worker = BackgroundWorker(
        db=db,
        execute_profile=lambda profile: {"profile": profile, "ready": True},
        node_id="worker-a",
        poll_seconds=0.01,
    )
    result = asyncio.run(worker.run_once())

    assert result["claimed"] == 1
    assert result["executed"] == ["worker-task"]
    restored = db.get_background_task("worker-task")
    assert restored.status == "succeeded"
    assert restored.result["profile"] == "summary"
    assert restored.execution_node == "worker-a"
    assert restored.lease_id == ""


def test_background_worker_profile_filter_leaves_other_tasks_queued(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    for task_id, profile in (("worker-summary", "summary"), ("worker-light", "light")):
        db.save_ops_health_refresh_job(
            OpsHealthRefreshJobRecord(id=task_id, profile=profile, status="queued")
        )

    worker = BackgroundWorker(
        db=db,
        execute_profile=lambda profile: {"profile": profile},
        node_id="worker-a",
        profile="summary",
    )
    asyncio.run(worker.run_once())

    assert db.get_background_task("worker-summary").status == "succeeded"
    assert db.get_background_task("worker-light").status == "queued"


def test_background_worker_cli_parses_single_cycle_and_scope():
    args = parse_args(["--once", "--node-id", "worker-b", "--batch-size", "3", "--profile", "summary"])

    assert args.once is True
    assert args.node_id == "worker-b"
    assert args.batch_size == 3
    assert args.profile == "summary"


def test_worker_node_registry_tracks_heartbeat_and_stop(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    registered = db.save_background_worker_node(
        "worker-node",
        host="host-a",
        process_id=123,
        version="background-worker.v1",
        metadata={"profile": "all"},
    )
    assert registered["status"] == "online"
    assert registered["metadata"]["profile"] == "all"

    heartbeat = db.heartbeat_background_worker_node("worker-node", last_task_at="task-1")
    assert heartbeat["last_task_at"] == "task-1"
    assert db.list_background_worker_nodes()[0]["status"] == "online"

    stopped = db.stop_background_worker_node("worker-node")
    assert stopped["status"] == "offline"
