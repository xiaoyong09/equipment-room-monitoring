# Copilot ROI Schema And Rollout Plan

## Goal

Unify VisionOS Enterprise and the equipment-room monitoring system around one
ROI Copilot output shape while keeping persistence and alarm switching guarded.

## Unified Copilot Output

```json
{
  "schema_version": "copilot.roi.v1",
  "local_roi_config": {
    "roi_type": "meter",
    "roi": {}
  },
  "external_roi_service_config": {
    "schema_version": "roi.v1",
    "roi_type": "meter",
    "config": {
      "type": "meter",
      "algorithm_profile": "equipment_room"
    }
  },
  "preview_request_payload": {
    "image_base64": "",
    "items": []
  },
  "risk_hints": [
    "OpenCV is required for calibrated digital meter recognition.",
    "External recognition must stay in compare mode until accepted."
  ]
}
```

## Recognition Config Mapping

- `meter`: include `meter_type`, scale, threshold, digital display crop,
  decimal constraints, pointer calibration, HSV needle range, and OCR backend.
- `indicator`: include HSV range, brightness threshold, normal state, and alarm
  semantics.
- `switch`: include states, normal state, detect mode, center, angle or endpoint
  calibration.

## Rollout Field

Each ROI may later carry:

```json
{
  "recognition_backend": "local"
}
```

Allowed values:

- `local`: current default; local equipment-room engine produces runtime result
  and alarms.
- `compare`: local engine remains authoritative; external service result is
  recorded only for comparison and acceptance.
- `external`: external service result becomes authoritative for that ROI.

## External Mode Gate

`external` mode must require all of these:

- external service health is `ok=true`
- `ready_for_calibrated_roi=true` for calibrated meter/indicator/switch ROIs
- continuous stable result count reaches configured `N`
- value error is below the ROI threshold for meter samples
- state accuracy is acceptable for indicator/switch samples
- operator has confirmed the specific ROI
- rollback target is still `local`

## Current Implementation Status

- Implemented: external preview route and panel.
- Implemented: contract smoke and synthetic sample replay.
- Implemented: report fields reserve local vs external comparison.
- Not yet implemented: persisted `recognition_backend` field.
- Not yet implemented: runtime compare mode.
- Not yet implemented: external authoritative alarm path.

## Next Safe Implementation Slice

1. Add `recognition_backend` to ROI draft/config schemas with default `local`.
2. Add UI display only, no runtime behavior change.
3. Add compare-mode runtime shadow call and report only.
4. Add acceptance checks.
5. Add guarded external mode behind operator confirmation.
