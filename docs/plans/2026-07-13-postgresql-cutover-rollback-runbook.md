# PostgreSQL Cutover And Rollback Runbook

## Preconditions

- A tested PostgreSQL database URL is available in `MONITOR_POSTGRESQL_DATABASE_URL`.
- A current SQLite runtime backup has been created and stored outside the application directory.
- `python scripts/smoke_postgresql_runtime.py --database-url <url> --output-dir logs/postgresql-runtime-smoke` passes against the target PostgreSQL database and produces `postgresql-runtime-smoke-report.json` covering asset, model-release, alarm, work-order, notification, and audit tables.
- If no managed PostgreSQL test database is available but Docker is available, `python scripts/run_postgresql_smoke_docker.py --image postgres:18 --output-dir logs/postgresql-runtime-smoke` can create a temporary PostgreSQL container from a local image, run the same runtime smoke gate, archive `postgresql-runtime-smoke-report.json`, and remove the container.
- In air-gapped sites, preload the PostgreSQL image with `python scripts/run_postgresql_smoke_docker.py --image-tar <postgres-image.tar> --output-dir logs/postgresql-runtime-smoke`. The script runs `docker load -i`, uses the loaded image name when Docker reports one, and records the image load metadata in the smoke report.
- The Docker smoke helper waits for the TCP port and then retries the real product CRUD smoke until PostgreSQL is fully initialized. The acceptance signal is still `"ok": true` in `postgresql-runtime-smoke-report.json`; Docker container creation alone is not sufficient evidence.
- If PostgreSQL binaries are installed locally, `python scripts/run_postgresql_smoke_local.py --pg-bin "C:\Program Files\PostgreSQL\18\bin" --output-dir logs/postgresql-runtime-smoke` can create a temporary trust-auth local PostgreSQL cluster, run the same runtime smoke gate, archive `postgresql-runtime-smoke-report.json`, stop the cluster, and remove the temporary data directory.
- `python scripts/migrate_sqlite_to_postgresql.py export --sqlite-db <sqlite.db> --output-dir <migration-dir>` completes with the expected table list, including alarm, work-order, notification, and audit tables.
- `python scripts/drill_postgresql_cutover.py --sqlite-db .\data\monitor.db --database-url $env:MONITOR_POSTGRESQL_DATABASE_URL` completes with `ready=true` before formal cutover.
- The offline release package includes `scripts/drill_postgresql_cutover.py`, `scripts/migrate_sqlite_to_postgresql.py`, `scripts/smoke_postgresql_runtime.py`, `scripts/run_postgresql_smoke_docker.py`, and `scripts/run_postgresql_smoke_local.py` for operator-side cutover and validation.

## Cutover Steps

1. Stop the application service.
2. Create a runtime backup from the current SQLite deployment.
3. Run the unified cutover drill:

```powershell
python scripts/drill_postgresql_cutover.py `
  --sqlite-db .\data\monitor.db `
  --database-url $env:MONITOR_POSTGRESQL_DATABASE_URL `
  --output-dir .\logs\postgresql-cutover-drill
```

The command writes `postgresql-cutover-drill-latest.json` and returns:

- `0`: backup, export, import, and PostgreSQL CRUD smoke all passed.
- `1`: a local or database step failed.
- `2`: no hard failure, but external PostgreSQL evidence is still required.

If no managed PostgreSQL test database is available but local PostgreSQL binaries are installed, run the same drill against a temporary local cluster:

```powershell
python scripts/drill_postgresql_cutover.py `
  --sqlite-db .\data\monitor.db `
  --use-local-postgresql `
  --pg-bin "C:\Program Files\PostgreSQL\18\bin" `
  --output-dir .\logs\postgresql-cutover-drill
```

This mode creates a temporary trust-auth PostgreSQL cluster, imports the JSONL data, runs the product CRUD smoke, records cleanup evidence, and removes the temporary data directory unless `--keep-pg-data` is set.

4. If manual replay is required, export SQLite data:

```powershell
python scripts/migrate_sqlite_to_postgresql.py export --sqlite-db .\data\monitor.db --output-dir .\data\migration-postgresql
```

5. Import JSONL data into PostgreSQL:

```powershell
python scripts/migrate_sqlite_to_postgresql.py import --input-dir .\data\migration-postgresql --database-url $env:MONITOR_POSTGRESQL_DATABASE_URL
```

6. Update runtime config:

```json
{
  "database_backend": "postgresql",
  "database_url": "<postgresql-url>"
}
```

7. Run the live readiness probe:

```powershell
$env:MONITOR_POSTGRESQL_LIVE_CHECK = "1"
python scripts/smoke_postgresql_runtime.py --database-url $env:MONITOR_POSTGRESQL_DATABASE_URL --output-dir .\logs\postgresql-runtime-smoke
```

If Docker is the only available PostgreSQL runtime in the validation environment:

```powershell
python scripts/run_postgresql_smoke_docker.py --image postgres:18 --output-dir .\logs\postgresql-runtime-smoke
```

If the Docker image must be supplied offline:

```powershell
python scripts/run_postgresql_smoke_docker.py --image-tar .\postgres-18.tar --output-dir .\logs\postgresql-runtime-smoke
```

If Docker is not healthy but local PostgreSQL binaries are installed:

```powershell
python scripts/run_postgresql_smoke_local.py `
  --pg-bin "C:\Program Files\PostgreSQL\18\bin" `
  --output-dir .\logs\postgresql-runtime-smoke
```

8. Start the application service.
9. Run the site acceptance or production readiness script and confirm no database backend issue is reported.

## Rollback Steps

1. Stop the application service.
2. Restore the last known-good SQLite runtime backup.
3. Reset runtime config:

```json
{
  "database_backend": "sqlite",
  "database_url": ""
}
```

4. Start the application service.
5. Run readiness and core CRUD checks:

```powershell
python -m pytest tests/test_asset_master_data.py tests/test_service_bootstrap.py -q
```

6. Record the rollback in the delivery log with:
   - PostgreSQL URL host only, not credentials;
   - failure timestamp;
   - failed command and redacted error;
   - restored backup directory;
   - operator.

## Acceptance Evidence

- PostgreSQL smoke output with `"ok": true` and `postgresql-runtime-smoke-report.json` covering the required core tables.
- PostgreSQL cutover drill output with `ready=true` and `postgresql-cutover-drill-latest.json`.
- Migration manifest from `data/migration-postgresql/manifest.json`.
- Migration JSONL files covering the alarm workflow tables in addition to asset/model-release tables.
- Production release readiness output showing `postgresql_migration_manifest_exists = true` and no `postgresql_migration_missing_tables`.
- Readiness output showing `database_backend = postgresql` and `database_backend_supported = true`.
- If rollback is used, restored SQLite readiness output and the rollback delivery log entry.
