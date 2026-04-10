# Alarm Workorder And Wechat Bridge Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add alarm snapshot retention, automatic work-order creation, and targeted responsible-person HTTP callbacks with future WeChat configuration reserved in the runtime model.

**Architecture:** Keep alarm creation authoritative in the existing backend, then enrich created alarms through a new side-effect coordinator that captures snapshots, persists work orders, resolves dispatch rules, and records delivery history. Expose one new alarm-detail API for the frontend so the current alarm list can gain a detail drawer without a larger routing change.

**Tech Stack:** Python 3.12, FastAPI, SQLite, requests, Vue 3, Pinia, Element Plus, pytest, Vite

---

### Task 1: Lock Down Failing Backend Tests

**Files:**
- Modify: `tests/test_alarm_notifications.py`
- Create: `tests/test_alarm_snapshot_delivery.py`
- Create: `tests/test_alarm_detail_api.py`

**Step 1: Write the failing snapshot test**

Add a test that creates a camera alarm, runs the created-alarm side effects, and expects:

- the alarm has `image_url == "/api/alarms/<id>/image"`
- the alarm `data.snapshot_status == "captured"`
- the snapshot file exists on disk

**Step 2: Run the snapshot test to verify RED**

Run:

```powershell
pytest tests/test_alarm_snapshot_delivery.py::test_camera_alarm_creation_persists_snapshot -q
```

Expected:

- FAIL because no snapshot persistence exists yet

**Step 3: Write the failing work-order and notification tests**

Add tests that expect:

- every created alarm gets a work order
- dispatch rules target the configured responsible contacts
- one notification event row is created per callback attempt
- callback failure does not prevent alarm creation

**Step 4: Run the notification tests to verify RED**

Run:

```powershell
pytest tests/test_alarm_snapshot_delivery.py tests/test_alarm_notifications.py -q
```

Expected:

- FAIL because work orders, rule matching, and delivery history do not exist yet

**Step 5: Write the failing alarm detail API test**

Add a test for `GET /api/alarms/{alarm_id}/detail` that expects:

- alarm payload
- related work order
- related notification history

**Step 6: Run the detail API test to verify RED**

Run:

```powershell
pytest tests/test_alarm_detail_api.py::test_alarm_detail_returns_alarm_workorder_and_notifications -q
```

Expected:

- FAIL because the endpoint does not exist yet

### Task 2: Add Persistent Models And Database Support

**Files:**
- Create: `backend/models/work_order.py`
- Create: `backend/models/notification.py`
- Modify: `backend/models/config.py`
- Modify: `backend/services/database.py`

**Step 1: Write the minimal work-order model**

Create a dataclass with:

- `id`
- `alarm_id`
- `status`
- `priority`
- `title`
- `description`
- `assignee_id`
- `assignee_name`
- `assigned_by`
- `due_at`
- `started_at`
- `resolved_at`
- `resolution_note`
- `snapshot_path`
- `created_at`
- `updated_at`

**Step 2: Write the minimal notification-event model**

Create a dataclass with:

- `id`
- `alarm_id`
- `work_order_id`
- `channel`
- `recipient_id`
- `recipient_name`
- `status`
- `request_payload`
- `response_excerpt`
- `error_message`
- `sent_at`

**Step 3: Extend runtime config**

Add:

- `alarm_snapshot_dir`
- `alarm_contacts`
- `alarm_dispatch_rules`
- `wechat_enabled`
- `wechat_app_id`
- `wechat_app_secret`
- `wechat_template_id`
- `wechat_miniprogram_appid`

Ensure `to_dict` and `from_dict` round-trip these fields.

**Step 4: Add SQLite tables and persistence helpers**

In `backend/services/database.py`, add:

- table creation for `work_orders`
- table creation for `notification_events`
- row converters
- save/get/list helpers for work orders
- save/list helpers for notification events

**Step 5: Run the model/database tests**

Run:

```powershell
pytest tests/test_alarm_snapshot_delivery.py -q
```

Expected:

- tests still fail, but now because orchestration behavior is missing rather than persistence primitives

### Task 3: Build Alarm Snapshot, Work-Order, And Dispatch Services

**Files:**
- Create: `backend/services/alarm_snapshot_service.py`
- Create: `backend/services/work_order_service.py`
- Create: `backend/services/alarm_delivery_service.py`
- Modify: `backend/services/push_service.py`
- Modify: `backend/services/alarm_service.py`
- Modify: `backend/services/camera_service.py`

