from backend.services.sql_dialect import FIRST_WAVE_TABLE_COLUMNS, get_sql_dialect


def test_sqlite_upsert_uses_existing_insert_or_replace_shape():
    dialect = get_sql_dialect("sqlite")
    statement = dialect.upsert("cameras", FIRST_WAVE_TABLE_COLUMNS["cameras"])

    assert statement.sql.startswith("INSERT OR REPLACE INTO cameras")
    assert "VALUES (?, ?, ?" in statement.sql
    assert dialect.limit_offset_clause() == "LIMIT ? OFFSET ?"


def test_postgresql_upsert_uses_on_conflict_shape_for_first_wave_tables():
    dialect = get_sql_dialect("postgresql")

    for table, columns in FIRST_WAVE_TABLE_COLUMNS.items():
        statement = dialect.upsert(table, columns)

        assert statement.sql.startswith(f"INSERT INTO {table}")
        assert "ON CONFLICT (id) DO UPDATE SET" in statement.sql
        assert "%s" in statement.sql
        assert "EXCLUDED." in statement.sql
        assert statement.columns == columns

    assert dialect.limit_offset_clause() == "LIMIT %s OFFSET %s"


def test_platform_migration_table_columns_include_alarm_asset_and_release_tables():
    expected_tables = {
        "cameras",
        "sensors",
        "gateways",
        "audio_sources",
        "alarms",
        "work_orders",
        "notification_events",
        "audit_events",
        "asset_sites",
        "asset_rooms",
        "asset_records",
        "visual_model_release_records",
    }

    assert expected_tables.issubset(set(FIRST_WAVE_TABLE_COLUMNS))
    assert "quality_gate_summary" in FIRST_WAVE_TABLE_COLUMNS["visual_model_release_records"]
    assert "metadata" in FIRST_WAVE_TABLE_COLUMNS["asset_records"]
    assert "retry_count" in FIRST_WAVE_TABLE_COLUMNS["notification_events"]


def test_postgresql_dialect_normalizes_backend_aliases():
    assert get_sql_dialect("postgres").backend == "postgresql"
    assert get_sql_dialect("psql").backend == "postgresql"
