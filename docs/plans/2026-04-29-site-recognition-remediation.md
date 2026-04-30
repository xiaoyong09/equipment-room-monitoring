# Site Recognition Remediation Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Build a site-ready fixed-camera recognition MVP with scene template semantics, switch ROI recognition, and semantic ROI alarm payloads.

**Architecture:** Extend the existing camera JSON configuration path instead of introducing new normalized tables, add a dedicated `switch_detector` alongside the current indicator and meter ROI flow, and upgrade the API/UI/alarm layers so the same scene template drives preview, runtime analysis, and acceptance evidence.

**Tech Stack:** Python 3.12, FastAPI, SQLite, Vue 3, Element Plus, pytest, Vite

---

### Task 1: Extend camera scene and ROI domain models

**Files:**
- Modify: `backend/models/camera.py`
- Test: `tests/test_indicator_meter_config.py`
- Create: `tests/test_switch_config.py`

**Step 1: Write the failing tests**

Cover:

- `CameraConfig` round-trips `scene_name`, `cabinet_name`, `primary_task`, `scene_notes`
- `CameraIndicator` round-trips `on_meaning`, `off_meaning`, `blink_meaning`, `normal_state`
- `CameraMeter` round-trips `unit`, `center_x`, `center_y`, `angle_min`, `angle_max`, `normal_min`, `warning_max`
- `CameraSwitch` round-trips `switch_type`, `detect_mode`, `states`, `normal_state`

**Step 2: Run tests to verify they fail**

Run:
```powershell
pytest tests/test_indicator_meter_config.py tests/test_switch_config.py -q
```

Expected:
`FAIL` with missing fields or missing `CameraSwitch`.

**Step 3: Write minimal implementation**

- Add scene fields to `CameraConfig`
- Extend `CameraIndicator` and `CameraMeter`
- Add `CameraSwitch`
- Add `switches` to `Camera`
- Update `to_dict()` and `from_dict()`

**Step 4: Run tests to verify they pass**

Run:
```powershell
pytest tests/test_indicator_meter_config.py tests/test_switch_config.py -q
```

Expected:
`PASS`

**Step 5: Commit**

```powershell
git add backend/models/camera.py tests/test_indicator_meter_config.py tests/test_switch_config.py
git commit -m "feat: extend camera scene and switch models"
```

### Task 2: Persist expanded ROI config and migrate legacy databases

**Files:**
- Modify: `backend/services/database.py`
- Test: `tests/test_indicator_meter_db.py`
- Create: `tests/test_switch_db.py`

**Step 1: Write the failing tests**

Cover:

- saving/loading `switches`
- persisting new indicator and meter semantic fields
- automatic migration when legacy `cameras` table lacks `switches`

**Step 2: Run tests to verify they fail**

Run:
```powershell
pytest tests/test_indicator_meter_db.py tests/test_switch_db.py -q
```

Expected:
`FAIL` because `switches` are not persisted or old tables are not upgraded.

**Step 3: Write minimal implementation**

- Add `switches` JSON column to the `cameras` table definition
- Extend camera table migration helper to backfill `switches`
- Keep JSON-first persistence for indicators, meters, and switches

**Step 4: Run tests to verify they pass**

Run:
```powershell
pytest tests/test_indicator_meter_db.py tests/test_switch_db.py -q
```

Expected:
`PASS`

**Step 5: Commit**

```powershell
git add backend/services/database.py tests/test_indicator_meter_db.py tests/test_switch_db.py
git commit -m "feat: persist switch and scene roi config"
```

### Task 3: Propagate scene template and switch config through the API

**Files:**
- Modify: `main.py`
- Modify: `backend/services/camera_service.py`
- Modify: `frontend/src/utils/api.js`
- Test: `tests/test_indicator_meter_api.py`
- Test: `tests/test_camera_service.py`

**Step 1: Write the failing tests**

Cover:

- `GET /api/cameras/{id}` returns new scene, indicator, meter, and switch fields
- `POST /api/cameras/{id}/switches` saves switch ROI configuration
- runtime `start_analysis()` propagates `switches` and scene metadata into processor config
- ROI preview accepts `switches`

**Step 2: Run tests to verify they fail**

Run:
```powershell
pytest tests/test_indicator_meter_api.py tests/test_camera_service.py -q
```

Expected:
`FAIL` with missing endpoint, missing payload fields, or missing runtime config propagation.

**Step 3: Write minimal implementation**

- Add `update_camera_switches` endpoint
- Extend ROI preview request/response shape to include `switches`
- Propagate scene fields and `switches` in `CameraService.start_analysis()` and preview setup
- Add `cameraApi.updateSwitches()`

**Step 4: Run tests to verify they pass**

Run:
```powershell
pytest tests/test_indicator_meter_api.py tests/test_camera_service.py -q
```

Expected:
`PASS`

**Step 5: Commit**

```powershell
git add main.py backend/services/camera_service.py frontend/src/utils/api.js tests/test_indicator_meter_api.py tests/test_camera_service.py
git commit -m "feat: expose scene template and switch roi api"
```

### Task 4: Implement switch ROI detection and unify ROI result output

