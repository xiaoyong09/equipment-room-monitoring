import json
import logging
import sqlite3
from pathlib import Path

import main
import pytest
from backend.core.deployment import collect_delivery_readiness
from backend.core.security import hash_password
from backend.models.config import SystemConfig


def test_create_runtime_backup_exports_config_database_and_manifest(tmp_path):
    from backend.core.backup import create_runtime_backup

    db_path = tmp_path / "data" / "monitor.db"
    db_path.parent.mkdir(parents=True)
    with sqlite3.connect(db_path) as connection:
        connection.execute("CREATE TABLE sample (id INTEGER PRIMARY KEY, name TEXT)")
        connection.execute("INSERT INTO sample(name) VALUES ('formal-delivery')")
        connection.commit()

    config_path = tmp_path / "config" / "system.json"
    config_path.parent.mkdir(parents=True)
    config = SystemConfig(
        db_path=str(db_path),
        model_path=str(tmp_path / "assets" / "model.pt"),
        enable_voice=False,
        enable_push=False,
    )
    config_path.write_text(config.to_json(), encoding="utf-8")

    result = create_runtime_backup(
        system_config=config,
        config_path=str(config_path),
        backup_root=tmp_path / "backups",
    )

    backup_dir = Path(result["backup_dir"])
    manifest = json.loads((backup_dir / "manifest.json").read_text(encoding="utf-8"))

    assert result["ready"] is True
    assert backup_dir.exists()
    assert (backup_dir / "config" / "system.json").exists()
    assert (backup_dir / "data" / "monitor.db").exists()
    assert manifest["files"]["config"]["exists"] is True
    assert manifest["files"]["database"]["exists"] is True


def test_main_uses_configured_production_startup_settings(tmp_path, monkeypatch):
    config = SystemConfig(
        host="127.0.0.1",
        port=9012,
        debug=False,
        db_path=str(tmp_path / "data" / "monitor.db"),
        model_path=str(tmp_path / "assets" / "model.pt"),
        log_path=str(tmp_path / "logs"),
        backup_path=str(tmp_path / "backups"),
        enable_voice=False,
        enable_push=False,
    )

    monkeypatch.setattr(main.SystemConfig, "load", classmethod(lambda cls, filepath: config))
    monkeypatch.setenv("MONITOR_CONFIG_PATH", str(tmp_path / "config" / "system.json"))

    captured = {}

    def fake_run(app_target, **kwargs):
        captured["app_target"] = app_target
        captured["kwargs"] = kwargs

    monkeypatch.setattr(main.uvicorn, "run", fake_run)

    main.main()

    assert captured["kwargs"]["host"] == "127.0.0.1"
    assert captured["kwargs"]["port"] == 9012
    assert captured["kwargs"]["reload"] is False
    assert captured["kwargs"]["log_config"] is None
    assert Path(config.log_path).exists()
    assert Path(config.backup_path).exists()


def test_structured_logging_writes_json_records(tmp_path):
    from backend.core.logging_config import configure_application_logging

    log_dir = tmp_path / "logs"
    configure_application_logging(log_dir=str(log_dir), level="INFO", structured=True)

    logger = logging.getLogger("structured.test")
    logger.info("structured message")

    log_file = log_dir / "application.log"
    payload = json.loads(log_file.read_text(encoding="utf-8").strip())

    assert payload["level"] == "INFO"
    assert payload["logger"] == "structured.test"
    assert payload["message"] == "structured message"


def test_restore_runtime_backup_recovers_config_and_database(tmp_path):
    from backend.core.backup import create_runtime_backup, restore_runtime_backup

    db_path = tmp_path / "runtime" / "data" / "monitor.db"
    db_path.parent.mkdir(parents=True)
    with sqlite3.connect(db_path) as connection:
        connection.execute("CREATE TABLE sample (id INTEGER PRIMARY KEY, name TEXT)")
        connection.execute("INSERT INTO sample(name) VALUES ('restore-check')")
        connection.commit()

    config_path = tmp_path / "runtime" / "config" / "system.json"
    config_path.parent.mkdir(parents=True)
    config = SystemConfig(
        db_path=str(db_path),
        model_path=str(tmp_path / "runtime" / "assets" / "models" / "model.pt"),
        enable_voice=False,
        enable_push=False,
    )
    config_path.write_text(config.to_json(), encoding="utf-8")

    backup = create_runtime_backup(
        system_config=config,
        config_path=str(config_path),
        backup_root=tmp_path / "backups",
    )

    restored = restore_runtime_backup(
        backup_dir=Path(backup["backup_dir"]),
        restore_root=tmp_path / "restored-runtime",
    )

    restored_config = Path(restored["restored_paths"]["config"])
    restored_db = Path(restored["restored_paths"]["database"])

    assert restored["ready"] is True
    assert restored_config.exists()
    assert restored_db.exists()
    restored_config_data = json.loads(restored_config.read_text(encoding="utf-8"))
    assert restored_config_data["db_path"].replace("\\", "/").endswith("data/monitor.db")

    with sqlite3.connect(restored_db) as connection:
        restored_name = connection.execute("SELECT name FROM sample").fetchone()[0]

    assert restored_name == "restore-check"


