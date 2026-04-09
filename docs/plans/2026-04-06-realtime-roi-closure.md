# Realtime ROI Closure Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Build a realtime ROI processing closure that pushes indicator and meter analysis results to the camera detail page, highlights abnormal regions by severity, and enriches alarms with ROI metadata.

**Architecture:** Extend the existing processor-to-camera-service pipeline so each analysis cycle emits normalized ROI result payloads, cache the latest per-camera result set in memory, expose an API for initial page load, and broadcast incremental updates over the existing WebSocket channel. On the frontend, keep snapshot refresh on a 500 ms HTTP timer while ROI values and abnormal states arrive through WebSocket updates.

**Tech Stack:** FastAPI, Python dataclasses, SQLite-backed services, Vue 3, Element Plus, Axios, browser WebSocket API, Node 18 built-in test runner, pytest

---

### Task 1: Define backend ROI realtime result primitives

**Files:**
- Modify: `backend/core/video_processor.py`
- Modify: `backend/services/camera_service.py`
- Test: `tests/test_indicator_meter_alarm.py`

**Step 1: Write the failing test**

```python
def test_roi_result_payload_contains_value_threshold_and_severity():
    service = CameraService(db=None, alarm_service=None)
    payload = service._build_roi_alarm_payload(
        camera_id="cam-1",
        roi_result={
            "roi_id": "meter-1",
            "roi_name": "1号电流表",
            "roi_type": "meter",
            "value": 87.5,
            "threshold_min": 60.0,
            "threshold_max": 80.0,
            "severity": "error",
        },
    )
    assert payload["roi_name"] == "1号电流表"
    assert payload["value"] == 87.5
    assert payload["severity"] == "error"
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_indicator_meter_alarm.py::test_roi_result_payload_contains_value_threshold_and_severity -v`
Expected: FAIL because `_build_roi_alarm_payload` does not exist yet.

**Step 3: Write minimal implementation**

```python
def _build_roi_alarm_payload(self, camera_id: str, roi_result: Dict) -> Dict:
    return {
        "camera_id": camera_id,
        "roi_id": roi_result.get("roi_id"),
        "roi_name": roi_result.get("roi_name"),
        "roi_type": roi_result.get("roi_type"),
        "value": roi_result.get("value"),
        "threshold_min": roi_result.get("threshold_min"),
        "threshold_max": roi_result.get("threshold_max"),
        "severity": roi_result.get("severity", "normal"),
    }
```

**Step 4: Run test to verify it passes**

Run: `pytest tests/test_indicator_meter_alarm.py::test_roi_result_payload_contains_value_threshold_and_severity -v`
Expected: PASS

**Step 5: Commit**

```bash
git add tests/test_indicator_meter_alarm.py backend/services/camera_service.py
git commit -m "test: add ROI alarm payload primitive"
```

### Task 2: Emit normalized realtime ROI results from the processor

**Files:**
- Modify: `backend/core/video_processor.py`
- Test: `tests/test_indicator_meter_alarm.py`

**Step 1: Write the failing test**

```python
def test_meter_roi_above_threshold_is_marked_error():
    processor = VideoProcessor(ProcessorConfig(camera_id="cam-1"))
    severity = processor._classify_meter_severity(value=87.5, minimum=60.0, maximum=80.0)
    assert severity == "error"
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_indicator_meter_alarm.py::test_meter_roi_above_threshold_is_marked_error -v`
Expected: FAIL because `_classify_meter_severity` does not exist yet.

**Step 3: Write minimal implementation**

```python
def _classify_meter_severity(self, value: float, minimum: Optional[float], maximum: Optional[float]) -> str:
    if maximum is not None and value > maximum:
        overflow = (value - maximum) / max(abs(maximum), 1.0)
        if overflow >= 0.2:
            return "critical"
        if overflow >= 0.1:
            return "error"
        return "warning"
    if minimum is not None and value < minimum:
        underflow = (minimum - value) / max(abs(minimum), 1.0)
        if underflow >= 0.2:
            return "critical"
        if underflow >= 0.1:
            return "error"
        return "warning"
    return "normal"
```

**Step 4: Run test to verify it passes**

