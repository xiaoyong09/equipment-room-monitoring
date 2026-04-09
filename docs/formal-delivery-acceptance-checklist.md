# Formal Delivery Acceptance Checklist

## 1. Environment Readiness

- Python runtime, Node.js, and required dependencies are installed.
- `config/system.json` exists and matches the deployment host.
- `assets/models/yolov8n.pt` or the configured model file exists.
- `frontend/dist/index.html` exists after `npm run build`.
- Authentication is enabled in `config/system.json`.
- `auth_password_hash` and `session_secret` are configured with delivery values, not defaults.
- `python .\scripts\preflight_check.py` returns `ready: true`.

## 2. Service Startup

- `.\scripts\start_backend.ps1` starts successfully on the target machine.
- `GET /api/health` returns `status=healthy`.
- `GET /api/health/ready` returns HTTP 200.
- The root path `/` serves the built frontend instead of JSON.
- `POST /api/auth/login` succeeds with the delivery administrator account.
- Protected APIs such as `GET /api/cameras` return HTTP 200 after login and HTTP 401 before login.
- Log output is generated under the configured `log_path`.

## 3. Core Business Verification

- Camera list, sensor list, and alarm list APIs return data normally.
- Camera analysis can be started and stopped without entering a false running state.
- Sensor threshold reporting can create alarms and broadcast to WebSocket clients.
- Voice service behavior matches the config. If `tts_enabled=false`, startup does not fail.

## 4. Backup And Recovery Drill

- `python .\scripts\backup_runtime_state.py` creates a backup package successfully.
- `python .\scripts\backup_runtime_state.py --include-model --include-frontend` creates a full recovery package successfully.
- The generated `manifest.json` contains config and database artifacts.
- The generated `manifest.json` contains model and frontend artifacts when full recovery mode is used.
- `python .\scripts\restore_runtime_state.py <backup_dir> <restore_root>` completes successfully.
- `.\scripts\drill_runtime_recovery.ps1` completes successfully and returns `preflight_ready=true`.
- `.\scripts\smoke_restored_runtime.ps1 -AuthPassword <bootstrap-password>` completes successfully.
- The restored runtime serves `/` and `/api/health/ready` after a real backend startup.
- Restored `config/system.json` points to the restored database path.
- The restored SQLite database can be opened and queried.

## 5. Windows Service Delivery

- WinSW executable is prepared on the target machine.
- `.\scripts\install_windows_service.ps1 -WinSWExePath <path>` installs successfully.
- The Windows service starts automatically after installation.
- Service restart behavior is configured and validated after a manual stop/start cycle.
- `.\scripts\uninstall_windows_service.ps1` can remove the service cleanly.
- `.\scripts\validate_winsw_install.ps1 -WinSWExePath <path> -AuthPassword <bootstrap-password>` completes successfully.

## 6. Handover Materials

- Nginx sample config is available at `deploy/nginx/monitoring.conf`.
- Backup and restore commands are documented for operations staff.
- Administrator bootstrap credential rotation steps are documented.
- Password hash generation is documented via `scripts/generate_auth_password_hash.py`.
- Known limitations are explained clearly before acceptance sign-off.
- Deployment operator confirms final backup package location and restore drill record.
