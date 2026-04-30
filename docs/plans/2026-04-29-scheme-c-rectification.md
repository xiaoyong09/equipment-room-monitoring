# Scheme C Rectification Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Move the project from a generic all-in-one camera model toward Scheme C: intrusion on the existing general detector, fire/smoke on a dedicated lightweight path, and water leak on fixed-camera ROI recognition with per-camera risk selection.

**Architecture:** Start with the configuration foundation so every camera can declare room type, risk profile, and enabled tasks. Once that control plane is in place, wire the runtime to respect those choices, then add the dedicated fire/smoke and water-leak paths without forcing every camera to run every task.

**Tech Stack:** FastAPI, Python dataclasses, SQLite, Vue 3, Pinia, Element Plus, pytest.

---

## Progress Checkpoints

- Completed:
  - Phase 1 / Task 1: camera risk profile model
  - Phase 1 / Task 2: camera API and service persistence
  - Phase 1 / Task 3: frontend camera configuration
- Completed:
  - Phase 2 / Task 4 (current slice): runtime now respects camera `use_sub_stream`, and analysis startup passes `room_type`, `risk_profile`, and camera-scoped `detect_types` into runtime config.
- Completed:
  - Phase 3 / Task 5 (current slice): added `fire_smoke_model_path`, analysis startup now passes the dedicated fire/smoke model path into runtime, fire/smoke-only cameras can load the dedicated path without forcing the general detector, and runtime can merge general intrusion detections with dedicated fire/smoke detections.
- Completed:
  - Phase 3 / Task 5 (field-calibration slice): exposed `fire_smoke_model_path` in system settings, added per-camera fire/smoke confirmation frames plus minimum area ratio controls, and updated acceptance/SOP docs with initial calibration baselines.
- Completed:
  - Phase 3 / Task 5 (runtime-application slice): saving a camera now hot-applies running-processor reliability, ROI, and task-filter parameters where safe; the camera update API also returns `runtime_sync` metadata so the field side can see when a controlled restart is still required for stream or model-path changes.
- Completed:
  - Phase 3 / Task 6 (current slice): replaced generic `water_leak` dependency with fixed-camera ROI water recognition, added per-ROI diff/change-ratio/alarm-severity settings, wired save and preview APIs to hot-apply `water_leak_rois`, and updated the camera detail page so operators can draw, preview, and persist water-leak ROIs per camera.
- Completed:
  - Phase 3 / Task 6 (guardrail slice): water-leak ROI runtime now stays disabled unless the camera explicitly enables `water_leak`, so non-water-risk rooms do not spend CPU on this path or accumulate false baseline results.
- Completed:
  - Phase 3 / Task 6 (baseline persistence slice): added per-ROI dry-baseline capture and disk persistence, runtime can reload persisted baselines after hot-apply or restart, ordinary ROI threshold edits preserve existing baseline metadata, and the camera detail page now shows baseline status plus a one-click recapture action for saved water-leak ROIs.
- Completed:
  - Phase 3 / Task 6 (operations slice): added explicit water-leak baseline clear action, runtime warnings for missing or shape-mismatched persisted baselines, combined runtime hint display in the camera detail page, and a water-risk acceptance checklist covering dry-baseline capture, wet-sample alarm, and dry recovery.
- Completed:
  - Phase 3 / Task 6 (commissioning-summary slice): added batch water-leak commissioning summary retrieval, camera-list review/export actions, and frontend CSV/JSON export formatting so the field team can inspect one selected batch and carry the evidence away without manual spreadsheet work.
- Completed:
  - Phase 4 / acceptance-report slice: added room-level water-leak acceptance report generation, manual checklist inputs, and frontend JSON/Markdown export so a selected camera batch can be archived as one commissioning report without waiting for a separate spreadsheet pass.
- Completed:
  - Phase 4 / report-packaging slice: added backend water-leak acceptance report persistence under the runtime log tree, generated JSON/Markdown/DOCX/PDF artifacts, exposed save/list/detail/download APIs, and added frontend save/history/reopen flows so the field team can reopen one room batch without rebuilding the checklist from scratch.
