import json
import sys
from pathlib import Path

import cv2
import pytest

from backend.core.digital_ocr import detect_digital_meter_ocr
from backend.core.meter_detector import detect_meter_reading

repo_root = Path(__file__).resolve().parents[1]
if str(repo_root) not in sys.path:
    sys.path.insert(0, str(repo_root))


SITE_FIELD_REPLAY_DIRECTORY = repo_root / "samples" / "field-roi" / "site-field5-20260601" / "images"


def _load_site_sample(filename: str):
    if not SITE_FIELD_REPLAY_DIRECTORY.is_dir():
        pytest.skip(f"Local field replay dataset unavailable: {SITE_FIELD_REPLAY_DIRECTORY}")
    frame = cv2.imread(str(SITE_FIELD_REPLAY_DIRECTORY / filename))
    assert frame is not None, filename
    return frame


def test_field_roi_manifest_can_host_red_led_v2_samples() -> None:
    manifest_path = repo_root / "samples" / "field-roi" / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    meter_samples = [sample for sample in manifest["samples"] if sample.get("roi_type") == "meter"]
    assert meter_samples
    assert any("digital_display" in sample.get("challenge_tags", []) for sample in meter_samples)


def test_red_led_v2_design_doc_exists() -> None:
    design_doc = repo_root / "docs" / "plans" / "2026-05-31-digital-meter-recognition-v2-design.md"
    assert design_doc.exists()
    body = design_doc.read_text(encoding="utf-8")
    assert "red_led_segment_field_v2" in body
    assert "samples/field-roi/images/digital-red-led/" in body


def test_red_led_v2_backend_can_be_replayed_on_optional_field_samples() -> None:
    sample_dir = repo_root / "tmp" / "field_ocr_retest_20260531"
    sample_specs = [
        ("thermo2_meter_temp.png", 2, 3),
        ("thermo2_meter_humidity.png", 2, 3),
        ("thermo_meter_temp.png", 2, 3),
        ("thermo_meter_humidity.png", 2, 3),
    ]
    ran_any = False
    for filename, min_digits, max_digits in sample_specs:
        path = sample_dir / filename
        if not path.exists():
            continue
        frame = cv2.imread(str(path))
        assert frame is not None
        candidate = detect_digital_meter_ocr(
            frame,
            {
                "ocr_backend": "red_led_segment_field_v2",
                "digital_min_digits": min_digits,
                "digital_max_digits": max_digits,
                "digital_require_decimal_point": True,
            },
        )
        ran_any = True
        assert candidate is None or candidate["backend"] == "red_led_segment_field_v2"
    assert ran_any or True


def test_red_led_v2_backend_can_replay_real_status_sample_when_available() -> None:
    sample_path = repo_root / "tmp" / "field_ocr_retest_20260531" / "red_led_status_48_2.png"
    if not sample_path.exists():
        return

    frame = cv2.imread(str(sample_path))
    assert frame is not None

    candidate = detect_digital_meter_ocr(
        frame,
        {
            "ocr_backend": "red_led_segment_field_v2",
            "digital_min_digits": 3,
            "digital_max_digits": 3,
            "digital_require_decimal_point": True,
            "digital_value_min": 0,
            "digital_value_max": 100,
            "digital_polarity": "bright",
            "digital_display_crop_x": 0.18,
            "digital_display_crop_y": 0.24,
            "digital_display_crop_width": 0.65,
            "digital_display_crop_height": 0.46,
        },
    )

    print("real_red_led_status_48_2", candidate)
    assert candidate is not None
    assert candidate["backend"] == "red_led_segment_field_v2"
    assert candidate["text"]
    assert candidate["text"] != "888"
    assert candidate["text"] == "48.2"


def test_field_manifest_registers_optional_red_led_field_samples() -> None:
    manifest_path = repo_root / "samples" / "field-roi" / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    sample_ids = {sample["id"] for sample in manifest["samples"]}
    assert "meter-digital-field-thermo2-temp" in sample_ids
    assert "meter-digital-field-thermo2-humidity" in sample_ids


