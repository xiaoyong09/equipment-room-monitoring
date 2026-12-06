from backend.core.deployment import collect_delivery_readiness
from backend.models.asset import AssetSite
from backend.models.config import SystemConfig
from backend.services.database import DatabaseConnectionFactory, DatabaseService, normalize_database_backend


class _FakePostgresCursor:
    def __init__(self):
        self.statements = []
        self.description = []
        self.rowcount = 1

    def execute(self, sql, params=None):
        self.statements.append((sql, params))
        return self

    def fetchone(self):
        return None

    def fetchall(self):
        return []


class _FakePostgresConnection:
    def __init__(self):
        self.cursor_obj = _FakePostgresCursor()
        self.committed = False
        self.closed = False

    def cursor(self):
        return self.cursor_obj

    def commit(self):
        self.committed = True

    def rollback(self):
        pass

    def close(self):
        self.closed = True


def test_database_backend_config_roundtrip_normalizes_aliases(tmp_path):
    config = SystemConfig.from_dict(
        {
            "database_backend": "postgres",
            "database_url": "postgresql://monitor:secret@db:5432/monitor",
            "db_path": str(tmp_path / "monitor.db"),
        }
    )

    payload = config.to_dict()

    assert config.database_backend == "postgresql"
    assert payload["database_backend"] == "postgresql"
    assert payload["database_url"] == "postgresql://monitor:secret@db:5432/monitor"
    assert normalize_database_backend("psql") == "postgresql"


def test_database_service_from_config_keeps_sqlite_default(tmp_path):
    db_path = tmp_path / "data" / "monitor.db"
    config = SystemConfig(db_path=str(db_path), database_backend="sqlite")

    db = DatabaseService.from_config(config)

    assert db.database_backend == "sqlite"
    assert db.db_path == str(db_path)
    assert db_path.exists()


def test_postgresql_backend_initializes_runtime_adapter_and_translates_upsert(tmp_path, monkeypatch):
    connections = []

    def fake_connect(self):
        connection = _FakePostgresConnection()
        connections.append(connection)
        return connection

    monkeypatch.setattr(DatabaseConnectionFactory, "connect", fake_connect)
    config = SystemConfig(
        db_path=str(tmp_path / "monitor.db"),
        database_backend="postgresql",
        database_url="postgresql://monitor:secret@db:5432/monitor",
    )

    db = DatabaseService.from_config(config)
    assert db.database_backend == "postgresql"
    assert any("BIGSERIAL PRIMARY KEY" in sql for sql, _params in connections[0].cursor_obj.statements)

    db.save_asset_site(AssetSite(id="site-a", name="Site A"))
    upsert_sql, upsert_params = connections[-1].cursor_obj.statements[-1]

    assert upsert_sql.startswith("INSERT INTO asset_sites")
    assert "ON CONFLICT (id) DO UPDATE SET" in upsert_sql
    assert "%s" in upsert_sql
    assert upsert_params[0] == "site-a"


def test_postgresql_connection_factory_reports_configuration_without_connecting():
    factory = DatabaseConnectionFactory(
        backend="postgresql",
        database_url="postgresql://monitor:secret@db:5432/monitor",
    )

    readiness = factory.readiness()

    assert readiness["database_backend"] == "postgresql"
    assert readiness["database_url_configured"] is True
    assert "postgresql_driver_available" in readiness


