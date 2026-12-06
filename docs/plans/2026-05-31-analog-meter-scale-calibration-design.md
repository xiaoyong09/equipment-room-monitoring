# Analog Meter Scale Calibration Design

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add a field-friendly analog meter scale configuration block that lets operators describe linear dial tick structure and auto-generate `angle_calibration_points`.

**Architecture:** Extend analog meter ROI config with a small optional `scale_calibration` group for linear dials only. Keep pointer detection unchanged; use the new fields only to generate or refresh `angle_calibration_points`, so this feature improves value mapping accuracy without destabilizing the existing pointer backend logic.

**Tech Stack:** Vue 3, Element Plus, existing ROI config utilities, Python dataclass camera config, existing meter replay tests.

---

## Scope

- First version only supports `analog` meters with linear scales.
- Focus on round pressure / vacuum style dials first, but keep the data model generic enough for other linear analog dials.
- Do not replace manual `angle_calibration_points`; instead provide a fast way to generate them.

## UX

In the analog meter editor, add a compact "刻度设置" block with:

- `启用刻度生成`
- `大格数`
- `每大格小格数`
- `每大格值`
- `起始角`
- `终止角`
- `一键生成标定点`

Optional computed preview text:

- `总小格数`
- `满量程值`
- `预计生成点数`

Behavior:

- Operators fill the linear scale structure.
- Clicking "一键生成标定点" replaces `angle_calibration_points` with evenly spaced points from start angle to end angle.
- It does not alter ROI box or pointer HSV.
- It should also update `scale_max` if the generated full-scale value differs and the user is using the generated linear model.

## Data Model

Add optional meter fields:

- `scale_calibration_enabled: bool`
- `scale_major_divisions: int`
- `scale_minor_per_major: int`
- `scale_value_per_major: float`

These fields are stored with meter ROI config and round-tripped through frontend/backend payloads.

## Generation Logic

For a linear dial:

- total major divisions = `scale_major_divisions`
- full-scale value = `scale_min + scale_major_divisions * scale_value_per_major`
- generated points:
  - count = `scale_major_divisions + 1`
  - angle step = `(angle_max - angle_min) / scale_major_divisions`
  - value step = `scale_value_per_major`

Generate point `i`:

- angle = `angle_min + angle_step * i`
- value = `scale_min + scale_value_per_major * i`

If divisions <= 0, do not generate.

## Testing

- Frontend unit tests:
  - payload keeps new scale calibration fields
  - generator creates expected points for a linear 0-2.5 MPa dial
- Backend config roundtrip tests:
  - dataclass persists new fields
- Existing analog replay tests must remain green

## Notes

- This feature improves mapping precision, not raw pointer detection.
- Nonlinear dials still need manual `angle_calibration_points`.