- Completed:
  - Phase 4 / acceptance-operations slice: added saved-report delete and cleanup controls, added room-level water acceptance aggregation into the operations overview, and surfaced a dashboard summary so the field team can see which water-risk rooms are baseline-pending, report-missing, manual-pending, or fully passed.
- Completed:
  - Phase 4 / acceptance-workflow slice: added dashboard room drill-down actions into the cameras page, route-driven room scoping plus auto-selection for water workflows, and room-filtered saved-report history so the field team can jump from one room summary directly into summary review or archived acceptance evidence.
- Completed:
  - Phase 4 / settings-retention slice: added a system-wide default retention count for saved water acceptance reports, surfaced the setting in the operations section, and preloaded that value into the cameras-page cleanup workflow so field cleanup behavior no longer depends on manual operator memory.
- Completed:
  - Phase 4 / camera-remediation slice: added room-summary remediation target resolution in the operations overview, surfaced dashboard `Fix Next` actions with issue hints, and wired camera-detail route focus so the field team can jump from one room summary directly into the relevant water-leak ROI configuration area.
- Completed:
  - Phase 4 / room-remediation-queue slice: added ordered room remediation target queues in the operations overview, surfaced room-scoped remediation badges plus `Fix First` shortcuts in the cameras page, and added previous/next room remediation navigation in camera detail so the field team can clear pending water issues in sequence without bouncing back to the dashboard.
- Completed:
  - Phase 4 / remediation-completion slice: camera detail now detects when the current remediation target drops out of the room queue after ROI save or water-baseline capture, shows an explicit completion cue, and offers one-click `Open Next` / `Room Cameras` actions so field operators can continue the room workflow without manually re-checking the queue.
- Completed:
  - Phase 4 / room-closeout slice: when the last remediation target in a room is cleared, camera detail now upgrades the completion banner into a room-closeout cue with direct `Acceptance Summary` and `Saved Reports` actions, so the field team can finish room evidence collection without backing through the camera list first.
- Completed:
  - Phase 4 / report-freshness slice: operations overview, room scope, and saved-report history now compare each room's latest saved acceptance report with persisted water-camera activity timestamps, surface `Report Needs Refresh` cues when room evidence is stale, and fix camera timestamp hydration from the database so freshness checks use real persisted update times instead of the page-read time.
- Verification:
  - `pytest tests/test_camera_service.py tests/test_camera_reliability_config.py tests/test_indicator_meter_api.py tests/test_camera_roi_preview.py tests/test_apply_camera_scene_template.py tests/test_camera_scene_template_roundtrip.py tests/test_video_confirmation.py tests/test_alarm_config_api.py -q`
  - Result: `45 passed`
  - `pytest tests/test_indicator_meter_alarm.py tests/test_visual_label_contract.py tests/test_camera_risk_profiles.py tests/test_video_processor_local_source.py -q`
  - Result: `38 passed`
  - `pytest tests/test_video_confirmation.py tests/test_indicator_meter_api.py tests/test_camera_roi_preview.py -q`
  - Result: `13 passed`
  - `npm run test:unit -- roiRealtime.test.js`
  - Result: `32 passed`
  - `pytest tests/test_camera_service.py tests/test_camera_reliability_config.py tests/test_indicator_meter_api.py tests/test_camera_roi_preview.py tests/test_video_confirmation.py tests/test_indicator_meter_alarm.py tests/test_visual_label_contract.py tests/test_camera_risk_profiles.py tests/test_video_processor_local_source.py -q`
  - Result: `69 passed`
  - `npm run build`
  - Result: `success`
  - `pytest tests/test_video_confirmation.py tests/test_indicator_meter_api.py -q`
  - Result: `15 passed`
  - `npm run test:unit -- roiRealtime.test.js`
  - Result: `34 passed`
  - `pytest tests/test_camera_service.py tests/test_camera_reliability_config.py tests/test_indicator_meter_api.py tests/test_camera_roi_preview.py tests/test_video_confirmation.py tests/test_indicator_meter_alarm.py tests/test_visual_label_contract.py tests/test_camera_risk_profiles.py tests/test_video_processor_local_source.py -q`
  - Result: `72 passed`
  - `npm run build`
  - Result: `success`
