from pathlib import Path

from backend.core.diagnostics import build_diagnostics_bundle, list_diagnostics_history
from backend.models.config import SystemConfig
from backend.services.database import DatabaseService


def _build_test_bundle(tmp_path, redaction="standard"):
    db_path = tmp_path / "data" / "monitor.db"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    db = DatabaseService(str(db_path))
    config_path = tmp_path / "config" / "system.json"
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config = SystemConfig(
        db_path=str(db_path),
        model_path=str(tmp_path / "assets" / "model.pt"),
        backup_path=str(tmp_path / "backups"),
        diagnostics_retention_count=2,
        diagnostics_retention_days=30,
        enable_voice=False,
        enable_push=False,
    )
    config.save(str(config_path))
    return build_diagnostics_bundle(
        system_config=config,
        config_path=str(config_path),
        output_root=tmp_path / "diagnostics",
        health_snapshot={"status": "healthy"},
        operations_snapshot={"service": {"uptime_seconds": 10}},
        db=db,
        redaction=redaction,
    )


def test_diagnostics_bundle_prunes_old_history_entries(tmp_path):
    first = _build_test_bundle(tmp_path, redaction="standard")
    second = _build_test_bundle(tmp_path, redaction="strict")
    third = _build_test_bundle(tmp_path, redaction="none")

    history = list_diagnostics_history(tmp_path / "diagnostics")

    assert len(history) == 2
    names = {item["name"] for item in history}
    assert Path(third["archive_path"]).name in names
    assert Path(second["archive_path"]).name in names
    assert Path(first["archive_path"]).name not in names


def test_diagnostics_history_delete_endpoint_removes_archive(client):
    created = client.post("/api/system/diagnostics/export", params={"redaction": "strict"})
    assert created.status_code == 200
    archive_name = Path(created.json()["archive_path"]).name

    delete_response = client.delete(f"/api/system/diagnostics/history/{archive_name}")
    assert delete_response.status_code == 200

    history = client.get("/api/system/diagnostics/history").json()["items"]
    assert all(item["name"] != archive_name for item in history)
