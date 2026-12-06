from datetime import UTC, datetime, timedelta
from pathlib import Path
import zipfile

from backend.core.background_task_archives import (
    build_background_job_archive,
    cleanup_background_job_archives,
)
from backend.core.background_task_center import (
    build_background_task_item,
    extract_background_task_logs,
    summarize_background_tasks,
)
from backend.core.background_task_registry import get_background_task_type, list_background_task_types


def test_background_task_projection_and_bounded_logs():
    job = {
        "id": "task-1",
        "profile": "full-regression",
        "status": "running",
        "result": {"refresh": {"release_regression": {"stdout_tail": "abcdef"}}},
        "error": {},
    }

    item = build_background_task_item(job, task_type="ops_health_refresh", display_name="巡检")
    logs = extract_background_task_logs(job, limit=3)

    assert item["task_type"] == "ops_health_refresh"
    assert item["display_name"] == "巡检"
    assert item["can_cancel"] is True
    assert logs["stdout_tail"] == "def"
    assert logs["available"] is True


def test_background_task_archive_and_retention_cleanup(tmp_path):
    artifact = tmp_path / "evidence.json"
    artifact.write_text("{}", encoding="utf-8")
    archive_root = tmp_path / "archives"
    job = {
        "id": "task-archive",
        "profile": "summary",
        "status": "succeeded",
        "result": {"artifacts": {"report_path": str(artifact)}},
        "error": {},
    }

    result = build_background_job_archive(job, archive_root, task_type="ops_health_refresh")
    archive_path = Path(result["archive_path"])
    assert archive_path.exists()
    with zipfile.ZipFile(archive_path) as archive:
        assert "manifest.json" in archive.namelist()
        assert "artifacts.json" in archive.namelist()
        assert any(name.startswith("evidence/") for name in archive.namelist())

    old = archive_root / "background-job-old.zip"
    old.write_bytes(b"old")
    old_time = (datetime.now(UTC) - timedelta(days=31)).timestamp()
    import os

    os.utime(old, (old_time, old_time))
    cleanup = cleanup_background_job_archives(archive_root, prefix="background-job-", max_age_days=30)
    assert old.name in cleanup["deleted"]
    assert not old.exists()


def test_background_task_summary_counts_status_types_and_duration():
    items = [
        {"status": "succeeded", "task_type": "ops_health_refresh", "duration_seconds": 10},
        {"status": "failed", "task_type": "ops_health_refresh", "duration_seconds": 20},
        {"status": "running", "task_type": "diagnostics", "duration_seconds": 5},
    ]

    summary = summarize_background_tasks(items)

    assert summary["total"] == 3
    assert summary["active"] == 1
    assert summary["counts"]["failed"] == 1
    assert summary["type_counts"]["ops_health_refresh"] == 2
    assert summary["success_rate"] == 0.5
    assert summary["average_duration_seconds"] == 11.667
    assert summary["queue_depth"] == 0
    assert summary["retry_total"] == 0
    assert summary["execution_node_counts"]["unassigned"] == 3


def test_background_task_registry_separates_available_and_planned_types():
    available = list_background_task_types(include_planned=False)
    all_types = list_background_task_types()

    assert [item["task_type"] for item in available] == ["ops_health_refresh", "release_regression", "postgresql_cutover_drill", "external_roi_replay", "diagnostics_export"]
    assert len(all_types) >= 5
    assert get_background_task_type("release_regression")["state"] == "available"
    assert get_background_task_type("postgresql_cutover_drill")["state"] == "available"
    assert get_background_task_type("external_roi_replay")["state"] == "available"
    assert get_background_task_type("diagnostics_export")["state"] == "available"
    assert "archive" in get_background_task_type("ops_health_refresh")["capabilities"]