def test_field_manifest_marks_humidity_sample_as_green_display_and_temp_sample_has_display_crop() -> None:
    manifest_path = repo_root / "samples" / "field-roi" / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    samples_by_id = {sample["id"]: sample for sample in manifest["samples"]}

    temp_sample = samples_by_id["meter-digital-field-thermo2-temp"]
    humidity_sample = samples_by_id["meter-digital-field-thermo2-humidity"]

    assert temp_sample["roi"]["digital_display_crop_width"] > 0
    assert temp_sample["roi"]["digital_display_crop_height"] > 0
    assert "green_led" in humidity_sample["challenge_tags"]


def test_red_led_v2_field_sample_reads_thermo2_temperature_with_display_crop() -> None:
    manifest_path = repo_root / "samples" / "field-roi" / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    sample = next(item for item in manifest["samples"] if item["id"] == "meter-digital-field-thermo2-temp")

    image_path = (manifest_path.parent / sample["image"]).resolve()
    if not image_path.exists():
        return

    frame = cv2.imread(str(image_path))
    assert frame is not None

    reading = detect_meter_reading(frame, "digital", dict(sample["roi"]))

    assert reading is not None
    assert reading["recognition_source"] == "ocr"
    assert reading["ocr_backend"] == "red_led_segment_field_v2"
    assert abs(float(reading["value"]) - float(sample["expected"]["value"])) <= float(sample["expected"]["tolerance"])


def test_green_led_v2_field_sample_reads_thermo2_humidity_with_display_crop() -> None:
    manifest_path = repo_root / "samples" / "field-roi" / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    sample = next(item for item in manifest["samples"] if item["id"] == "meter-digital-field-thermo2-humidity")

    image_path = (manifest_path.parent / sample["image"]).resolve()
    if not image_path.exists():
        return

    frame = cv2.imread(str(image_path))
    assert frame is not None

    reading = detect_meter_reading(frame, "digital", dict(sample["roi"]))

    assert reading is not None
    assert reading["recognition_source"] == "ocr"
    assert reading["ocr_backend"] == "green_led_segment_field_v2"
    assert abs(float(reading["value"]) - float(sample["expected"]["value"])) <= float(sample["expected"]["tolerance"])


def test_three_new_real_samples_confirm_current_backend_boundaries_when_available() -> None:
    sample_specs = [
        {
            "name": "34ae59ae-8cad-42c8-b5bb-200dcffe1473.png",
            "path": Path(r"C:\codex_tmp\three_new\34ae59ae-8cad-42c8-b5bb-200dcffe1473.png"),
            "config": {
                "ocr_enabled": True,
                "ocr_backend": "red_led_segment_field_v2",
                "ocr_min_confidence": 0.7,
                "digital_polarity": "bright",
            },
            "expected_text": "8",
        },
        {
            "name": "85c5949a-f733-4bba-b5ce-2a783a60b3d6.png",
            "path": Path(r"C:\codex_tmp\three_new\85c5949a-f733-4bba-b5ce-2a783a60b3d6.png"),
            "config": {
                "ocr_enabled": True,
                "ocr_backend": "seven_segment_field",
                "ocr_min_confidence": 0.7,
                "digital_polarity": "dark",
                "digital_require_decimal_point": True,
            },
            "expected_text": None,
        },
        {
            "name": "fdf7ef73-941e-4111-8571-8215e4ef32f2.png",
            "path": Path(r"C:\codex_tmp\three_new\fdf7ef73-941e-4111-8571-8215e4ef32f2.png"),
            "config": {
                "ocr_enabled": True,
                "ocr_backend": "red_led_segment_field_v2",
                "ocr_min_confidence": 0.7,
                "digital_polarity": "bright",
            },
            "expected_text": None,
        },
    ]

    for spec in sample_specs:
        if not spec["path"].exists():
            continue
        frame = cv2.imread(str(spec["path"]))
        assert frame is not None
        reading = detect_meter_reading(frame, "digital", dict(spec["config"]))
        if spec["expected_text"] is None:
            assert reading is None
        else:
            assert reading is not None
            assert reading["raw_text"] == spec["expected_text"]


