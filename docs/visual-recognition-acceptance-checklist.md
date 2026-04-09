# Visual Recognition Acceptance Checklist

## Automated Evidence

- `visual_model_name` is configured in runtime config.
- `visual_model_path` points to an existing model file.
- `visual_model_metrics_path` points to the latest metrics JSON when evaluation has been run.
- Latest reviewed annotation export exists under `data/annotation-exports`.
- Site acceptance report includes:
  - model name
  - model path
  - metrics path
  - latest dataset export path

## Manual Validation

1. Use a real camera feed and confirm the target class appears in a realistic scene.
2. Verify the active model is the one expected for this site.
3. Confirm the latest metrics file matches the active model version.
4. Review at least one recent exported dataset directory and confirm:
   - reviewed images are present
   - YOLO label files are present
   - `data.yaml` uses the canonical labels
5. Confirm at least one sample can be captured from the camera detail page into the annotation queue.
6. Confirm at least one reviewed annotation item can be exported into a dataset bundle.
7. If a smoke/fire/water demo clip is available, verify the resulting alarm type matches the canonical label.

## Exit Criteria

- Automated checks are green.
- Manual steps 1-7 are signed off.
- Residual limitations are documented if the current model only covers part of the intended class set.
