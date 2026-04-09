# Anomaly Reliability Hardening Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add configurable reliability controls for critical cameras so water intrusion, human intrusion, indicator anomalies, and meter anomalies can be tuned, diagnosed, and verified in the current single-machine deployment.

**Architecture:** Keep the current FastAPI + SQLite + Vue single-process architecture, but extend camera config persistence, video processing confirmation logic, ROI diagnostics, and camera detail UX. The implementation should preserve current behavior for non-critical cameras and layer the new reliability controls on top of the existing ROI pipeline.

**Tech Stack:** Python 3.12, FastAPI, SQLite, pytest, Vue 3, Element Plus, Vite

---

### Task 1: Persist Reliability Controls in Camera Config

**Files:**
- Modify: `backend/models/camera.py`
- Modify: `main.py`
- Test: `tests/test_camera_reliability_config.py`

**Step 1: Write the failing test**

```python
from backend.models.camera import Camera, CameraConfig


def test_camera_config_round_trips_reliability_fields():
    camera = Camera(
        id="cam-1",
        name="Critical Camera",
        ip="192.0.2.10",
        config=CameraConfig(
            critical_mode=True,
            target_alarm_latency_seconds=3.0,
            water_confirmation_frames=2,
            intrusion_confirmation_frames=2,
            indicator_confirmation_frames=3,
            meter_confirmation_frames=3,
            recovery_confirmation_frames=2,
            enable_roi_diagnostics=True,
        ),
    )

    restored = Camera.from_dict(camera.to_dict())

    assert restored.config.critical_mode is True
    assert restored.config.target_alarm_latency_seconds == 3.0
    assert restored.config.water_confirmation_frames == 2
    assert restored.config.enable_roi_diagnostics is True
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_camera_reliability_config.py::test_camera_config_round_trips_reliability_fields -v`

Expected: FAIL because `CameraConfig` does not expose the new reliability fields.

**Step 3: Write minimal implementation**

- Add reliability fields to `CameraConfig` in `backend/models/camera.py`.
- Ensure `Camera.to_dict()` emits them.
- Ensure `Camera.from_dict()` restores them.

**Step 4: Run test to verify it passes**

Run: `pytest tests/test_camera_reliability_config.py::test_camera_config_round_trips_reliability_fields -v`

Expected: PASS

**Step 5: Commit**

```bash
git add backend/models/camera.py tests/test_camera_reliability_config.py
git commit -m "feat: persist camera reliability controls"
```

### Task 2: Make Camera Updates Safely Merge Nested Config

**Files:**
- Modify: `main.py`
- Test: `tests/test_camera_reliability_config.py`

**Step 1: Write the failing test**

```python
from fastapi.testclient import TestClient

import main


def test_update_camera_merges_nested_config(client: TestClient):
    created = client.post("/api/cameras", json={"name": "cam", "ip": "192.0.2.20"})
    camera_id = created.json()["id"]

    updated = client.put(
        f"/api/cameras/{camera_id}",
        json={
            "config": {
                "critical_mode": True,
                "water_confirmation_frames": 2,
            }
        },
    )

    assert updated.status_code == 200
    body = updated.json()
    assert body["config"]["critical_mode"] is True
    assert body["config"]["water_confirmation_frames"] == 2
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_camera_reliability_config.py::test_update_camera_merges_nested_config -v`

Expected: FAIL because the current endpoint overwrites `camera.config` with a raw dict.

**Step 3: Write minimal implementation**

- Update `main.py` camera update logic so nested `config` patches are merged into the existing `CameraConfig` object.
- Keep the rest of the camera update behavior unchanged.

**Step 4: Run test to verify it passes**

Run: `pytest tests/test_camera_reliability_config.py::test_update_camera_merges_nested_config -v`

Expected: PASS

**Step 5: Commit**

```bash
git add main.py tests/test_camera_reliability_config.py
git commit -m "fix: merge nested camera config updates safely"
```

### Task 3: Add ROI Diagnostics and Confirmation Metadata

**Files:**
- Modify: `backend/core/video_processor.py`
- Test: `tests/test_indicator_meter_alarm.py`

**Step 1: Write the failing test**