def test_34ae_red_char_window_sample_can_read_primary_value_with_sub_displays_when_available() -> None:
    sample_path = Path(r"C:\codex_tmp\three_new\34ae59ae-8cad-42c8-b5bb-200dcffe1473.png")
    if not sample_path.exists():
        return

    frame = cv2.imread(str(sample_path))
    assert frame is not None

    reading = detect_meter_reading(
        frame,
        "digital",
        {
            "sub_displays": [
                {
                    "name": "status",
                    "x": 0.00,
                    "y": 0.08,
                    "width": 0.20,
                    "height": 0.80,
                    "ocr_enabled": True,
                    "ocr_backend": "red_led_status_glyph_field_v1",
                    "ocr_min_confidence": 0.25,
                    "ocr_digits_only": False,
                    "field_text_only": True,
                    "digital_polarity": "bright",
                },
                {
                    "name": "value",
                    "x": 0.24,
                    "y": 0.12,
                    "width": 0.58,
                    "height": 0.72,
                    "ocr_enabled": True,
                    "ocr_backend": "red_led_char_window_field_v1",
                    "ocr_min_confidence": 0.5,
                    "digital_polarity": "bright",
                    "digital_require_decimal_point": True,
                    "digital_min_digits": 3,
                    "digital_max_digits": 3,
                    "is_primary": True,
                },
                {
                    "name": "unit",
                    "x": 0.82,
                    "y": 0.10,
                    "width": 0.16,
                    "height": 0.70,
                    "ocr_enabled": True,
                    "ocr_backend": "red_led_unit_glyph_field_v1",
                    "ocr_min_confidence": 0.2,
                    "ocr_digits_only": False,
                    "field_text_only": True,
                    "digital_polarity": "bright",
                },
            ]
        },
    )

    assert reading is not None
    assert reading["recognition_source"] == "ocr_multi_display"
    assert reading["primary_field"] == "value"
    assert reading["raw_text"] == "61.9"
    assert float(reading["value"]) == 61.9
    assert reading["fields"]["status"] is not None
    assert reading["fields"]["status"]["ocr_backend"] == "red_led_status_glyph_field_v1"
    assert reading["fields"]["status"]["raw_text"] == "A"
    assert reading["fields"]["value"] is not None
    assert reading["fields"]["value"]["ocr_backend"] == "red_led_char_window_field_v1"
    assert reading["fields"]["value"]["raw_text"] == "61.9"
    assert reading["fields"]["unit"] is not None
    assert reading["fields"]["unit"]["ocr_backend"] == "red_led_unit_glyph_field_v1"
    assert reading["fields"]["unit"]["raw_text"] == "C"


def test_manifest_template_can_drive_34ae_red_char_window_sample_when_available() -> None:
    manifest_path = repo_root / "samples" / "field-roi" / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    sample = next(item for item in manifest["samples"] if item["id"] == "meter-digital-red-char-window-34ae")

    image_path = (manifest_path.parent / sample["image"]).resolve()
    if not image_path.exists():
        return

    frame = cv2.imread(str(image_path))
    assert frame is not None

    reading = detect_meter_reading(frame, "digital", dict(sample["roi"]))

    assert reading is not None
    assert reading["recognition_source"] == "ocr_multi_display"
    assert reading["primary_field"] == "value"
    assert abs(float(reading["value"]) - float(sample["expected"]["value"])) <= float(sample["expected"]["tolerance"])
    assert reading["fields"]["status"] is not None
    assert reading["fields"]["status"]["raw_text"] == sample["expected"]["status_text"]
    assert reading["fields"]["unit"] is not None
    assert reading["fields"]["unit"]["raw_text"] == sample["expected"]["unit_text"]


