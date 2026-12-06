import json

from fastapi.testclient import TestClient

import main
from backend.core.security import DEFAULT_SESSION_SECRET, hash_password, is_secure_session_secret
from backend.models.config import SystemConfig


def test_session_secret_validation_rejects_known_delivery_placeholders():
    assert is_secure_session_secret("ready-session-secret") is True
    assert is_secure_session_secret(DEFAULT_SESSION_SECRET) is False
    assert is_secure_session_secret("test-session-secret-123") is False


def test_cors_preflight_allows_only_configured_origins(tmp_path, monkeypatch):
    db_path = tmp_path / "monitor.db"
    model_path = tmp_path / "model.pt"
    model_path.write_bytes(b"model")

    config = SystemConfig(
        db_path=str(db_path),
        model_path=str(model_path),
        use_gpu=False,
        enable_voice=False,
        enable_push=False,
        auth_enabled=True,
        auth_username="admin",
        auth_password_hash=hash_password("Monitor@123456"),
        session_secret="cors-session-secret",
        cors_allowed_origins=["https://monitor.example.com"],
        trusted_hosts=["monitor.example.com", "testserver"],
    )

    monkeypatch.setattr(main.SystemConfig, "load", classmethod(lambda cls, filepath: config))

    with TestClient(main.app, base_url="https://monitor.example.com") as client:
        allowed = client.options(
            "/api/auth/login",
            headers={
                "Origin": "https://monitor.example.com",
                "Access-Control-Request-Method": "POST",
            },
        )
        assert allowed.status_code == 200
        assert allowed.headers["access-control-allow-origin"] == "https://monitor.example.com"

        blocked = client.options(
            "/api/auth/login",
            headers={
                "Origin": "https://evil.example.com",
                "Access-Control-Request-Method": "POST",
            },
        )
        assert blocked.status_code == 403


def test_rejects_untrusted_host_header(tmp_path, monkeypatch):
    db_path = tmp_path / "monitor.db"
    model_path = tmp_path / "model.pt"
    model_path.write_bytes(b"model")

    config = SystemConfig(
        db_path=str(db_path),
        model_path=str(model_path),
        use_gpu=False,
        enable_voice=False,
        enable_push=False,
        trusted_hosts=["monitor.example.com", "testserver"],
    )

    monkeypatch.setattr(main.SystemConfig, "load", classmethod(lambda cls, filepath: config))

    with TestClient(main.app, base_url="https://monitor.example.com") as client:
        allowed = client.get("/api/health")
        assert allowed.status_code == 200

        blocked = client.get("/api/health", headers={"Host": "evil.example.com"})
        assert blocked.status_code == 400


def test_bootstrap_runtime_security_rotates_hash_and_secret(tmp_path):
    from backend.core.distribution import bootstrap_runtime_security

    config_path = tmp_path / "config" / "system.json"
    config_path.parent.mkdir(parents=True)
    credentials_path = tmp_path / "secrets" / "bootstrap-credentials.json"

    config = SystemConfig(
        db_path="./data/monitor.db",
        model_path="./assets/models/yolov8n.pt",
        enable_voice=False,
        enable_push=False,
        auth_enabled=True,
        auth_username="admin",
        auth_password_hash=hash_password("OldPassword!"),
        session_secret="old-session-secret",
    )
    config_path.write_text(config.to_json(), encoding="utf-8")

    result = bootstrap_runtime_security(
        config_path=config_path,
        credentials_output_path=credentials_path,
        username="delivery-admin",
        password="StrongPassword!2026",
        cors_allowed_origins=["https://monitor.example.com"],
        trusted_hosts=["monitor.example.com"],
    )

    rotated = SystemConfig.load(str(config_path))
    credentials = json.loads(credentials_path.read_text(encoding="utf-8"))

    assert result["auth_username"] == "delivery-admin"
    assert rotated.auth_enabled is True
    assert rotated.auth_username == "delivery-admin"
    assert rotated.auth_password_hash != config.auth_password_hash
    assert rotated.session_secret != "old-session-secret"
    assert rotated.session_secret != DEFAULT_SESSION_SECRET
    assert rotated.cors_allowed_origins == ["https://monitor.example.com"]
    assert rotated.trusted_hosts == ["monitor.example.com"]
    assert credentials["username"] == "delivery-admin"
    assert credentials["password"] == "StrongPassword!2026"
    assert credentials["session_secret"] == rotated.session_secret


def test_distribution_config_template_strips_live_secrets():
    from backend.core.distribution import create_distribution_config_template

    config = SystemConfig(
        db_path="./data/monitor.db",
        model_path="./assets/models/yolov8n.pt",
        enable_voice=False,
        enable_push=False,
        auth_enabled=True,
        auth_username="admin",
        auth_password_hash=hash_password("OldPassword!"),
        session_secret="old-session-secret",
        cors_allowed_origins=["https://monitor.example.com"],
        trusted_hosts=["monitor.example.com"],
    )

    template = create_distribution_config_template(config)

    assert template.auth_enabled is True
    assert template.auth_username == "admin"
    assert template.auth_password_hash == ""
    assert template.session_secret == DEFAULT_SESSION_SECRET
    assert template.cors_allowed_origins == []
    assert template.trusted_hosts == []
