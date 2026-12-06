# Independent ROI Service Adapter

## Goal

Add an optional adapter from the equipment-room monitoring system to the
independent ROI recognition service used in the dual-project migration plan.

## Runtime Boundary

- Disabled by default.
- Enabled only when `ROI_RECOGNITION_SERVICE_URL` is configured.
- Calls the independent service through HTTP only.
- Does not import VisionOS modules.
- Does not share VisionOS database, config, data, logs, or runtime state.
- Does not replace the local equipment-room ROI detector pipeline.

## New APIs

```text
GET  /api/roi-recognition-service/status
POST /api/roi-recognition-service/preview
POST /api/cameras/{camera_id}/roi-recognition-service/preview
POST /api/cameras/{camera_id}/roi-recognition-service/preview-batch
```

`preview` forwards an ROI service request and returns the result without saving
camera config, ROI config, alarms, readings, or work orders.

The camera-scoped preview endpoint accepts `roi_type`, `roi_id`, `image_base64`,
and optional `overrides`. It finds the local ROI configuration, converts it to
the independent service `roi.v1` contract, and forwards the request without
modifying the camera.

The camera-scoped batch preview endpoint accepts one `image_base64` plus
`items`, where each item contains `roi_type`, `roi_id`, and optional
`overrides`. It converts all matching local ROI configs into a single
`roi.v1` batch request for side-by-side meter, indicator, and switch checks.

The frontend shared API layer exports:

- `roiRecognitionServiceApi.status()`
- `roiRecognitionServiceApi.preview(payload)`
- `cameraApi.previewExternalRoiRecognition(cameraId, payload)`
- `cameraApi.previewExternalRoiRecognitionBatch(cameraId, payload)`

The frontend reusable preview layer also includes:

- `frontend/src/utils/roiRecognitionServicePreview.js`
- `frontend/src/components/ExternalRoiServicePreviewPanel.vue`

The utility layer builds camera-scoped batch preview payloads from existing
meter, indicator, and switch ROI lists, then normalizes status and preview
responses for display. The Vue panel is intentionally standalone and is not yet
mounted into `CameraDetail.vue`, so the existing ROI edit/save page remains
unchanged until the page template can be wired safely.

The first UI entry is an isolated debug route:

```text
/cameras/{camera_id}/roi-recognition-preview
```

This route loads the camera config and current snapshot, then renders the
standalone preview panel. It does not call ROI save APIs, camera update APIs,
Copilot execute APIs, native ROI preview start/stop APIs, or any work-order /
alarm persistence path.

The preview page now supports both current camera snapshots and uploaded local
images. The panel exposes explicit single-ROI preview and batch preview actions.
Both actions remain read-only.

The camera detail page remains unchanged in this step so the existing ROI
editing and save workflow cannot be affected by the optional external service.

## Environment

```powershell
$env:ROI_RECOGNITION_SERVICE_URL = "http://127.0.0.1:9108"
$env:ROI_RECOGNITION_SERVICE_TIMEOUT_SECONDS = "3"
```

## Intended Use

Use this adapter for contract testing, side-by-side algorithm comparison, and
field pilot verification. Production camera processing should continue using the
existing local ROI engine until a separate acceptance step explicitly switches a
specific ROI workflow to the external service.

## Verification

Dual-project HTTP contract smoke:

```powershell
cd H:\设备机房监控系统
python .\scripts\smoke_roi_recognition_service_contract.py --start-service
```

External ROI service sample replay:

```powershell
cd H:\设备机房监控系统
python .\scripts\replay_external_roi_service_samples.py --start-service
```

The replay report includes an acceptance table with truth values, reserved
local-engine result fields, external-service result fields, error, and
acceptable status.

The latest generated smoke report is:

```text
docs/plans/2026-07-11-roi-service-contract-smoke-report.json
```

Frontend utility tests:

```powershell
cd H:\设备机房监控系统\frontend
node --test src/utils/roiRecognitionServicePreview.test.js
```

Backend syntax check:

```powershell
cd H:\设备机房监控系统
python -m py_compile backend\services\roi_recognition_client.py main.py tests\test_roi_recognition_service_client.py
```

Full backend pytest still requires the equipment-room OpenCV dependency
available to `main.py` imports. When `cv2` is not installed, keep using focused
compile checks and pure adapter tests for this isolated migration slice.
