"""Image evaluation gates with separate coverage and performance evidence."""

from __future__ import annotations

import math

from ..models.camera import normalize_room_type, normalize_visual_label


COUNT_KEYS = {
    "min_samples", "min_groups", "min_cameras", "min_negative_samples",
    "min_samples_per_label", "min_groups_per_label", "min_samples_per_room",
    "min_groups_per_room",
}
RATE_KEYS = {"min_precision", "min_recall"}


def validate_quality_policy(policy: dict) -> dict:
    if not isinstance(policy, dict) or policy.get("schema_version") != "vision-image-gate.v1":
        raise ValueError("Quality policy requires schema_version=vision-image-gate.v1")
    allowed = COUNT_KEYS | RATE_KEYS | {
        "schema_version", "name", "required_labels", "required_room_types",
        "require_field_samples", "require_capture_metadata",
    }
    if set(policy) - allowed:
        raise ValueError(f"Unknown quality policy options: {sorted(set(policy) - allowed)}")
    for key in COUNT_KEYS | RATE_KEYS:
        value = policy.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ValueError(f"Quality policy {key} must be a finite number")
        if key in COUNT_KEYS and (value < 1 or int(value) != value):
            raise ValueError(f"Quality policy {key} must be a positive integer")
        if key in RATE_KEYS and not 0 < value <= 1:
            raise ValueError(f"Quality policy {key} must be in (0, 1]")
    for key in ("require_field_samples", "require_capture_metadata"):
        if not isinstance(policy.get(key), bool):
            raise ValueError(f"Quality policy {key} must be a boolean")
    labels = policy.get("required_labels")
    rooms = policy.get("required_room_types")
    if not isinstance(labels, list) or not labels or any(normalize_visual_label(label) is None for label in labels):
        raise ValueError("Quality policy requires supported labels")
    if not isinstance(rooms, list) or not rooms or any(normalize_room_type(room) == "custom" for room in rooms):
        raise ValueError("Quality policy requires explicit room types")
    return {
        **policy,
        "required_labels": sorted({normalize_visual_label(label) for label in labels}),
        "required_room_types": sorted({normalize_room_type(room) for room in rooms}),
    }


def evaluate_image_quality_gate(metrics: dict, policy: dict) -> dict:
    policy = validate_quality_policy(policy)
    checks = []

    def check(key, actual, threshold, passed):
        checks.append({"key": key, "actual": actual, "threshold": threshold, "passed": bool(passed)})

    def minimum(key, data, field, threshold):
        actual = data.get(field)
        valid = isinstance(actual, (int, float)) and not isinstance(actual, bool) and math.isfinite(actual)
        check(key, actual, threshold, valid and actual >= threshold)

    check("real_manifest_evaluation", metrics.get("evaluation_method"), "manifest_predictions_iou_matching",
          metrics.get("evaluation_method") == "manifest_predictions_iou_matching" and not metrics.get("dry_run", False))
    dataset = metrics.get("evaluation_set") or {}
    for threshold, field in (
        ("min_samples", "sample_count"), ("min_groups", "group_count"),
        ("min_cameras", "camera_count"), ("min_negative_samples", "negative_sample_count"),
    ):
        minimum(f"coverage.{field}", dataset, field, policy[threshold])
    if policy["require_field_samples"]:
        check("coverage.field_samples", dataset.get("field_sample_count"), dataset.get("sample_count"),
              dataset.get("sample_count", 0) > 0 and dataset.get("field_sample_count") == dataset.get("sample_count"))
    if policy["require_capture_metadata"]:
        check("coverage.capture_metadata", dataset.get("metadata_complete_count"), dataset.get("sample_count"),
              dataset.get("sample_count", 0) > 0 and dataset.get("metadata_complete_count") == dataset.get("sample_count"))

    def label_checks(prefix, summary):
        for label in policy["required_labels"]:
            row = (summary.get("by_label") or {}).get(label) or {}
            minimum(f"{prefix}.{label}.samples", row, "sample_count", policy["min_samples_per_label"])
            minimum(f"{prefix}.{label}.groups", row, "group_count", policy["min_groups_per_label"])
            for metric in ("precision", "recall"):
                minimum(f"{prefix}.{label}.{metric}", row, metric, policy[f"min_{metric}"])

    label_checks("labels", metrics)
    for room in policy["required_room_types"]:
        row = (metrics.get("by_room_type") or {}).get(room) or {}
        minimum(f"rooms.{room}.samples", row, "sample_count", policy["min_samples_per_room"])
        minimum(f"rooms.{room}.groups", row, "group_count", policy["min_groups_per_room"])
        # A dominant good class/room must never hide a failed minority class.
        label_checks(f"rooms.{room}", row)

    return {
        "schema_version": "vision-image-gate.v1",
        "enabled": True,
        "ready": all(item["passed"] for item in checks),
        "policy": policy,
        "checks": checks,
        "blocked_checks": [item["key"] for item in checks if not item["passed"]],
        "scope": "image_replay_only",
        "limitations": ["Passing this gate does not establish event recall, notification latency or false alarms per camera-hour."],
    }