def test_restore_runtime_backup_rejects_source_checkout_target(tmp_path):
    from backend.core.backup import create_runtime_backup, restore_runtime_backup

    db_path = tmp_path / "runtime" / "data" / "monitor.db"
    db_path.parent.mkdir(parents=True)
    with sqlite3.connect(db_path) as connection:
        connection.execute("CREATE TABLE sample (id INTEGER PRIMARY KEY, name TEXT)")
        connection.execute("INSERT INTO sample(name) VALUES ('restore-check')")
        connection.commit()

    config_path = tmp_path / "runtime" / "config" / "system.json"
    config_path.parent.mkdir(parents=True)
    config = SystemConfig(
        db_path=str(db_path),
        model_path=str(tmp_path / "runtime" / "assets" / "models" / "model.pt"),
        enable_voice=False,
        enable_push=False,
    )
    config_path.write_text(config.to_json(), encoding="utf-8")

    backup = create_runtime_backup(
        system_config=config,
        config_path=str(config_path),
        backup_root=tmp_path / "backups",
    )

    source_checkout = tmp_path / "source-checkout"
    (source_checkout / ".git").mkdir(parents=True)
    (source_checkout / "backend").mkdir()
    (source_checkout / "frontend").mkdir()
    (source_checkout / "scripts").mkdir()
    (source_checkout / "tests").mkdir()
    (source_checkout / "main.py").write_text("print('source')", encoding="utf-8")

    with pytest.raises(ValueError, match="Unsafe restore root"):
        restore_runtime_backup(
            backup_dir=Path(backup["backup_dir"]),
            restore_root=source_checkout,
            overwrite=True,
        )

    assert not (source_checkout / "config" / "system.json").exists()


def test_restore_with_model_and_frontend_is_ready_for_preflight(tmp_path, monkeypatch):
    from backend.core.backup import create_runtime_backup, restore_runtime_backup

    runtime_root = tmp_path / "runtime"
    db_path = runtime_root / "data" / "monitor.db"
    db_path.parent.mkdir(parents=True)
    with sqlite3.connect(db_path) as connection:
        connection.execute("CREATE TABLE sample (id INTEGER PRIMARY KEY, name TEXT)")
        connection.execute("INSERT INTO sample(name) VALUES ('ready-check')")
        connection.commit()

    model_path = runtime_root / "assets" / "models" / "model.pt"
    model_path.parent.mkdir(parents=True)
    model_path.write_bytes(b"model")

    frontend_dist = runtime_root / "frontend" / "dist"
    (frontend_dist / "assets").mkdir(parents=True)
    (frontend_dist / "index.html").write_text("<html>ready</html>", encoding="utf-8")
    (frontend_dist / "assets" / "main.js").write_text("console.log('ready')", encoding="utf-8")

    config_path = runtime_root / "config" / "system.json"
    config_path.parent.mkdir(parents=True)
    config = SystemConfig(
        db_path=str(db_path),
        model_path=str(model_path),
        enable_voice=False,
        enable_push=False,
        auth_enabled=True,
        auth_username="admin",
        auth_password_hash=hash_password("Monitor@123456"),
        session_secret="restore-ready-session-secret",
    )
    config_path.write_text(config.to_json(), encoding="utf-8")

    backup = create_runtime_backup(
        system_config=config,
        config_path=str(config_path),
        backup_root=tmp_path / "backups",
        include_model=True,
        include_frontend=True,
        frontend_dist=frontend_dist,
    )

    restored = restore_runtime_backup(
        backup_dir=Path(backup["backup_dir"]),
        restore_root=tmp_path / "restored-runtime",
    )

    restored_config_path = Path(restored["restored_paths"]["config"])
    restored_frontend_path = Path(restored["restored_paths"]["frontend_dist"])
    restored_config = SystemConfig.load(str(restored_config_path))
    monkeypatch.setenv("MONITOR_FRONTEND_DIST", str(restored_frontend_path))

    readiness = collect_delivery_readiness(restored_config, str(restored_config_path))

    assert restored["ready"] is True
    assert restored_frontend_path.joinpath("index.html").exists()
    assert readiness["ready"] is True


