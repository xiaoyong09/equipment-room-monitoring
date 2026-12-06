import json
import subprocess
import sys
from pathlib import Path

import cv2

from tests.test_meter_detector import build_digital_meter_image


def test_digital_meter_ocr_script_returns_json_when_no_engine_is_available(tmp_path) -> None:
    image_path = tmp_path / "meter.png"
    cv2.imwrite(str(image_path), build_digital_meter_image("1175"))

    completed = subprocess.run(
        [sys.executable, "scripts/digital_meter_ocr.py", str(image_path)],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=20,
        check=False,
    )

    assert completed.returncode == 0
    payload = json.loads(completed.stdout)
    assert set(payload) >= {"text", "confidence", "backend"}
    assert isinstance(payload["text"], str)
    assert 0.0 <= float(payload["confidence"]) <= 1.0


def test_digital_meter_ocr_script_parses_paddleocr_v3_result_shape(monkeypatch, tmp_path) -> None:
    from scripts import digital_meter_ocr

    image_path = tmp_path / "green-meter.png"
    cv2.imwrite(str(image_path), build_digital_meter_image("1179"))

    class FakePaddleOCR:
        def __init__(self, **_kwargs):
            pass

        def predict(self, _image_path):
            return [
                {
                    "rec_texts": ["1.179"],
                    "rec_scores": [0.919],
                }
            ]

    monkeypatch.setitem(sys.modules, "paddleocr", type("PaddleModule", (), {"PaddleOCR": FakePaddleOCR}))

    candidate = digital_meter_ocr._run_paddleocr(image_path, digits_only=True)

    assert candidate == {
        "text": "1.179",
        "confidence": 0.919,
        "backend": "paddleocr",
    }


def test_external_command_backend_uses_project_timeout_default(monkeypatch) -> None:
    from backend.core import digital_ocr

    captured = {}

    def fake_run(command, *, shell, capture_output, text, timeout, check):
        captured["timeout"] = timeout

        class Completed:
            returncode = 0
            stdout = '{"text":"396","confidence":0.98,"backend":"field_ocr"}'

        return Completed()

    monkeypatch.setattr(digital_ocr.subprocess, "run", fake_run)
    monkeypatch.setattr(digital_ocr.cv2, "imwrite", lambda *_args, **_kwargs: True)
    monkeypatch.setattr(digital_ocr.os, "remove", lambda *_args, **_kwargs: None)

    candidate = digital_ocr._external_command_backend(
        build_digital_meter_image("396"),
        {
            "ocr_command": [sys.executable, "fake_ocr.py", "{image}"],
        },
    )

    assert candidate is not None
    assert candidate["text"] == "396"
    assert captured["timeout"] == 8.0
