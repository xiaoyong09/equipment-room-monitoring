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


def test_rbac_allows_operator_reads_and_blocks_admin_actions(tmp_path, monkeypatch):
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
        auth_users=[
            {
                "username": "admin",
                "password_hash": hash_password("Admin@123"),
                "role": "admin",
                "enabled": True,
            },
            {
                "username": "operator",
                "password_hash": hash_password("Operator@123"),
                "role": "operator",
                "enabled": True,
            },
        ],
        session_secret="rbac-session-secret-123",
    )

    def fake_collect_ops(project_root):
        return {
            "schema_version": "ops-health-summary.v1",
            "ready": True,
            "checked_at": "2026-07-13T07:35:00+00:00",
            "summary": {"pass": 6, "fail": 0, "missing": 0, "warn": 0},
            "components": [],
            "blocking": [],
            "project_root": str(project_root),
        }

    def fake_write_ops(payload, output_dir):
        return {"latest_json_report_path": str(tmp_path / "ops-health-summary-latest.json")}

    def fake_run_ops_profile(profile):
        payload = fake_collect_ops(tmp_path)
        payload["refresh"] = {"profile": profile}
        payload["artifacts"] = fake_write_ops(payload, tmp_path)
        return payload

    monkeypatch.setattr(main.SystemConfig, "load", classmethod(lambda cls, filepath: config))
    monkeypatch.setattr(main, "collect_ops_health", fake_collect_ops)
    monkeypatch.setattr(main, "write_ops_health_summary_report", fake_write_ops)
    monkeypatch.setattr(main, "_run_ops_health_refresh_profile", fake_run_ops_profile)
    main.OPS_HEALTH_REFRESH_JOBS.clear()

    with TestClient(main.app) as client:
        from backend.models.ops_health import OpsHealthRefreshJobRecord

        main.db_service.save_ops_health_refresh_job(
            OpsHealthRefreshJobRecord(
                id="ops-archive-rbac",
                profile="summary",
                status="succeeded",
                actor="admin",
                result={"ready": True, "refresh": {"profile": "summary"}},
            )
        )
        operator_login = client.post(
            "/api/auth/login",
            json={"username": "operator", "password": "Operator@123"},
        )
        assert operator_login.status_code == 200
        assert operator_login.json()["role"] == "operator"

        operator_me = client.get("/api/auth/me")
        assert operator_me.status_code == 200
        assert operator_me.json()["authenticated"] is True
        assert operator_me.json()["role"] == "operator"

        allowed_read = client.get("/api/cameras")
        assert allowed_read.status_code == 200

        blocked_config_read = client.get("/api/config")
        assert blocked_config_read.status_code == 403

        blocked_config_update = client.put("/api/config", json={"watchboard_page_size": 8})
        assert blocked_config_update.status_code == 403

        blocked_audit = client.get("/api/system/audit-events")
        assert blocked_audit.status_code == 403

        allowed_ops_summary = client.get("/api/system/ops-health/summary")
        assert allowed_ops_summary.status_code == 200

        blocked_ops_refresh = client.post("/api/system/ops-health/summary/refresh", json={"profile": "summary"})
        assert blocked_ops_refresh.status_code == 403

        blocked_ops_refresh_job = client.post("/api/system/ops-health/summary/refresh-jobs", json={"profile": "summary"})
        assert blocked_ops_refresh_job.status_code == 403

        blocked_ops_cancel = client.post("/api/system/ops-health/summary/refresh-jobs/ops-any/cancel", json={})
        assert blocked_ops_cancel.status_code == 403

        blocked_ops_archive = client.get("/api/system/ops-health/summary/refresh-jobs/ops-archive-rbac/archive/download")
        assert blocked_ops_archive.status_code == 403

        allowed_task_list = client.get("/api/system/tasks")
        assert allowed_task_list.status_code == 200
        blocked_task_logs = client.get("/api/system/tasks/ops-archive-rbac/logs")
        assert blocked_task_logs.status_code == 403
        blocked_task_archive = client.get("/api/system/tasks/ops-archive-rbac/archive/download")
        assert blocked_task_archive.status_code == 403
        blocked_task_cancel = client.post("/api/system/tasks/ops-archive-rbac/cancel", json={})
        assert blocked_task_cancel.status_code == 403
        blocked_task_start = client.post("/api/system/tasks", json={"task_type": "release_regression"})
        assert blocked_task_start.status_code == 403

        blocked_database_plan = client.get("/api/system/database/migration-plan")
        assert blocked_database_plan.status_code == 403

        blocked_release_pack = client.get("/api/system/production-release/evidence-pack/download")
        assert blocked_release_pack.status_code == 403

        blocked_external_roi_report = client.post("/api/system/external-roi/replay-report", json={})
        assert blocked_external_roi_report.status_code == 403

        blocked_external_roi_download = client.get("/api/system/external-roi/replay-report/download")
        assert blocked_external_roi_download.status_code == 403

        blocked_protocol_reload = client.post("/api/system/gateway-protocols/reload")
        assert blocked_protocol_reload.status_code == 403

        blocked_protocol_validation = client.get("/api/system/gateway-protocols/validation")
        assert blocked_protocol_validation.status_code == 403

        blocked_asset_write = client.post("/api/system/asset-sites", json={"id": "site-a", "name": "Site A"})
        assert blocked_asset_write.status_code == 403

        client.post("/api/auth/logout")

        admin_login = client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "Admin@123"},
        )
        assert admin_login.status_code == 200
        assert admin_login.json()["role"] == "admin"

        admin_config = client.get("/api/config")
        assert admin_config.status_code == 200

        admin_audit = client.get("/api/system/audit-events")
        assert admin_audit.status_code == 200

        admin_ops_refresh = client.post("/api/system/ops-health/summary/refresh", json={"profile": "summary"})
        assert admin_ops_refresh.status_code == 200

        admin_ops_refresh_job = client.post("/api/system/ops-health/summary/refresh-jobs", json={"profile": "summary"})
        assert admin_ops_refresh_job.status_code == 202

        admin_ops_archive = client.get("/api/system/ops-health/summary/refresh-jobs/ops-archive-rbac/archive/download")
        assert admin_ops_archive.status_code == 200

        admin_task_detail = client.get("/api/system/tasks/ops-archive-rbac")
        assert admin_task_detail.status_code == 200
        admin_task_logs = client.get("/api/system/tasks/ops-archive-rbac/logs")
        assert admin_task_logs.status_code == 200
        admin_task_archive = client.get("/api/system/tasks/ops-archive-rbac/archive/download")
        assert admin_task_archive.status_code == 200
        admin_task_start = client.post("/api/system/tasks", json={"task_type": "release_regression"})
        assert admin_task_start.status_code == 202

        admin_protocol_validation = client.get("/api/system/gateway-protocols/validation")
        assert admin_protocol_validation.status_code == 200

        admin_release_pack = client.get("/api/system/production-release/evidence-pack/download")
        assert admin_release_pack.status_code == 200

        admin_external_roi_download = client.get("/api/system/external-roi/replay-report/download")
        assert admin_external_roi_download.status_code in {200, 404}

    main.db_service = None
    main.alarm_service = None
    main.camera_service = None
    main.sensor_service = None
    main.voice_service = None
    main.push_service = None
    main.config = None
    main.manager.active_connections.clear()
    main.OPS_HEALTH_REFRESH_JOBS.clear()