**Step 1: Implement snapshot persistence**

Create `AlarmSnapshotService` that:

- takes a base directory from config
- asks `CameraService` for a base64 snapshot
- writes one `.jpg` file per alarm
- returns snapshot metadata

**Step 2: Implement work-order creation**

Create `WorkOrderService` that:

- creates one work order per alarm
- derives priority and due time from the matched dispatch rule
- reuses the alarm title and description

**Step 3: Extend `PushService` with generic webhook delivery**

Add a method that accepts:

- explicit webhook URL
- JSON payload

and returns:

- success/failure
- response excerpt or error message

Keep the existing legacy `send_alarm_event` path working.

**Step 4: Implement dispatch-rule resolution**

Create logic in `AlarmDeliveryService` that:

- loads enabled contacts and rules from config
- matches rules by `alarm_type`, `room`, and `source_type`
- prefers the highest specificity score
- unions contacts across equally specific winning rules

**Step 5: Implement created-alarm orchestration**

In `AlarmDeliveryService`, add a method that:

- persists a snapshot when possible
- updates the alarm record with `image_url` and snapshot metadata
- creates the work order
- sends one webhook per resolved contact
- stores one notification event per attempt

**Step 6: Keep alarm lifecycle updates in sync**

Ensure resolved/closed alarms update their work-order status so the detail view stays coherent.

**Step 7: Run the orchestration tests**

Run:

```powershell
pytest tests/test_alarm_snapshot_delivery.py tests/test_alarm_notifications.py -q
```

Expected:

- PASS for the new backend behavior

### Task 4: Wire The New Services Into FastAPI

**Files:**
- Modify: `main.py`
- Modify: `backend/services/__init__.py`

**Step 1: Initialize the new services during app startup**

Instantiate:

- `AlarmSnapshotService`
- `WorkOrderService`
- `AlarmDeliveryService`

using the active config and existing service instances.

**Step 2: Update alarm event handling**

In `register_alarm_event_handlers`, make created alarms flow through the new coordinator before broadcast and targeted delivery.

Preserve:

- WebSocket events
- voice playback on create
- legacy global `push_webhook` behavior

**Step 3: Add new APIs**

Implement:

- `GET /api/alarms/{alarm_id}/detail`
- `GET /api/alarms/{alarm_id}/image`

**Step 4: Run API tests**

Run:

```powershell
pytest tests/test_alarm_detail_api.py tests/test_alarm_snapshot_delivery.py -q
```

Expected:

- PASS

### Task 5: Add Frontend Detail UI And Settings Controls

**Files:**
- Modify: `frontend/src/utils/api.js`
- Modify: `frontend/src/stores/alarm.js`
- Modify: `frontend/src/views/Alarms.vue`
- Modify: `frontend/src/views/Settings.vue`

**Step 1: Add alarm detail API methods**

Extend `alarmApi` with:

- `getDetail(id)`
- `getImageUrl(id)` only if the UI needs a helper beyond `image_url`

**Step 2: Add detail-loading state to the alarm store or local view state**

Support loading one alarm detail payload without disturbing the existing list state.

**Step 3: Add the alarm detail drawer**

In `Alarms.vue`, add:

- a `详情` button
- drawer/dialog state
- snapshot preview
- work-order summary
- notification history rendering
- clear empty states for missing snapshot or no recipients

**Step 4: Extend settings for contacts and dispatch rules**

In `Settings.vue`, add editable sections for:

- `alarm_contacts`
- `alarm_dispatch_rules`
- future WeChat fields with “reserved” explanatory text

Keep the form compatible with the existing `/api/config` save flow.

**Step 5: Run frontend verification**

Run:

```powershell
cd frontend
npm run build
```

Expected:

- successful production build

### Task 6: Final Verification

**Files:**
- No new code expected

**Step 1: Run the targeted backend suite**

Run:

```powershell
pytest tests/test_alarm_snapshot_delivery.py tests/test_alarm_detail_api.py tests/test_alarm_notifications.py tests/test_alarm_workflow_enhancements.py -q
```

**Step 2: Re-run frontend build**

Run:

```powershell
cd frontend
npm run build
```

**Step 3: Summarize remaining gaps honestly**

Call out anything still reserved for the future WeChat cutover, especially:

- real access-token exchange
- real template-message sending
- real operator identity to WeChat account binding
