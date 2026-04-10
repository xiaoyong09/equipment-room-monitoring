# Alarm Workorder And Wechat Bridge Design

**Goal**

Add a field-ready alarm escalation flow that captures one on-site snapshot for camera alarms, creates a persistent work order for every alarm, and sends targeted HTTP callbacks to configured responsible contacts while reserving the data model needed for a later WeChat Official Account integration.

**Recommended Approach**

Use the existing alarm event pipeline as the system of record and enrich alarm creation in one place instead of scattering logic across camera code, sensor code, and the frontend.

- Alarm creation remains centralized in `AlarmService`.
- A new alarm delivery/orchestration layer reacts to created alarms and performs three best-effort side effects in order:
  1. capture and persist a snapshot when the alarm source is a camera
  2. create or update the related work order
  3. dispatch targeted HTTP callbacks and record delivery history
- Existing WebSocket broadcast and legacy global webhook behavior stay intact so current runtime behavior does not regress.

**Why This Design**

- It keeps the alarm lifecycle authoritative in one place.
- It avoids turning `alarm.data.workflow` into a pseudo work-order database.
- It allows the field team to configure people and dispatch rules without code changes.
- It gives us a clean seam for a later real WeChat sender without rewriting the alarm pipeline.

**Out Of Scope For This Round**

- Real WeChat Official Account API calls
- A separate full-screen work-order management module
- User directory, RBAC, or multi-user approval workflow
- Video clip retention beyond the single still-image capture

## Architecture

### 1. Alarm Enrichment Flow

For newly created alarms:

1. `AlarmService` persists the alarm and fires the `created` event.
2. The alarm side-effect coordinator receives the event.
3. If the alarm source is a camera, it asks `CameraService` for the latest snapshot.
4. The snapshot is saved to `data/alarm_snapshots/<date>/...jpg`.
5. The alarm record is updated with:
   - `image_url` set to `/api/alarms/{alarm_id}/image`
   - `data.snapshot_path` set to the saved file path
   - `data.snapshot_status` set to `captured` or a failure reason
6. A work order is created if one does not already exist for the alarm.
7. Responsible contacts are resolved from dispatch rules.
8. One HTTP callback is sent per resolved contact with a structured payload.
9. Each delivery attempt is written to notification history.
10. The enriched alarm is broadcast to WebSocket clients.

For non-camera alarms:

- No snapshot is required.
- Work-order creation and targeted notifications still run.

### 2. Best-Effort Side Effects

Alarm creation must never fail just because snapshot capture or notification delivery fails.

- Snapshot failure still creates the alarm and work order.
- Notification failure still creates the alarm and work order.
- All failures are persisted as structured status so the UI can explain what happened.

### 3. Backward Compatibility

- Existing `push_webhook` remains supported as a legacy global webhook.
- Existing list APIs continue to work.
- Existing alarm workflow fields remain in place so current pages and tests do not break during the transition.

## Data Model

### Alarm Record

The current `alarms` table already contains `image_url` and `video_url`. This round will make `image_url` real.

The alarm `data` payload will gain:

- `snapshot_path`
- `snapshot_status`
- `snapshot_error`
- `dispatch_rule_id`
- `dispatch_contact_ids`

### Work Orders

Add a new `work_orders` table.

Suggested fields:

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

Behavior:

- Every alarm gets one work order at creation time.
- Work order priority and due time come from the matched dispatch rule when present.
- If no rule matches, the work order is still created with sensible defaults and no assignee.

### Notification Events

Add a new `notification_events` table.

Suggested fields:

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

This becomes the audit trail for “who was notified” and “whether it worked”.

## Runtime Configuration

Extend `SystemConfig` with the following fields:

- `alarm_snapshot_dir`
- `alarm_contacts`
- `alarm_dispatch_rules`
- `wechat_enabled`
- `wechat_app_id`
- `wechat_app_secret`
- `wechat_template_id`
- `wechat_miniprogram_appid`

### Alarm Contacts

Each contact entry should support:

- `id`
- `name`
- `role`
- `webhook_url`
- `wechat_openid`
- `enabled`

This round uses `webhook_url` in production code and preserves `wechat_openid` for future WeChat delivery.

### Alarm Dispatch Rules

Each rule should support:

- `id`
- `name`
- `alarm_type`
- `room`
- `source_type`
- `contact_ids`
- `priority`
- `due_minutes`
- `enabled`

Matching rules:

- empty fields mean “match all”
- more specific rules win over less specific rules
- specificity score is the count of non-empty match dimensions among `alarm_type`, `room`, and `source_type`
- if multiple best-scoring rules match, union the contact IDs and use the first rule as the metadata source for priority and due time

## API Design

### New Endpoints

- `GET /api/alarms/{alarm_id}/detail`
  - returns `alarm`, `work_order`, and `notifications`
- `GET /api/alarms/{alarm_id}/image`
  - serves the stored snapshot file if present

### Existing Endpoint Changes

- `GET /api/alarms`
  - continue returning the current list payload
  - list rows should include usable `image_url` when a snapshot exists
- `PUT /api/config`
  - persist and return the new contact/rule/WeChat configuration fields

## Frontend Design

### Alarm List

Keep the existing alarm table and add a `详情` action.

### Alarm Detail Drawer

Show:

- alarm summary
- snapshot image or a clear empty-state explanation
- generated work order
- dispatch target list
- delivery history

This gives operators a single place to confirm evidence, owner, and delivery outcome without introducing a separate work-order module yet.

### Settings Page

Add sections for:

- contacts
- dispatch rules
- future WeChat configuration

The WeChat section should clearly state that credentials are reserved for later activation and are not used by this round’s HTTP callback sender.

## Failure Handling

### Snapshot Failure

Possible reasons:

- alarm source is not a camera
- camera is not analyzing
- snapshot unavailable
- file write failure

Expected result:

- alarm exists
- work order exists
- snapshot UI shows a reason

### Notification Failure

Possible reasons:

- no matching contact
- contact disabled
- missing webhook URL
- HTTP timeout or error

Expected result:

- alarm exists
- work order exists
- a notification event row records the failure

## Testing Strategy

### Backend

Add or extend tests to prove:

- camera alarms persist a saved snapshot and expose `/api/alarms/{id}/image`
- alarm creation creates one work order
- dispatch rules resolve the right contacts
- one notification event is stored per targeted callback
- failures in snapshot or callback delivery do not prevent alarm persistence

### Frontend

Add UI tests for:

- loading alarm detail payload
- rendering image when present
- rendering empty-state text when absent
- showing work order and notification history

### Verification

- targeted `pytest` for the new backend behaviors
- `npm run build` for the frontend
- keep existing alarm notification tests green to avoid regressions

## Migration Notes

- Existing alarms without snapshots remain valid and simply render without images.
- Existing workflow metadata remains readable during the transition.
- Future real WeChat delivery should plug into the same contact resolution and notification history model instead of inventing a separate path.