Run: `pytest tests/test_indicator_meter_alarm.py::test_meter_roi_above_threshold_is_marked_error -v`
Expected: PASS

**Step 5: Commit**

```bash
git add tests/test_indicator_meter_alarm.py backend/core/video_processor.py
git commit -m "feat: classify realtime ROI severity"
```

### Task 3: Cache latest ROI results and expose an API baseline

**Files:**
- Modify: `backend/services/camera_service.py`
- Modify: `main.py`
- Test: `tests/test_indicator_meter_api.py`

**Step 1: Write the failing test**

```python
def test_camera_roi_results_endpoint_returns_latest_payload(client):
    response = client.get(f"/api/cameras/{camera_id}/roi-results")
    assert response.status_code == 200
    assert response.json()["items"][0]["roi_name"] == "1号电流表"
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_indicator_meter_api.py::test_camera_roi_results_endpoint_returns_latest_payload -v`
Expected: FAIL because the route does not exist yet.

**Step 3: Write minimal implementation**

```python
@app.get("/api/cameras/{camera_id}/roi-results")
async def get_camera_roi_results(camera_id: str):
    items = camera_service.get_latest_roi_results(camera_id)
    return {"items": items}
```

**Step 4: Run test to verify it passes**

Run: `pytest tests/test_indicator_meter_api.py::test_camera_roi_results_endpoint_returns_latest_payload -v`
Expected: PASS

**Step 5: Commit**

```bash
git add tests/test_indicator_meter_api.py main.py backend/services/camera_service.py
git commit -m "feat: expose latest ROI results endpoint"
```

### Task 4: Broadcast realtime ROI updates and enrich alarm payloads

**Files:**
- Modify: `backend/services/camera_service.py`
- Modify: `backend/models/alarm.py`
- Modify: `backend/services/alarm_service.py`
- Modify: `main.py`
- Test: `tests/test_alarm_flow.py`
- Test: `tests/test_indicator_meter_alarm.py`

**Step 1: Write the failing test**

```python
def test_roi_alarm_cooldown_key_is_scoped_by_roi_id():
    alarm = create_ai_alarm(
        "cam-1",
        "camera-a",
        AlarmType.ABNORMAL,
        detections=[],
        roi_payload={"roi_id": "meter-1", "roi_name": "1号电流表", "value": 87.5},
    )
    assert alarm.data["roi"]["roi_id"] == "meter-1"
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_indicator_meter_alarm.py::test_roi_alarm_cooldown_key_is_scoped_by_roi_id -v`
Expected: FAIL because ROI payload support does not exist yet.

**Step 3: Write minimal implementation**

```python
data = {"detections": detections, "roi": roi_payload or {}}
cache_suffix = data["roi"].get("roi_id", "")
cache_key = f"{alarm.source_type}:{alarm.source_id}:{alarm.alarm_type.value}:{cache_suffix}"
```

**Step 4: Run test to verify it passes**

Run: `pytest tests/test_indicator_meter_alarm.py::test_roi_alarm_cooldown_key_is_scoped_by_roi_id -v`
Expected: PASS

**Step 5: Commit**

```bash
git add tests/test_alarm_flow.py tests/test_indicator_meter_alarm.py backend/models/alarm.py backend/services/alarm_service.py backend/services/camera_service.py main.py
git commit -m "feat: broadcast realtime ROI updates and enrich alarms"
```

### Task 5: Add frontend realtime ROI helpers with tests

**Files:**
- Create: `frontend/src/utils/roiRealtime.js`
- Create: `frontend/src/utils/roiRealtime.test.js`

**Step 1: Write the failing test**

```javascript
import test from 'node:test'
import assert from 'node:assert/strict'
import { severityToBorderColor, sortRealtimeResults } from './roiRealtime.js'

test('severityToBorderColor maps critical to red', () => {
  assert.equal(severityToBorderColor('critical'), '#ef4444')
})

test('sortRealtimeResults keeps abnormal items first', () => {
  const items = [
    { roi_id: 'a', is_abnormal: false },
    { roi_id: 'b', is_abnormal: true }
  ]
  assert.deepEqual(sortRealtimeResults(items).map(item => item.roi_id), ['b', 'a'])
})
```