```python
import numpy as np

from backend.core.video_processor import ProcessorConfig, VideoProcessor


def test_roi_results_include_confirmation_and_quality_metadata(monkeypatch):
    config = ProcessorConfig(
        camera_id="cam-diag",
        critical_mode=True,
        indicator_confirmation_frames=3,
        enable_roi_diagnostics=True,
        indicators=[
            {
                "id": "indicator-1",
                "name": "Status Light",
                "x": 0,
                "y": 0,
                "width": 4,
                "height": 4,
                "threshold_min": 1,
                "threshold_max": 1,
            }
        ],
    )
    processor = VideoProcessor(config)
    monkeypatch.setattr(
        "backend.core.video_processor.detect_indicator_state",
        lambda *args, **kwargs: "off",
    )
    monkeypatch.setattr(processor.motion_detector, "detect", lambda frame: (False, 0.0))

    result = processor.process_frame(np.full((10, 10, 3), 40, dtype=np.uint8))
    roi_result = result.roi_results[0]

    assert roi_result["quality_ok"] is True
    assert roi_result["confirmed"] is False
    assert roi_result["confirmation_count"] == 1
    assert roi_result["required_confirmation_count"] == 3
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_indicator_meter_alarm.py::test_roi_results_include_confirmation_and_quality_metadata -v`

Expected: FAIL because ROI results currently lack diagnostics and confirmation fields.

**Step 3: Write minimal implementation**

- Extend `ProcessorConfig` with reliability fields.
- Add lightweight ROI quality checks in `VideoProcessor`.
- Track confirmation counts for ROI anomalies.
- Include confirmation and quality fields in `roi_results`.
- Preserve existing behavior for non-critical/default cameras.

**Step 4: Run test to verify it passes**

Run: `pytest tests/test_indicator_meter_alarm.py::test_roi_results_include_confirmation_and_quality_metadata -v`

Expected: PASS

**Step 5: Commit**

```bash
git add backend/core/video_processor.py tests/test_indicator_meter_alarm.py
git commit -m "feat: add ROI diagnostics and confirmation metadata"
```

### Task 4: Add Critical-Mode Confirmation for Water and Intrusion

**Files:**
- Modify: `backend/core/video_processor.py`
- Test: `tests/test_video_confirmation.py`

**Step 1: Write the failing test**

```python
import numpy as np

from backend.core.video_processor import ProcessorConfig, VideoProcessor


def test_intrusion_requires_multiple_hits_in_critical_mode():
    config = ProcessorConfig(
        camera_id="cam-intrusion",
        critical_mode=True,
        intrusion_confirmation_frames=2,
        detect_types=["intrusion"],
    )
    processor = VideoProcessor(config)
    processor.model = object()
    processor._detect_with_yolo = lambda frame: [{"label": "intrusion", "confidence": 0.9}]
    processor.motion_detector.detect = lambda frame: (False, 0.0)

    first = processor.process_frame(np.zeros((10, 10, 3), dtype=np.uint8))
    second = processor.process_frame(np.zeros((10, 10, 3), dtype=np.uint8))

    assert first.detections == []
    assert second.detections[0]["label"] == "intrusion"
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_video_confirmation.py::test_intrusion_requires_multiple_hits_in_critical_mode -v`

Expected: FAIL because AI detections are emitted immediately.

**Step 3: Write minimal implementation**

- Add per-label confirmation state for `water` and `intrusion`.
- Only emit formal detections after the configured confirmation count is met in critical mode.

**Step 4: Run test to verify it passes**

Run: `pytest tests/test_video_confirmation.py::test_intrusion_requires_multiple_hits_in_critical_mode -v`

Expected: PASS

**Step 5: Commit**

```bash
git add backend/core/video_processor.py tests/test_video_confirmation.py
git commit -m "feat: add critical mode confirmation for AI detections"
```

### Task 5: Surface Reliability Controls and ROI Runtime Status in Camera Detail

**Files:**
- Modify: `frontend/src/utils/api.js`
- Modify: `frontend/src/views/CameraDetail.vue`

**Step 1: Write the failing verification target**

- Camera detail should be able to load ROI runtime results.
- Camera detail should be able to save critical-mode reliability controls.
- Camera detail should show ROI confirmation and quality status.

**Step 2: Run verification to verify current gap**

Run: `npm run lint`
Run: `npm run build`

Expected: PASS currently, but the UI does not expose the new controls or ROI runtime metadata.

**Step 3: Write minimal implementation**

- Add `cameraApi.getRoiResults`.
- Add a reliability settings panel in `CameraDetail.vue`.
- Add an ROI runtime panel showing value, severity, confirmation progress, and quality status.
- Save reliability settings through the existing camera update endpoint.

**Step 4: Run verification to verify it passes**

Run: `npm run lint`
Run: `npm run build`

Expected: PASS

**Step 5: Commit**

```bash
git add frontend/src/utils/api.js frontend/src/views/CameraDetail.vue
git commit -m "feat: surface camera reliability controls and ROI runtime status"
```

### Task 6: Final Verification

**Files:**
- Verify only

**Step 1: Run backend verification**

Run: `pytest -q`

Expected: PASS

**Step 2: Run frontend verification**

Run: `cd frontend && npm run lint`
Run: `cd frontend && npm run build`

Expected: PASS

**Step 3: Commit**

```bash
git add .
git commit -m "feat: harden anomaly reliability workflow"
```