def test_system_config_load_accepts_utf8_bom(tmp_path):
    config_path = tmp_path / "config" / "system.json"
    config_path.parent.mkdir(parents=True)

    config = SystemConfig(
        db_path=str(tmp_path / "data" / "monitor.db"),
        model_path=str(tmp_path / "assets" / "model.pt"),
        enable_voice=False,
        enable_push=False,
        auth_enabled=True,
        auth_username="admin",
        auth_password_hash=hash_password("Monitor@123456"),
        session_secret="utf8-bom-session-secret",
    )

    config_path.write_text(config.to_json(), encoding="utf-8-sig")

    restored = SystemConfig.load(str(config_path))

    assert restored.auth_enabled is True
    assert restored.auth_username == "admin"
    assert restored.session_secret == "utf8-bom-session-secret"


def test_create_runtime_backup_avoids_directory_name_collisions(tmp_path, monkeypatch):
    import backend.core.backup as backup_module

    fixed_now = backup_module.datetime(2026, 4, 3, 1, 30, 0, tzinfo=backup_module.UTC)

    class FrozenDateTime:
        @staticmethod
        def now(tz=None):
            return fixed_now

    db_path = tmp_path / "runtime" / "data" / "monitor.db"
    db_path.parent.mkdir(parents=True)
    with sqlite3.connect(db_path) as connection:
        connection.execute("CREATE TABLE sample (id INTEGER PRIMARY KEY, name TEXT)")
        connection.commit()

    config_path = tmp_path / "runtime" / "config" / "system.json"
    config_path.parent.mkdir(parents=True)
    config = SystemConfig(
        db_path=str(db_path),
        model_path=str(tmp_path / "runtime" / "assets" / "models" / "model.pt"),
        enable_voice=False,
        enable_push=False,
        auth_enabled=True,
        auth_username="admin",
        auth_password_hash=hash_password("Monitor@123456"),
        session_secret="backup-collision-session-secret",
    )
    config_path.write_text(config.to_json(), encoding="utf-8")

    monkeypatch.setattr(backup_module, "datetime", FrozenDateTime)

    first = backup_module.create_runtime_backup(
        system_config=config,
        config_path=str(config_path),
        backup_root=tmp_path / "backups",
    )
    second = backup_module.create_runtime_backup(
        system_config=config,
        config_path=str(config_path),
        backup_root=tmp_path / "backups",
    )

    assert first["ready"] is True
    assert second["ready"] is True
    assert first["backup_dir"] != second["backup_dir"]


def test_update_config_persists_to_active_runtime_config_path(tmp_path, monkeypatch):
    config_path = tmp_path / "runtime-config" / "system.json"
    config_path.parent.mkdir(parents=True)
    model_path = tmp_path / "assets" / "models" / "model.pt"
    model_path.parent.mkdir(parents=True)
    model_path.write_bytes(b"model")

    config = SystemConfig(
        db_path=str(tmp_path / "data" / "monitor.db"),
        model_path=str(model_path),
        enable_voice=False,
        enable_push=False,
        auth_enabled=False,
    )
    config_path.write_text(config.to_json(), encoding="utf-8")

    monkeypatch.setenv("MONITOR_CONFIG_PATH", str(config_path))

    from fastapi.testclient import TestClient

    with TestClient(main.app) as client:
        response = client.put(
            "/api/config",
            json={
                "port": 8123,
                "push_webhook": "https://monitor.example.com/hook",
            },
        )

        assert response.status_code == 200

    persisted = SystemConfig.load(str(config_path))
    assert persisted.port == 8123
    assert persisted.push_webhook == "https://monitor.example.com/hook"

    main.db_service = None
    main.alarm_service = None
    main.camera_service = None
    main.sensor_service = None
    main.voice_service = None
    main.push_service = None
    main.config = None
    main.manager.active_connections.clear()


