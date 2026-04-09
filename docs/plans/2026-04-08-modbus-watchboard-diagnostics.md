# Modbus Watchboard Diagnostics Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Deepen the Modbus-TCP client, add paginated gateway poll-event filtering, support global watchboard rule saving with grouped rotation, and add diagnostics history filtering by redaction and time range.

**Architecture:** Extend the existing gateway adapter and database/query layers instead of creating a separate subsystem. Reuse the current watchboard and settings pages, but move more behavior into structured system config and server-side query parameters. Keep all new behavior under TDD with focused backend tests first, then lightweight frontend integration.

**Tech Stack:** Python 3.12, FastAPI, SQLite, Vue 3, Pinia, Element Plus, pytest

---

### Task 1: Deepen Modbus-TCP decoding and validation

**Files:**
- Modify: `backend/core/gateway_adapter.py`
- Test: `tests/test_gateway_modbus_adapter.py`
- Test: `tests/test_gateway_modbus_validation.py`
- Test: `tests/test_gateway_modbus_polling_details.py`

**Step 1: Write the failing tests**

Cover:
- decoding `uint16`, `int16`, `uint32`, `int32`, `float32`
- combining multiple registers into one logical value
- word-order handling
- response validation failures for invalid byte count, incomplete payload, exception code, transaction mismatch

**Step 2: Run test to verify it fails**

Run:
```powershell
pytest tests/test_gateway_modbus_adapter.py tests/test_gateway_modbus_validation.py tests/test_gateway_modbus_polling_details.py -q
```

Expected: FAIL because the adapter only supports a simple 16-bit path and limited validation.

**Step 3: Write minimal implementation**

Implement:
- normalized register definition parsing
- batch planning based on start address + quantity
- multi-type decoding helpers
- structured response validation
- health summary fields returned from `poll()`

**Step 4: Run test to verify it passes**

Run:
```powershell
pytest tests/test_gateway_modbus_adapter.py tests/test_gateway_modbus_validation.py tests/test_gateway_modbus_polling_details.py -q
```

### Task 2: Gateway poll-event pagination and filtering

**Files:**
- Modify: `backend/services/database.py`
- Modify: `backend/services/gateway_service.py`
- Modify: `main.py`
- Test: `tests/test_gateway_poll_history.py`
- Test: `tests/test_gateway_detail_api.py`

**Step 1: Write the failing tests**

Cover:
- querying poll events by `page` / `page_size`
- filtering by `event_type`
- filtering by `status`
- filtering by `time_from` / `time_to`
- response shape includes `items`, `total`, `page`, `page_size`

**Step 2: Run test to verify it fails**

Run:
```powershell
pytest tests/test_gateway_poll_history.py tests/test_gateway_detail_api.py -q
```

Expected: FAIL because the current API only supports a flat `limit`.

**Step 3: Write minimal implementation**

Implement:
- SQL query builder for paginated poll-event retrieval
- total-count query
- FastAPI params and validation
- service wrapper returning structured response

**Step 4: Run test to verify it passes**

Run:
```powershell
pytest tests/test_gateway_poll_history.py tests/test_gateway_detail_api.py -q
```

### Task 3: Add watchboard global grouping and save-current-rule support

**Files:**
- Modify: `backend/models/config.py`
- Modify: `main.py`
- Modify: `tests/test_watchboard_config.py`
- Modify: `frontend/src/utils/api.js`
- Modify: `frontend/src/views/Watchboard.vue`
- Modify: `frontend/src/views/Settings.vue`

**Step 1: Write the failing backend test**

Cover:
- new config fields survive `/api/config` read/write
- saved watchboard rule values are returned correctly

**Step 2: Run backend test to verify it fails**

Run:
```powershell
pytest tests/test_watchboard_config.py -q
```

Expected: FAIL because the new fields do not exist yet.

**Step 3: Implement minimal backend config support**

Add:
- `watchboard_group_mode`
- `watchboard_filter_mode`
- `watchboard_saved_room`

**Step 4: Run backend test to verify it passes**

Run:
```powershell
pytest tests/test_watchboard_config.py -q
```

**Step 5: Implement frontend watchboard behavior**

Add:
- group-mode selector
- filter-mode selector
- save-current-rule button that persists globally through `/api/config`
- grouped rotation logic with room/status grouping and within-group pagination

**Step 6: Verify frontend**

Run:
```powershell
cd frontend
npm run lint
npm run build
```

### Task 4: Add diagnostics history filtering

**Files:**
- Modify: `backend/core/diagnostics.py`
- Modify: `main.py`
- Test: `tests/test_diagnostics_history.py`
- Modify: `frontend/src/utils/api.js`
- Modify: `frontend/src/views/Settings.vue`

**Step 1: Write the failing test**

Cover:
- filtering diagnostics history by `redaction`
- filtering by `date_from` / `date_to`
- pagination fields in the response

**Step 2: Run test to verify it fails**

Run:
```powershell
pytest tests/test_diagnostics_history.py -q
```

Expected: FAIL because history currently returns an unfiltered list.

**Step 3: Write minimal implementation**

Implement:
- server-side history filtering and pagination
- API params in FastAPI
- settings-page filter controls and refresh flow

**Step 4: Run test to verify it passes**

Run:
```powershell
pytest tests/test_diagnostics_history.py -q
```

### Task 5: Final verification

**Files:**
- No new files expected

**Step 1: Run focused backend regression**

Run:
```powershell
pytest tests/test_gateway_modbus_adapter.py tests/test_gateway_modbus_validation.py tests/test_gateway_modbus_polling_details.py tests/test_gateway_poll_history.py tests/test_gateway_detail_api.py tests/test_watchboard_config.py tests/test_diagnostics_history.py -q
```

**Step 2: Run broader regression**

Run:
```powershell
pytest -q
```

**Step 3: Run readiness**

Run:
```powershell
python .\scripts\preflight_check.py
```

**Step 4: Run frontend verification**

Run:
```powershell
cd frontend
npm run lint
npm run build
```