- `pytest tests/test_indicator_meter_api.py tests/test_water_leak_acceptance_api.py -q`
- Result: `12 passed`
- `pytest tests/test_camera_service.py tests/test_camera_reliability_config.py tests/test_indicator_meter_api.py tests/test_camera_roi_preview.py tests/test_video_confirmation.py tests/test_indicator_meter_alarm.py tests/test_visual_label_contract.py tests/test_camera_risk_profiles.py tests/test_video_processor_local_source.py tests/test_water_leak_acceptance_api.py -q`
- Result: `80 passed`
- `npm run test:unit`
- Result: `41 passed`
- `npm run build`
- Result: `success`
- `pytest tests/test_operations_service.py tests/test_water_leak_acceptance_api.py -q`
- Result: `8 passed`
- `npm run test:unit`
- Result: `41 passed`
- `npm run build`
- Result: `success`
- `npm run test:unit`
- Result: `45 passed`
- `npm run build`
- Result: `success`
- `pytest tests/test_alarm_config_api.py -q`
- Result: `7 passed`
- `npm run test:unit`
- Result: `45 passed`
- `npm run build`
- Result: `success`
- `pytest tests/test_operations_service.py -q`
- Result: `5 passed`
- `node --test src/utils/waterAcceptanceRouteQuery.test.js`
- Result: `6 passed`
- `npm run test:unit`
- Result: `47 passed`
- `npm run build`
- Result: `success`
- `pytest tests/test_operations_service.py tests/test_water_leak_acceptance_api.py -q`
- Result: `9 passed`
- `node --test src/utils/waterAcceptanceRouteQuery.test.js`
- Result: `7 passed`
- `npm run test:unit`
- Result: `48 passed`
- `npm run build`
- Result: `success`
- `pytest tests/test_operations_service.py tests/test_water_leak_acceptance_api.py -q`
- Result: `9 passed`
- `node --test src/utils/waterAcceptanceRouteQuery.test.js`
- Result: `9 passed`
- `npm run test:unit`
- Result: `50 passed`
- `npm run build`
- Result: `success`
- `node --test src/utils/waterAcceptanceRouteQuery.test.js`
- Result: `11 passed`
- `npm run test:unit`
- Result: `52 passed`
- `npm run build`
- Result: `success`
- `pytest tests/test_camera_service.py tests/test_operations_service.py tests/test_water_leak_acceptance_api.py -q`
- Result: `26 passed`
- `npm run test:unit`
- Result: `52 passed`
- `npm run build`
- Result: `success`
- Current limitation:
  - The field team can now see when saved room evidence is stale, but refreshing that evidence still takes several clicks: operators must open summary or history, reopen the prior report context manually, and then save a replacement report themselves.
- Next recommendation:
  - Continue into a report-refresh workflow slice: add one-click `Refresh Report` actions from stale room cards and stale history rows, preload the latest commissioning summary while carrying forward the prior report's metadata and checklist as an editable draft, and let the field team replace stale evidence without rebuilding the report by hand.

---

## Phase 1: Control Plane Foundation

### Task 1: Camera risk profile model

**Files:**
- Modify: `backend/models/camera.py`
- Test: `tests/test_camera_risk_profiles.py`

**Work:**
1. Add room type and risk profile fields to camera config.
2. Add backend helpers for:
   - room type normalization
   - risk profile normalization
   - recommended detect types by risk profile
   - default risk profile by room type
3. Keep existing behavior safe for old data.

**Exit:**
- Camera config can round-trip `room_type`, `risk_profile`, and recommended `detect_types`.

**Next step after completion:**
- Push these fields through camera create/update/bulk-upsert so the API becomes the source of truth.

### Task 2: Camera API and service persistence

