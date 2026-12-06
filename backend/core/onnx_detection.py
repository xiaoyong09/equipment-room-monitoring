"""CPU/GPU-neutral YOLOv8 ONNX detection with explicit class metadata.

Only raw detection exports (NCHW RGB input, xywh + class probabilities) are
accepted. Segmentation, objectness and end-to-end NMS exports fail explicitly.
"""
from __future__ import annotations

import ast
import json
from pathlib import Path

import cv2
import numpy as np


class OnnxDetector:
    def __init__(self, session, model_path: str | Path):
        self.session = session
        inputs = session.get_inputs()
        if len(inputs) != 1:
            raise ValueError("ONNX detection requires one image input")
        self.input = inputs[0]
        shape = self.input.shape
        if len(shape) != 4 or shape[1] != 3 or shape[0] not in (1, None, "batch") and isinstance(shape[0], int):
            raise ValueError("ONNX detection requires batch=1 NCHW RGB input")
        if self.input.type not in {"tensor(float)", "tensor(float16)"}:
            raise ValueError("ONNX input must be float32 or float16")
        self.height = shape[2] if isinstance(shape[2], int) and shape[2] > 0 else 640
        self.width = shape[3] if isinstance(shape[3], int) and shape[3] > 0 else 640
        self.names = self._load_names(session, Path(model_path))

    @staticmethod
    def _load_names(session, path: Path) -> dict[int, str]:
        metadata = session.get_modelmeta().custom_metadata_map or {}
        names = metadata.get("names")
        if names:
            try:
                names = json.loads(names)
            except json.JSONDecodeError:
                names = ast.literal_eval(names)
        else:
            for candidate in (path.with_suffix(".labels.json"), path.parent / "labels.json"):
                if candidate.exists():
                    names = json.loads(candidate.read_text(encoding="utf-8-sig"))
                    break
        if isinstance(names, list):
            names = dict(enumerate(names))
        if not isinstance(names, dict) or not names:
            raise ValueError("ONNX model needs names metadata or an adjacent labels.json")
        names = {int(key): str(value) for key, value in names.items()}
        if set(names) != set(range(len(names))) or any(not value.strip() for value in names.values()):
            raise ValueError("ONNX class indices must be contiguous and labels nonempty")
        return names

    def predict(self, frame: np.ndarray, confidence: float = 0.001, iou: float = 0.45) -> list[dict]:
        if frame is None or frame.size == 0:
            raise ValueError("Empty ONNX input frame")
        height, width = frame.shape[:2]
        scale = min(self.width / width, self.height / height)
        new_width, new_height = round(width * scale), round(height * scale)
        left, top = (self.width - new_width) // 2, (self.height - new_height) // 2
        resized = cv2.resize(frame, (new_width, new_height))
        image = cv2.copyMakeBorder(resized, top, self.height - new_height - top,
                                   left, self.width - new_width - left, cv2.BORDER_CONSTANT,
                                   value=(114, 114, 114))
        dtype = np.float16 if self.input.type == "tensor(float16)" else np.float32
        tensor = np.ascontiguousarray(image[:, :, ::-1].transpose(2, 0, 1)[None], dtype=dtype) / 255
        outputs = self.session.run(None, {self.input.name: tensor})
        if len(outputs) != 1:
            raise ValueError("Only YOLOv8 detection ONNX exports with one output are supported")
        raw = np.asarray(outputs[0])
        columns = 4 + len(self.names)
        if raw.ndim != 3 or raw.shape[0] != 1:
            raise ValueError(f"Unsupported ONNX output shape: {raw.shape}")
        raw = raw[0]
        if raw.shape[0] == columns:
            raw = raw.T
        elif raw.shape[1] != columns:
            raise ValueError(f"ONNX output does not match {len(self.names)} class labels: {raw.shape}")
        candidates = []
        for row in raw:
            if not np.all(np.isfinite(row)) or row[2] <= 0 or row[3] <= 0:
                continue
            cls = int(np.argmax(row[4:]))
            score = float(row[4 + cls])
            if not 0 <= score <= 1:
                raise ValueError("ONNX output must contain class probabilities, not logits")
            if score < confidence:
                continue
            x, y, box_width, box_height = map(float, row[:4])
            # Use the actual rounded resize dimensions, not an approximate scale.
            scale_x, scale_y = new_width / width, new_height / height
            x1 = max(0., min(float(width), (x - box_width / 2 - left) / scale_x))
            y1 = max(0., min(float(height), (y - box_height / 2 - top) / scale_y))
            x2 = max(0., min(float(width), (x + box_width / 2 - left) / scale_x))
            y2 = max(0., min(float(height), (y + box_height / 2 - top) / scale_y))
            if x2 > x1 and y2 > y1:
                candidates.append({"class_id": cls, "confidence": score, "bbox": [x1, y1, x2, y2]})
        selected = []
        # Suppress overlaps within a class; overlapping fire and smoke remain separate.
        for cls in self.names:
            group = [item for item in candidates if item["class_id"] == cls]
            boxes = [[d["bbox"][0], d["bbox"][1], d["bbox"][2] - d["bbox"][0],
                      d["bbox"][3] - d["bbox"][1]] for d in group]
            indices = cv2.dnn.NMSBoxes(boxes, [d["confidence"] for d in group], confidence, iou) if group else []
            for index in np.asarray(indices).reshape(-1):
                selected.append(group[int(index)])
        return sorted(selected, key=lambda item: item["confidence"], reverse=True)[:300]
