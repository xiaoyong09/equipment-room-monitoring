# Operations And Workflows Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add operations visibility, offline/system alarms, ROI preview workflows, batch operations, diagnostics export, and improved operator-facing dashboards.

**Architecture:** Add a backend operations monitor service plus new APIs for overview, diagnostics, workflow actions, ROI preview, and batch operations. Update the existing Vue views with responsive health panels and a new watchboard route.

**Tech Stack:** Python 3.12, FastAPI, SQLite, Vue 3, Pinia, Element Plus, PowerShell, pytest

---

### Task 1: Backend operational data and offline alarms

**Files:**
- Modify: `backend/core/video_processor.py`
- Modify: `backend/services/camera_service.py`
- Modify: `backend/services/sensor_service.py`
- Modify: `backend/services/database.py`
- Create: `backend/services/operations_service.py`
- Modify: `backend/models/alarm.py`
- Modify: `main.py`
- Test: `tests/test_operations_service.py`

**Step 1: Write the failing test**

Cover:
- camera last frame / last analyze timestamps
- sensor last report timestamps
- disk + uptime overview payload
- offline/system alarm creation

**Step 2: Run test to verify it fails**

Run:
```powershell
pytest tests/test_operations_service.py -q
```

**Step 3: Write minimal implementation**

Add the operations service, periodic checks, and new overview endpoints.

**Step 4: Run test to verify it passes**

Run:
```powershell
pytest tests/test_operations_service.py -q
```

### Task 2: Alarm workflow enhancements

**Files:**
- Modify: `backend/services/alarm_service.py`
- Modify: `main.py`
- Test: `tests/test_alarm_workflow_enhancements.py`

**Step 1: Write the failing test**

Cover:
- acknowledge / assign / transfer
- workflow metadata persistence
- overdue reminder calculation

**Step 2: Run test to verify it fails**

Run:
```powershell
pytest tests/test_alarm_workflow_enhancements.py -q
```

**Step 3: Write minimal implementation**

Add workflow endpoints and computed overdue metadata.

**Step 4: Run test to verify it passes**

Run:
```powershell
pytest tests/test_alarm_workflow_enhancements.py -q
```

### Task 3: ROI preview and batch operations

**Files:**
- Modify: `backend/services/camera_service.py`
- Modify: `main.py`
- Test: `tests/test_camera_roi_preview.py`

**Step 1: Write the failing test**

Cover:
- preview-only ROI application without persistence
- copy ROI from one camera to many
- bulk camera start/stop

**Step 2: Run test to verify it fails**

Run:
```powershell
pytest tests/test_camera_roi_preview.py -q
```

**Step 3: Write minimal implementation**

Add preview session and batch endpoints.

**Step 4: Run test to verify it passes**

Run:
```powershell
pytest tests/test_camera_roi_preview.py -q
```

### Task 4: Diagnostics export

**Files:**
- Create: `backend/core/diagnostics.py`
- Modify: `main.py`
- Test: `tests/test_diagnostics_export.py`

**Step 1: Write the failing test**

Cover:
- diagnostics archive creation
- included files/manifest
- health snapshot and DB summary

**Step 2: Run test to verify it fails**

Run:
```powershell
pytest tests/test_diagnostics_export.py -q
```

**Step 3: Write minimal implementation**

Add a diagnostics exporter and API endpoint.

**Step 4: Run test to verify it passes**

Run:
```powershell
pytest tests/test_diagnostics_export.py -q
```

### Task 5: Frontend dashboards, big screen, batch controls, responsive layout

**Files:**
- Modify: `frontend/src/utils/api.js`
- Modify: `frontend/src/router/index.js`
- Modify: `frontend/src/views/Dashboard.vue`
- Modify: `frontend/src/views/CameraDetail.vue`
- Modify: `frontend/src/views/Alarms.vue`
- Modify: `frontend/src/views/Cameras.vue`
- Modify: `frontend/src/views/Sensors.vue`
- Modify: `frontend/src/views/Settings.vue`
- Modify: `frontend/src/styles/main.scss`
- Create: `frontend/src/views/Watchboard.vue`

**Step 1: Implement health board and watchboard**

Show device health, offline risks, disk, uptime, and recent alarms.

**Step 2: Implement ROI preview and batch actions**

Expose trial run, copy ROI, and bulk camera/sensor actions.

**Step 3: Implement workflow UI**

Expose acknowledge, assign, template notes, and overdue tags.

**Step 4: Add diagnostics export and responsive layout**

Improve mobile/small-screen behavior across key pages.

**Step 5: Verify**

Run:
```powershell
cd frontend
npm run lint
npm run build
```

### Task 6: Final verification

**Files:**
- No new files expected

**Step 1: Run backend tests**

Run:
```powershell
pytest -q
```

**Step 2: Run readiness**

Run:
```powershell
python .\scripts\preflight_check.py
```

**Step 3: Run frontend verification**

Run:
```powershell
cd frontend
npm run lint
npm run build
```
