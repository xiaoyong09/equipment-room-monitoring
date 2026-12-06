# Audio Anomaly Monitoring Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add the first engineering slice of equipment-room sound anomaly monitoring: audio source management, lightweight baseline scoring, and alarm linkage with camera snapshots.

**Architecture:** Treat audio monitoring as a first-class domain next to cameras and sensors. Store `AudioSource` records in SQLite, expose CRUD and scoring APIs in FastAPI, use lightweight feature-distance scoring first, and reuse the existing alarm delivery pipeline with `source_type="audio"` and `linked_camera_id` for snapshots.

**Tech Stack:** FastAPI, SQLite, dataclasses, NumPy, existing alarm/work-order/push services, pytest.

---

### Task 1: Audio Source Domain And Database

**Files:**
- Create: `backend/models/audio.py`
- Modify: `backend/services/database.py`
- Modify: `backend/services/repositories.py`
- Test: `tests/test_audio_source_service.py`

**Steps:**
1. Write failing tests for `AudioSource.to_dict/from_dict`, saving to SQLite, listing by room, and migrating a fresh DB.
2. Verify the tests fail because the model and database methods do not exist.
3. Add `AudioSource` and `AudioSourceStatus`.
4. Add `audio_sources` table, indexes, row mapper, and CRUD helpers.
5. Re-run focused tests.

### Task 2: Lightweight Audio Baseline Scoring

**Files:**
- Create: `backend/core/audio_anomaly.py`
- Test: `tests/test_audio_anomaly.py`

**Steps:**
1. Write failing tests for feature extraction, baseline profile creation, anomaly scoring, and severity classification.
2. Verify the tests fail because the module does not exist.
3. Implement NumPy-based time/frequency feature extraction.
4. Implement baseline mean/std profile and z-score distance scoring.
5. Re-run focused tests.

### Task 3: Audio Source Service And Alarm Creation

**Files:**
- Create: `backend/services/audio_service.py`
- Modify: `backend/models/alarm.py`
- Test: `tests/test_audio_source_service.py`

**Steps:**
1. Write failing tests for creating/updating/deleting audio sources and recording an abnormal score.
2. Verify the tests fail because `AudioSourceService` and `sound_anomaly` alarm are missing.
3. Add `AlarmType.SOUND_ANOMALY` and `create_sound_anomaly_alarm`.
4. Add `AudioSourceService` with baseline update, score recording, threshold classification, and alarm submission.
5. Re-run focused tests.

### Task 4: Snapshot Delivery For Audio Alarms

**Files:**
- Modify: `backend/services/alarm_snapshot_service.py`
- Modify: `backend/services/alarm_delivery_service.py`
- Test: `tests/test_audio_alarm_delivery.py`

**Steps:**
1. Write a failing test showing an audio alarm with `linked_camera_id` persists a camera snapshot.
2. Verify the test fails because snapshots only support camera alarms.
3. Extend snapshot capture to resolve camera id from audio alarm data.
4. Keep existing camera-alarm behavior unchanged.
5. Re-run focused tests.

### Task 5: FastAPI Endpoints

**Files:**
- Modify: `main.py`
- Modify: `tests/conftest.py`
- Test: `tests/test_audio_source_api.py`

**Steps:**
1. Write failing API tests for listing, creating, updating, stream-test command preview, baseline profile update, score report, and deleting audio sources.
2. Verify the tests fail because endpoints are missing.
3. Initialize `audio_source_service` in app startup.
4. Add `/api/audio-sources` endpoints.
5. Re-run focused tests.

### Task 6: Frontend API Hook

**Files:**
- Modify: `frontend/src/utils/api.js`
- Test: `frontend/src/api/index.test.js` or existing API utility tests when applicable.

**Steps:**
1. Add `audioSourceApi` methods that mirror the backend endpoints.
2. Keep the full Chinese management page for the next UI phase.
3. Run frontend unit tests if the local dependency set is available.

### Task 7: Verification

**Files:**
- Test: focused backend tests.

**Steps:**
1. Run `pytest tests/test_audio_anomaly.py tests/test_audio_source_service.py tests/test_audio_alarm_delivery.py tests/test_audio_source_api.py -q`.
2. Run related regression tests for alarm snapshot delivery.
3. Record remaining work: FFmpeg live capture, Chinese UI page, test guide, installer dependency notes, and ONNX phase.

### Task 8: FFmpeg Baseline Capture And Field UI

**Status:** Implemented on 2026-05-21.

**Files:**
- Modify: `backend/services/audio_service.py`
- Modify: `main.py`
- Modify: `frontend/src/utils/api.js`
- Modify: `frontend/src/views/AudioSources.vue`
- Test: `tests/test_audio_source_service.py`
- Test: `tests/test_audio_source_api.py`
- Test: `frontend/src/api/index.test.js`
- Test: `frontend/src/utils/roiRealtime.test.js`

