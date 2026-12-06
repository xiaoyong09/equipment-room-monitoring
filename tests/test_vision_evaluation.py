import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from backend.core.vision_evaluation import evaluate_manifest
from scripts.append_vision_eval_sample import append_sample


def manifest(tmp_path):
    samples = []
    for index, annotations in enumerate(([{"label": "fire", "bbox": [2, 2, 6, 6]}], [],
                                         [{"label": "fire", "bbox": [2, 2, 6, 6]}])):
        _, image = cv2.imencode(".png", np.full((12, 12, 3), index + 50, np.uint8))
        (tmp_path / f"{index}.png").write_bytes(image.tobytes())
        samples.append({"id": str(index), "image": f"{index}.png", "split": "test", "annotations": annotations})
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps({"samples": samples}), encoding="utf-8")
    return path


def test_evaluation_uses_each_selected_image_and_counts_duplicates_negatives_and_misses(tmp_path):
    path = manifest(tmp_path)
    seen = []
    def predictor(frame):
        seen.append(int(frame[0, 0, 0]))
        return ([{"label": "fire", "confidence": .9, "bbox": [2, 2, 8, 8]},
                 {"label": "fire", "confidence": .8, "bbox": [2, 2, 8, 8]}] if seen[-1] == 50 else
                [{"label": "fire", "confidence": .7, "bbox": [2, 2, 8, 8]}] if seen[-1] == 51 else [])
    result = evaluate_manifest(path, predictor, ["fire", "smoke"])
    assert seen == [50, 51, 52]
    assert result["precision"] == pytest.approx(1 / 3)
    assert result["recall"] == .5
    assert result["by_label"]["fire"]["AP50"] == .5
    assert result["by_label"]["smoke"]["recall"] is None
    assert result["evaluation_set"]["negative_sample_count"] == 1
    assert result["sample_results"][2]["false_negative"] == 1
    assert len(result["evaluation_set"]["manifest_sha256"]) == 64


def test_training_images_are_excluded_and_empty_split_fails(tmp_path):
    path = manifest(tmp_path)
    data = json.loads(path.read_text())
    data["samples"][0]["split"] = "train"
    path.write_text(json.dumps(data))
    result = evaluate_manifest(path, lambda frame: [], ["fire"])
    assert result["evaluation_set"]["sample_count"] == 2
    assert result["evaluation_set"]["skipped_count"] == 1
    with pytest.raises(ValueError, match="No evaluation"):
        evaluate_manifest(path, lambda frame: [], ["fire"], split="validation")


def test_duplicate_images_and_missing_annotations_fail_instead_of_inflating_scores(tmp_path):
    path = manifest(tmp_path)
    data = json.loads(path.read_text())
    data["samples"][1]["image"] = "0.png"
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="Duplicate"):
        evaluate_manifest(path, lambda frame: [], ["fire"])
    data["samples"][1]["image"] = "1.png"
    del data["samples"][0]["annotations"]
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="annotations"):
        evaluate_manifest(path, lambda frame: [], ["fire"])


def test_out_of_frame_annotations_fail_and_aliases_are_matched(tmp_path):
    path = manifest(tmp_path)
    data = json.loads(path.read_text())
    data["samples"][0]["annotations"][0]["label"] = "water"
    path.write_text(json.dumps(data))
    result = evaluate_manifest(path, lambda frame: [{"label": "water_leak", "confidence": .9, "bbox": [2, 2, 8, 8]}], ["water"])
    assert result["by_label"]["water_leak"]["true_positive"] == 1
    data["samples"][0]["annotations"][0]["bbox"] = [2, 2, 100, 6]
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="outside"):
        evaluate_manifest(path, lambda frame: [], ["water"])


def test_field_import_scales_boxes_with_image_and_allows_explicit_negatives(tmp_path):
    _, encoded = cv2.imencode(".png", np.full((100, 200, 3), 80, np.uint8))
    source = tmp_path / "source.png"
    source.write_bytes(encoded.tobytes())
    sample = append_sample(tmp_path / "manifest.json", tmp_path / "images", source,
                           "field-1", "fire", "test", [20, 10, 40, 30], 100)
    assert sample["annotations"][0]["bbox"] == [10, 5, 20, 15]
    assert sample["image_size"] == [100, 50]
    with pytest.raises(ValueError, match="Duplicate"):
        append_sample(tmp_path / "manifest.json", tmp_path / "images", source,
                      "field-2", "normal", "test", [], 100)
    with pytest.raises(ValueError, match="Positive"):
        append_sample(tmp_path / "manifest.json", tmp_path / "images", source,
                      "field-3", "fire", "test", [], 100)
    negative = append_sample(tmp_path / "negative.json", tmp_path / "neg", source,
                             "negative-1", "normal", "test", [], 100)
    assert negative["is_negative"] is True
    assert negative["annotations"] == []
