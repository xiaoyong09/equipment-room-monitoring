# Realtime ROI Closure Design

## Overview
Build a realtime ROI processing closure for camera detail pages so operators can see the latest indicator and meter analysis results without manual refresh. The closure must link ROI configuration, frame analysis, realtime UI updates, abnormality highlighting, and enriched alarm content in one flow.

## Goals
- Show the latest ROI analysis results in the camera detail page while analysis is running.
- Highlight abnormal ROI regions on the latest snapshot with severity-specific colors.
- Enrich ROI alarms with ROI name, current value, threshold range, and severity.
- Keep the end-to-end display target within 500 ms for the single-node LAN deployment scenario.
- Refresh ROI data automatically with no manual action from the operator.

## Non-Goals
- Historical ROI trend storage and querying.
- Streaming full video frames through WebSocket.
- Multi-node synchronization or hard realtime guarantees across unstable networks.

## Current State
- `backend/core/video_processor.py` already evaluates indicator and meter ROI thresholds and emits lightweight detection objects.
- `backend/services/camera_service.py` already passes indicator and meter ROI configuration into the AI engine.
- `main.py` already exposes camera snapshot and stats endpoints and broadcasts alarm events through `/ws`.
- `frontend/src/views/CameraDetail.vue` already supports ROI drawing and snapshot overlay rendering, but it does not consume realtime ROI result payloads.
- Alarm cooldown keys are coarse and can collapse multiple ROI alarms from the same camera into one logical event.

## Architecture
Use a mixed realtime approach:
- Keep snapshots on HTTP and refresh them on a 500 ms interval only while the detail page is visible and the camera is analyzing.
- Push ROI analysis results through the existing WebSocket channel as lightweight JSON events.
- Store the latest ROI analysis state in memory on the backend so the detail page can fetch an immediate baseline before the next WebSocket event arrives.

This keeps the payload small, reuses the existing transport, and avoids rewriting the snapshot path into a streaming protocol.

## Data Model
Introduce a normalized ROI realtime payload shared between backend and frontend:

```json
{
  "camera_id": "cam-1",
  "roi_id": "meter-1",
  "roi_name": "1号电流表",
  "roi_type": "meter",
  "value": 87.5,
  "display_value": "87.5 A",
  "state": "over_max",
  "threshold_min": 60.0,
  "threshold_max": 80.0,
  "is_abnormal": true,
  "severity": "error",
  "analyzed_at": "2026-04-06T16:00:00+08:00",
  "latency_ms": 180
}
```

`severity` values:
- `normal`
- `warning`
- `error`
- `critical`

## Backend Design

### Video Processor
- Extend ROI evaluation so indicator and meter detections are converted into normalized realtime result objects.
- Track the latest ROI results for every processed frame, including analyzed timestamp and latency.
- Compute severity from abnormality magnitude:
  - Meter ROI: derive severity from how far the reading is outside the configured threshold range.
  - Indicator ROI: derive severity from abnormal streak count so one noisy frame does not immediately produce the strongest highlight.
- Keep a `latest_roi_results` snapshot on the processor for low-latency reads.

### Camera Service
- Maintain a per-camera cache of the latest ROI results.
- Expose helpers to fetch the latest ROI results for a camera and to consume processor callbacks when new ROI results arrive.
- Broadcast a new WebSocket event such as `camera_roi_update` whenever a camera produces a fresh ROI result set.

### FastAPI Layer
- Add `GET /api/cameras/{camera_id}/roi-results` so the detail page can fetch the latest baseline state on mount.
- Reuse `/ws` for incremental ROI result updates.
- Keep alarm events and ROI result updates as separate message types so frontend handling stays explicit.

### Alarm Enrichment
- Extend alarm creation for ROI abnormalities so each alarm includes:
  - ROI name
  - ROI type
  - current value
  - threshold minimum and maximum
  - severity
- Update the cooldown key to include `roi_id` so different ROI regions on the same camera do not suppress each other.
- Preserve the existing camera-level abnormal alarm type while storing richer ROI details inside `alarm.data`.

## Frontend Design

### Camera Detail Page
- Fetch the latest camera data, stats, snapshot, and ROI result baseline on mount.
- Open the shared WebSocket channel and listen for `camera_roi_update` events matching the current camera.
- Refresh snapshots every 500 ms only when:
  - the route is active
  - the page is visible
  - the camera status is `analyzing`
- Render all ROI regions on the snapshot.
- Color borders by severity:
  - `normal`: cyan
  - `warning`: yellow
  - `error`: orange
  - `critical`: red
- Add a realtime ROI result panel grouped by `indicator` and `meter`, showing:
  - ROI name
  - current value
  - threshold range
  - severity/status
  - analyzed time
  - latency
- Support two-way focus:
  - clicking a result row highlights the matching ROI on the image
  - clicking an ROI border highlights the matching row

### Alarm List
- Surface ROI name, current value, threshold range, and severity from `alarm.data`.
- Keep the existing list view, but enrich the source detail so operators can decide severity without leaving the alarm page.

## Data Flow
1. Camera frame is captured.
2. `VideoProcessor` evaluates meter and indicator ROIs.
3. Processor normalizes ROI results and stores the latest snapshot.
4. Processor invokes the camera service callback with the new realtime ROI result set.
5. `CameraService` caches the new payload and asks the WebSocket manager to broadcast `camera_roi_update`.
6. The detail page receives the event and updates the ROI panel and border colors immediately.
7. If any ROI result is abnormal, the alarm path creates an enriched alarm with ROI details.
8. Alarm list updates through the existing alarm fetch flow and realtime alarm broadcasts.

## Error Handling
- If snapshot refresh fails, keep the last successful image and continue receiving ROI result updates.
- If WebSocket disconnects, show the last known ROI result state and allow the page to reconnect on the next load or socket reconnect path.
- If no ROI result is available yet for a configured ROI, display it as `waiting` instead of marking it abnormal.
- If a processor restarts, the first `GET /roi-results` response may be empty and should be treated as a valid warm-up state.

## Performance and Latency
- Do not push snapshot binaries over WebSocket.
- Keep WebSocket messages limited to ROI metadata and values.
- Refresh snapshots on demand only for the active detail page.
- Attach `analyzed_at` and `latency_ms` to every ROI result so frontend verification can measure whether the typical path stays below the 500 ms target.

## Testing and Verification
- Backend tests:
  - ROI result normalization and severity classification.
  - Latest ROI result fetch endpoint.
  - ROI alarm payload includes name, value, threshold, and severity.
  - Cooldown key includes `roi_id`.
- Frontend tests:
  - Realtime helper logic for severity styling and row ordering.
  - Manual verification of WebSocket-driven updates and snapshot auto-refresh.
- End-to-end verification:
  - Configure multiple ROI regions on one camera.
  - Trigger normal, warning, and critical cases.
  - Confirm snapshot border color, ROI panel state, and alarm payload stay consistent.
