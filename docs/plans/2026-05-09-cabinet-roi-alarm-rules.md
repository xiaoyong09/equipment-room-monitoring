# Cabinet ROI Alarm Rules Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add first-phase single-element alarm rules for cabinet ROI elements so field operators can define alarms for indicator lights, analog meters, and switch states.

**Architecture:** Keep recognition and alarm judgement separate. Existing ROI detectors continue producing `value` and `state`; a new rule evaluator applies per-ROI `alarm_rules` and enriches ROI runtime results before the existing alarm pipeline consumes abnormal ROI results. Existing `threshold_min/max` and `normal_state` behavior remains the compatibility fallback when no rules are configured.

**Tech Stack:** Python dataclasses/FastAPI backend, Vue 3 + Element Plus frontend, Node test runner for frontend utilities, pytest for backend tests.

---

### Task 1: Backend Rule Evaluator

**Files:**
- Create: `backend/core/roi_alarm_rules.py`
- Test: `tests/test_roi_alarm_rules.py`

**Step 1: Write failing tests**

Cover:
- `state_is` marks indicator on as critical.
- `state_not` marks switch not in auto as warning.
- `value_gt`, `value_lt`, and `value_outside_range` evaluate meter values.
- `unavailable` evaluates `state == unavailable`.
- Disabled or malformed rules are ignored.

**Step 2: Run red**

Run: `python -m pytest tests\test_roi_alarm_rules.py -q`

Expected: import failure because `backend.core.roi_alarm_rules` does not exist.

**Step 3: Implement evaluator**

Create a small stateless function:

```python
evaluate_roi_alarm_rules(roi_result: dict, rules: list[dict]) -> dict
```

It returns a copy of `roi_result` enriched with `matched_rule`, `rule_id`, `rule_name`, `rule_message`, `rule_condition`, `is_abnormal`, and `severity` when a rule matches. It does not handle duration yet; duration is handled in the video processor state.

**Step 4: Run green**

Run: `python -m pytest tests\test_roi_alarm_rules.py -q`

Expected: all tests pass.

### Task 2: Persist Alarm Rules on ROI Models and APIs

**Files:**
- Modify: `backend/models/camera.py`
- Modify: `backend/services/camera_runtime.py`
- Modify: `main.py`
- Test: `tests/test_indicator_meter_api.py`

**Step 1: Write failing tests**

Add API tests proving:
- indicator `alarm_rules` persist through POST `/indicators` and GET `/cameras/{id}`.
- meter `alarm_rules` persist through POST `/meters`.
- switch `alarm_rules` persist through POST `/switches`.
- runtime sync includes each element's `alarm_rules`.

**Step 2: Run red**

Run: `python -m pytest tests\test_indicator_meter_api.py -k alarm_rules -q`

Expected: failures because `alarm_rules` are absent in response/runtime config.

**Step 3: Implement persistence**

Add `alarm_rules: List[Dict[str, Any]] = field(default_factory=list)` to `CameraIndicator`, `CameraMeter`, and `CameraSwitch`. Include it in `Camera.to_dict()`, `Camera.from_dict()`, API constructors, and `CameraRuntimeConfigBuilder`.

**Step 4: Run green**

Run: `python -m pytest tests\test_indicator_meter_api.py -k alarm_rules -q`

Expected: tests pass.

### Task 3: Apply Rules in Video Processor

**Files:**
- Modify: `backend/core/video_processor.py`
- Test: `tests/test_indicator_meter_alarm.py`

**Step 1: Write failing tests**

Cover:
- fault indicator with `state_is on` emits an abnormal ROI result with rule metadata.
- analog meter with `value_gt` emits rule severity/message instead of fallback threshold behavior.
- switch with `state_is stop` emits critical abnormal result.
- no `alarm_rules` preserves existing `threshold_min/max` and `normal_state` behavior.

**Step 2: Run red**

Run: `python -m pytest tests\test_indicator_meter_alarm.py -k alarm_rule -q`

Expected: failures because runtime rule metadata is not produced.

**Step 3: Implement rule application**

Import `evaluate_roi_alarm_rules`. After each indicator, meter, and switch ROI result is built, apply configured `alarm_rules` before appending runtime metadata. Keep legacy fallback when `alarm_rules` is empty.

**Step 4: Run green**

Run: `python -m pytest tests\test_indicator_meter_alarm.py -k alarm_rule -q`

Expected: tests pass.

### Task 4: Frontend Rule Payload Helpers

**Files:**
- Modify: `frontend/src/utils/roiRealtime.js`
- Test: `frontend/src/utils/roiRealtime.test.js`

**Step 1: Write failing tests**

Cover:
- indicator payload preserves `alarm_rules`.
- meter payload preserves `alarm_rules`.
- switch payload preserves `alarm_rules`.
- default draft contains one disabled template rule for each kind.

**Step 2: Run red**

Run: `npm run test:unit -- src/utils/roiRealtime.test.js`

Expected: tests fail because payload helper drops `alarm_rules`.

**Step 3: Implement helper support**

Add `normalizeAlarmRules`, default rule templates, and include `alarm_rules` in `buildCameraDetailRoiPayload`.

**Step 4: Run green**

Run: `npm run test:unit -- src/utils/roiRealtime.test.js`

Expected: tests pass.

### Task 5: Camera Detail Rule Editor

**Files:**
- Modify: `frontend/src/views/CameraDetail.vue`

**Step 1: Add UI**

In ROI Settings, add an `Alarm Rules` section shared by indicator, meter, and switch. Use a compact repeated row/card:
- Enabled
- Name
- Condition
- State or numeric threshold fields based on condition
- Severity
- Confirmation frames
- Duration seconds
- Message
- Delete

Add an `Add Rule` button using defaults for the selected ROI type.

**Step 2: Runtime display**

In ROI Runtime, show `rule_name` and `rule_message` when present.

**Step 3: Manual verification**

Run: `npm run lint`

Expected: no lint errors.

### Task 6: Regression Verification

**Files:**
- No production edits.

**Step 1: Backend targeted**

Run:

```powershell
python -m pytest tests\test_roi_alarm_rules.py tests\test_indicator_meter_alarm.py tests\test_indicator_meter_api.py -q
```

Expected: pass.

**Step 2: Frontend targeted**

Run:

```powershell
npm run test:unit -- src/utils/roiRealtime.test.js
```

from `frontend`.

Expected: pass.

**Step 3: Frontend lint**

Run:

```powershell
npm run lint
```

from `frontend`.

Expected: pass.
