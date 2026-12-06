import importlib.util
import json
import subprocess
import sys
from pathlib import Path

from PIL import Image


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = PROJECT_ROOT / "scripts" / "append_field_roi_sample.py"


def _load_script_module():
    spec = importlib.util.spec_from_file_location("append_field_roi_sample", SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _write_png(path: Path, color: tuple[int, int, int] = (255, 255, 255)) -> None:
    Image.new("RGB", (2, 2), color).save(path)


def test_append_field_roi_sample_imports_deidentified_image_with_template(tmp_path):
    manifest_path = tmp_path / "manifest.json"
    image_root = tmp_path / "images"
    source_image = tmp_path / "source.png"
    source_image.write_bytes(
        bytes.fromhex(
            "89504e470d0a1a0a0000000d4948445200000001000000010802000000907753de0000000c4944415408d763f8ffff3f0005fe02fea73581e40000000049454e44ae426082"
        )
    )
    manifest_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "sample_set": "tmp-field-roi",
                "samples": [
                    {
                        "id": "switch-template",
                        "roi_type": "switch",
                        "challenge_tags": ["fixed_camera", "selector_angle", "nominal"],
                        "image": "images/switch_template.png",
                        "roi": {
                            "id": "switch-mode",
                            "x": 0,
                            "y": 0,
                            "width": 120,
                            "height": 120,
                            "detect_mode": "angle",
                            "center_x": 60,
                            "center_y": 60,
                            "states": [
                                {"code": "auto", "label": "自动", "angle": 90},
                                {"code": "manual", "label": "手动", "angle": 270},
                            ],
                            "normal_state": "auto",
                        },
                        "expected": {"state": "auto"},
                    }
                ],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    result = subprocess.run(
        [
            sys.executable,
            "scripts/append_field_roi_sample.py",
            "--manifest",
            str(manifest_path),
            "--image-root",
            str(image_root),
            "--source-image",
            str(source_image),
            "--sample-id",
            "switch-field-001",
            "--roi-type",
            "switch",
            "--expected-state",
            "auto",
            "--template-sample-id",
            "switch-template",
            "--challenge-tags",
            "fixed_camera,label_nearby,field_deidentified",
        ],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        timeout=300,
    )

    assert result.returncode == 0, result.stdout + "\n" + result.stderr
    body = json.loads(result.stdout)
    imported_image = manifest_path.parent / body["image"]
    assert imported_image.exists()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    imported = next(item for item in manifest["samples"] if item["id"] == "switch-field-001")
    assert imported["roi_type"] == "switch"
    assert imported["roi"]["states"][0]["code"] == "auto"
    assert imported["challenge_tags"] == ["fixed_camera", "label_nearby", "field_deidentified"]
    assert imported["source"] == "field_roi_deidentified"
    assert imported["expected"] == {"state": "auto"}


def test_append_field_roi_sample_rejects_duplicate_source_hash(tmp_path):
    module = _load_script_module()
    manifest_path = tmp_path / "manifest.json"
    image_root = tmp_path / "images"
    source_image = tmp_path / "source.png"
    _write_png(source_image, (120, 10, 10))
    source_hash = module._file_sha256(source_image)
    manifest_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "sample_set": "tmp-field-roi",
                "samples": [
                    {
                        "id": "switch-template",
                        "roi_type": "switch",
                        "challenge_tags": ["fixed_camera", "selector_angle", "nominal"],
                        "image": "images/switch_template.png",
                        "roi": {
                            "id": "switch-mode",
                            "x": 0,
                            "y": 0,
                            "width": 120,
                            "height": 120,
                            "detect_mode": "angle",
                            "center_x": 60,
                            "center_y": 60,
                            "states": [
                                {"code": "auto", "label": "自动", "angle": 90},
                                {"code": "manual", "label": "手动", "angle": 270},
                            ],
                            "normal_state": "auto",
                        },
                        "expected": {"state": "auto"},
                    },
                    {
                        "id": "switch-field-existing",
                        "roi_type": "switch",
                        "challenge_tags": ["fixed_camera", "field_deidentified"],
                        "image": "images/switch-field-existing.png",
                        "roi": {"id": "switch-mode"},
                        "expected": {"state": "auto"},
                        "source": "field_roi_deidentified",
                        "source_sha256": source_hash,
                        "imported_at": "2026-07-12T00:00:00+00:00",
                    },
                ],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    try:
        module.append_sample(
            manifest_path=manifest_path,
            image_root=image_root,
            source_image=source_image,
            sample_id="switch-field-duplicate",
            roi_type="switch",
            expected_state="auto",
            challenge_tags=["fixed_camera", "field_deidentified"],
            template_sample_id="switch-template",
        )
    except ValueError as exc:
        assert "source image already imported" in str(exc)
        assert "switch-field-existing" in str(exc)
    else:
        raise AssertionError("duplicate source hash should be rejected")


def test_append_field_roi_sample_supports_water_baseline_import(tmp_path):
    module = _load_script_module()
    manifest_path = tmp_path / "manifest.json"
    image_root = tmp_path / "images"
    source_image = tmp_path / "wet.png"
    baseline_image = tmp_path / "baseline.png"
    source_image.write_bytes(
        bytes.fromhex(
            "89504e470d0a1a0a0000000d4948445200000001000000010802000000907753de0000000c4944415408d763f8ffff3f0005fe02fea73581e40000000049454e44ae426082"
        )
    )
    baseline_image.write_bytes(
        bytes.fromhex(
            "89504e470d0a1a0a0000000d4948445200000001000000010802000000907753de0000000c4944415408d763f8ffff3f0005fe02fea73581e40000000049454e44ae426082"
        )
    )
    manifest_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "sample_set": "tmp-field-roi",
                "samples": [
                    {
                        "id": "water-template",
                        "roi_type": "water_leak",
                        "challenge_tags": ["fixed_camera", "baseline_reference", "dry_floor"],
                        "image": "images/water_template.png",
                        "baseline_image": "images/water_template_base.png",
                        "roi": {
                            "id": "water-floor",
                            "x": 0,
                            "y": 0,
                            "width": 128,
                            "height": 96,
                            "diff_threshold": 20,
                            "change_ratio_threshold": 0.12,
                        },
                        "expected": {"state": "dry"},
                    }
                ],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    sample = module.append_sample(
        manifest_path=manifest_path,
        image_root=image_root,
        source_image=source_image,
        sample_id="water-field-001",
        roi_type="water_leak",
        expected_state="wet",
        challenge_tags=["fixed_camera", "wet_floor", "field_deidentified"],
        template_sample_id="water-template",
        baseline_image=baseline_image,
    )

    assert sample["baseline_image"].endswith("water-field-001-baseline.png")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    imported = next(item for item in manifest["samples"] if item["id"] == "water-field-001")
    assert imported["expected"] == {"state": "wet"}
    assert imported["baseline_image"].endswith("water-field-001-baseline.png")


def test_append_field_roi_samples_batch_imports_multiple_items(tmp_path):
    manifest_path = tmp_path / "manifest.json"
    image_root = tmp_path / "images"
    batch_path = tmp_path / "batch.json"
    switch_source = tmp_path / "switch.png"
    water_source = tmp_path / "water.png"
    water_baseline = tmp_path / "water-baseline.png"
    _write_png(switch_source, (220, 20, 20))
    _write_png(water_source, (20, 80, 220))
    _write_png(water_baseline, (20, 180, 80))
    manifest_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "sample_set": "tmp-field-roi",
                "samples": [
                    {
                        "id": "switch-template",
                        "roi_type": "switch",
                        "challenge_tags": ["fixed_camera", "selector_angle", "nominal"],
                        "image": "images/switch_template.png",
                        "roi": {
                            "id": "switch-mode",
                            "x": 0,
                            "y": 0,
                            "width": 120,
                            "height": 120,
                            "detect_mode": "angle",
                            "center_x": 60,
                            "center_y": 60,
                            "states": [
                                {"code": "auto", "label": "自动", "angle": 90},
                                {"code": "manual", "label": "手动", "angle": 270}
                            ],
                            "normal_state": "auto"
                        },
                        "expected": {"state": "auto"}
                    },
                    {
                        "id": "water-template",
                        "roi_type": "water_leak",
                        "challenge_tags": ["fixed_camera", "baseline_reference", "dry_floor"],
                        "image": "images/water_template.png",
                        "baseline_image": "images/water_template_base.png",
                        "roi": {
                            "id": "water-floor",
                            "x": 0,
                            "y": 0,
                            "width": 128,
                            "height": 96,
                            "diff_threshold": 20,
                            "change_ratio_threshold": 0.12
                        },
                        "expected": {"state": "dry"}
                    }
                ]
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    batch_path.write_text(
        json.dumps(
            {
                "items": [
                    {
                        "source_image": str(switch_source),
                        "sample_id": "switch-field-002",
                        "roi_type": "switch",
                        "expected_state": "auto",
                        "template_sample_id": "switch-template",
                        "challenge_tags": ["fixed_camera", "label_nearby", "field_deidentified"],
                    },
                    {
                        "source_image": str(water_source),
                        "baseline_image": str(water_baseline),
                        "sample_id": "water-field-002",
                        "roi_type": "water_leak",
                        "expected_state": "wet",
                        "template_sample_id": "water-template",
                        "challenge_tags": ["fixed_camera", "wet_floor", "field_deidentified"],
                    },
                ]
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    result = subprocess.run(
        [
            sys.executable,
            "scripts/append_field_roi_samples_batch.py",
            "--manifest",
            str(manifest_path),
            "--image-root",
            str(image_root),
            "--batch-file",
            str(batch_path),
        ],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        timeout=300,
    )

    assert result.returncode == 0, result.stdout + "\n" + result.stderr
    body = json.loads(result.stdout)
    assert body["imported"] == 2
    assert len(body["items"]) == 2
    assert body["imported_sample_ids"] == ["switch-field-002", "water-field-002"]
    assert body["new_challenge_tags"] == ["field_deidentified", "fixed_camera", "label_nearby", "wet_floor"]
    assert body["remaining_coverage_gaps"]["switch"] == [
        "normal_state_deviation",
        "glare",
        "occlusion",
        "view_angle",
        "cabinet_type_pump_control",
    ]
    assert body["sample_pool_quality"]["summary"]["imported_deidentified_samples"] == 2
    assert body["sample_pool_quality"]["summary"]["duplicate_source_group_count"] == 0
    assert body["sample_pool_quality"]["summary"]["deidentification_issue_count"] == 0
    assert any(hint["roi_type"] == "switch" for hint in body["coverage_gap_hints"])
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    ids = {item["id"] for item in manifest["samples"]}
    assert {"switch-field-002", "water-field-002"}.issubset(ids)


def test_append_field_roi_sample_supports_digital_meter_template_library(tmp_path):
    module = _load_script_module()
    manifest_path = tmp_path / "manifest.json"
    image_root = tmp_path / "images"
    source_image = tmp_path / "meter.png"
    source_image.write_bytes(
        bytes.fromhex(
            "89504e470d0a1a0a0000000d4948445200000001000000010802000000907753de0000000c4944415408d763f8ffff3f0005fe02fea73581e40000000049454e44ae426082"
        )
    )
    manifest_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "sample_set": "tmp-field-roi",
                "samples": [],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    sample = module.append_sample(
        manifest_path=manifest_path,
        image_root=image_root,
        source_image=source_image,
        sample_id="meter-field-034ae",
        roi_type="meter",
        expected_state="normal",
        challenge_tags=["fixed_camera", "field_deidentified", "char_window"],
        template_sample_id="",
        digital_meter_template_id="red-char-window-3field-v1",
    )

    assert sample["roi_type"] == "meter"
    assert sample["digital_meter_template_id"] == "red-char-window-3field-v1"
    assert sample["roi"]["meter_type"] == "digital"
    assert len(sample["roi"]["sub_displays"]) == 3
    assert sample["roi"]["sub_displays"][0]["name"] == "status"
    assert sample["roi"]["sub_displays"][1]["name"] == "value"
    assert sample["roi"]["sub_displays"][2]["name"] == "unit"

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    imported = next(item for item in manifest["samples"] if item["id"] == "meter-field-034ae")
    assert imported["digital_meter_template_id"] == "red-char-window-3field-v1"
    assert imported["roi"]["sub_displays"][1]["ocr_backend"] == "red_led_char_window_field_v1"


def test_field_roi_batch_example_declares_required_item_fields():
    example_path = PROJECT_ROOT / "samples" / "field-roi" / "field-roi-batch.example.json"
    payload = json.loads(example_path.read_text(encoding="utf-8"))

    assert isinstance(payload.get("items"), list)
    assert len(payload["items"]) >= 2

    switch_item = next(item for item in payload["items"] if item["roi_type"] == "switch")
    assert {
        "source_image",
        "sample_id",
        "roi_type",
        "expected_state",
        "template_sample_id",
        "challenge_tags",
    }.issubset(set(switch_item))

    water_item = next(item for item in payload["items"] if item["roi_type"] == "water_leak")
    assert "baseline_image" in water_item


def test_field_roi_batch_example_can_include_digital_meter_template_id():
    example_path = PROJECT_ROOT / "samples" / "field-roi" / "field-roi-batch.example.json"
    payload = json.loads(example_path.read_text(encoding="utf-8"))

    meter_item = next(item for item in payload["items"] if item["roi_type"] == "meter")
    assert meter_item["digital_meter_template_id"] == "red-char-window-3field-v1"