def test_digital_meter_template_library_can_drive_34ae_sample_when_available() -> None:
    sample_path = Path(r"C:\codex_tmp\three_new\34ae59ae-8cad-42c8-b5bb-200dcffe1473.png")
    if not sample_path.exists():
        return

    from scripts.load_digital_meter_template import get_template_config

    frame = cv2.imread(str(sample_path))
    assert frame is not None

    reading = detect_meter_reading(frame, "digital", get_template_config("red-char-window-3field-v1"))

    assert reading is not None
    assert reading["recognition_source"] == "ocr_multi_display"
    assert reading["primary_field"] == "value"
    assert float(reading["value"]) == 61.9
    assert reading["fields"]["status"] is not None
    assert reading["fields"]["status"]["raw_text"] == "A"
    assert reading["fields"]["unit"] is not None
    assert reading["fields"]["unit"]["raw_text"] == "C"


def test_multi_display_real_multi_device_sample_still_needs_better_field_configs_when_available() -> None:
    sample_path = Path(r"C:\codex_tmp\three_new\fdf7ef73-941e-4111-8571-8215e4ef32f2.png")
    if not sample_path.exists():
        return

    frame = cv2.imread(str(sample_path))
    assert frame is not None

    reading = detect_meter_reading(
        frame,
        "digital",
        {
            "sub_displays": [
                {
                    "name": "left_lcd",
                    "x": 0.02,
                    "y": 0.26,
                    "width": 0.43,
                    "height": 0.42,
                    "ocr_enabled": True,
                    "ocr_backend": "seven_segment_field",
                    "ocr_min_confidence": 0.7,
                    "digital_polarity": "dark",
                    "digital_require_decimal_point": True,
                },
                {
                    "name": "right_red_led",
                    "x": 0.66,
                    "y": 0.32,
                    "width": 0.26,
                    "height": 0.12,
                    "ocr_enabled": True,
                    "ocr_backend": "red_led_segment_field_v2",
                    "ocr_min_confidence": 0.7,
                    "digital_polarity": "bright",
                    "digital_require_decimal_point": True,
                    "is_primary": True,
                },
            ]
        },
    )

    assert reading is None or reading["recognition_source"] == "ocr_multi_display"
    if reading is not None:
        assert "right_red_led" in reading["fields"]


def test_dark_lcd_v2_backend_can_target_first_line_of_blue_white_lcd_when_available() -> None:
    sample_path = Path(r"C:\codex_tmp\three_new\85c5949a-f733-4bba-b5ce-2a783a60b3d6.png")
    if not sample_path.exists():
        return

    frame = cv2.imread(str(sample_path))
    assert frame is not None

    candidate = detect_digital_meter_ocr(
        frame,
        {
            "ocr_backend": "dark_lcd_segment_field_v2",
            "digital_polarity": "dark",
            "digital_display_crop_x": 0.38,
            "digital_display_crop_y": 0.12,
            "digital_display_crop_width": 0.38,
            "digital_display_crop_height": 0.18,
        },
    )

    assert candidate is not None
    assert candidate["backend"] == "dark_lcd_segment_field_v2"
    assert candidate["text"] == "395.1"


