# Cabinet ROI Templates And Alarm Presets Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Improve field configuration for control cabinets by adding practical indicator, meter, and alarm-rule presets while preserving existing ROI recognition behavior.

**Architecture:** Keep recognition unchanged: ROI detectors still output state/value, and alarm rules decide whether that output is abnormal. Add reusable frontend helpers in `frontend/src/utils/roiRealtime.js` and expose them in `frontend/src/views/CameraDetail.vue` so field users can apply common cabinet semantics without writing JSON or hand-building rules.

**Tech Stack:** Vue 3, Element Plus, Node test runner, existing ROI helpers and alarm rule validation.

---

### Task 1: Indicator Semantic Presets

**Files:**
- Modify: `frontend/src/utils/roiRealtime.js`
- Test: `frontend/src/utils/roiRealtime.test.js`
- Modify: `frontend/src/views/CameraDetail.vue`

**Steps:**
1. Write failing tests for `getCabinetIndicatorPreset("fault")` and `getCabinetIndicatorPreset("power")`.
2. Verify tests fail because the helper is missing.
3. Implement indicator presets that return editable fields: `name`, `on_meaning`, `off_meaning`, `blink_meaning`, `normal_state`, and `alarm_rules`.
4. Add buttons in the indicator ROI editor: Running, Fault, Power, Alarm.
5. Re-run focused frontend tests.

### Task 2: Meter Measurement Presets

**Files:**
- Modify: `frontend/src/utils/roiRealtime.js`
- Test: `frontend/src/utils/roiRealtime.test.js`
- Modify: `frontend/src/views/CameraDetail.vue`

**Steps:**
1. Write failing tests for current, voltage, pressure, and temperature meter presets.
2. Verify tests fail because the helper is missing.
3. Implement `getCabinetMeterPreset()` returning unit, normal range, alarm thresholds, display precision, and a default enabled/disabled alarm rule.
4. Add meter preset buttons in the meter ROI editor.
5. Preserve the selected `meter_type` when a preset is applied.

### Task 3: Recommended Alarm Rule Presets

**Files:**
- Modify: `frontend/src/utils/roiRealtime.js`
- Test: `frontend/src/utils/roiRealtime.test.js`
- Modify: `frontend/src/views/CameraDetail.vue`

**Steps:**
1. Write failing tests for `buildRecommendedCabinetAlarmRule()` on indicator, meter, and switch ROI drafts.
2. Verify tests fail because the helper is missing.
3. Implement recommended rules:
   - Indicator: `state_not normal_state`, or fault/alarm light `state_is on`.
   - Meter: `value_outside_range` when min/max exist, otherwise `value_gt threshold_max` or `value_lt threshold_min`.
   - Switch: `state_not normal_state`, with `stop` as fallback.
4. Add buttons in Alarm Rules: Recommended Rule and Unreadable Rule.
5. Re-run focused tests and `npm.cmd run build`.

### Task 4: Verification

**Files:**
- Test: `frontend/src/utils/roiRealtime.test.js`

**Steps:**
1. Run `npm.cmd run test:unit -- src/utils/roiRealtime.test.js`.
2. Run `npm.cmd run build`.
3. Report any residual limitations: complex digital meters, severe glare, camera movement, and non-fixed viewpoints remain later-stage work.
