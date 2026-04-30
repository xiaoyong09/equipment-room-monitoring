import json
from pathlib import Path

from backend.core.deployment import collect_delivery_readiness
from backend.core.security import hash_password
from backend.models.config import SystemConfig


def test_readiness_endpoint_reports_missing_delivery_dependencies(client, monkeypatch, tmp_path):
    missing_frontend_dist = tmp_path / "frontend-dist"
    monkeypatch.setenv("MONITOR_FRONTEND_DIST", str(missing_frontend_dist))

    response = client.get("/api/health/ready")

    assert response.status_code == 503
    body = response.json()
    assert body["ready"] is False
    failed_checks = {issue["check"] for issue in body["issues"]}
    assert "model_exists" in failed_checks
    assert "frontend_built" in failed_checks


def test_root_and_spa_routes_serve_frontend_build(client, monkeypatch, tmp_path):
    frontend_dist = tmp_path / "frontend-dist"
    assets_dir = frontend_dist / "assets"
    assets_dir.mkdir(parents=True)
    (frontend_dist / "index.html").write_text(
        "<html><body>formal-delivery-ui</body></html>",
        encoding="utf-8",
    )
    (assets_dir / "main.js").write_text(
        "console.log('formal-delivery');",
        encoding="utf-8",
    )
    monkeypatch.setenv("MONITOR_FRONTEND_DIST", str(frontend_dist))

    root_response = client.get("/")
    asset_response = client.get("/assets/main.js")
    spa_response = client.get("/cameras")

    assert root_response.status_code == 200
    assert "formal-delivery-ui" in root_response.text
    assert asset_response.status_code == 200
    assert asset_response.text == "console.log('formal-delivery');"
    assert spa_response.status_code == 200
    assert "formal-delivery-ui" in spa_response.text


def test_readiness_fails_when_frontend_source_is_newer_than_dist(monkeypatch, tmp_path):
    frontend_root = tmp_path / "frontend"
    frontend_source = frontend_root / "src"
    frontend_dist = frontend_root / "dist"
    config_dir = tmp_path / "config"
    data_dir = tmp_path / "data"
    assets_dir = tmp_path / "assets" / "models"

    frontend_source.mkdir(parents=True)
    frontend_dist.mkdir(parents=True)
    config_dir.mkdir(parents=True)
    data_dir.mkdir(parents=True)
    assets_dir.mkdir(parents=True)

    (frontend_root / "package.json").write_text('{"name":"fixture"}', encoding="utf-8")
    (frontend_source / "App.vue").write_text("<template><div>newer source</div></template>", encoding="utf-8")
    (frontend_dist / "index.html").write_text("<html><body>old dist</body></html>", encoding="utf-8")
    (frontend_dist / "build-manifest.json").write_text(
        json.dumps({"source_hash": "stale-build-fingerprint"}),
        encoding="utf-8",
    )

    model_path = assets_dir / "model.pt"
    model_path.write_bytes(b"model")

    config = SystemConfig(
        db_path="./data/monitor.db",
        model_path="./assets/models/model.pt",
        auth_enabled=True,
        auth_username="admin",
        auth_password_hash=hash_password("Monitor@123456"),
        session_secret="ready-session-secret",
    )
    config_path = config_dir / "system.json"
    config_path.write_text(config.to_json(), encoding="utf-8")

    monkeypatch.setenv("MONITOR_FRONTEND_DIST", str(frontend_dist))
    monkeypatch.setenv("MONITOR_FRONTEND_SOURCE", str(frontend_source))

    readiness = collect_delivery_readiness(config, str(config_path))

    assert readiness["ready"] is False
    failed_checks = {issue["check"] for issue in readiness["issues"]}
    assert "frontend_build_current" in failed_checks


def test_readiness_fails_without_websocket_runtime_support(monkeypatch, tmp_path):
    frontend_root = tmp_path / "frontend"
    frontend_source = frontend_root / "src"
    frontend_dist = frontend_root / "dist"
    config_dir = tmp_path / "config"
    assets_dir = tmp_path / "assets" / "models"

    frontend_source.mkdir(parents=True)
    frontend_dist.mkdir(parents=True)
    config_dir.mkdir(parents=True)
    assets_dir.mkdir(parents=True)

    (frontend_root / "package.json").write_text('{"name":"fixture"}', encoding="utf-8")
    (frontend_source / "App.vue").write_text("<template><div>ready</div></template>", encoding="utf-8")
    (frontend_dist / "index.html").write_text("<html><body>ready dist</body></html>", encoding="utf-8")
    manifest_hash = "ready-fingerprint"
    (frontend_dist / "build-manifest.json").write_text(
        json.dumps({"source_hash": manifest_hash}),
        encoding="utf-8",
    )

    model_path = assets_dir / "model.pt"
    model_path.write_bytes(b"model")

    config = SystemConfig(
        db_path="./data/monitor.db",
        model_path="./assets/models/model.pt",
        auth_enabled=True,
        auth_username="admin",
        auth_password_hash=hash_password("Monitor@123456"),
        session_secret="ready-session-secret",
    )
    config_path = config_dir / "system.json"
    config_path.write_text(config.to_json(), encoding="utf-8")

    monkeypatch.setenv("MONITOR_FRONTEND_DIST", str(frontend_dist))
    monkeypatch.setenv("MONITOR_FRONTEND_SOURCE", str(frontend_source))
    monkeypatch.setattr(
        "backend.core.deployment.calculate_frontend_source_hash",
        lambda source_path: manifest_hash,
    )
    monkeypatch.setattr(
        "backend.core.deployment.detect_websocket_runtime_support",
        lambda: (False, ""),
    )

    readiness = collect_delivery_readiness(config, str(config_path))

    assert readiness["ready"] is False
    failed_checks = {issue["check"] for issue in readiness["issues"]}
    assert "websocket_runtime_supported" in failed_checks
