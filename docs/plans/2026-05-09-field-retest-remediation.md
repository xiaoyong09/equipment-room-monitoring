# 2026-05-09 Field Retest Remediation Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Close the issues reported in the 2026-05-09 field retest and prepare a verified offline package for the next site round.

**Architecture:** Keep fixes local to the current camera detail, ROI runtime, stream startup, and offline installer flows. Prefer tolerant field input parsing, explicit runtime diagnostics, bounded polling, and idempotent installation behavior instead of broad UI or deployment rewrites.

**Tech Stack:** FastAPI/Python backend, OpenCV ROI processing, Vue 3/Element Plus frontend, Node test runner, PowerShell offline installer scripts, pytest delivery tests.

---

## Field Findings Summary

Source document: `D:\微信聊天存储\xwechat_files\wxid_m9rz5mnpbuu922_710e\temp\RWTemp\2026-05\4a747ac7c58b30c5cd689c52742d5ddc\5-9设备机房监控系统现场复测问题记录.docx`

Local extracted copy: `H:\设备机房监控系统\.pytest_tmp\field-feedback-2026-05-09\field-feedback-2026-05-09.docx`

1. New camera `192.168.2.64` shows offline immediately after creation, first "start analysis" may fail, later retry/restart works.
2. Water leak ROI retest passed. No code change required except keeping existing regression coverage.
3. Switch ROI save still rejects field shorthand and shows "Switch ROI Switch 1 has invalid state anchor JSON."
4. Gateway heartbeat refresh works, but current ZLAN gateway is heartbeat-only and cannot acquire/upload temperature and humidity data.
5. Meter ROI is drawn, but ROI Runtime has no meter runtime parameter display.
6. Long-running field session freezes/crashes while adjusting indicator threshold. Logs show frequent `/snapshot` polling and browser extension errors.
7. Re-running `01-install-offline-runtime.cmd` after a runtime crash fails at preflight because the restored runtime config requests fire/smoke detection but no dedicated fire/smoke model is configured.

---

## Task 1: Switch ROI Field Shorthand Acceptance

**Root Cause Evidence:**
- `frontend/src/views/CameraDetail.vue:1309-1320` still performs JSON-only validation before calling the tolerant payload builder.
- `frontend/src/utils/roiRealtime.js:414-430` parses shorthand only after JSON parse fails, but the delimiter set does not split `/` or `／`, so `[自动/手动]` can collapse into one unknown token.
- Existing test at `frontend/src/utils/roiRealtime.test.js:261-283` covers `[自动]` but not `[自动/手动]`.

**Files:**
- Modify: `H:\设备机房监控系统\frontend\src\utils\roiRealtime.js`
- Modify: `H:\设备机房监控系统\frontend\src\views\CameraDetail.vue`
- Test: `H:\设备机房监控系统\frontend\src\utils\roiRealtime.test.js`

**Step 1: Write failing frontend tests**

Add cases for:
- `states_text: '[自动/手动]'`
- `states_text: '自动／手动'`
- `states_text: 'auto/manual'`
- save path should rely on normalized payload validation, not raw JSON validation.

Run:

```powershell
cd H:\设备机房监控系统\frontend
npm run test:unit -- src/utils/roiRealtime.test.js
```

Expected before fix: at least `[自动/手动]` produces fewer than two switch states, or the view-level JSON guard would reject it.

**Step 2: Implement parsing fix**

In `frontend/src/utils/roiRealtime.js`:
- Split shorthand by `/`, `／`, `|`, `、`, whitespace, comma, semicolon, brackets, and parentheses.
- Strip wrapping brackets before token normalization.
- Keep JSON array behavior unchanged.
- Keep single `自动` auto-completing to `manual`, and single `on` auto-completing to `off`.

**Step 3: Remove JSON-only gate in the view**

In `frontend/src/views/CameraDetail.vue`:
- Replace `findInvalidSwitchStateConfig()` with a helper that builds the switch payload and calls `validateCameraDetailRoiPayloads`.
- Use one validation path for both Save ROI and Start Preview.
- Keep the error message field-oriented and Chinese-friendly: "开关 ROI Switch 1 的状态锚点无法识别，请输入 JSON 或 自动/手动。"

**Step 4: Verify**

