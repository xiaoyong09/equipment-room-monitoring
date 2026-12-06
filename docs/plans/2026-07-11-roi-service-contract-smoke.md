# ROI Service Contract Smoke Test

## Purpose

Verify the dual-project ROI recognition contract without real cameras and
without writing business data.

The smoke test:

- starts or targets the independent VisionOS ROI recognition service
- builds requests through the equipment-room adapter
- sends one batch request covering meter, indicator, and switch ROI types
- uses a synthetic PGM image instead of camera snapshots
- writes no camera, ROI, alarm, reading, work-order, database, config, or log
  state

## Script

```text
H:\设备机房监控系统\scripts\smoke_roi_recognition_service_contract.py
```

## Recommended Local Run

Run from the equipment-room project root. This starts the VisionOS ROI service
in a temporary subprocess on a free local port:

```powershell
python .\scripts\smoke_roi_recognition_service_contract.py --start-service
```

With the bundled Codex Python runtime:

```powershell
& "C:\Users\Administrator\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe" .\scripts\smoke_roi_recognition_service_contract.py --start-service
```

Optional JSON report:

```powershell
python .\scripts\smoke_roi_recognition_service_contract.py --start-service --report .\docs\plans\roi-service-contract-smoke-report.json
```

## Run Against An Existing Service

```powershell
$env:ROI_RECOGNITION_SERVICE_URL = "http://127.0.0.1:9108"
python .\scripts\smoke_roi_recognition_service_contract.py
```

## Pass Criteria

- `/health` returns `ok=true`
- batch response returns `ok=true`
- exactly three result items are returned
- meter ROI returns `state=high`
- indicator ROI returns `state=on`
- switch ROI returns `state=auto`
- response has no item errors

## Isolation Boundary

The script imports only the equipment-room adapter:

```text
backend.services.roi_recognition_client
```

It does not import VisionOS Python modules. When `--start-service` is used, the
VisionOS service is launched as a separate process and is contacted through HTTP
only.
