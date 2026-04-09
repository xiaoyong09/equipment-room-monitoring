from pathlib import Path
import zipfile

from backend.core.diagnostics import build_diagnostics_bundle
from backend.models.config import SystemConfig
from backend.services.database import DatabaseService


def test_build_diagnostics_bundle_includes_manifest_and_snapshots(tmp_path):
    db_path = tmp_path / "data" / "monitor.db"
    db_path.parent.mkdir(parents=True)
    db = DatabaseService(str(db_path))

    config_path = tmp_path / "config" / "system.json"
    config_path.parent.mkdir(parents=True)
    config = SystemConfig(
        db_path=str(db_path),
        model_path=str(tmp_path / "assets" / "model.pt"),
        log_path=str(tmp_path / "logs"),
        backup_path=str(tmp_path / "backups"),
        enable_voice=False,
        enable_push=False,
    )
    config.save(str(config_path))

    log_dir = Path(config.log_path)
    log_dir.mkdir(parents=True, exist_ok=True)
    (log_dir / "application.log").write_text("line-1\nline-2\nline-3\n", encoding="utf-8")

    result = build_diagnostics_bundle(
        system_config=config,
        config_path=str(config_path),
        output_root=tmp_path / "diagnostics",
        health_snapshot={"status": "healthy"},
        operations_snapshot={"service": {"uptime_seconds": 10}},
        db=db,
    )

    archive_path = Path(result["archive_path"])
    assert archive_path.exists()

    with zipfile.ZipFile(archive_path) as archive:
        names = set(archive.namelist())
        assert "manifest.json" in names
        assert "config/system.json" in names
        assert "health.json" in names
        assert "operations.json" in names
        assert "database-summary.json" in names
