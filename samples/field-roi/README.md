# Field ROI Sample Set

This directory contains anonymized ROI sample images for smoke-level replay tests.
The images are synthetic cabinet-style crops that avoid site-identifying content while
preserving the visual properties needed by the lightweight ROI detectors.

## Manifest Schema

`manifest.json` uses `schema_version: 1` and contains a `samples` list.
Each sample includes:

- `id`: stable sample identifier.
- `roi_type`: one of `indicator`, `meter`, `switch`, `water_leak`.
- `challenge_tags`: coverage tags describing which field condition this sample exercises.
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

The report includes:

- per-sample recognition output
- a meter error report with absolute error, full-scale error percent, and failure reason
- a state accuracy report for indicator / switch / water_leak samples
- a coverage summary showing present challenge tags and missing recommended tags

The current sample set is still a smoke-level baseline. If the coverage summary reports
missing tags such as `glare`, `occlusion`, or `low_light`, that is a signal to add the next
round of de-identified field samples rather than an automatic replay failure.

Recommended coverage tags now include field challenge and cabinet context:

- `glare`, `occlusion`, `low_light`, `view_angle`
- `cabinet_type_power_distribution`, `cabinet_type_pump_control`

When importing real field crops, include the cabinet type and challenge condition in
`--challenge-tags` so the coverage summary can show which gaps are closed.

To append a real de-identified field ROI image into this replay set without editing
`manifest.json` by hand, use:

```powershell
python .\scripts\append_field_roi_sample.py `
  --source-image C:\field\redacted\switch_auto_001.png `
  --sample-id switch-field-001 `
  --roi-type switch `
  --expected-state auto `
  --template-sample-id switch-selector-auto `
  --challenge-tags fixed_camera,label_nearby,field_deidentified
```

For `water_leak` samples, also provide `--baseline-image` so the replay set stores a paired
dry baseline.

If the field team has multiple samples ready at once, use the batch importer:

```powershell
python .\scripts\append_field_roi_samples_batch.py `
  --batch-file .\samples\field-roi\field-roi-batch.example.json
```

The batch file should contain an `items` list. Each item mirrors the single-sample CLI fields
such as `source_image`, `sample_id`, `roi_type`, `expected_state`, `template_sample_id`,
`challenge_tags`, and optional `baseline_image`.

The batch importer also returns a short import summary:

- `imported_sample_ids`
- `new_challenge_tags`
- `remaining_coverage_gaps`
- `coverage_gap_hints`
- `sample_pool_quality`

This makes it easier to see whether the newly imported field samples actually reduced the
current coverage gaps.

The importer rejects a source image whose `source_sha256` already exists under another
sample id. If the duplicate is intentional after manual review, pass
`--allow-duplicate-source` on the single or batch importer.

For a governance-only check without running replay, use:

```powershell
python .\scripts\field_roi_coverage_summary.py `
  --manifest .\samples\field-roi\manifest.json `
  --output-dir .\logs\field-roi-coverage
```

The coverage report now includes:

- recommended tag gap hints for the next import batch
- duplicate `source_sha256` groups
- de-identification metadata issues for samples imported with `source: field_roi_deidentified`

The repo now includes a small deterministic generator for challenge variants:

```powershell
python .\scripts\generate_field_roi_challenge_samples.py
```

It refreshes the current synthetic challenge samples for:

- indicator glare
- indicator low light
- indicator occlusion
- meter glare
- meter low light
- meter blue pointer
- meter digital seven-segment display
- meter digital decimal point
- switch occlusion
- switch glare
- switch label nearby
- water shadow change
- water low light
- water glare
