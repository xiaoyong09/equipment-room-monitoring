"""Compatibility wrapper for operations health refresh job archives."""

from backend.core.background_task_archives import build_background_job_archive


def build_ops_health_refresh_job_archive(job: dict, output_root) -> dict:
    """Build the legacy ops-health archive shape through the shared builder."""

    result = build_background_job_archive(
        job,
        output_root,
        task_type="ops_health_refresh",
        archive_prefix="ops-health-refresh-job",
        schema_version="ops-health-refresh-job-archive.v1",
        readme_title="Ops Health Refresh Job Archive",
    )
    result.pop("task_type", None)
    return result