def test_delivery_readiness_exposes_health_page_checks(tmp_path, monkeypatch):
    model_path = tmp_path / "assets" / "models" / "model.pt"
    frontend_dist = tmp_path / "frontend" / "dist"
    model_path.parent.mkdir(parents=True)
    frontend_dist.mkdir(parents=True)
    model_path.write_bytes(b"model")
    (frontend_dist / "index.html").write_text("<html>ready</html>", encoding="utf-8")

    config_path = tmp_path / "config" / "system.json"
    config_path.parent.mkdir(parents=True)
    config = SystemConfig(
        db_path=str(tmp_path / "data" / "monitor.db"),
        model_path=str(model_path),
        backup_path=str(tmp_path / "backups"),
        use_gpu=False,
        auth_enabled=True,
        auth_username="admin",
        auth_password_hash=hash_password("Monitor@123456"),
        session_secret="health-page-session-secret",
    )
    config.save(str(config_path))
    monkeypatch.setenv("MONITOR_FRONTEND_DIST", str(frontend_dist))
    monkeypatch.setenv("MONITOR_FRONTEND_SOURCE", str(tmp_path / "missing-frontend-src"))

    readiness = collect_delivery_readiness(config, str(config_path))
    checks = readiness["checks"]

    assert "model_exists" in checks
    assert "frontend_build_current" in checks
    assert "websocket_runtime_supported" in checks
    assert "auth_enabled" in checks
    assert "backup_path_writable" in checks
    assert "runtime_backup_available" in checks
    assert "runtime_backup_manifest_ok" in checks
    assert "disk_free_gb" in checks
    assert "disk_free_bytes" in checks
    assert checks["disk_free_bytes"] > 0