**Files:**
- Create: `backend/core/switch_detector.py`
- Modify: `backend/core/video_processor.py`
- Test: `tests/test_switch_detector.py`
- Test: `tests/test_indicator_meter_alarm.py`

**Step 1: Write the failing tests**

Cover:

- `detect_switch_state()` returns normalized `state` and `state_label` for angle-based switch configs
- `VideoProcessor.process_frame()` emits `roi_type = "switch"` results
- abnormal switch states participate in the existing confirmation and ROI update callback flow

**Step 2: Run tests to verify they fail**

Run:
```powershell
pytest tests/test_switch_detector.py tests/test_indicator_meter_alarm.py -q
```

Expected:
`FAIL` with missing detector or missing switch ROI result handling.

**Step 3: Write minimal implementation**

- Implement angle/endpoint-first switch recognition in `switch_detector.py`
- Extend `ProcessorConfig` with `switches`
- Add `_evaluate_switches()` or equivalent integration in `VideoProcessor`
- Normalize switch ROI results to match indicator/meter result structure

**Step 4: Run tests to verify they pass**

Run:
```powershell
pytest tests/test_switch_detector.py tests/test_indicator_meter_alarm.py -q
```

Expected:
`PASS`

**Step 5: Commit**

```powershell
git add backend/core/switch_detector.py backend/core/video_processor.py tests/test_switch_detector.py tests/test_indicator_meter_alarm.py
git commit -m "feat: add switch roi recognition"
```

### Task 5: Upgrade the camera detail UI into a scene template editor

**Files:**
- Modify: `frontend/src/views/CameraDetail.vue`
- Modify: `frontend/src/utils/api.js`

**Step 1: Implement scene template fields**

Add editable fields for:

- scene name
- cabinet name
- primary task
- scene notes

**Step 2: Add the third ROI tab and full payload builders**

- Add `switch` to the ROI type selector
- Split the current `buildRoiPayload()` logic so indicator, meter, and switch payloads each preserve their semantic fields
- Keep refresh, save, and preview flows aligned with the backend payload shape

**Step 3: Add per-ROI semantic forms**

- indicator semantics
- meter calibration
- switch state anchors and normal state

**Step 4: Verify frontend quality**

Run:
```powershell
cd frontend
npm run lint
npm run test:unit
npm run build
```

Expected:
all commands exit successfully

**Step 5: Commit**

```powershell
git add frontend/src/views/CameraDetail.vue frontend/src/utils/api.js
git commit -m "feat: add scene template roi editor"
```

### Task 6: Enrich ROI alarm payloads and acceptance wording

**Files:**
- Modify: `backend/services/camera_service.py`
- Modify: `backend/models/alarm.py`
- Modify: `docs/visual-recognition-acceptance-checklist.md`
- Modify: `docs/site-acceptance-report-format.md`
- Test: `tests/test_indicator_meter_alarm.py`
- Test: `tests/test_site_acceptance.py`

**Step 1: Write the failing tests**

Cover:

- `alarm.data["roi"]` includes `scene_name`, `cabinet_name`, `state`, `state_label`, `normal_state`, `display_value`, `unit`, `quality_status`
- switch alarms generate stable IDs and clear descriptions
- acceptance output uses task-specific metrics instead of a single total accuracy value

**Step 2: Run tests to verify they fail**

Run:
```powershell
pytest tests/test_indicator_meter_alarm.py tests/test_site_acceptance.py -q
```

Expected:
`FAIL` because alarm payloads and acceptance wording are still generic.

**Step 3: Write minimal implementation**

- Extend ROI alarm payload builder
- Update `create_ai_alarm()` description generation for semantic ROI states
- Revise acceptance docs to separate fire/smoke/water, indicator, meter, and switch metrics

**Step 4: Run tests to verify they pass**

Run:
```powershell
pytest tests/test_indicator_meter_alarm.py tests/test_site_acceptance.py -q
```

Expected:
`PASS`

**Step 5: Commit**

```powershell
git add backend/services/camera_service.py backend/models/alarm.py docs/visual-recognition-acceptance-checklist.md docs/site-acceptance-report-format.md tests/test_indicator_meter_alarm.py tests/test_site_acceptance.py
git commit -m "feat: add semantic roi alarm payloads"
```

### Task 7: Final verification

**Files:**
- No new files expected

**Step 1: Run focused backend regression**

Run:
```powershell
pytest tests/test_indicator_meter_config.py tests/test_switch_config.py tests/test_indicator_meter_db.py tests/test_switch_db.py tests/test_indicator_meter_api.py tests/test_camera_service.py tests/test_switch_detector.py tests/test_indicator_meter_alarm.py tests/test_site_acceptance.py -q
```

Expected:
`PASS`

**Step 2: Run full backend verification**

Run:
```powershell
pytest -q
```

Expected:
`PASS`

**Step 3: Run frontend verification**

Run:
```powershell
cd frontend
npm run lint
npm run test:unit
npm run build
```

Expected:
all commands exit successfully

**Step 4: Run readiness checks**

Run:
```powershell
python .\scripts\preflight_check.py
```

Expected:
preflight completes without blocking issues
