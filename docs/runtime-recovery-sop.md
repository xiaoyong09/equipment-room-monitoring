# Runtime Recovery SOP

## Purpose

This SOP defines the minimum steps to back up and restore the formal delivery deployment on a single machine.

## Backup

```powershell
python .\scripts\backup_runtime_state.py
python .\scripts\backup_runtime_state.py --include-model
python .\scripts\backup_runtime_state.py --include-model --include-frontend
```

Expected result:
- A directory like `backups\monitor-backup-YYYYMMDD-HHMMSSZ`
- A `manifest.json` file inside the backup package

## Restore

```powershell
python .\scripts\restore_runtime_state.py .\backups\monitor-backup-YYYYMMDD-HHMMSSZ C:\restore\monitor-runtime
```

Optional overwrite mode:

```powershell
python .\scripts\restore_runtime_state.py .\backups\monitor-backup-YYYYMMDD-HHMMSSZ C:\restore\monitor-runtime --overwrite
```

Expected restore layout:
- `C:\restore\monitor-runtime\config\system.json`
- `C:\restore\monitor-runtime\data\monitor.db`
- `C:\restore\monitor-runtime\assets\models\...` when the backup package includes the model
- `C:\restore\monitor-runtime\frontend\dist\...` when the backup package includes the frontend build

## Verification After Restore

1. Open the restored `config\system.json` and confirm `db_path` points to `./data/<db file>`.
2. Confirm the restored SQLite file exists and is readable.
3. If frontend build output is restored, set `MONITOR_FRONTEND_DIST` to the restored `frontend\dist` path before preflight.
4. Run the restored environment preflight if the frontend and model are present.
5. If authentication is enabled, verify that `auth_password_hash` and `session_secret` are present in the restored config.
6. Run the restored-runtime smoke test so the restored package is validated with a real backend startup, not only preflight.
7. Record the restore result and keep the generated manifest with the drill evidence.

## One-Command Drill

```powershell
.\scripts\drill_runtime_recovery.ps1
```

## Restored Runtime Startup Smoke Test

```powershell
.\scripts\smoke_restored_runtime.ps1 -AuthPassword <bootstrap-password>
```

This smoke test creates a full backup package, restores it to a temporary directory, starts the backend against the restored config and frontend bundle, and verifies:
- `/api/health/ready`
- `/`
- authenticated access to a protected API when auth is enabled

## Password Rotation

Generate a new password hash before delivery handover:

```powershell
python .\scripts\generate_auth_password_hash.py "<new-password>"
```

Update `config\system.json` with the new `auth_password_hash` and replace `session_secret` with a deployment-specific random secret.

## Notes

- The restore process is file-based and does not overwrite existing target files unless `--overwrite` is used.
- If the model is not included in the backup package, provide the model file separately before final startup verification.