**Result:**
1. Added `/api/audio-sources/{source_id}/baseline-capture`.
2. Added FFmpeg PCM capture with injectable runner, timeout handling, and failure status persistence.
3. Converted captured PCM to one-second feature windows and reused the existing baseline profile builder.
4. Added Chinese field UI action `采集正常声音` with configurable capture duration.
5. Kept manual feature-array import as a debugging and offline-sample fallback.

### Task 9: Runtime Monitoring And Consecutive Alarm Gate

**Status:** Implemented on 2026-05-21.

**Files:**
- Modify: `backend/services/audio_service.py`
- Modify: `main.py`
- Modify: `frontend/src/utils/api.js`
- Modify: `frontend/src/views/AudioSources.vue`
- Test: `tests/test_audio_source_service.py`
- Test: `tests/test_audio_source_api.py`
- Test: `frontend/src/api/index.test.js`
- Test: `frontend/src/utils/roiRealtime.test.js`

**Result:**
1. Added `monitor_once` to run one sound monitoring cycle: FFmpeg PCM capture, feature extraction, baseline scoring, and severity classification.
2. Added consecutive abnormal duration tracking so sound alarms are created only after `consecutive_seconds` is met.
3. Added start/stop background monitoring controls and runtime status state.
4. Added `/api/audio-sources/{source_id}/monitoring/start` and `/api/audio-sources/{source_id}/monitoring/stop`.
5. Added Chinese page actions `开始监测` and `停止监测`, and displayed active points as `监测中`.

### Task 10: Log-Mel AutoEncoder Training Scaffold

**Status:** Implemented on 2026-05-21.

**Files:**
- Create: `backend/core/audio_autoencoder.py`
- Modify: `backend/services/audio_service.py`
- Modify: `main.py`
- Modify: `frontend/src/utils/api.js`
- Modify: `frontend/src/views/AudioSources.vue`
- Test: `tests/test_audio_autoencoder.py`
- Test: `tests/test_audio_source_service.py`
- Test: `tests/test_audio_source_api.py`
- Test: `frontend/src/api/index.test.js`
- Test: `frontend/src/utils/roiRealtime.test.js`

**Result:**
1. Added Log-Mel window extraction and a NumPy-only linear AutoEncoder/PCA reconstruction scorer as the phase-3 engineering scaffold.
2. Added model artifact save/load as `.npz`, with profile metadata shaped for later ONNX export/runtime replacement.
3. Added `AudioSourceService.train_autoencoder_model` to capture live PCM with FFmpeg, train the model, persist thresholds, and store the model profile under `baseline_profile.autoencoder`.
4. Updated runtime monitoring so trained AutoEncoder profiles are preferred for scoring, while the lightweight feature baseline remains the fallback.
5. Added `/api/audio-sources/{source_id}/autoencoder/train`.
6. Added `audioSourceApi.trainAutoencoderModel` and the Chinese field action `训练声纹模型`.

**Remaining Phase-3 Follow-up:**
1. Replace the NumPy linear scaffold with a true 1D-CNN AutoEncoder export path after confirming packaged dependencies for training.
2. Add ONNX Runtime inference as an optional runtime backend, keeping `.npz` fallback for offline installer compatibility.
3. Collect real normal/abnormal field audio to tune Log-Mel parameters, thresholds, and minimum recommended training duration.

### Task 11: No-Hardware Offline Audio Validation

**Status:** Implemented on 2026-05-22.

**Files:**
- Modify: `backend/services/audio_service.py`
- Modify: `main.py`
- Create: `scripts/generate_audio_offline_samples.py`
- Test: `tests/test_audio_source_service.py`
- Test: `tests/test_audio_source_api.py`
- Test: `tests/test_audio_sample_script.py`

**Result:**
1. Added offline WAV sample loading for 16 kHz/16-bit PCM development samples.
2. Added `AudioSourceService.train_autoencoder_model_from_files` so normal WAV samples can train the same Log-Mel AutoEncoder without RTSP hardware.
3. Added `AudioSourceService.score_autoencoder_file` so abnormal WAV samples can exercise model scoring and alarm creation.
4. Added `/api/audio-sources/{source_id}/autoencoder/train-files` and `/api/audio-sources/{source_id}/autoencoder/score-file`.
5. Added `scripts/generate_audio_offline_samples.py` to generate two normal motor-like samples and one high-frequency abnormal sample for no-hardware validation.

**No-Hardware Test Flow:**
1. Generate WAV fixtures:
   `python scripts/generate_audio_offline_samples.py --output-dir samples/audio-offline --seconds 3`
2. Create an audio source with `source_kind=file`.
3. Train with `normal_motor_120hz.wav` and `normal_motor_125hz.wav` through `/autoencoder/train-files`.
4. Score `abnormal_high_frequency_2400hz.wav` through `/autoencoder/score-file`.
5. Check that the response returns `score_method=autoencoder_file` and severity reaches `warning` or `critical`.

