# Site Feedback Remediation Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Remove the highest-impact field blockers around camera editing, initial camera commissioning alarms, and misleading voice-test behavior.

**Architecture:** Keep the fix narrow and regression-driven. Add failing tests at the API/model/UI utility seams first, then patch backend update normalization, camera commissioning defaults, and frontend payload/message handling so the saved runtime state matches what field users see.

**Tech Stack:** FastAPI, Python dataclasses, SQLite persistence, Vue 3, Element Plus, pytest, node:test

---

### Task 1: Lock down camera update regressions

**Files:**
- Modify: `tests/test_camera_reliability_config.py`
- Modify: `tests/test_camera_service.py`
- Modify: `main.py`
- Modify: `backend/services/camera_service.py`

**Step 1: Write the failing tests**

Add tests that prove:
- updating a camera through `PUT /api/cameras/{id}` accepts string `camera_type` values without crashing
- blank edit passwords preserve the stored password
- changing camera connection fields rebuilds generated RTSP URLs

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_camera_reliability_config.py tests/test_camera_service.py -k "camera_update or update_camera" -v`

**Step 3: Write minimal implementation**

Normalize typed update fields in `main.py`, and centralize camera edit reconciliation in `CameraService`.

**Step 4: Run test to verify it passes**

Run the same pytest command and confirm green.

### Task 2: Stop new cameras from immediately poisoning readiness/offline health

**Files:**
- Modify: `tests/test_camera_risk_profiles.py`
- Modify: `tests/test_operations_service.py`
- Modify: `backend/models/camera.py`
- Modify: `backend/services/operations_service.py`
- Modify: `frontend/src/utils/cameraRiskProfiles.js`
- Modify: `frontend/src/utils/cameraRiskProfiles.test.js`
- Modify: `frontend/src/views/Cameras.vue`

**Step 1: Write the failing tests**

Add tests that prove:
- custom cameras can remain with no detect tasks selected
- newly created offline cameras are not immediately marked as offline risk during the commissioning grace window

**Step 2: Run tests to verify failure**

Run:
- `pytest tests/test_camera_risk_profiles.py tests/test_operations_service.py -v`
- `node --test frontend/src/utils/cameraRiskProfiles.test.js`

**Step 3: Write minimal implementation**

Preserve empty detect-task selections for custom cameras, add a commissioning grace rule to operations health, and stop the camera form from force-selecting every detect task by default.

**Step 4: Run tests to verify pass**

Run the same commands and confirm green.

### Task 3: Align voice test messaging with actual capability

**Files:**
- Modify: `tests/test_service_bootstrap.py` or add a focused API test file
- Modify: `main.py`
- Modify: `frontend/src/views/Settings.vue`

**Step 1: Write the failing test**

Add a test that asserts `/api/voice/test` returns metadata describing host-side TTS playback rather than implying camera-speaker delivery.

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_service_bootstrap.py tests/test_alarm_notifications.py -k "voice" -v`

**Step 3: Write minimal implementation**

Return explicit target/capability fields from the backend and show a clearer success toast in settings.

**Step 4: Run test to verify it passes**

Run the same pytest command and confirm green.

### Task 4: Final verification

**Files:**
- No new files required

**Step 1: Run focused verification**

Run:
- `pytest tests/test_camera_reliability_config.py tests/test_camera_service.py tests/test_camera_risk_profiles.py tests/test_operations_service.py tests/test_service_bootstrap.py tests/test_alarm_notifications.py -v`
- `node --test frontend/src/utils/cameraRiskProfiles.test.js`

**Step 2: Summarize residual risk**

Call out the items not yet fully implemented in this pass, especially gateway protocol onboarding, ROI switch save diagnostics, and water-leak algorithm precision.