**Step 2: Run test to verify it fails**

Run: `node --test frontend/src/utils/roiRealtime.test.js`
Expected: FAIL because `roiRealtime.js` does not exist yet.

**Step 3: Write minimal implementation**

```javascript
export function severityToBorderColor(severity) {
  return {
    normal: '#38bdf8',
    warning: '#facc15',
    error: '#fb923c',
    critical: '#ef4444'
  }[severity || 'normal'] || '#38bdf8'
}

export function sortRealtimeResults(items) {
  return [...items].sort((left, right) => Number(Boolean(right.is_abnormal)) - Number(Boolean(left.is_abnormal)))
}
```

**Step 4: Run test to verify it passes**

Run: `node --test frontend/src/utils/roiRealtime.test.js`
Expected: PASS

**Step 5: Commit**

```bash
git add frontend/src/utils/roiRealtime.js frontend/src/utils/roiRealtime.test.js
git commit -m "test: add realtime ROI frontend helpers"
```

### Task 6: Integrate realtime ROI updates into Camera Detail and alarm display

**Files:**
- Modify: `frontend/src/views/CameraDetail.vue`
- Modify: `frontend/src/views/Alarms.vue`
- Modify: `frontend/src/utils/api.js`
- Modify: `frontend/src/stores/alarm.js`
- Modify: `frontend/src/utils/roiRealtime.js`

**Step 1: Write the failing test**

```javascript
test('formatRealtimeValue renders threshold range', () => {
  assert.equal(
    formatRealtimeThreshold({ threshold_min: 60, threshold_max: 80 }),
    '60 - 80'
  )
})
```

**Step 2: Run test to verify it fails**

Run: `node --test frontend/src/utils/roiRealtime.test.js`
Expected: FAIL because the formatting helper does not exist yet.

**Step 3: Write minimal implementation**

```javascript
export function formatRealtimeThreshold(item) {
  const min = item.threshold_min
  const max = item.threshold_max
  if (min == null && max == null) return '-'
  if (min == null) return `<= ${max}`
  if (max == null) return `>= ${min}`
  return `${min} - ${max}`
}
```

Then wire the page to:
- fetch `/api/cameras/{id}/roi-results` on mount
- open a WebSocket listener for `camera_roi_update`
- refresh snapshots every 500 ms while the page is visible and the camera is analyzing
- render severity-colored borders and realtime result cards
- show ROI fields in the alarm table

**Step 4: Run test to verify it passes**

Run: `node --test frontend/src/utils/roiRealtime.test.js`
Expected: PASS

**Step 5: Commit**

```bash
git add frontend/src/views/CameraDetail.vue frontend/src/views/Alarms.vue frontend/src/utils/api.js frontend/src/stores/alarm.js frontend/src/utils/roiRealtime.js frontend/src/utils/roiRealtime.test.js
git commit -m "feat: close realtime ROI display loop"
```

### Task 7: Verify the full closure

**Files:**
- Modify: `README.md`
- Test: `tests/test_indicator_meter_alarm.py`
- Test: `tests/test_indicator_meter_api.py`
- Test: `tests/test_alarm_flow.py`

**Step 1: Write the failing test**

```python
def test_roi_alarm_payload_contains_threshold_range_for_ui():
    ...
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_indicator_meter_alarm.py tests/test_indicator_meter_api.py tests/test_alarm_flow.py -v`
Expected: FAIL until the final payload shape is complete.

**Step 3: Write minimal implementation**

```python
# Finish any missing payload fields and update README verification notes.
```

**Step 4: Run test to verify it passes**

Run: `pytest tests/test_indicator_meter_alarm.py tests/test_indicator_meter_api.py tests/test_alarm_flow.py -v`
Expected: PASS

Run: `node --test frontend/src/utils/roiRealtime.test.js`
Expected: PASS

Run: `npm run lint`
Expected: PASS

**Step 5: Commit**

```bash
git add README.md tests/test_indicator_meter_alarm.py tests/test_indicator_meter_api.py tests/test_alarm_flow.py
git commit -m "docs: verify realtime ROI closure"
```
