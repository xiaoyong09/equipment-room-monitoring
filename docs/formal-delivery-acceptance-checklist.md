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
- Gateway list and audio source list APIs return data normally.
- Camera analysis can be started and stopped without entering a false running state.
- Sensor threshold reporting can create alarms and broadcast to WebSocket clients.
- Voice service behavior matches the config. If `tts_enabled=false`, startup does not fail.

## 4. Field Validation For Operators

- Camera commissioning: from `/cameras`, verify the target camera can open detail view, capture snapshot, start analysis, and keep ROI preview running without startup errors.
- Camera commissioning: when a live ROI preview fails, the UI must show a concrete reason such as missing `rtsp_url` or missing ROI payload, not only a generic failure.
- Gateway/sensor validation: from `/sensors`, verify the target gateway shows heartbeat or last poll time, and the detail drawer exposes an ingest sample or poll diagnostics the operator can use on site.
- Gateway/sensor validation: for polling gateways, confirm protocol mapping and `register_map` are configured, then trigger one poll or ingest and verify sensor data becomes available.
- Audio/voice monitoring: from `/audio-sources`, verify the page exposes `音频流检测`, `采集正常声音`, and `开始监测` actions.
- Audio/voice monitoring: if an audio source has no independent `stream_url` but has `linked_camera_id`, confirm the UI still allows probe, baseline capture, and monitoring by reusing the linked camera main stream.
- Audio/voice monitoring: when the first probe does not pass, confirm the page shows each attempted stream result, including whether the system tried 主码流, 子码流, or the default RTSP source.
- Audio/voice monitoring: if the 手机 or browser preview has sound but the system initially reports no sound, explicitly compare the previewed stream with the 系统最终命中的取流来源, and confirm whether 主码流 / 子码流 consistency has been verified.
- Audio/voice monitoring: run one stream probe, confirm baseline capture reaches `ready`, then start monitoring and verify the source does not immediately fall back to error unless the stream probe already reports a real issue.
- Audio/voice monitoring: retain one attempted-streams diagnosis screenshot and record the system final matched stream source for sign-off.
- Audio/voice monitoring: run `POST /api/voice/test` or the site acceptance voice option and confirm the field speaker is actually audible, because HTTP 200 alone is not enough for sign-off.

## 5. Backup And Recovery Drill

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

## 6. Windows Service Delivery

- WinSW executable is prepared on the target machine.
- `.\scripts\install_windows_service.ps1 -WinSWExePath <path>` installs successfully.
- The Windows service starts automatically after installation.
- Service restart behavior is configured and validated after a manual stop/start cycle.
- `.\scripts\uninstall_windows_service.ps1` can remove the service cleanly.
- `.\scripts\validate_winsw_install.ps1 -WinSWExePath <path> -AuthPassword <bootstrap-password>` completes successfully.

## 7. Handover Materials

- Nginx sample config is available at `deploy/nginx/monitoring.conf`.
- Backup and restore commands are documented for operations staff.
- Administrator bootstrap credential rotation steps are documented.
- Password hash generation is documented via `scripts/generate_auth_password_hash.py`.
- Known limitations are explained clearly before acceptance sign-off.
- Deployment operator confirms final backup package location and restore drill record.
