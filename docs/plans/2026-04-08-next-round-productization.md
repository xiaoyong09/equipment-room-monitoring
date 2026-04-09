# Next Round Productization Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add gateway protocol abstraction, diagnostics history/redaction, and multi-camera watchboard paging.

**Architecture:** Introduce a pluggable gateway adapter module with a first-party `http-json` adapter, extend diagnostics export into a managed archive history with redaction levels, and evolve the watchboard into a paged multi-camera snapshot carousel using existing APIs.

**Tech Stack:** Python 3.12, FastAPI, SQLite, Vue 3, Pinia, Element Plus, pytest

---

### Task 1: Gateway protocol abstraction

**Files:**
- Create: `backend/core/gateway_adapter.py`
- Modify: `backend/models/sensor.py`
- Modify: `backend/services/database.py`
- Modify: `backend/services/gateway_service.py`
- Modify: `main.py`
- Test: `tests/test_gateway_protocol_api.py`

**Step 1: Write the failing test**

Cover:
- creating a gateway with protocol metadata
- ingesting `http-json` heartbeat + sensor reports
- updating sensor values and gateway last_seen through one gateway payload

**Step 2: Run test to verify it fails**

Run:
```powershell
pytest tests/test_gateway_protocol_api.py -q
```

**Step 3: Write minimal implementation**

Add the adapter registry, the `http-json` adapter, and the unified ingest endpoint.

**Step 4: Run test to verify it passes**

Run:
```powershell
pytest tests/test_gateway_protocol_api.py -q
```

### Task 2: Diagnostics history and redaction

**Files:**
- Modify: `backend/core/diagnostics.py`
- Modify: `main.py`
- Test: `tests/test_diagnostics_history.py`

**Step 1: Write the failing test**

Cover:
- redaction modes
- history manifest creation
- list endpoint and file download by name

**Step 2: Run test to verify it fails**

Run:
```powershell
pytest tests/test_diagnostics_history.py -q
```

**Step 3: Write minimal implementation**

Implement redaction helpers, archive history indexing, and history/list/download endpoints.

**Step 4: Run test to verify it passes**

Run:
```powershell
pytest tests/test_diagnostics_history.py -q
```

### Task 3: Watchboard multi-view paging

**Files:**
- Modify: `frontend/src/views/Watchboard.vue`
- Modify: `frontend/src/views/Settings.vue`
- Modify: `frontend/src/utils/api.js`

**Step 1: Implement snapshot page groups**

Show 4 cameras per page, rotate pages, and prioritize risky/analyzing cameras.

**Step 2: Implement diagnostics history UI**

Expose recent diagnostics bundles and direct download links.

**Step 3: Verify**

Run:
```powershell
cd frontend
npm run lint
npm run build
```

### Task 4: Final verification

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