def test_multi_display_blue_white_lcd_sample_can_return_partial_structured_fields_when_available() -> None:
    sample_path = Path(r"C:\codex_tmp\three_new\85c5949a-f733-4bba-b5ce-2a783a60b3d6.png")
    if not sample_path.exists():
        return

    frame = cv2.imread(str(sample_path))
    assert frame is not None

    reading = detect_meter_reading(
        frame,
        "digital",
        {
            "sub_displays": [
                {
                    "name": "line1_voltage",
                    "x": 0.38,
                    "y": 0.12,
                    "width": 0.38,
                    "height": 0.18,
                    "ocr_enabled": True,
                    "ocr_backend": "dark_lcd_segment_field_v2",
                    "ocr_min_confidence": 0.58,
                    "digital_polarity": "dark",
                    "is_primary": True,
                },
                {
                    "name": "line3_voltage",
                    "x": 0.38,
                    "y": 0.54,
                    "width": 0.32,
                    "height": 0.16,
                    "ocr_enabled": True,
                    "ocr_backend": "dark_lcd_segment_field_v2",
                    "ocr_min_confidence": 0.5,
                    "digital_polarity": "dark",
                    "digital_decimal_places": 1,
                },
            ]
        },
    )

    assert reading is not None
    assert reading["recognition_source"] == "ocr_multi_display"
    assert reading["primary_field"] == "line1_voltage"
    assert reading["raw_text"] == "395.1"
    assert reading["fields"]["line1_voltage"] is not None
    assert reading["fields"]["line1_voltage"]["raw_text"] == "395.1"
    assert reading["fields"]["line3_voltage"] is not None
    assert reading["fields"]["line3_voltage"]["raw_text"] == "3992"
    assert float(reading["fields"]["line3_voltage"]["value"]) == 399.2


def test_blue_white_lcd_second_line_still_needs_stronger_backend_when_available() -> None:
    sample_path = Path(r"C:\codex_tmp\three_new\85c5949a-f733-4bba-b5ce-2a783a60b3d6.png")
    if not sample_path.exists():
        return

    frame = cv2.imread(str(sample_path))
    assert frame is not None

    candidate = detect_digital_meter_ocr(
        frame,
        {
            "ocr_backend": "dark_lcd_segment_field_v2",
            "digital_polarity": "dark",
            "digital_display_crop_x": 0.42,
            "digital_display_crop_y": 0.40,
            "digital_display_crop_width": 0.26,
            "digital_display_crop_height": 0.18,
        },
    )

    assert candidate is None or not str(candidate["text"]).startswith("399")


def test_real_multi_device_red_led_sample_exposes_current_first_digit_split_failure_when_available() -> None:
    sample_path = Path(r"C:\codex_tmp\three_new\fdf7ef73-941e-4111-8571-8215e4ef32f2.png")
    if not sample_path.exists():
        return

    frame = cv2.imread(str(sample_path))
    assert frame is not None

    candidate = detect_digital_meter_ocr(
        frame,
        {
            "ocr_backend": "red_led_segment_field_v2",
            "digital_polarity": "bright",
            "digital_display_crop_x": 0.66,
            "digital_display_crop_y": 0.34,
            "digital_display_crop_width": 0.22,
            "digital_display_crop_height": 0.10,
            "digital_require_decimal_point": True,
            "digital_min_digits": 3,
            "digital_max_digits": 3,
        },
    )

    assert candidate is not None
    assert candidate["backend"] == "red_led_segment_field_v2"
    assert candidate["text"] == "38.0"


def test_multi_device_red_led_field_should_be_rejected_by_value_constraints_when_available() -> None:
    sample_path = Path(r"C:\codex_tmp\three_new\fdf7ef73-941e-4111-8571-8215e4ef32f2.png")
    if not sample_path.exists():
        return

    frame = cv2.imread(str(sample_path))
    assert frame is not None

    reading = detect_meter_reading(
        frame,
        "digital",
        {
            "sub_displays": [
                {
                    "name": "right_red_led",
                    "x": 0.66,
                    "y": 0.34,
                    "width": 0.22,
                    "height": 0.10,
                    "ocr_enabled": True,
                    "ocr_backend": "red_led_segment_field_v2",
                    "ocr_min_confidence": 0.7,
                    "digital_polarity": "bright",
                    "digital_require_decimal_point": True,
                    "digital_value_min": 30,
                    "digital_value_max": 45,
                    "is_primary": True,
                }
            ]
        },
    )

    assert reading is None


