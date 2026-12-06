import json
import sqlite3
from types import SimpleNamespace
from pathlib import Path

from backend.core import deployment
from backend.core.deployment import collect_delivery_readiness, collect_workspace_traceability
from backend.models.audio import AudioSource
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


def test_workspace_traceability_is_optional_for_runtime_bundle_and_blocks_dirty_source(tmp_path, monkeypatch):
    bundle_report = collect_workspace_traceability(tmp_path)
    assert bundle_report["applicable"] is False
    assert bundle_report["ready"] is True

    (tmp_path / ".git").mkdir()
    monkeypatch.setattr(
        deployment.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(returncode=0, stdout=" M backend/services/alarm_service.py\n?? notes.txt\n", stderr=""),
    )
    source_report = collect_workspace_traceability(tmp_path)

    assert source_report["applicable"] is True
    assert source_report["ready"] is False
    assert source_report["changed_total"] == 2
    assert source_report["untracked_total"] == 1
    assert source_report["unstaged_total"] == 1


def test_readiness_reports_missing_backend_entrypoint_scripts(tmp_path, monkeypatch):
    config_dir = tmp_path / "config"
    config_dir.mkdir(parents=True)
    (tmp_path / "main.py").write_text("# runtime entrypoint", encoding="utf-8")
    config = SystemConfig()
    config_path = config_dir / "system.json"
    config_path.write_text(config.to_json(), encoding="utf-8")

    readiness = collect_delivery_readiness(config, str(config_path))

    assert readiness["checks"]["runtime_entrypoint_dependencies_applicable"] is True
    assert readiness["checks"]["runtime_entrypoint_dependencies_ready"] is False
    assert readiness["checks"]["missing_runtime_entrypoint_files"] == [
        "scripts/generate_operations_acceptance_report.py",
        "scripts/generate_field_closure_pack.py",
    ]
    assert "runtime_entrypoint_dependencies_ready" in {
        issue["check"] for issue in readiness["issues"]
    }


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


def test_readiness_fails_when_configured_fire_smoke_model_is_missing(monkeypatch, tmp_path):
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
    (frontend_dist / "build-manifest.json").write_text(
        json.dumps({"source_hash": "ready-fingerprint"}),
        encoding="utf-8",
    )

    model_path = assets_dir / "model.pt"
    model_path.write_bytes(b"model")

    config = SystemConfig(
        db_path="./data/monitor.db",
        model_path="./assets/models/model.pt",
        fire_smoke_model_path="./assets/models/fire-smoke.pt",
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
        lambda source_path: "ready-fingerprint",
    )
    monkeypatch.setattr(
        "backend.core.deployment.detect_websocket_runtime_support",
        lambda: (True, "websockets"),
    )
    monkeypatch.setattr(
        "backend.core.deployment.is_ffmpeg_available",
        lambda system_config=None: False,
    )
    monkeypatch.setattr(
        "backend.core.deployment.collect_audio_monitoring_requirements",
        lambda db_file: {
            "audio_source_scan_ok": True,
            "audio_source_scan_error": "",
            "audio_source_count": 1,
            "audio_source_names": ["配电房音频"],
            "audio_monitoring_requested": True,
        },
    )

    readiness = collect_delivery_readiness(config, str(config_path))

    assert readiness["ready"] is False
    assert readiness["checks"]["fire_smoke_model_configured"] is True
    assert readiness["checks"]["fire_smoke_model_exists"] is False
    failed_checks = {issue["check"] for issue in readiness["issues"]}
    assert "fire_smoke_model_exists" in failed_checks


