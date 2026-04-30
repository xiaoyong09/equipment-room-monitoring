# Field ROI Sample Set

This directory contains anonymized ROI sample images for smoke-level replay tests.
The images are synthetic cabinet-style crops that avoid site-identifying content while
preserving the visual properties needed by the lightweight ROI detectors.

## Manifest Schema

`manifest.json` uses `schema_version: 1` and contains a `samples` list.
Each sample includes:

- `id`: stable sample identifier.
- `roi_type`: one of `indicator`, `meter`, `switch`, `water_leak`.
- `image` or `frames`: PNG path relative to this directory.
- `baseline_image`: required for `water_leak` samples.
- `roi`: detector configuration and crop rectangle.
- `expected`: expected state and optional expected numeric value/tolerance.

The replay command is:

```powershell
python .\scripts\replay_roi_samples.py `
  --manifest .\samples\field-roi\manifest.json `
  --output-dir .\logs\roi-sample-replay
```

The report includes per-sample recognition output and a meter error report with
absolute error, full-scale error percent, and failure reason.
