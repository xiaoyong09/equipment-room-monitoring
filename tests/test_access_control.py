import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

import main
from backend.core.security import hash_password
from backend.models.config import SystemConfig


def test_auth_protects_api_and_allows_login(tmp_path, monkeypatch):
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
        session_secret="test-session-secret-123",
    )

    monkeypatch.setattr(main.SystemConfig, "load", classmethod(lambda cls, filepath: config))

    with TestClient(main.app) as client:
        health = client.get("/api/health")
        assert health.status_code == 200

        me = client.get("/api/auth/me")
        assert me.status_code == 200
        assert me.json()["authenticated"] is False

        protected = client.get("/api/cameras")
        assert protected.status_code == 401

        with pytest.raises(WebSocketDisconnect) as unauthorized_ws:
            with client.websocket_connect("/ws"):
                pass
        assert unauthorized_ws.value.code == 4401

        failed_login = client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "wrong-password"},
        )
        assert failed_login.status_code == 401

        login = client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "Monitor@123456"},
        )
        assert login.status_code == 200
        assert login.json()["authenticated"] is True

        with client.websocket_connect("/ws") as websocket:
            websocket.send_text("ping")
            assert websocket.receive_json() == {"type": "pong"}

        allowed = client.get("/api/cameras")
        assert allowed.status_code == 200

        logout = client.post("/api/auth/logout")
        assert logout.status_code == 200

        protected_again = client.get("/api/cameras")
        assert protected_again.status_code == 401

    main.db_service = None
    main.alarm_service = None
    main.camera_service = None
    main.sensor_service = None
    main.voice_service = None
    main.push_service = None
    main.config = None
    main.manager.active_connections.clear()
