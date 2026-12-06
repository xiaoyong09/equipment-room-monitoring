"""Independent manifest evaluation; never uses a model's remembered dataset."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import cv2
import numpy as np

from ..models.camera import normalize_room_type, normalize_visual_label


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def box_iou(first, second) -> float:
    overlap = max(0., min(first[2], second[2]) - max(first[0], second[0])) * max(0., min(first[3], second[3]) - max(first[1], second[1]))
    area = lambda box: max(0., box[2] - box[0]) * max(0., box[3] - box[1])
    return overlap / max(area(first) + area(second) - overlap, 1e-12)


def evaluate_manifest(manifest_path: str | Path, predictor, model_names, *, split="all", confidence=0.6, iou=0.5) -> dict:
    if not 0 < confidence <= 1 or iou != 0.5:
        raise ValueError("confidence must be in (0, 1]; AP50 uses IoU=0.5")
    manifest_path = Path(manifest_path).resolve()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    names = model_names.values() if isinstance(model_names, dict) else model_names
    targets = sorted({normalize_visual_label(name) for name in names} - {None})
    if not targets:
        raise ValueError("Model has no supported fire/smoke/water/intrusion labels")
    records, skipped, seen, ids = [], [], {}, set()
    # A capture session or continuous video belongs to one split. Counting
    # adjacent frames as independent evidence would overstate generalization.
    group_splits = {}
    for sample in manifest.get("samples", []):
        group = str(sample.get("group_id") or "").strip()
        sample_split = str(sample.get("split", "test"))
        if group and group in group_splits and group_splits[group] != sample_split:
            raise ValueError(f"Capture group crosses dataset splits: {group}")
        if group:
            group_splits[group] = sample_split
    label_counts = {label: 0 for label in targets}
    for sample in manifest.get("samples", []):
        sample_id = str(sample.get("id") or "")
        if not sample_id or sample_id in ids:
            raise ValueError("Evaluation sample IDs must be unique and nonempty")
        ids.add(sample_id)
        sample_split = str(sample.get("split", "test"))
        if sample_split == "train" or split != "all" and sample_split != split:
            skipped.append({"id": sample_id, "reason": "split_excluded", "split": sample_split})
            continue
        image_path = (manifest_path.parent / sample["image"]).resolve()
        if not image_path.is_relative_to(manifest_path.parent):
            raise ValueError(f"Evaluation image escapes manifest directory: {sample_id}")
        digest = file_sha256(image_path)
        if digest in seen:
            raise ValueError(f"Duplicate evaluation image: {sample_id} and {seen[digest]}")
        seen[digest] = sample_id
        frame = cv2.imdecode(np.fromfile(image_path, dtype=np.uint8), cv2.IMREAD_COLOR)
        if frame is None:
            raise ValueError(f"Unreadable evaluation image: {sample_id}")
        height, width = frame.shape[:2]
        truth, ignored = [], []
        if "annotations" not in sample:
            raise ValueError(f"Explicit annotations required, including [] for negatives: {sample_id}")
        if not sample["annotations"] and normalize_visual_label(sample.get("label")) in targets and not sample.get("is_negative", False):
            raise ValueError(f"Positive sample has no bounding-box annotations: {sample_id}")
        for annotation in sample["annotations"]:
            label = normalize_visual_label(annotation["label"])
            if label is None:
                raise ValueError(f"Unknown annotation label: {annotation['label']}")
            x, y, w, h = map(float, annotation["bbox"])
            if not np.all(np.isfinite([x, y, w, h])) or min(x, y) < 0 or min(w, h) <= 0 or x + w > width or y + h > height:
                raise ValueError(f"Annotation outside image: {sample_id}")
            item = {"label": label, "bbox": [x, y, x + w, y + h]}
            if label in targets:
                truth.append(item)
                label_counts[label] += 1
            else:
                ignored.append(item)
        predictions = []
        for prediction in predictor(frame):
            label = normalize_visual_label(prediction["label"])
            score = float(prediction["confidence"])
            box = list(map(float, prediction["bbox"]))
            if label not in targets or not np.isfinite(score) or not 0 <= score <= 1:
                raise ValueError(f"Invalid model prediction: {sample_id}")
            if len(box) != 4 or not np.all(np.isfinite(box)) or box[2] <= box[0] or box[3] <= box[1]:
                raise ValueError(f"Invalid predicted box: {sample_id}")
            predictions.append({"label": label, "confidence": score, "bbox": box})
        records.append({"id": sample_id, "image": sample["image"], "image_sha256": digest,
                        "split": sample_split, "source": sample.get("source", "unspecified"),
                        "group_id": str(sample.get("group_id") or "").strip(),
                        "camera_id": str(sample.get("camera_id") or "").strip(),
                        "room_type": normalize_room_type(sample.get("room_type", "")),
                        "truth": truth, "ignored_truth": ignored, "predictions": predictions})
    if not records:
        raise ValueError("No evaluation samples selected")
    summary = _score_records(records, targets, confidence=confidence, iou=iou)
    by_room = {}
    for room_type in sorted({record["room_type"] for record in records}):
        room_records = [record for record in records if record["room_type"] == room_type]
        by_room[room_type] = {
            **_score_records(room_records, targets, confidence=confidence, iou=iou),
            **_coverage_counts(room_records),
        }
    return {"schema_version": "vision-manifest-evaluation.v1", "evaluation_method": "manifest_predictions_iou_matching",
            "evaluation_set": {"path": str(manifest_path), "manifest_sha256": file_sha256(manifest_path),
                               **_coverage_counts(records), "label_counts": label_counts, "split": split,
                               "skipped_count": len(skipped)},
            "confidence_threshold": confidence, "iou_threshold": iou,
            **summary, "by_room_type": by_room,
            "sample_results": records, "skipped_samples": skipped,
            "limitations": ["Image-level replay is not an event-level recall, temporal alarm latency, or camera-hour false-alarm test.",
                            "Classes absent from ground truth are excluded from mAP; inspect label counts before release.",
                            "Capture groups are supplied metadata; they do not prove event independence or field authenticity."]}


def _coverage_counts(records: list[dict]) -> dict:
    return {
        "sample_count": len(records),
        "negative_sample_count": sum(not record["truth"] for record in records),
        "group_count": len({record["group_id"] for record in records if record["group_id"]}),
        "camera_count": len({record["camera_id"] for record in records if record["camera_id"]}),
        "field_sample_count": sum(record["source"] in {"field", "field_deidentified"} for record in records),
        "metadata_complete_count": sum(bool(record["group_id"] and record["camera_id"] and record["room_type"] != "custom") for record in records),
    }


def _score_records(records: list[dict], targets: list[str], *, confidence: float, iou: float) -> dict:
    # Reset counts because the same records are scored globally and by room.
    for record in records:
        record["true_positive"] = 0
        record["false_positive"] = 0
    label_counts = {label: sum(item["label"] == label for record in records for item in record["truth"]) for label in targets}
    by_label, total_tp, total_fp, total_fn = {}, 0, 0, 0
    for label in targets:
        truths = {record["id"]: [item["bbox"] for item in record["truth"] if item["label"] == label] for record in records}
        matched = {key: set() for key in truths}
        ranked = sorted([(prediction["confidence"], record["id"], prediction["bbox"])
                         for record in records for prediction in record["predictions"] if prediction["label"] == label], reverse=True)
        tp, fp, ranked_tp, ranked_fp = 0, 0, [], []
        for score, sample_id, box in ranked:
            candidates = [(box_iou(box, gt), index) for index, gt in enumerate(truths[sample_id]) if index not in matched[sample_id]]
            overlap, index = max(candidates, default=(0., -1))
            hit = index >= 0 and overlap >= iou
            if hit:
                matched[sample_id].add(index)
            ranked_tp.append(int(hit))
            ranked_fp.append(int(not hit))
            if score >= confidence:
                tp += int(hit)
                fp += int(not hit)
                record = next(item for item in records if item["id"] == sample_id)
                key = "true_positive" if hit else "false_positive"
                record[key] = record.get(key, 0) + 1
        count = label_counts[label]
        fn = count - tp
        cumulative_tp, cumulative_fp = np.cumsum(ranked_tp), np.cumsum(ranked_fp)
        recall_curve = cumulative_tp / max(count, 1)
        precision_curve = cumulative_tp / np.maximum(cumulative_tp + cumulative_fp, 1)
        recall_curve = np.concatenate(([0.], recall_curve, [1.]))
        precision_curve = np.concatenate(([0.], precision_curve, [0.]))
        precision_curve = np.maximum.accumulate(precision_curve[::-1])[::-1]
        changes = np.where(recall_curve[1:] != recall_curve[:-1])[0]
        ap = float(np.sum((recall_curve[changes + 1] - recall_curve[changes]) * precision_curve[changes + 1])) if count else None
        label_records = [record for record in records if any(item["label"] == label for item in record["truth"])]
        by_label[label] = {"ground_truth_count": count, "sample_count": len(label_records),
                           "group_count": len({record["group_id"] for record in label_records if record["group_id"]}),
                           "true_positive": tp, "false_positive": fp,
                           "false_negative": fn, "precision": tp / (tp + fp) if tp + fp else 0.,
                           "recall": tp / count if count else None, "AP50": ap}
        total_tp, total_fp, total_fn = total_tp + tp, total_fp + fp, total_fn + fn
    for record in records:
        record["false_negative"] = len(record["truth"]) - record.get("true_positive", 0)
        record["passed"] = record["false_negative"] == 0 and record.get("false_positive", 0) == 0
    aps = [item["AP50"] for item in by_label.values() if item["AP50"] is not None]
    return {"precision": total_tp / (total_tp + total_fp) if total_tp + total_fp else 0.,
            "recall": total_tp / (total_tp + total_fn) if total_tp + total_fn else 0.,
            "mAP50": sum(aps) / len(aps) if aps else 0., "by_label": by_label}