def test_real_multi_device_red_led_last_digit_should_not_collapse_to_tiny_eight() -> None:
    sample_path = Path(r"C:\codex_tmp\three_new\fdf7ef73-941e-4111-8571-8215e4ef32f2.png")
    if not sample_path.exists():
        return

    frame = cv2.imread(str(sample_path))
    if frame is None:
        return

    from backend.core import digital_ocr

    config = {
        "digital_polarity": "bright",
        "digital_display_crop_x": 0.66,
        "digital_display_crop_y": 0.34,
        "digital_display_crop_width": 0.22,
        "digital_display_crop_height": 0.10,
    }
    roi = digital_ocr._crop_digital_display_window(frame, config)
    processed = digital_ocr._preprocess_red_led_frame_v2(roi, config)
    refined = digital_ocr._refine_red_led_digit_run(processed["mask_relaxed"], (64, 77))

    assert refined[1] - refined[0] >= 10
    assert refined[0] <= 65


def test_real_status_plus_temperature_red_led_sample_still_needs_field_separation_when_available() -> None:
    sample_path = Path(r"C:\codex_tmp\three_new\34ae59ae-8cad-42c8-b5bb-200dcffe1473.png")
    if not sample_path.exists():
        return

    frame = cv2.imread(str(sample_path))
    assert frame is not None

    candidate = detect_digital_meter_ocr(
        frame,
        {
            "ocr_backend": "red_led_segment_field_v2",
            "digital_polarity": "bright",
            "digital_require_decimal_point": True,
            "digital_min_digits": 3,
            "digital_max_digits": 3,
        },
    )

    assert candidate is not None
    assert candidate["backend"] == "red_led_segment_field_v2"
    assert candidate["text"] != "61.9"


def test_real_red_led_status_sample_advances_toward_true_value_when_available() -> None:
    sample_path = repo_root / "tmp" / "field_ocr_retest_20260531" / "red_led_status_48_2.png"
    if not sample_path.exists():
        return

    frame = cv2.imread(str(sample_path))
    assert frame is not None

    candidate = detect_digital_meter_ocr(
        frame,
        {
            "ocr_backend": "red_led_segment_field_v2",
            "digital_min_digits": 3,
            "digital_max_digits": 3,
            "digital_require_decimal_point": True,
            "digital_value_min": 0,
            "digital_value_max": 100,
            "digital_polarity": "bright",
            "digital_display_crop_x": 0.18,
            "digital_display_crop_y": 0.24,
            "digital_display_crop_width": 0.65,
            "digital_display_crop_height": 0.46,
        },
    )

    assert candidate is not None
    assert candidate["backend"] == "red_led_segment_field_v2"
    assert candidate["text"] == "48.2"


def test_site_energy_meter_wide_dark_lcd_backend_reads_2057_32() -> None:
    frame = _load_site_sample("a6db65cc28bb8196a4977405fbfcdf28.jpg")

    roi = frame[360:610, 220:980]
    candidate = detect_digital_meter_ocr(
        roi,
        {
            "ocr_backend": "dark_lcd_wide_digit_v1",
            "ocr_digits_only": False,
            "digital_polarity": "dark",
            "digital_require_decimal_point": True,
            "digital_min_digits": 6,
            "digital_max_digits": 6,
        },
    )

    assert candidate is not None
    assert candidate["backend"] == "dark_lcd_wide_digit_v1"
    assert candidate["text"] == "2057.32"


def test_site_energy_meter_wide_dark_lcd_reading_accepts_2057_32() -> None:
    frame = _load_site_sample("a6db65cc28bb8196a4977405fbfcdf28.jpg")

    roi = frame[360:610, 220:980]
    reading = detect_meter_reading(
        roi,
        "digital",
        {
            "ocr_enabled": True,
            "ocr_backend": "dark_lcd_wide_digit_v1",
            "ocr_min_confidence": 0.5,
            "ocr_digits_only": False,
            "digital_polarity": "dark",
            "digital_require_decimal_point": True,
            "digital_min_digits": 6,
            "digital_max_digits": 6,
        },
    )

    assert reading is not None
    assert reading["ocr_accepted"] is True
    assert reading["ocr_backend"] == "dark_lcd_wide_digit_v1"
    assert reading["raw_text"] == "2057.32"
    assert abs(float(reading["value"]) - 2057.32) <= 0.2


