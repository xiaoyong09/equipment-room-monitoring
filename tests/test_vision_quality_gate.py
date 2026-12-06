import json
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

from backend.core.vision_evaluation import evaluate_manifest
from backend.core.vision_quality_gate import evaluate_image_quality_gate, validate_quality_policy
from backend.models.model_registry import _build_visual_model_registration_gate
from scripts.append_vision_eval_sample import append_sample


ROOT = Path(__file__).resolve().parents[1]


def dataset(tmp_path, *, same_group=False, missing_metadata=False):
    samples = []
    for index in range(6):
        path = tmp_path / f"{index}.png"
        path.write_bytes(cv2.imencode(".png", np.full((12, 12, 3), index + 50, np.uint8))[1].tobytes())
        label = ("fire", "smoke", None)[index % 3]
        item = {"id": str(index), "image": path.name, "split": "test", "source": "field_deidentified",
                "room_type": "water_pump" if index < 3 else "power_distribution",
                "camera_id": "pump" if index < 3 else "power",
                "group_id": "one-video" if same_group else str(index),
                "annotations": [{"label": label, "bbox": [2, 2, 6, 6]}] if label else []}
        if missing_metadata:
            item.pop("group_id")
        samples.append(item)
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"samples": samples}), encoding="utf-8")
    return manifest


def predictor(frame):
    index = int(frame[0, 0, 0]) - 50
    label = ("fire", "smoke", None)[index % 3]
    return [{"label": label, "confidence": .9, "bbox": [2, 2, 8, 8]}] if label else []


def small_policy():
    policy = json.loads((ROOT / "docs/camera-first-pilot-quality-policy.json").read_text(encoding="utf-8"))
    for key in list(policy):
        if key.startswith("min_") and key not in {"min_precision", "min_recall"}:
            policy[key] = 1
    return policy


def test_evaluation_reports_room_label_and_capture_groups(tmp_path):
    report = evaluate_manifest(dataset(tmp_path), predictor, ["fire", "smoke"])
    assert report["evaluation_set"]["group_count"] == 6
    assert report["evaluation_set"]["camera_count"] == 2
    assert report["by_room_type"]["water_pump"]["by_label"]["smoke"]["recall"] == 1
    assert evaluate_image_quality_gate(report, small_policy())["ready"] is True
    # Real pilot policy must block six otherwise perfect images.
    policy = json.loads((ROOT / "docs/camera-first-pilot-quality-policy.json").read_text(encoding="utf-8"))
    assert evaluate_image_quality_gate(report, policy)["ready"] is False


def test_gate_blocks_frames_from_single_capture_group(tmp_path):
    report = evaluate_manifest(dataset(tmp_path, same_group=True), predictor, ["fire", "smoke"])
    policy = {**small_policy(), "min_groups": 2}
    gate = evaluate_image_quality_gate(report, policy)
    assert gate["ready"] is False
    assert "coverage.group_count" in gate["blocked_checks"]


def test_gate_blocks_missing_capture_metadata_and_minority_room_failure(tmp_path):
    report = evaluate_manifest(dataset(tmp_path, missing_metadata=True), predictor, ["fire", "smoke"])
    assert "coverage.capture_metadata" in evaluate_image_quality_gate(report, small_policy())["blocked_checks"]
    path = dataset(tmp_path)
    def miss_one_room(frame):
        return [] if int(frame[0, 0, 0]) == 54 else predictor(frame)
    report = evaluate_manifest(path, miss_one_room, ["fire", "smoke"])
    gate = evaluate_image_quality_gate(report, small_policy())
    assert "rooms.power_distribution.smoke.recall" in gate["blocked_checks"]


def test_evaluation_rejects_group_leakage_even_if_training_is_skipped(tmp_path):
    path = dataset(tmp_path, same_group=True)
    payload = json.loads(path.read_text())
    payload["samples"][0]["split"] = "train"
    path.write_text(json.dumps(payload))
    with pytest.raises(ValueError, match="crosses dataset splits"):
        evaluate_manifest(path, predictor, ["fire", "smoke"])


def test_import_preserves_field_group_metadata_and_rejects_cross_split_update(tmp_path):
    dataset(tmp_path)
    target = tmp_path / "imported/manifest.json"
    sample = append_sample(target, target.parent / "images", tmp_path / "0.png",
                           "site-1", "fire", "test", [2, 2, 6, 6], 0,
                           room_type="water_pump", camera_id="site-pump-1", group_id="session-1")
    assert sample["room_type"] == "water_pump"
    assert sample["camera_id"] == "site-pump-1"
    assert sample["group_id"] == "session-1"
    before = target.read_bytes()
    with pytest.raises(ValueError, match="crosses dataset splits"):
        append_sample(target, target.parent / "images", tmp_path / "1.png",
                      "site-2", "smoke", "validation", [2, 2, 6, 6], 0,
                      room_type="water_pump", camera_id="site-pump-1", group_id="session-1")
    assert target.read_bytes() == before


def test_failed_declared_gate_blocks_registry_despite_high_aggregate_metrics():
    metrics = {"precision": 1, "recall": 1, "mAP50": 1,
               "evaluation_set": {"sample_count": 100, "label_counts": {"fire": 100}},
               "gate": {"enabled": True, "ready": False, "blocked_checks": ["coverage.group_count"]}}
    gate = _build_visual_model_registration_gate({"labels": ["fire"], "metrics": metrics})
    assert next(item for item in gate["checks"] if item["key"] == "evaluation_quality_gate")["status"] == "fail"
    assert gate["ready"] is False


def test_cli_dry_run_cannot_pass_quality_policy(tmp_path):
    model = tmp_path / "model.pt"
    model.write_bytes(b"unused-dry-run-model")
    result = subprocess.run([sys.executable, "scripts/evaluate_visual_model.py", "--model", str(model),
                             "--model-name", "policy-test", "--dry-run", "--no-register",
                             "--output-root", str(tmp_path / "metrics"), "--quality-policy",
                             str(ROOT / "docs/camera-first-pilot-quality-policy.json")],
                            cwd=ROOT, capture_output=True, timeout=30)
    assert result.returncode == 1, result.stderr
    report = json.loads((tmp_path / "metrics/policy-test-metrics.json").read_text(encoding="utf-8"))
    assert report["gate"]["ready"] is False
    assert "real_manifest_evaluation" in report["gate"]["blocked_checks"]


@pytest.mark.parametrize("patch", [{"min_samples": 0}, {"min_recall": float("nan")}, {"min_precision": 1.1},
                                   {"required_labels": ["not-a-class"]}, {"require_field_samples": "false"}, {"typo": 1}])
def test_quality_policy_rejects_invalid_options(patch):
    with pytest.raises(ValueError):
        validate_quality_policy({**small_policy(), **patch})