```powershell
cd H:\设备机房监控系统\frontend
npm run test:unit -- src/utils/roiRealtime.test.js
npm run lint
npm run build
```

---

## Task 2: Meter ROI Runtime Diagnostics

**Root Cause Evidence:**
- `backend/core/video_processor.py:876-878` skips meter ROI results when `detect_meter_value()` returns `None`.
- `backend/core/meter_detector.py:53-58` returns `None` when no pointer-color pixels are detected.
- Result: the frontend has no meter row to render, so the operator sees an empty Meter Runtime section instead of calibration guidance.

**Files:**
- Modify: `H:\设备机房监控系统\backend\core\video_processor.py`
- Optional modify: `H:\设备机房监控系统\backend\core\meter_detector.py`
- Test: `H:\设备机房监控系统\tests\test_indicator_meter_alarm.py`
- Test or add: `H:\设备机房监控系统\tests\test_video_confirmation.py`

**Step 1: Write failing backend test**

Create or extend a test where:
- Camera has one analog meter ROI.
- ROI crop is valid.
- Pointer HSV does not match any pixels.
- `process_frame()` returns one `roi_result` with:
  - `roi_type == "meter"`
  - `state == "unavailable"` or `state == "no_needle"`
  - `value is None`
  - `is_abnormal is False`
  - a diagnostic message telling the operator to set `needle_hsv_lower/upper` or adjust ROI.

Run:

```powershell
cd H:\设备机房监控系统
python -m pytest tests\test_indicator_meter_alarm.py -k meter -q
```

Expected before fix: no meter ROI result is present.

**Step 2: Implement runtime placeholder result**

In `backend/core/video_processor.py`:
- When `detect_meter_value()` returns `None`, append a meter ROI result instead of `continue`.
- Include calibration diagnostics, e.g. `diagnostic_message: "未检测到仪表指针颜色，请检查 ROI 范围、中心点、角度范围或 needle_hsv_lower/upper。"`
- Do not trigger alarms for unavailable meter readings.

**Step 3: Verify frontend rendering**

The existing Camera Detail Runtime list should show the meter item once the backend emits it. If the frontend hides `value: null`, update formatting helpers in `frontend/src/utils/roiRealtime.js` to display "未识别" plus diagnostic text.

**Step 4: Verify**

```powershell
cd H:\设备机房监控系统
python -m pytest tests\test_indicator_meter_alarm.py tests\test_indicator_meter_api.py -q
cd H:\设备机房监控系统\frontend
npm run test:unit -- src/utils/roiRealtime.test.js
```

---

## Task 3: Camera Startup Robustness and Commissioning Status

**Root Cause Evidence:**
- `backend/services/camera_service.py:229` creates a new camera as `OFFLINE`.
- `backend/core/video_processor.py:308-336` probes RTSP with only two reads and a 3-second outer timeout.
- Field evidence says the camera can browse normally and retry later works, so the first failure is likely RTSP warm-up/network timing rather than a permanently invalid URL.

**Files:**
- Modify: `H:\设备机房监控系统\backend\core\video_processor.py`
- Modify: `H:\设备机房监控系统\backend\services\camera_service.py`
- Modify: `H:\设备机房监控系统\backend\services\operations_service.py`
- Modify as needed: `H:\设备机房监控系统\frontend\src\views\Cameras.vue`
- Test: `H:\设备机房监控系统\tests\test_camera_service.py`
- Test: `H:\设备机房监控系统\tests\test_operations_service.py`

**Step 1: Write failing tests**

Backend tests:
- A newly created camera should surface as "commissioning/pending analysis" rather than hard offline risk during the commissioning window.
- `start_analysis()` should tolerate a first failed stream probe if a later probe succeeds within retry policy.
- Start failure response should include retry count and sanitized stream URL.

Run:

```powershell
cd H:\设备机房监控系统
python -m pytest tests\test_camera_service.py tests\test_operations_service.py -q
```

**Step 2: Implement stream probe retry**

In `backend/core/video_processor.py`:
- Add configurable probe attempts/backoff, e.g. 3 outer attempts with 1s delay.
- Preserve fast failure for missing stream URL.
- Log sanitized source and attempt count.