def test_readiness_fails_when_active_camera_requests_fire_smoke_without_dedicated_model(monkeypatch, tmp_path):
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
    (frontend_source / "App.vue").write_text("<template><div>ready</div></template>", encoding="utf-8")
    (frontend_dist / "index.html").write_text("<html><body>ready dist</body></html>", encoding="utf-8")
    (frontend_dist / "build-manifest.json").write_text(
        json.dumps({"source_hash": "ready-fingerprint"}),
        encoding="utf-8",
    )

    model_path = assets_dir / "model.pt"
    model_path.write_bytes(b"model")
    db_path = data_dir / "monitor.db"
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE cameras (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                is_enabled INTEGER DEFAULT 1,
                config TEXT DEFAULT '{}'
            )
            """
        )
        conn.execute(
            "INSERT INTO cameras (id, name, is_enabled, config) VALUES (?, ?, ?, ?)",
            (
                "cam-fire-smoke",
                "配电室火烟测试摄像机",
                1,
                json.dumps({"detect_types": ["fire", "smoke"]}, ensure_ascii=False),
            ),
        )

    config = SystemConfig(
        db_path="./data/monitor.db",
        model_path="./assets/models/model.pt",
        fire_smoke_model_path="",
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
        lambda source_path: "ready-fingerprint",
    )
    monkeypatch.setattr(
        "backend.core.deployment.detect_websocket_runtime_support",
        lambda: (True, "websockets"),
    )
    monkeypatch.setattr(
        "backend.core.deployment.is_ffmpeg_available",
        lambda system_config=None: False,
    )
    monkeypatch.setattr(
        "backend.core.deployment.collect_audio_monitoring_requirements",
        lambda db_file: {
            "audio_source_scan_ok": True,
            "audio_source_scan_error": "",
            "audio_source_count": 1,
            "audio_source_names": ["配电房音频"],
            "audio_monitoring_requested": True,
        },
    )

    readiness = collect_delivery_readiness(config, str(config_path))

    assert readiness["ready"] is False
    assert readiness["checks"]["fire_smoke_detection_requested"] is True
    assert readiness["checks"]["fire_smoke_runtime_ready"] is False
    assert readiness["checks"]["fire_smoke_camera_count"] == 1
    assert readiness["checks"]["fire_smoke_camera_names"] == ["配电室火烟测试摄像机"]
    fire_smoke_issue = next(issue for issue in readiness["issues"] if issue["check"] == "fire_smoke_runtime_ready")
    assert "register_visual_model_package.py" in fire_smoke_issue["message"]
    assert "配电室火烟测试摄像机" in fire_smoke_issue["message"]
    failed_checks = {issue["check"] for issue in readiness["issues"]}
    assert "fire_smoke_runtime_ready" in failed_checks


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


def test_readiness_fails_when_visual_runtime_support_is_missing(monkeypatch, tmp_path):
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
    (frontend_dist / "build-manifest.json").write_text(
        json.dumps({"source_hash": "ready-fingerprint"}),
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
        lambda source_path: "ready-fingerprint",
    )
    monkeypatch.setattr(
        "backend.core.deployment.detect_websocket_runtime_support",
        lambda: (True, "websockets"),
    )
    monkeypatch.setattr(
        "backend.core.deployment.detect_visual_runtime_support",
        lambda config_path: {
            "visual_runtime_check_required": True,
            "visual_runtime_supported": False,
            "visual_runtime_error": "WinError 1114 while loading c10.dll",
            "visual_runtime_missing_support_dlls": ["msvcp140.dll"],
        },
    )

    readiness = collect_delivery_readiness(config, str(config_path))

    assert readiness["ready"] is False
    assert readiness["checks"]["visual_runtime_check_required"] is True
    assert readiness["checks"]["visual_runtime_supported"] is False
    failed_checks = {issue["check"] for issue in readiness["issues"]}
    assert "visual_runtime_supported" in failed_checks
    visual_issue = next(issue for issue in readiness["issues"] if issue["check"] == "visual_runtime_supported")
    assert "msvcp140.dll" in visual_issue["message"]
    assert "Visual C++" in visual_issue["message"]


def test_readiness_keeps_low_disk_space_as_non_blocking_warning(monkeypatch, tmp_path):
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
    (frontend_dist / "build-manifest.json").write_text(
        json.dumps({"source_hash": "ready-fingerprint"}),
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
        lambda source_path: "ready-fingerprint",
    )
    monkeypatch.setattr(
        "backend.core.deployment.detect_websocket_runtime_support",
        lambda: (True, "websockets"),
    )
    monkeypatch.setattr(
        "backend.core.deployment.collect_disk_space",
        lambda path, warning_threshold_gb: {
            "disk_total_bytes": 1000,
            "disk_used_bytes": 980,
            "disk_free_bytes": 20,
            "disk_free_gb": 0.02,
            "disk_free_warning_gb": float(warning_threshold_gb),
            "disk_free_ok": False,
        },
    )

    readiness = collect_delivery_readiness(config, str(config_path))

    assert readiness["ready"] is True
    assert readiness["checks"]["disk_free_ok"] is False
    failed_checks = {issue["check"] for issue in readiness["issues"]}
    assert "disk_free_ok" not in failed_checks


def test_readiness_fails_when_enabled_audio_source_requires_missing_ffmpeg(monkeypatch, tmp_path):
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
    (frontend_source / "App.vue").write_text("<template><div>ready</div></template>", encoding="utf-8")
    (frontend_dist / "index.html").write_text("<html><body>ready dist</body></html>", encoding="utf-8")
    (frontend_dist / "build-manifest.json").write_text(
        json.dumps({"source_hash": "ready-fingerprint"}),
        encoding="utf-8",
    )

    model_path = assets_dir / "model.pt"
    model_path.write_bytes(b"model")
    db_path = data_dir / "monitor.db"
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE audio_sources (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                source_kind TEXT DEFAULT 'rtsp',
                stream_url TEXT DEFAULT '',
                room TEXT DEFAULT '',
                location TEXT DEFAULT '',
                linked_camera_id TEXT DEFAULT '',
                is_enabled INTEGER DEFAULT 1,
                status TEXT DEFAULT 'offline',
                sample_rate INTEGER DEFAULT 16000,
                channel_count INTEGER DEFAULT 1,
                baseline_status TEXT DEFAULT 'none',
                baseline_profile TEXT DEFAULT '{}',
                warning_threshold REAL,
                critical_threshold REAL,
                consecutive_seconds REAL DEFAULT 3,
                smoothing_seconds REAL DEFAULT 3,
                current_score REAL,
                last_score_at TEXT,
                last_error TEXT DEFAULT '',
                notes TEXT DEFAULT '',
                created_at TEXT,
                updated_at TEXT
            )
            """
        )
        conn.execute(
            """
            INSERT INTO audio_sources (
                id, name, source_kind, stream_url, is_enabled, status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, datetime('now'), datetime('now'))
            """,
            ("audio-rtsp-1", "配电房音频", "rtsp", "rtsp://192.0.2.90/audio", 1, "offline"),
        )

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
        lambda source_path: "ready-fingerprint",
    )
    monkeypatch.setattr(
        "backend.core.deployment.detect_websocket_runtime_support",
        lambda: (True, "websockets"),
    )
    monkeypatch.setattr(
        "backend.core.deployment.is_ffmpeg_available",
        lambda system_config=None: False,
    )
    monkeypatch.setattr(
        "backend.core.deployment.collect_audio_monitoring_requirements",
        lambda db_file: {
            "audio_source_scan_ok": True,
            "audio_source_scan_error": "",
            "audio_source_count": 1,
            "audio_source_names": ["配电房音频"],
            "audio_monitoring_requested": True,
        },
    )

    readiness = collect_delivery_readiness(config, str(config_path))

    assert readiness["ready"] is False
    assert readiness["checks"]["audio_source_count"] == 1
    assert readiness["checks"]["audio_monitoring_requested"] is True
    assert readiness["checks"]["ffmpeg_available"] is False
    failed_checks = {issue["check"] for issue in readiness["issues"]}
    assert "ffmpeg_available" in failed_checks
