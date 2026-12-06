# External ROI Service Replay

## Goal

Replay ROI sample manifests through the independent VisionOS ROI recognition
service while keeping the equipment-room project isolated.

This is the next step after the basic HTTP contract smoke test. The smoke test
proves the service contract is reachable; this replay script gives us a
repeatable acceptance harness for synthetic images now and real field snapshots
later.

## Files

```text
scripts/replay_external_roi_service_samples.py
scripts/import_external_roi_service_samples.py
scripts/export_external_roi_service_manifest_from_field_roi.py
samples/external-roi-service/manifest.json
samples/external-roi-service/synthetic-control-panel.pgm
samples/external-roi-service/field-roi-spec.example.json
```

## Recommended Run

From the equipment-room project root:

```powershell
python .\scripts\replay_external_roi_service_samples.py --start-service
```

With the bundled Codex Python runtime:

```powershell
& "C:\Users\Administrator\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe" .\scripts\replay_external_roi_service_samples.py --start-service
```

The script writes:

```text
logs/external-roi-service-replay/external-roi-service-replay-report.json
logs/external-roi-service-replay/external-roi-service-replay-report.md
```

## Run Against Existing Service

```powershell
$env:ROI_RECOGNITION_SERVICE_URL = "http://127.0.0.1:9108"
python .\scripts\replay_external_roi_service_samples.py
```

## Import Field Images

Use this when historical screenshots or hand-cropped field images become
available:

```powershell
python .\scripts\import_external_roi_service_samples.py `
  --source-dir .\field-images `
  --roi-spec .\samples\external-roi-service\field-roi-spec.example.json `
  --output-dir .\samples\external-roi-service\field-import
```

Then replay the generated manifest:

```powershell
python .\scripts\replay_external_roi_service_samples.py `
  --start-service `
  --manifest .\samples\external-roi-service\field-import\manifest.json
```

## Export Existing Field ROI Manifests

Use this when the equipment-room project already has ROI sample manifests under
`samples/field-roi`:

```powershell
python .\scripts\export_external_roi_service_manifest_from_field_roi.py `
  --source-manifest .\samples\field-roi\site-field5-20260601\manifest.json `
  --output-dir .\samples\external-roi-service\site-field5-export-cropped `
  --sample-set external-roi-service-site-field5-20260601-cropped `
  --crop-roi-images
```

The export path:

- keeps only `meter`, `indicator`, and `switch`
- skips unsupported multi-frame or missing optional assets
- copies images into a replay-only directory
- optionally crops each ROI into its own image and resets ROI bounds to `0,0`
- keeps the source manifest/sample/ROI IDs in metadata
- writes `conversion-report.json` and `conversion-report.md`

`--crop-roi-images` is recommended for real field photos because large full
camera frames can make the external service batch request slow or timeout.

## Local Vs External Comparison

When OpenCV is available in the equipment-room Python runtime, include the local
engine result in the same acceptance report:

```powershell
python .\scripts\replay_external_roi_service_samples.py `
  --start-service `
  --include-local `
  --per-sample `
  --manifest .\samples\external-roi-service\manifest.json `
  --output-dir .\logs\external-roi-service-replay-compare
```

The external service result remains the pass/fail source for this replay. Local
engine failures are recorded in `local_result` so unsupported image formats or
legacy local replay limitations do not hide external service acceptance status.

`--per-sample` is recommended for real field sets. One slow or failing ROI then
becomes a row-level error instead of blocking the whole report.

## Manifest Shape

```json
{
  "schema_version": 1,
  "sample_set": "external-roi-service-synthetic-v1",
  "samples": [
    {
      "id": "synthetic-meter-high",
      "roi_type": "meter",
      "image": "synthetic-control-panel.pgm",
      "roi": {
        "id": "synthetic-meter-high",
        "x": 0,
        "y": 0,
        "width": 4,
        "height": 4
      },
      "expected": {
        "state": "high"
      }
    }
  ]
}
```

## Acceptance Boundary

- Uses HTTP only.
- Imports the equipment-room adapter, not VisionOS modules.
- Does not write camera, ROI, alarm, reading, work-order, database, config, or
  log state.
- Uses synthetic PGM images by default.
- Can later be pointed at anonymized JPEG/PNG field snapshots without changing
  the service contract.

## Current Limitation

OpenCV/numpy/Pillow are now available in the bundled runtime. Synthetic replay
passes, and field-image replay now exposes real algorithm gaps instead of only
contract gaps.

Current `site-field5` cropped compare result after the OCR, panel-pointer, and
indicator glare pass:

- external service: `10 / 10` passed
- local equipment-room replay: `10 / 10` passed
- external now passes: dark LCD voltage, wide dark LCD energy value, red LED
  controller value, panel voltmeter, glare/view-angle indicators, and selector
  switch `Ux`
- service errors: `0`

Current main `samples/field-roi/manifest.json` export result:

- source samples: `27`
- external-service-compatible exported samples: `20`
- skipped by design: blink multi-frame indicator, water leak samples, and one
  missing optional red-char-window asset
- external service compare result: `20 / 20` passed
- local equipment-room replay result in the same report: `20 / 20` passed
- service errors: `0`

Implemented migration slices:

1. dark LCD / wide digit field backend parity for the external service
2. red LED controller window backend parity for the external service
3. large analog ROI timeout mitigation in the external service
4. local panel-pointer HoughLinesP shape compatibility guard
5. Unicode-safe sample loading for local replay and pointer replay tests
6. strong colored glare-core rescue for lit indicator recognition
7. full-frame digital display export guard for relative `digital_display_crop_*`
8. red/green LED segment field v2 OCR parity through an isolated pure-algorithm
   copy inside the VisionOS ROI service

Next algorithm priority from this report:

1. collect more on/off indicator samples around `site5-img5-normal-power-green-on`
2. add more field manifests before enabling any external runtime authority
3. add multi-frame blink replay support if external indicator blink acceptance
   becomes a requirement
4. keep `external` runtime mode disabled until compare-mode field acceptance
   stays stable on more samples