def test_database_service_builds_first_wave_postgresql_migration_sql(tmp_path):
    config = SystemConfig(db_path=str(tmp_path / "monitor.db"), database_backend="sqlite")
    db = DatabaseService.from_config(config)

    plan = db.build_first_wave_migration_sql("postgresql")

    assert plan["backend"] == "postgresql"
    assert {"cameras", "sensors", "gateways", "alarms", "audit_events", "asset_records", "ops_health_refresh_jobs", "background_tasks"}.issubset(set(plan["tables"]))
    assert "ON CONFLICT (id) DO UPDATE SET" in plan["tables"]["cameras"]["upsert_sql"]
    assert plan["tables"]["sensors"]["limit_offset_clause"] == "LIMIT %s OFFSET %s"
    assert "quality_gate_summary" in plan["tables"]["visual_model_release_records"]["columns"]
    assert "result" in plan["tables"]["ops_health_refresh_jobs"]["columns"]
    assert {"task_type", "parameters", "progress", "retry_count", "execution_node", "timeout_seconds", "idempotency_key", "lease_id", "lease_expires_at", "last_heartbeat_at"}.issubset(
        set(plan["tables"]["ops_health_refresh_jobs"]["columns"])
    )
    assert "result" in plan["tables"]["background_tasks"]["columns"]
    assert {"lease_id", "lease_expires_at", "last_heartbeat_at"}.issubset(
        set(plan["tables"]["background_tasks"]["columns"])
    )


def test_database_migration_plan_api_returns_first_wave_tables(client):
    response = client.get("/api/system/database/migration-plan", params={"backend": "postgresql"})

    assert response.status_code == 200
    payload = response.json()
    assert payload["backend"] == "postgresql"
    assert {"cameras", "sensors", "gateways", "alarms", "work_orders", "notification_events", "audit_events"}.issubset(set(payload["tables"]))
    assert {"asset_sites", "asset_rooms", "asset_records", "visual_model_release_records"}.issubset(set(payload["tables"]))
    assert "ops_health_refresh_jobs" in payload["tables"]
    assert "background_tasks" in payload["tables"]
    assert "ON CONFLICT (id) DO UPDATE SET" in payload["tables"]["gateways"]["upsert_sql"]


def test_readiness_flags_postgresql_runtime_supported_when_driver_and_url_exist(tmp_path, monkeypatch):
    monkeypatch.setattr(DatabaseConnectionFactory, "_postgresql_driver_available", staticmethod(lambda: True))
    model_path = tmp_path / "model.pt"
    model_path.write_bytes(b"model")
    config_path = tmp_path / "config" / "system.json"
    config_path.parent.mkdir(parents=True)
    config = SystemConfig(
        db_path=str(tmp_path / "monitor.db"),
        model_path=str(model_path),
        database_backend="postgresql",
        database_url="postgresql://monitor:secret@db:5432/monitor",
        enable_voice=False,
        enable_push=False,
    )
    config.save(str(config_path))

    readiness = collect_delivery_readiness(config, str(config_path))

    assert readiness["checks"]["database_backend"] == "postgresql"
    assert readiness["checks"]["database_url_configured"] is True
    assert readiness["checks"]["postgresql_driver_available"] is True
    assert readiness["checks"]["database_backend_supported"] is True
    assert not any(issue["check"] == "database_backend_supported" for issue in readiness["issues"])


def test_readiness_can_run_optional_postgresql_live_probe(tmp_path, monkeypatch):
    class LiveCursor:
        def execute(self, sql):
            self.sql = sql

        def fetchone(self):
            return {"ok": 1}

    class LiveConnection:
        def cursor(self):
            return LiveCursor()

        def close(self):
            pass

    monkeypatch.setattr(DatabaseConnectionFactory, "_postgresql_driver_available", staticmethod(lambda: True))
    monkeypatch.setattr(DatabaseConnectionFactory, "connect", lambda self: LiveConnection())
    monkeypatch.setenv("MONITOR_POSTGRESQL_LIVE_CHECK", "1")

    model_path = tmp_path / "model.pt"
    model_path.write_bytes(b"model")
    config_path = tmp_path / "config" / "system.json"
    config_path.parent.mkdir(parents=True)
    config = SystemConfig(
        db_path=str(tmp_path / "monitor.db"),
        model_path=str(model_path),
        database_backend="postgresql",
        database_url="postgresql://monitor:secret@db:5432/monitor",
        enable_voice=False,
        enable_push=False,
    )
    config.save(str(config_path))

    readiness = collect_delivery_readiness(config, str(config_path))

    assert readiness["checks"]["postgresql_live_check_requested"] is True
    assert readiness["checks"]["postgresql_live_check_ok"] is True
    assert not any(issue["check"] == "postgresql_live_check_ok" for issue in readiness["issues"])
