# Watchboard Status Poster Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Replace watchboard snapshot empty states with structured status posters so the platform stays readable when cameras are not actively producing realtime snapshots.

**Architecture:** Keep the existing snapshot API contract and build the fallback entirely on top of the current operations overview payload. Let `Watchboard.vue` choose between realtime image rendering and poster rendering, and keep `CameraDetail.vue` limited to clearer empty-state messaging.

**Tech Stack:** Python 3.12, FastAPI, Vue 3, Pinia, Element Plus, pytest, Vite

---

### Task 1: Lock the watchboard fallback behavior with failing tests

**Files:**
- Create: `tests/test_watchboard_status_poster.py`
- Modify: `tests/test_camera_snapshot_api.py`

**Step 1: Write the failing test**

Cover:
- existing camera with `available=false` stays a successful API response
- poster metadata is derivable from operations overview camera items
- no regression to `404` for snapshot-unavailable cameras

**Step 2: Run test to verify it fails**

Run:
```powershell
pytest tests/test_camera_snapshot_api.py tests/test_watchboard_status_poster.py -q
```

Expected: FAIL because poster-specific mapping helpers do not exist yet.

**Step 3: Write minimal implementation**

Add the smallest helper surface needed for poster rendering and keep the API regression tests green.

**Step 4: Run test to verify it passes**

Run:
```powershell
pytest tests/test_camera_snapshot_api.py tests/test_watchboard_status_poster.py -q
```

**Step 5: Commit**

```powershell
git add tests/test_camera_snapshot_api.py tests/test_watchboard_status_poster.py
git commit -m "test: cover watchboard status poster fallback"
```

### Task 2: Implement watchboard poster state and rendering

**Files:**
- Modify: `frontend/src/views/Watchboard.vue`

**Step 1: Write the failing test or targeted assertion path**

Define the expected rendering states:
- non-analyzing camera renders poster without requesting snapshot
- analyzing camera with image renders image
- analyzing camera with `available=false` renders poster with “snapshot unavailable” messaging

**Step 2: Run verification to confirm the gap**

Run:
```powershell
npm run lint
npm run build
```

Expected: build is green before change, but the UI still only shows a generic empty placeholder.

**Step 3: Write minimal implementation**

Implement:
- poster-model helper functions in `Watchboard.vue`
- poster rendering block inside each snapshot card
- risk badge and reason text
- status-specific color treatment while preserving current layout

**Step 4: Run frontend verification**

Run:
```powershell
cd frontend
npm run lint
npm run build
```

Expected: PASS.

**Step 5: Commit**

```powershell
git add frontend/src/views/Watchboard.vue
git commit -m "feat: add watchboard status poster fallback"
```

### Task 3: Align camera detail empty-state messaging

**Files:**
- Modify: `frontend/src/views/CameraDetail.vue`

**Step 1: Write the failing expectation**

Define two user-facing empty states:
- camera not analyzing
- analyzing but snapshot unavailable

**Step 2: Verify current behavior**

Run:
```powershell
cd frontend
npm run lint
```

Expected: current code compiles, but the empty-state message is generic and loses runtime context.

**Step 3: Write minimal implementation**

Implement:
- a computed empty-state message based on camera status and `snapshotUnavailable`
- reuse the existing `ElEmpty` block instead of adding new layout

**Step 4: Re-run verification**

Run:
```powershell
cd frontend
npm run lint
npm run build
```

Expected: PASS.

**Step 5: Commit**

```powershell
git add frontend/src/views/CameraDetail.vue
git commit -m "feat: clarify camera snapshot empty states"
```

### Task 4: Final verification

**Files:**
- No new files expected

**Step 1: Run focused backend tests**

Run:
```powershell
pytest tests/test_camera_snapshot_api.py tests/test_watchboard_status_poster.py -q
```

**Step 2: Run full backend regression**

Run:
```powershell
pytest -q
```

**Step 3: Run frontend verification**

Run:
```powershell
cd frontend
npm run lint
npm run build
```

**Step 4: Run a runtime spot check**

Run:
```powershell
python - <<'PY'
from backend.models.config import SystemConfig
from backend.services.database import DatabaseService
from backend.services.alarm_service import AlarmService
from backend.services.camera_service import CameraService

cfg = SystemConfig.load("config/system.json")
db = DatabaseService(cfg.db_path)
svc = CameraService(db, AlarmService(db), system_config=cfg)
for cam in db.get_all_cameras():
    payload = svc.get_snapshot_payload(cam.id)
    print(cam.name, payload["status"], payload["available"], payload["reason"])
PY
```

Expected: existing non-analyzing cameras report `available=False` with a structured reason instead of requiring a 404-based fallback.