### Task 12: Frontend No-Hardware Audio Validation

**Status:** Implemented on 2026-05-22.

**Files:**
- Modify: `frontend/src/utils/api.js`
- Modify: `frontend/src/views/AudioSources.vue`
- Test: `frontend/src/api/index.test.js`
- Test: `frontend/src/utils/roiRealtime.test.js`

**Result:**
1. Added `audioSourceApi.trainAutoencoderModelFromFiles` for `/autoencoder/train-files`.
2. Added `audioSourceApi.scoreAutoencoderFile` for `/autoencoder/score-file`.
3. Added a Chinese field action `离线样本验证` on the sound monitoring page.
4. Added a no-hardware validation dialog with `正常样本路径`, `异常样本路径`, training sensitivity, offline training, and offline abnormal scoring.
5. Displayed offline score result with method, anomaly score, severity, and alarm creation state so testers can validate the sound anomaly logic before hardware is available.

### Task 13: Offline Audio Validation Report Export

**Status:** Implemented on 2026-05-22.

**Files:**
- Create: `frontend/src/utils/audioOfflineValidationReport.js`
- Modify: `frontend/src/views/AudioSources.vue`
- Modify: `frontend/package.json`
- Test: `frontend/src/utils/audioOfflineValidationReport.test.js`
- Test: `frontend/src/utils/roiRealtime.test.js`

**Result:**
1. Added a frontend report builder for no-hardware sound validation evidence.
2. Rendered a Chinese Markdown report with point metadata, normal sample paths, abnormal sample path, threshold sigma, anomaly score, severity, and alarm status.
3. Added `生成验证报告`, `报告预览`, and `下载报告` actions to the offline validation dialog.
4. Included the report unit test in the default frontend unit test command so future changes keep this evidence flow covered.

### Task 14: One-Click Offline Audio Sample Generation

**Status:** Implemented on 2026-05-22.

**Files:**
- Modify: `main.py`
- Modify: `frontend/src/utils/api.js`
- Modify: `frontend/src/views/AudioSources.vue`
- Test: `tests/test_audio_source_api.py`
- Test: `frontend/src/api/index.test.js`
- Test: `frontend/src/utils/roiRealtime.test.js`

**Result:**
1. Added `/api/audio-sources/offline-samples/generate` to generate normal and abnormal WAV fixtures from the existing sample generator.
2. Added `audioSourceApi.generateOfflineSamples`.
3. Added `生成示例样本` to the offline validation dialog.
4. After generation, the page automatically fills the normal sample paths and abnormal sample path, so testers can train, score, and export a report without opening a command line.

### Task 15: Offline Normal-Sample False-Alarm Recheck

**Status:** Implemented on 2026-05-22.

**Files:**
- Modify: `backend/services/audio_service.py`
- Modify: `frontend/src/views/AudioSources.vue`
- Modify: `frontend/src/utils/audioOfflineValidationReport.js`
- Test: `tests/test_audio_source_service.py`
- Test: `frontend/src/utils/audioOfflineValidationReport.test.js`
- Test: `frontend/src/utils/roiRealtime.test.js`

**Result:**
1. Added an offline normal-sample recheck action in the sound validation dialog.
2. Normal WAV samples now reuse `/autoencoder/score-file` with `allow_alarm=false`, so field testers can confirm false-alarm risk without creating real alarms.
3. The dialog displays per-normal-sample score, severity, and alarm state.
4. Offline validation reports now include both normal-sample false-alarm evidence and abnormal-sample detection evidence.
5. `AudioSourceService.score_autoencoder_file` returns `file_path` in the response, making downloaded reports and API evidence traceable to the exact WAV file.

### Task 16: One-Click Offline Audio Validation Flow

**Status:** Implemented on 2026-05-22.

**Files:**
- Create: `frontend/src/utils/audioOfflineValidationFlow.js`
- Create: `frontend/src/utils/audioOfflineValidationFlow.test.js`
- Modify: `frontend/src/views/AudioSources.vue`
- Modify: `frontend/package.json`
- Test: `frontend/src/utils/audioOfflineValidationFlow.test.js`
- Test: `frontend/src/utils/roiRealtime.test.js`

**Result:**
1. Added `runAudioOfflineValidationFlow` to execute the no-hardware verification sequence in a fixed order: generate samples, train from normal samples, score normal samples without alarms, score abnormal sample with alarm enabled, and build the evidence report.
2. Added the Chinese field action `一键离线验证` to the sound validation dialog.
3. The one-click action automatically fills sample paths, displays normal and abnormal score results, and generates the report preview.
4. The unit test locks down the API call order and confirms that normal scoring uses `allowAlarm=false` while abnormal scoring uses `allowAlarm=true`.
