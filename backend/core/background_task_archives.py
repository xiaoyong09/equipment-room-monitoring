"""Reusable archives and retention cleanup for background tasks."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
import zipfile


MAX_EMBEDDED_ARTIFACT_BYTES = 10 * 1024 * 1024


def _safe_name(value: str, fallback: str = "item") -> str:
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "-", str(value or "").strip()).strip("-._")
    return safe or fallback


def _json_default(value: Any) -> str:
    if isinstance(value, Path):
        return str(value)
    return str(value)


def _dump_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2, default=_json_default)


def _collect_artifacts(value: Any, *, trail: str = "$") -> list[dict]:
    artifacts: list[dict] = []
    if isinstance(value, dict):
        for key, child in value.items():
            key_text = str(key)
            child_trail = f"{trail}.{key_text}"
            if isinstance(child, str) and (
                "path" in key_text.lower()
                or key_text.lower().endswith("_file")
                or key_text.lower() in {"json", "markdown"}
            ):
                normalized = child.strip()
                if normalized:
                    artifacts.append(
                        {
                            "source": child_trail,
                            "path": normalized,
                            "exists": Path(normalized).exists(),
                        }
                    )
            artifacts.extend(_collect_artifacts(child, trail=child_trail))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            artifacts.extend(_collect_artifacts(child, trail=f"{trail}[{index}]"))
    return artifacts


def _artifact_archive_name(path: Path, index: int) -> str:
    stem = _safe_name(path.stem, fallback=f"artifact-{index}")
    suffix = path.suffix if path.suffix else ".dat"
    return f"evidence/{index:03d}-{stem}{suffix}"


def build_background_job_archive(
    job: dict,
    output_root,
    *,
    task_type: str = "background",
    archive_prefix: str = "background-job",
    schema_version: str = "background-job-archive.v1",
    readme_title: str = "Background Task Archive",
) -> dict:
    """Build a bounded archive with task metadata, logs, and referenced evidence."""

    output_dir = Path(output_root).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    created_at = datetime.now(UTC).isoformat()
    timestamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%SZ")
    job_id = _safe_name(str(job.get("id") or "background-job"), fallback="background-job")
    prefix = _safe_name(archive_prefix, fallback="background-job")
    archive_path = output_dir / f"{prefix}-{job_id}-{timestamp}.zip"
    suffix = 1
    while archive_path.exists():
        archive_path = output_dir / f"{prefix}-{job_id}-{timestamp}-{suffix}.zip"
        suffix += 1

    result = job.get("result") if isinstance(job.get("result"), dict) else {}
    error = job.get("error") if isinstance(job.get("error"), dict) else {}
    refresh = result.get("refresh") if isinstance(result.get("refresh"), dict) else {}
    regression = result.get("release_regression") if isinstance(result.get("release_regression"), dict) else {}
    if not regression:
        regression = refresh.get("release_regression") if isinstance(refresh.get("release_regression"), dict) else {}
    artifacts = _collect_artifacts({"job": job, "result": result})
    embedded = []
    manifest = {
        "schema_version": schema_version,
        "created_at": created_at,
        "archive_name": archive_path.name,
        "job_id": job.get("id"),
        "task_type": task_type,
        "profile": job.get("profile"),
        "status": job.get("status"),
        "artifact_count": len(artifacts),
        "embedded_artifact_count": 0,
    }

    with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("job.json", _dump_json(job))
        archive.writestr("result.json", _dump_json(result))
        archive.writestr("error.json", _dump_json(error))
        archive.writestr("logs/release-regression.stdout.tail.log", str(regression.get("stdout_tail") or ""))
        archive.writestr("logs/release-regression.stderr.tail.log", str(regression.get("stderr_tail") or ""))
        archive.writestr(
            "README.md",
            "\n".join(
                [
                    f"# {readme_title}",
                    "",
                    "This archive contains one background operational task snapshot.",
                    "Use `job.json`, `result.json`, `error.json`, and `artifacts.json` as the evidence index.",
                ]
            ),
        )

        seen_paths: set[str] = set()
        for index, item in enumerate(artifacts, start=1):
            path_text = str(item.get("path") or "")
            if not path_text or path_text in seen_paths:
                continue
            seen_paths.add(path_text)
            path = Path(path_text)
            if not path.is_file():
                continue
            size = path.stat().st_size
            if size > MAX_EMBEDDED_ARTIFACT_BYTES:
                item["embedded"] = False
                item["skip_reason"] = "artifact_too_large"
                item["size_bytes"] = size
                continue
            arcname = _artifact_archive_name(path, index)
            archive.write(path, arcname)
            item["embedded"] = True
            item["archive_name"] = arcname
            item["size_bytes"] = size
            embedded.append(item)

        manifest["embedded_artifact_count"] = len(embedded)
        archive.writestr("artifacts.json", _dump_json({"items": artifacts}))
        archive.writestr("manifest.json", _dump_json(manifest))

    return {
        "archive_path": str(archive_path),
        "created_at": created_at,
        "job_id": job.get("id"),
        "task_type": task_type,
        "status": job.get("status"),
        "artifact_count": len(artifacts),
        "embedded_artifact_count": len(embedded),
    }


def cleanup_background_job_archives(
    output_root,
    *,
    prefix: str = "",
    max_count: int = 50,
    max_age_days: int = 30,
    now: datetime | None = None,
) -> dict:
    """Delete expired/excess task archives and return an auditable summary."""

    output_dir = Path(output_root).resolve()
    if not output_dir.exists():
        return {"root": str(output_dir), "deleted": [], "remaining": 0}
    normalized_prefix = str(prefix or "").strip()
    files = [
        path
        for path in output_dir.glob("*.zip")
        if not normalized_prefix or path.name.startswith(normalized_prefix)
    ]
    current = now or datetime.now(UTC)
    cutoff = current - timedelta(days=max(0, int(max_age_days or 0)))
    ordered = sorted(files, key=lambda path: path.stat().st_mtime, reverse=True)
    keep: set[Path] = set(ordered[: max(1, int(max_count or 1))])
    deleted: list[str] = []
    for path in ordered:
        modified = datetime.fromtimestamp(path.stat().st_mtime, tz=UTC)
        if modified < cutoff or path not in keep:
            path.unlink(missing_ok=True)
            deleted.append(path.name)
    return {"root": str(output_dir), "deleted": deleted, "remaining": max(0, len(files) - len(deleted))}
