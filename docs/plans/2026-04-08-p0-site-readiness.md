# P0 Site Readiness Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Close the highest-risk deployment gaps so the system can be packaged, installed, configured, and operated on a real single-machine site deployment with fewer manual failure points.

**Architecture:** Keep the current FastAPI + SQLite + Vue 3 architecture, but make the runtime configuration authoritative, route alarm side effects through explicit services, and add an offline-friendly release/install workflow. Prefer small, test-backed changes over broad refactors.

**Tech Stack:** Python 3.12, FastAPI, SQLite, requests, PowerShell, Vue 3, Pinia, Vite, pytest

---

### Task 1: Lock down failing tests for P0 behavior

**Files:**
- Modify: `tests/test_operational_hardening.py`
- Modify: `tests/test_service_bootstrap.py`
- Create: `tests/test_alarm_notifications.py`
- Create: `tests/test_release_bundle.py`

**Step 1: Write failing tests for runtime config persistence**

Add coverage proving `/api/config` writes back to the active `MONITOR_CONFIG_PATH` file rather than hard-coding `./config/system.json`.

**Step 2: Write failing tests for config-driven alarm side effects**

Add tests that show:
- created alarms trigger voice playback when voice is enabled
- created alarms send a webhook when push is enabled and a webhook is configured
- configured `alarm_cooldown` is used by camera and sensor alarms

**Step 3: Write failing tests for release bundle generation**

Add tests that show the release bundle command creates:
- a sanitized distribution config
- a wheelhouse/offline install scaffold
- install/bootstrap scripts for field deployment

**Step 4: Run only the new tests to confirm RED**

Run:
```powershell
pytest tests/test_operational_hardening.py tests/test_service_bootstrap.py tests/test_alarm_notifications.py tests/test_release_bundle.py -q
```

**Step 5: Commit**

Do not commit yet in this session.

### Task 2: Fix runtime configuration authority

**Files:**
- Modify: `main.py`
- Modify: `backend/models/config.py`
- Modify: `backend/services/camera_service.py`
- Modify: `backend/services/sensor_service.py`

**Step 1: Make active config path authoritative**

Update config save flows to persist back to `get_config_path()` and keep the in-memory runtime config synchronized.

**Step 2: Wire configured alarm cooldown into services**

Pass the active system config through camera and sensor alarm creation paths so `alarm_cooldown` actually affects runtime behavior.

**Step 3: Wire `use_gpu` into processor startup**

Pass `use_gpu` through the camera processing stack so model loading and inference device selection follow the saved config.

**Step 4: Run targeted tests**

Run:
```powershell
pytest tests/test_operational_hardening.py tests/test_camera_service.py tests/test_alarm_notifications.py -q
```

### Task 3: Add alarm notification services

**Files:**
- Create: `backend/services/push_service.py`
- Modify: `main.py`
- Modify: `backend/services/voice_service.py`
- Modify: `backend/models/config.py`

**Step 1: Add a push notification service**

Implement a small webhook sender that posts structured alarm payloads and degrades safely on network errors.

**Step 2: Register alarm side effects**

Hook alarm event subscriptions so create/resolve/close events:
- continue broadcasting over WebSocket
- trigger voice playback on creation when enabled
- trigger webhook delivery when enabled

**Step 3: Make voice enablement understandable**

Align voice runtime behavior with the visible settings so a site operator can enable TTS without hidden config mismatch.

**Step 4: Run targeted tests**

Run:
```powershell
pytest tests/test_alarm_notifications.py tests/test_service_bootstrap.py tests/test_access_control.py -q
```

### Task 4: Build offline-friendly release tooling

**Files:**
- Create: `scripts/bootstrap_runtime_security.py`
- Create: `scripts/build_offline_release.ps1`
- Create: `scripts/install_offline_release.ps1`
- Modify: `scripts/build_release.ps1`
- Modify: `backend/core/distribution.py`

**Step 1: Expose runtime security bootstrap as a script**

Wrap the existing distribution helper so field deployments can initialize credentials and trusted hosts without manual JSON editing.

**Step 2: Build an offline release bundle**

Create a PowerShell script that produces a staging directory containing:
- built frontend
- sanitized config template
- wheelhouse for Python dependencies
- install/bootstrap scripts
- docs needed at the site

**Step 3: Add an offline install script**

Create a PowerShell installer that:
- creates a venv
- installs Python packages from the bundled wheelhouse
- installs frontend artifacts
- runs preflight

**Step 4: Run targeted tests**

Run:
```powershell
pytest tests/test_release_bundle.py tests/test_runtime_security.py tests/test_delivery_readiness.py -q
```

### Task 5: Surface the new controls in the UI and docs

**Files:**
- Modify: `frontend/src/views/Settings.vue`
- Modify: `frontend/src/views/Alarms.vue`
- Modify: `frontend/src/stores/auth.js`
- Modify: `docs/部署调试使用手册.md`
- Modify: `README.md`

**Step 1: Expose the missing settings**

Show the site-relevant settings that now work in runtime:
- `tts_enabled`
- `push_webhook`
- guidance around `alarm_cooldown`

**Step 2: Use the authenticated operator name in alarm handling**

Replace placeholder handler text with the real logged-in username.

**Step 3: Update field deployment docs**

Document the new offline release/install/bootstrap path and the required site acceptance flow.

**Step 4: Run frontend and doc-adjacent verification**

Run:
```powershell
cd frontend
npm run lint
npm run build
```

### Task 6: Full verification

**Files:**
- No code changes expected

**Step 1: Run the backend test suite**

Run:
```powershell
pytest -q
```

**Step 2: Run readiness verification**

Run:
```powershell
python .\scripts\preflight_check.py
```

**Step 3: Rebuild frontend**

Run:
```powershell
cd frontend
npm run lint
npm run build
```

**Step 4: Summarize residual blockers honestly**

If any remaining P0 item still depends on real site hardware or field network policy, call that out explicitly rather than implying it was verified locally.