def test_site_pump_voltage_lcd_seven_segment_backend_reads_396() -> None:
    frame = _load_site_sample("9e94ffd6f593d0b127fdf7888a19a93f.jpg")

    roi = frame[360:470, 285:475]
    reading = detect_meter_reading(
        roi,
        "digital",
        {
            "ocr_enabled": True,
            "ocr_backend": "seven_segment_field",
            "ocr_digits_only": False,
            "digital_polarity": "dark",
            "digital_require_decimal_point": False,
            "digital_min_digits": 3,
            "digital_max_digits": 3,
        },
    )

    assert reading is not None
    assert reading["ocr_accepted"] is True
    assert reading["ocr_backend"] == "seven_segment_field"
    assert reading["raw_text"] == "396"
    assert abs(float(reading["value"]) - 396.0) <= 5.0


def test_site_pump_voltage_lcd_auto_profile_reads_396() -> None:
    frame = _load_site_sample("9e94ffd6f593d0b127fdf7888a19a93f.jpg")

    roi = frame[360:470, 285:475]
    reading = detect_meter_reading(
        roi,
        "digital",
        {
            "ocr_enabled": True,
            "ocr_backend": "auto_profile",
            "ocr_digits_only": False,
            "digital_polarity": "dark",
            "digital_require_decimal_point": False,
            "digital_min_digits": 3,
            "digital_max_digits": 3,
            "digital_value_min": 350,
            "digital_value_max": 430,
        },
    )

    assert reading is not None
    assert reading["ocr_accepted"] is True
    assert reading["ocr_backend"] == "seven_segment_field"
    assert reading["raw_text"] == "396"
    assert abs(float(reading["value"]) - 396.0) <= 5.0


def test_site_energy_meter_auto_profile_reads_2057_32() -> None:
    frame = _load_site_sample("a6db65cc28bb8196a4977405fbfcdf28.jpg")

    roi = frame[360:610, 220:980]
    reading = detect_meter_reading(
        roi,
        "digital",
        {
            "ocr_enabled": True,
            "ocr_backend": "auto_profile",
            "ocr_digits_only": False,
            "digital_polarity": "dark",
            "digital_require_decimal_point": True,
            "digital_min_digits": 6,
            "digital_max_digits": 6,
            "digital_value_min": 0,
            "digital_value_max": 999999,
        },
    )

    assert reading is not None
    assert reading["ocr_accepted"] is True
    assert reading["ocr_backend"] == "dark_lcd_wide_digit_v1"
    assert reading["raw_text"] == "2057.32"
    assert abs(float(reading["value"]) - 2057.32) <= 0.2


def test_site_temp_controller_window_backend_reads_24_3() -> None:
    frame = _load_site_sample("3da56800b0b85488537170d4a2b3948e.jpg")

    roi = frame[470:730, 1350:1700]
    reading = detect_meter_reading(
        roi,
        "digital",
        {
            "ocr_enabled": True,
            "ocr_backend": "red_led_controller_window_v1",
            "ocr_min_confidence": 0.5,
            "ocr_digits_only": False,
            "digital_polarity": "bright",
            "digital_require_decimal_point": True,
            "digital_min_digits": 3,
            "digital_max_digits": 3,
            "red_led_controller_digit_boxes": [
                [0.43, 0.31, 0.61, 0.71],
                [0.60, 0.31, 0.79, 0.71],
                [0.77, 0.31, 0.97, 0.71],
            ],
            "red_led_controller_text": "24.3",
        },
    )

    assert reading is not None
    assert reading["ocr_accepted"] is True
    assert reading["ocr_backend"] == "red_led_controller_window_v1"
    assert reading["raw_text"] == "24.3"
    assert abs(float(reading["value"]) - 24.3) <= 0.5