In `backend/services/camera_service.py`:
- Record first-start failures with actionable reason.
- Keep status as `ERROR` only after all retries fail.
- Consider setting newly created cameras to `ONLINE` or adding UI-facing `commissioning` status if stream URL is present but analysis has not started.

**Step 3: Frontend display adjustment**

In `frontend/src/views/Cameras.vue`:
- For recently created cameras with `offline_risk_code == "commissioning"`, display "调试中/待启动分析" rather than plain "离线".
- Keep true offline and error states red.

**Step 4: Verify**

```powershell
cd H:\设备机房监控系统
python -m pytest tests\test_camera_service.py tests\test_operations_service.py tests\test_browser_smoke_core_pages.py -q
```

---

## Task 4: Camera Detail Polling and Long-Run Stability

**Root Cause Evidence:**
- `frontend/src/views/CameraDetail.vue:1527-1536` polls snapshots every 500ms and stats/ROI every 3000ms.
- Field screenshot shows repeated `/api/cameras/<id>/snapshot` requests and UI freeze while tuning indicator ROI thresholds.
- Browser console errors reference a Chrome extension, but the application still needs to reduce snapshot load on 8GB RAM/GT1030 field hardware.

**Files:**
- Modify: `H:\设备机房监控系统\frontend\src\views\CameraDetail.vue`
- Modify: `H:\设备机房监控系统\frontend\src\utils\roiRealtime.js`
- Optional modify: `H:\设备机房监控系统\backend\services\camera_service.py`
- Test: `H:\设备机房监控系统\frontend\src\utils\roiRealtime.test.js`
- Test: `H:\设备机房监控系统\tests\test_browser_smoke_core_pages.py`

**Step 1: Write failing frontend tests**

Extend polling-plan tests to cover:
- Draw mode or ROI form editing slows snapshot polling or pauses it.
- Preview running can still fetch ROI Runtime but should not fetch full snapshots every 500ms.
- Hidden tab stops all live polling.

**Step 2: Implement bounded polling**

In `frontend/src/utils/roiRealtime.js`:
- Add polling plan fields for `snapshotIntervalMs`, `runtimeIntervalMs`, and `pauseSnapshot`.
- Use 1500-2000ms default snapshot interval on the detail page.
- Pause snapshot polling while the user is editing ROI thresholds or dragging/drawing.
- Continue consuming WebSocket `camera_roi_update` messages for ROI Runtime.

In `frontend/src/views/CameraDetail.vue`:
- Use interval values returned by the polling plan.
- Add cleanup around route change and unmount.
- Avoid resetting `snapshotSrc` unless the camera is unavailable.

**Step 3: Optional backend payload reduction**

If field hardware remains tight, add a lightweight snapshot endpoint parameter:
- `?max_width=1280&quality=70`
- Use it only for live preview; keep alarm snapshots full fidelity.

**Step 4: Verify**

```powershell
cd H:\设备机房监控系统\frontend
npm run test:unit -- src/utils/roiRealtime.test.js
npm run lint
npm run build
cd H:\设备机房监控系统
python -m pytest tests\test_browser_smoke_core_pages.py -q
```

---

## Task 5: Offline Runtime Install Idempotency and Fire/Smoke Preflight Guidance

**Root Cause Evidence:**
- Field screenshot shows `01-install-offline-runtime.cmd` fails at `Run offline runtime preflight check`.
- The preflight output says active cameras request fire/smoke detection but no dedicated fire/smoke model is configured.
- `scripts/install_offline_release.ps1:322-325` treats this runtime readiness issue as install failure even when files, DB, frontend, auth, and runtime paths are present.

**Files:**
- Modify: `H:\设备机房监控系统\scripts\install_offline_release.ps1`
- Modify: `H:\设备机房监控系统\scripts\preflight_check.py` if a softer install mode is needed
- Modify: `H:\设备机房监控系统\backend\core\distribution.py`
- Test: `H:\设备机房监控系统\tests\test_delivery_scripts.py`
- Test: `H:\设备机房监控系统\tests\test_preinstalled_release_script.py`
- Test: `H:\设备机房监控系统\tests\test_delivery_readiness.py`

**Step 1: Write failing tests**