**Files:**
- Modify: `main.py`
- Modify: `backend/services/camera_service.py`
- Test: `tests/test_camera_risk_profiles.py`

**Work:**
1. Accept config fields during camera create.
2. Preserve and update risk profile settings during camera update.
3. Apply recommended detect types when the caller selects a room type / risk profile but omits explicit detect types.

**Exit:**
- API clients can create and update cameras using room-aware defaults.

**Next step after completion:**
- Surface the new fields in the frontend so the field team does not need to memorize which room should enable which task.

### Task 3: Frontend camera configuration

**Files:**
- Modify: `frontend/src/views/Cameras.vue`
- Modify: `frontend/src/views/CameraDetail.vue`
- Modify: `frontend/src/stores/camera.js` (only if needed)

**Work:**
1. Add room type and risk profile selectors.
2. Auto-fill detect types from the selected profile.
3. Allow manual override after the default is applied.
4. Show the chosen profile on the detail page.

**Exit:**
- Operators can configure a camera by room type instead of remembering fire/smoke/water combinations.

**Next step after completion:**
- Make runtime use these settings to disable irrelevant analysis paths and reduce false alarms plus server load.

## Phase 2: Runtime Alignment

### Task 4: Runtime respects per-camera enabled tasks

**Files:**
- Modify: `backend/services/camera_service.py`
- Modify: `backend/core/video_processor.py`
- Test: `tests/test_camera_service.py`
- Test: `tests/test_video_confirmation.py`

**Work:**
1. Ensure only enabled tasks are passed into runtime.
2. Stop hard-wiring every camera toward the same analysis assumptions.
3. Fix stream selection so main/sub stream choice actually takes effect.

**Exit:**
- A water-pump-room camera no longer wastes work on disabled fire/smoke checks.

**Next step after completion:**
- Introduce dedicated fire/smoke runtime and ROI water path without carrying old generic assumptions.

## Phase 3: Dedicated Recognition Paths

### Task 5: Fire/smoke dedicated path

**Files:**
- Modify: `backend/core/video_processor.py`
- Modify: `backend/models/config.py`
- Test: `tests/test_visual_label_contract.py`
- Test: `tests/test_video_processor_local_source.py`

**Work:**
1. Add a dedicated fire/smoke model path configuration.
2. Keep intrusion on the current general detector for now.
3. Gate fire/smoke inference behind the per-camera task selection.

**Exit:**
- Fire/smoke no longer depends on the generic COCO detector.

**Next step after completion:**
- Replace generic water-leak detection with fixed-camera ROI logic to reduce false alarms and compute load.

### Task 6: Water leak ROI-only path

**Files:**
- Modify: `backend/core/video_processor.py`
- Modify: `frontend/src/views/CameraDetail.vue`
- Test: `tests/test_video_confirmation.py`
- Test: `tests/test_camera_roi_preview.py`

**Work:**
1. Introduce ground ROI water-leak evaluation.
2. Add confirmation-window logic for stable water alarms.
3. Keep it disabled unless the camera risk profile includes water.

**Exit:**
- Water leak detection becomes fixed-scene, ROI-based, and cheaper to run.

**Next step after completion:**
- Tune acceptance metrics and field runbook around the split task architecture.

## Phase 4: Acceptance and Guardrails

### Task 7: Acceptance metrics and field workflow

**Files:**
- Modify: `docs/visual-recognition-acceptance-checklist.md`
- Modify: `docs/鐏伨鐑熼浘绉按瑙嗚璇嗗埆娴嬭瘯SOP.md`
- Modify: `docs/鐜板満楠屾敹鏈€鐭竻鍗?md`

**Work:**
1. Split acceptance by task:
   - intrusion
   - fire/smoke
   - water leak
2. Add room-type-specific test expectations.
3. Record false alarm and first alarm latency targets.

**Exit:**
- The field team tests the right task for the right room instead of replaying one generic script everywhere.

**Next step after completion:**
- Start site-specific tuning with real camera footage and sample backfill.

