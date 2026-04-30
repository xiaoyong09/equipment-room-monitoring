# Visual Recognition Acceptance Checklist

## Automated Evidence

- `visual_model_name` is configured in runtime config.
- `visual_model_path` points to an existing model file.
- `fire_smoke_model_path` points to an existing dedicated fire/smoke model file when any site camera enables `fire` or `smoke`.
- `visual_model_metrics_path` points to the latest metrics JSON when evaluation has been run.
- Latest reviewed annotation export exists under `data/annotation-exports`.
- Site acceptance report includes:
  - model name
  - model path
  - metrics path
  - latest dataset export path

## Task-Specific Acceptance Targets

### Fire / Smoke / Water

- `precision`
- `recall`
- `false_alarm_rate_per_8h`
- `first_alarm_latency_seconds`
- record per-camera fire/smoke calibration values:
  - `fire_confirmation_frames`
  - `smoke_confirmation_frames`
  - `fire_min_area_ratio`
  - `smoke_min_area_ratio`
- for water-leak ROI cameras, record:
  - `water_confirmation_frames`
  - ROI name
  - `diff_threshold`
  - `change_ratio_threshold`
  - `baseline_captured_at`

### Indicator State

- `state_classification_accuracy`
- `continuous_stability_runs`
- `alarm_description_matches_site_semantics`

### Meter Reading

- `mean_absolute_error`
- `full_scale_error_percent`
- mean absolute error should be recorded alongside the engineering unit
- `reading_unit_matches_scene_template`

### Switch Position

- `state_classification_accuracy`
- `confusion matrix`
- `normal_state_deviation_description`

## Manual Validation

1. Use a real camera feed and confirm the target class or ROI state appears in a realistic scene.
2. Verify the active model is the one expected for this site.
3. For any camera with `fire` or `smoke` enabled, verify the dedicated fire/smoke model path is configured and reachable.
4. Confirm the latest metrics file matches the active model version.
5. Review at least one recent exported dataset directory and confirm:
  - reviewed images are present
  - YOLO label files are present
  - `data.yaml` uses the canonical labels
6. Confirm at least one sample can be captured from the camera detail page into the annotation queue.
7. Confirm at least one reviewed annotation item can be exported into a dataset bundle.
8. For scene-template ROI checks, verify the report records scene name, cabinet name, ROI name, current state, and expected normal state.
9. For fire/smoke cameras, record the initial calibration baseline used on site, including confirmation frames and minimum area ratio.
10. For every water-risk camera using water-leak ROI mode:
  - save the ROI geometry first
  - capture a dry baseline while the floor is confirmed dry
  - confirm the ROI shows a captured baseline status with no missing/shape-mismatch warning
  - present a wet sample and verify the water alarm triggers within the configured confirmation window
  - remove the wet sample and verify the ROI returns to dry after recovery confirmation
11. If any water-leak ROI reports a missing baseline file or baseline size mismatch, do not sign off until the baseline is recaptured or the stale baseline is cleared.

## Exit Criteria

- Automated checks are green.
- Manual steps 1-11 are signed off.
- Fire / Smoke / Water, Indicator State, Meter Reading, and Switch Position all use their own acceptance metrics.
- Residual limitations are documented if the current model only covers part of the intended class set.