def test_delivery_readiness_reports_latest_runtime_backup_manifest(tmp_path, monkeypatch):
    config, config_path, frontend_dist = _write_ready_runtime_config(tmp_path)
    backup_dir = Path(config.backup_path) / "monitor-backup-20260713-010000Z"
    backup_dir.mkdir(parents=True)
    manifest = {
        "created_at": "2026-07-13T01:00:00+00:00",
        "ready": True,
        "files": {
            "config": {"exists": True},
            "database": {"exists": True},
            "model": {"included": True, "exists": True},
            "frontend_dist": {"included": True, "exists": True},
        },
    }
    (backup_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    monkeypatch.setenv("MONITOR_FRONTEND_DIST", str(frontend_dist))
    monkeypatch.setenv("MONITOR_FRONTEND_SOURCE", str(tmp_path / "missing-frontend-src"))

    readiness = collect_delivery_readiness(config, str(config_path))
    checks = readiness["checks"]

    assert checks["runtime_backup_available"] is True
    assert checks["runtime_backup_manifest_ok"] is True
    assert checks["runtime_backup_ready"] is True
    assert checks["runtime_backup_latest_dir"] == str(backup_dir.resolve())
    assert checks["runtime_backup_config_included"] is True
    assert checks["runtime_backup_database_included"] is True
    assert checks["runtime_backup_model_included"] is True
    assert checks["runtime_backup_frontend_included"] is True


def _write_ready_runtime_config(tmp_path):
    model_path = tmp_path / "assets" / "models" / "model.pt"
    frontend_dist = tmp_path / "frontend" / "dist"
    model_path.parent.mkdir(parents=True)
    frontend_dist.mkdir(parents=True)
    model_path.write_bytes(b"model")
    (frontend_dist / "index.html").write_text("<html>ready</html>", encoding="utf-8")

    config_path = tmp_path / "config" / "system.json"
    config_path.parent.mkdir(parents=True)
    config = SystemConfig(
        db_path=str(tmp_path / "data" / "monitor.db"),
        model_path=str(model_path),
        backup_path=str(tmp_path / "backups"),
        use_gpu=False,
        auth_enabled=True,
        auth_username="admin",
        auth_password_hash=hash_password("Monitor@123456"),
        session_secret="gateway-plugin-session-secret",
    )
    config.save(str(config_path))
    return config, config_path, frontend_dist


def test_delivery_readiness_accepts_valid_gateway_protocol_plugin_dir(tmp_path, monkeypatch):
    config, config_path, frontend_dist = _write_ready_runtime_config(tmp_path)
    plugin_dir = tmp_path / "gateway-plugins"
    plugin_dir.mkdir()
    (plugin_dir / "field-protocol.json").write_text(
        json.dumps(
            {
                "key": "field-protocol",
                "label": "Field Protocol",
                "description": "Field gateway protocol package.",
                "config_template": {"host": "127.0.0.1"},
                "enabled": True,
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("MONITOR_FRONTEND_DIST", str(frontend_dist))
    monkeypatch.setenv("MONITOR_FRONTEND_SOURCE", str(tmp_path / "missing-frontend-src"))
    monkeypatch.setenv("MONITOR_GATEWAY_PROTOCOL_PLUGIN_DIR", str(plugin_dir))

    readiness = collect_delivery_readiness(config, str(config_path))
    checks = readiness["checks"]

    assert readiness["ready"] is True
    assert checks["gateway_protocol_plugin_configured"] is True
    assert checks["gateway_protocol_plugin_ok"] is True
    assert checks["gateway_protocol_plugin_manifest_count"] == 1


def test_delivery_readiness_blocks_invalid_gateway_protocol_plugin_dir(tmp_path, monkeypatch):
    config, config_path, frontend_dist = _write_ready_runtime_config(tmp_path)
    plugin_dir = tmp_path / "gateway-plugins"
    plugin_dir.mkdir()
    (plugin_dir / "broken.json").write_text(json.dumps({"key": "broken"}), encoding="utf-8")
    monkeypatch.setenv("MONITOR_FRONTEND_DIST", str(frontend_dist))
    monkeypatch.setenv("MONITOR_FRONTEND_SOURCE", str(tmp_path / "missing-frontend-src"))
    monkeypatch.setenv("MONITOR_GATEWAY_PROTOCOL_PLUGIN_DIR", str(plugin_dir))

    readiness = collect_delivery_readiness(config, str(config_path))
    failed_checks = {issue["check"] for issue in readiness["issues"]}

    assert readiness["ready"] is False
    assert readiness["checks"]["gateway_protocol_plugin_ok"] is False
    assert "gateway_protocol_plugin_ok" in failed_checks


def test_field_diagnostics_bundle_uses_strict_redaction(tmp_path):
    from backend.core.diagnostics import build_field_diagnostics_bundle
    from backend.services.database import DatabaseService
    import zipfile

    db_path = tmp_path / "data" / "monitor.db"
    db_service = DatabaseService(str(db_path))
    model_path = tmp_path / "assets" / "models" / "model.pt"
    model_path.parent.mkdir(parents=True)
    model_path.write_bytes(b"model")
    config = SystemConfig(
        db_path=str(db_path),
        model_path=str(model_path),
        backup_path=str(tmp_path / "backups"),
        push_webhook="https://example.invalid/hook",
        auth_enabled=True,
        auth_username="admin",
        auth_password_hash=hash_password("Monitor@123456"),
        session_secret="diagnostics-session-secret",
    )

    result = build_field_diagnostics_bundle(
        system_config=config,
        config_path=str(tmp_path / "config" / "system.json"),
        output_root=tmp_path / "diagnostics",
        health_snapshot={"status": "healthy"},
        operations_snapshot={"storage": {"free_gb": 100}},
        db=db_service,
    )

    archive_path = Path(result["archive_path"])
    assert archive_path.exists()
    assert result["redaction"] == "strict"
    with zipfile.ZipFile(archive_path) as archive:
        names = set(archive.namelist())
        assert "redaction-manifest.json" in names
        config_payload = json.loads(archive.read("config/system.json").decode("utf-8"))
        redaction_payload = json.loads(archive.read("redaction-manifest.json").decode("utf-8"))
    assert config_payload["auth_password_hash"] == "***redacted***"
    assert config_payload["auth_username"] == "***redacted***"
    assert config_payload["db_path"] == "***redacted***"
    assert "auth_password_hash" in redaction_payload["redacted_fields"]


def test_startup_wizard_status_and_completion_updates_security(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    config_path = tmp_path / "config" / "system.json"
    model_path = tmp_path / "assets" / "models" / "model.pt"
    model_path.parent.mkdir(parents=True)
    model_path.write_bytes(b"model")
    config = SystemConfig(
        db_path=str(tmp_path / "data" / "monitor.db"),
        model_path=str(model_path),
        auth_enabled=False,
        session_secret="change-this-session-secret-before-delivery",
    )
    config.save(str(config_path))
    monkeypatch.setenv("MONITOR_CONFIG_PATH", str(config_path))
    monkeypatch.setattr(main, "config", config)

    with TestClient(main.app) as client:
        status = client.get("/api/system/startup-wizard")
        assert status.status_code == 200
        assert status.json()["needs_setup"] is True

        completed = client.post(
            "/api/system/startup-wizard/complete",
            json={
                "username": "operator",
                "password": "Monitor@123456",
                "trusted_hosts": ["127.0.0.1"],
                "cors_allowed_origins": ["http://127.0.0.1:8000"],
            },
        )
        assert completed.status_code == 200
        assert completed.json()["needs_setup"] is False

    persisted = SystemConfig.load(str(config_path))
    assert persisted.auth_enabled is True
    assert persisted.auth_username == "operator"
    assert persisted.auth_password_hash
    assert persisted.session_secret != "change-this-session-secret-before-delivery"
    assert persisted.trusted_hosts == ["127.0.0.1"]
    assert persisted.cors_allowed_origins == ["http://127.0.0.1:8000"]
    main.config = None
