import json
import subprocess
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_digital_meter_template_library_contains_red_char_window_template() -> None:
    template_path = PROJECT_ROOT / "samples" / "field-roi" / "digital-meter-templates.json"
    payload = json.loads(template_path.read_text(encoding="utf-8"))

    template = next(item for item in payload["templates"] if item["id"] == "red-char-window-3field-v1")
    assert template["roi"]["meter_type"] == "digital"
    assert len(template["roi"]["sub_displays"]) == 3
    assert template["roi"]["sub_displays"][0]["name"] == "status"
    assert template["roi"]["sub_displays"][1]["name"] == "value"
    assert template["roi"]["sub_displays"][2]["name"] == "unit"


def test_digital_meter_template_library_contains_auto_profile_template() -> None:
    template_path = PROJECT_ROOT / "samples" / "field-roi" / "digital-meter-templates.json"
    payload = json.loads(template_path.read_text(encoding="utf-8"))

    template = next(item for item in payload["templates"] if item["id"] == "auto-digital-meter-v1")
    assert template["roi"]["meter_type"] == "digital"
    assert template["roi"]["ocr_enabled"] is True
    assert template["roi"]["ocr_backend"] == "auto_profile"
    assert template["roi"]["ocr_min_confidence"] == 0.5


def test_load_digital_meter_template_script_prints_template_config() -> None:
    result = subprocess.run(
        [
            sys.executable,
            "scripts/load_digital_meter_template.py",
            "--template-id",
            "red-char-window-3field-v1",
        ],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        timeout=300,
    )

    assert result.returncode == 0, result.stdout + "\n" + result.stderr
    payload = json.loads(result.stdout)
    assert payload["meter_type"] == "digital"
    assert len(payload["sub_displays"]) == 3
    assert payload["sub_displays"][1]["is_primary"] is True
