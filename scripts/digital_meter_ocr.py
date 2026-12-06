from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Optional

import cv2
import numpy as np


def _normalize_text(text: object, digits_only: bool = True) -> str:
    raw_text = str(text or "").strip()
    raw_text = raw_text.replace("，", ".").replace(",", ".")
    raw_text = raw_text.translate(str.maketrans({"O": "0", "o": "0", "I": "1", "l": "1", "|": "1"}))
    if not digits_only:
        return raw_text
    return "".join(char for char in raw_text if char in "0123456789.-").strip(".")


def _candidate_from_text(text: object, backend: str, confidence: float = 0.85, digits_only: bool = True) -> Optional[dict]:
    normalized = _normalize_text(text, digits_only=digits_only)
    if not normalized:
        return None
    match = re.search(r"[-+]?\d+(?:\.\d+)?", normalized)
    if not match:
        return None
    return {
        "text": match.group(0),
        "confidence": max(0.0, min(1.0, float(confidence))),
        "backend": backend,
    }


def _run_project_segment_reader(image_path: Path, digits_only: bool) -> Optional[dict]:
    try:
        from backend.core.meter_detector import _read_digital_text_for_polarity
    except Exception:
        return None

    image = cv2.imread(str(image_path))
    if image is None:
        return None

    candidates = []
    variants = [image]
    height, width = image.shape[:2]
    if height >= 20 and width >= 40:
        variants.append(image[max(0, int(height * 0.12)) : min(height, int(height * 0.94)), max(0, int(width * 0.10)) : min(width, int(width * 0.92))])
        variants.append(image[max(0, int(height * 0.20)) : min(height, int(height * 0.95)), max(0, int(width * 0.16)) : min(width, int(width * 0.90))])

    for variant in variants:
        for polarity in ("dark", "bright"):
            text = _read_digital_text_for_polarity(variant, polarity)
            candidate = _candidate_from_text(text, "project_segment", confidence=0.78, digits_only=digits_only)
            if candidate:
                candidates.append(candidate)
    if not candidates:
        return None
    return max(candidates, key=lambda item: (sum(ch.isdigit() for ch in str(item.get("text") or "")), len(str(item.get("text") or ""))))


def _run_paddleocr(image_path: Path, digits_only: bool) -> Optional[dict]:
    os.environ.setdefault("PADDLE_PDX_ENABLE_MKLDNN_BYDEFAULT", "0")
    os.environ.setdefault("FLAGS_use_mkldnn", "0")
    try:
        from paddleocr import PaddleOCR  # type: ignore
    except Exception:
        return None

    try:
        ocr = PaddleOCR(
            lang="en",
            use_textline_orientation=False,
            use_doc_orientation_classify=False,
            use_doc_unwarping=False,
            enable_mkldnn=False,
        )
        result = ocr.predict(str(image_path))
    except Exception:
        return None

    texts = []
    confidences = []
    for page in result or []:
        if isinstance(page, dict):
            texts.extend(str(text) for text in page.get("rec_texts") or [] if str(text).strip())
            for score in page.get("rec_scores") or []:
                try:
                    confidences.append(float(score))
                except (TypeError, ValueError):
                    pass
            continue
        for item in page or []:
            if not isinstance(item, (list, tuple)) or len(item) < 2:
                continue
            payload = item[1]
            if isinstance(payload, (list, tuple)) and payload:
                texts.append(str(payload[0]))
                if len(payload) > 1:
                    try:
                        confidences.append(float(payload[1]))
                    except (TypeError, ValueError):
                        pass
    confidence = max(confidences) if confidences else 0.85
    return _candidate_from_text(" ".join(texts), "paddleocr", confidence=confidence, digits_only=digits_only)


