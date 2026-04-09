from datetime import UTC, datetime, timedelta
from pathlib import Path

from backend.core.diagnostics import cleanup_diagnostics_history, list_diagnostics_history
from backend.models.config import SystemConfig


def test_cleanup_diagnostics_history_prunes_by_age_and_count(tmp_path):
    history_root = tmp_path / "diagnostics"
    history_root.mkdir(parents=True)
    old_archive = history_root / "old.zip"
    old_archive.write_bytes(b"old")
    keep_archive = history_root / "keep.zip"
    keep_archive.write_bytes(b"keep")
    keep_archive_2 = history_root / "keep2.zip"
    keep_archive_2.write_bytes(b"keep2")

    history = [
        {
            "name": "keep2.zip",
            "archive_path": str(keep_archive_2),
            "created_at": datetime.now(UTC).isoformat(),
            "redaction": "standard",
            "size_bytes": keep_archive_2.stat().st_size,
        },
        {
            "name": "keep.zip",
            "archive_path": str(keep_archive),
            "created_at": (datetime.now(UTC) - timedelta(days=1)).isoformat(),
            "redaction": "standard",
            "size_bytes": keep_archive.stat().st_size,
        },
        {
            "name": "old.zip",
            "archive_path": str(old_archive),
            "created_at": (datetime.now(UTC) - timedelta(days=40)).isoformat(),
            "redaction": "standard",
            "size_bytes": old_archive.stat().st_size,
        },
    ]
    (history_root / "index.json").write_text(__import__("json").dumps(history, ensure_ascii=False, indent=2), encoding="utf-8")

    config = SystemConfig(
        diagnostics_retention_count=1,
        diagnostics_retention_days=30,
    )

    cleaned = cleanup_diagnostics_history(history_root, config)
    remaining = list_diagnostics_history(history_root)

    assert cleaned["deleted"] >= 2
    assert len(remaining) == 1
    assert remaining[0]["name"] == "keep2.zip"
    assert not old_archive.exists()