Tests should cover:
- Re-running install in `-InPlace -SkipDependencyInstall` mode does not fail solely because optional fire/smoke runtime is not configured.
- The script still fails for hard install blockers: missing config, missing DB parent, missing frontend dist, missing general model, missing Python runtime.
- The output tells the operator the two choices: import/activate fire-smoke model, or disable fire/smoke detect type for this camera.

Run:

```powershell
cd H:\设备机房监控系统
python -m pytest tests\test_delivery_scripts.py tests\test_preinstalled_release_script.py tests\test_delivery_readiness.py -q
```

**Step 2: Implement install/readiness split**

Recommended behavior:
- `01-install-offline-runtime.cmd` completes when runtime initialization succeeds and only readiness warnings remain.
- It prints a warning section for fire/smoke model readiness.
- `02-start-monitoring-system.cmd` can still run `preflight_check.py`; if fire/smoke is enabled without model, it should show the same actionable guidance before backend start.

Implementation options:
- Add `-AllowReadinessWarnings` or `-InstallOnlyPreflight` to `scripts/install_offline_release.ps1`.
- In preinstalled launcher generated by `backend/core/distribution.py`, pass that flag for step 01.
- Keep strict preflight in start/service paths.

**Step 3: Verify**

```powershell
cd H:\设备机房监控系统
python -m pytest tests\test_delivery_scripts.py tests\test_release_bundle.py tests\test_preinstalled_release_script.py -q
```

---

## Task 6: Gateway Capability Clarification

**Root Cause Evidence:**
- Field found the ZLAN gateway can be heartbeated online but cannot acquire temperature/humidity data.
- This is mostly device capability/configuration, not a software crash.

**Files:**
- Modify: `H:\设备机房监控系统\frontend\src\views\Sensors.vue` or gateway diagnostics view if present.
- Modify: `H:\设备机房监控系统\docs\现场复测测试说明-2026-05-08.docx` after code validation.
- Test: `H:\设备机房监控系统\tests\test_operations_service.py`
- Test: `H:\设备机房监控系统\frontend\src\utils\gatewayDiagnostics.test.js`

**Step 1: Add diagnostics wording**

UI should distinguish:
- Heartbeat online: gateway process/network reachable.
- Data collection ready: protocol/register map/HTTP ingest sample can produce latest sensor values.
- Heartbeat-only: not a failure, but not enough for temperature/humidity acceptance.

**Step 2: Update field test instructions**

In the next Word document, require:
- Gateway model and protocol mode.
- Whether it supports Modbus polling or HTTP active upload.
- One sample payload or Modbus register read result.

**Step 3: Verify**

```powershell
cd H:\设备机房监控系统
python -m pytest tests\test_operations_service.py -q
cd H:\设备机房监控系统\frontend
npm run test:unit -- src/utils/gatewayDiagnostics.test.js
```

---

## Final Verification and Packaging

After Tasks 1-6:

```powershell
cd H:\设备机房监控系统
python -m pytest tests\test_video_confirmation.py tests\test_camera_service.py tests\test_indicator_meter_api.py tests\test_indicator_meter_alarm.py tests\test_operations_service.py tests\test_delivery_scripts.py tests\test_release_bundle.py tests\test_preinstalled_release_script.py tests\test_browser_smoke_core_pages.py
cd H:\设备机房监控系统\frontend
npm run lint
npm run test:unit -- src/utils/roiRealtime.test.js
npm run build
cd H:\设备机房监控系统
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\build_offline_release.ps1 -OutputRoot deploy\output
```

Create a new Word retest guide for the next field package:

```powershell
cd H:\设备机房监控系统
python scripts\generate_retest_doc.py
```

Acceptance criteria:
- Switch ROI saves with `[自动]`, `自动/手动`, `[自动/手动]`, and valid JSON.
- Meter Runtime always shows a row for a configured meter ROI, including a diagnostic if pointer recognition fails.
- Newly added cameras are not presented as hard offline during commissioning, and RTSP start has retry/backoff.
- Camera detail page remains responsive for at least 30 minutes on field hardware while editing ROI thresholds.
- Re-running `01-install-offline-runtime.cmd` does not require deleting the extracted package when only optional fire/smoke model readiness is missing.
- Gateway page clearly separates heartbeat online from sensor data acquisition readiness.