def _run_easyocr(image_path: Path, digits_only: bool) -> Optional[dict]:
    try:
        import easyocr  # type: ignore
    except Exception:
        return None

    try:
        reader = easyocr.Reader(["en"], gpu=False, verbose=False)
        result = reader.readtext(str(image_path), detail=1, allowlist="0123456789.,-IlOo|")
    except Exception:
        return None

    texts = []
    confidences = []
    for item in result or []:
        if not isinstance(item, (list, tuple)) or len(item) < 2:
            continue
        texts.append(str(item[1]))
        if len(item) > 2:
            try:
                confidences.append(float(item[2]))
            except (TypeError, ValueError):
                pass
    confidence = max(confidences) if confidences else 0.8
    return _candidate_from_text(" ".join(texts), "easyocr", confidence=confidence, digits_only=digits_only)


def _build_tesseract_variants(image_path: Path) -> list[Path]:
    image = cv2.imread(str(image_path))
    if image is None:
        return [image_path]
    variants = [image_path]
    temp_dir = Path(tempfile.mkdtemp(prefix="digital-meter-ocr-variants-"))
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)

    masks = [
        cv2.inRange(hsv, np.array([35, 40, 40], dtype=np.uint8), np.array([95, 255, 255], dtype=np.uint8)),
        cv2.inRange(hsv, np.array([0, 50, 50], dtype=np.uint8), np.array([12, 255, 255], dtype=np.uint8))
        | cv2.inRange(hsv, np.array([165, 50, 50], dtype=np.uint8), np.array([179, 255, 255], dtype=np.uint8)),
        cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)[1],
        cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)[1],
    ]
    for index, mask in enumerate(masks):
        if not np.any(mask):
            continue
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((2, 2), dtype=np.uint8))
        scaled = cv2.resize(mask, None, fx=4, fy=4, interpolation=cv2.INTER_CUBIC)
        padded = cv2.copyMakeBorder(scaled, 20, 20, 20, 20, cv2.BORDER_CONSTANT, value=0)
        variant_path = temp_dir / f"variant-{index}.png"
        if cv2.imwrite(str(variant_path), padded):
            variants.append(variant_path)
    return variants


def _run_tesseract_once(tesseract: str, image_path: Path, psm: str, digits_only: bool) -> Optional[dict]:
    try:
        completed = subprocess.run(
            [
                tesseract,
                str(image_path),
                "stdout",
                "--psm",
                psm,
                "-c",
                "tessedit_char_whitelist=0123456789.,-IlOo|",
            ],
            capture_output=True,
            text=True,
            timeout=8,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if completed.returncode != 0:
        return None
    return _candidate_from_text(completed.stdout, "tesseract", confidence=0.8, digits_only=digits_only)


def _run_tesseract(image_path: Path, digits_only: bool) -> Optional[dict]:
    tesseract = shutil.which("tesseract")
    if not tesseract:
        for candidate in (
            Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe"),
            Path(r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"),
        ):
            if candidate.exists():
                tesseract = str(candidate)
                break
    if not tesseract:
        return None

    candidates = []
    for variant in _build_tesseract_variants(image_path):
        for psm in ("7", "8", "13"):
            candidate = _run_tesseract_once(tesseract, variant, psm, digits_only)
            if candidate:
                candidates.append(candidate)
    if not candidates:
        return None
    return max(candidates, key=lambda item: (len(str(item.get("text") or "")), float(item.get("confidence") or 0.0)))


def recognize(image_path: Path, *, digits_only: bool = True) -> dict:
    for runner in (_run_project_segment_reader, _run_paddleocr, _run_easyocr, _run_tesseract):
        candidate = runner(image_path, digits_only)
        if candidate:
            return candidate
    return {
        "text": "",
        "confidence": 0.0,
        "backend": "digital_meter_ocr",
        "error": "No OCR engine available. Install paddleocr, easyocr, or tesseract, or set DIGITAL_METER_OCR_COMMAND.",
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Recognize a digital meter ROI and print JSON for external_command OCR.")
    parser.add_argument("image", help="Path to ROI image.")
    parser.add_argument("--allow-text", action="store_true", help="Keep non-numeric OCR text instead of filtering to digits.")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    image_path = Path(args.image)
    if not image_path.exists():
        print(json.dumps({"text": "", "confidence": 0.0, "backend": "digital_meter_ocr", "error": "image not found"}))
        return 2
    print(json.dumps(recognize(image_path, digits_only=not args.allow_text), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
