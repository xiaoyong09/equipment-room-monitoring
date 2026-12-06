# Phase 5 PostgreSQL Runtime Progress

## Completed In This Iteration

- Removed the PostgreSQL runtime hard gate from `DatabaseService`.
- Added psycopg-backed PostgreSQL connections through `DatabaseConnectionFactory`.
- Added a PostgreSQL cursor/connection compatibility layer:
  - translates `?` placeholders to `%s`;
  - translates SQLite `INSERT OR REPLACE` into PostgreSQL `INSERT ... ON CONFLICT (id) DO UPDATE`;
  - returns row objects that support both mapping-style and index-style access.
- Split schema initialization where PostgreSQL differs from SQLite:
  - `sensor_data_history.id` uses `BIGSERIAL PRIMARY KEY`;
  - `gateway_poll_events.id` uses `BIGSERIAL PRIMARY KEY`;
  - SQLite-only `PRAGMA table_info` column backfills are skipped for PostgreSQL.
- Updated readiness checks so PostgreSQL is considered runtime-supported when `database_url` is configured and `psycopg` is available.
- Added regression coverage for PostgreSQL initialization and upsert translation.
- Added `scripts/smoke_postgresql_runtime.py` for live PostgreSQL CRUD smoke validation when a real database URL is available.
- Added `scripts/smoke_postgresql_runtime.py --output-dir <dir>` evidence output so CRUD smoke runs can be archived as `postgresql-runtime-smoke-report.json`.
- Expanded the PostgreSQL CRUD smoke to cover `alarms`, `work_orders`, `notification_events`, and `audit_events` in addition to asset/model-release tables.
- Added `scripts/migrate_sqlite_to_postgresql.py` with JSONL `export`, `import`, and combined `migrate` commands for SQLite-to-PostgreSQL bootstrap, covering the asset, model-release, alarm, work-order, notification, and audit tables, and included it in the offline release scaffold.
- Added production release readiness checks for the SQLite-to-PostgreSQL migration manifest, including exported table count and missing core table warnings.
- Added the PostgreSQL migration manifest status to the system health formal-release cards.
- Added optional readiness live probe via `MONITOR_POSTGRESQL_LIVE_CHECK=1`; it runs a `SELECT 1` check only when explicitly requested.
- Added `build_release.ps1` integration that runs PostgreSQL CRUD smoke automatically when the runtime config selects PostgreSQL.
- Added `docs/plans/2026-07-13-postgresql-cutover-rollback-runbook.md` for cutover, verification, and SQLite rollback.
- Added runtime protocol plugin loading through `adapter_file` / `adapter_class` manifests guarded by `MONITOR_GATEWAY_PROTOCOL_PLUGIN_ALLOW_CODE=1`.
- Added production release readiness warnings for PostgreSQL backends that have not requested the live smoke probe.
- Added shared gateway protocol plugin package validation in the core adapter module.
- Added delivery readiness checks for configured gateway protocol plugin directories via `MONITOR_GATEWAY_PROTOCOL_PLUGIN_DIR`.
- Added gateway protocol plugin state to production release readiness checks and summary.
- Added the sample runtime plugin package validator to the Phase 5 regression suite.
- Added in-process gateway protocol plugin reload through `POST /api/system/gateway-protocols/reload` and a sensor/gateway page refresh action, so newly deployed descriptor or runtime plugin packages can be made visible without restarting the service.
- Added a settings-page PostgreSQL migration plan preview so operators can inspect the first-wave table SQL before cutover.
- Added admin-only gateway protocol plugin validation APIs:
  - `GET /api/system/gateway-protocols/validation`
  - `GET /api/system/gateway-protocols/validation/download`
- Added a settings-page gateway protocol plugin validation panel with JSON report download for release evidence archival.

## Current Boundary

The project now has a real PostgreSQL runtime adapter path. Live PostgreSQL acceptance still requires an actual database service in the deployment environment; the smoke script can validate this through `--database-url` or `MONITOR_POSTGRESQL_DATABASE_URL` and can write an archiveable CRUD smoke report that covers the core alarm workflow tables. Cutover releases can now also expose the migration manifest in production readiness, but a fresh PostgreSQL installation may legitimately have no SQLite migration manifest.

The project also has a packageable gateway protocol plugin mechanism with descriptor-only and gated runtime Python adapter loading. The plugin package can now be validated and exported from both CLI and UI before release. Real MQTT/SNMP/BACnet field acceptance still requires a reachable gateway, credentials, and site network access.

## Recommended Next Work

1. Run a live PostgreSQL acceptance pass in an environment with a real database URL.
2. Validate one real MQTT/SNMP/BACnet plugin against a field gateway once device credentials and network access are available.
3. Archive the UI-downloaded gateway protocol validation JSON with the production release readiness report for the selected site plugin package.
