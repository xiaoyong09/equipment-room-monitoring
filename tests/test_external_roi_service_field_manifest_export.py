import importlib.util
import json
import subprocess
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = PROJECT_ROOT / "scripts" / "export_external_roi_service_manifest_from_field_roi.py"


PNG_BYTES = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010802000000907753de"
    "0000000c4944415408d763f8ffff3f0005fe02fea73581e40000000049454e44ae426082"
)


def _load_script_module():
    spec = importlib.util.spec_from_file_location("export_external_roi_service_manifest_from_field_roi", SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_export_field_roi_manifest_keeps_only_external_service_roi_types(tmp_path):
    module = _load_script_module()
    image_dir = tmp_path / "images"
    image_dir.mkdir()
    (image_dir / "panel.png").write_bytes(PNG_BYTES)
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "sample_set": "field-source",
                "samples": [
                    {
                        "id": "indicator-on",
                        "roi_type": "indicator",
                        "image": "images/panel.png",
                        "roi": {"id": "same-roi", "x": 0, "y": 0, "width": 1, "height": 1},
                        "expected": {"state": "on"},
                        "challenge_tags": ["field_sample"],
                    },
                    {
                        "id": "meter-high",
                        "roi_type": "meter",
                        "image": "images/panel.png",
                        "roi": {"id": "same-roi", "x": 0, "y": 0, "width": 1, "height": 1, "meter_type": "analog"},
                        "expected": {"state": "high", "value": 90},
                    },
                    {
                        "id": "water-wet",
                        "roi_type": "water_leak",
                        "image": "images/panel.png",
                        "roi": {"id": "water", "x": 0, "y": 0, "width": 1, "height": 1},
                        "expected": {"state": "wet"},
                    },
                    {
                        "id": "indicator-blink",
                        "roi_type": "indicator",
                        "frames": ["images/panel.png", "images/panel.png"],
                        "roi": {"id": "blink", "x": 0, "y": 0, "width": 1, "height": 1},
                        "expected": {"state": "blink"},
                    },
                    {
                        "id": "optional-missing",
                        "roi_type": "meter",
                        "image": "images/missing.png",
                        "optional_asset": True,
                        "roi": {"id": "missing", "x": 0, "y": 0, "width": 1, "height": 1},
                        "expected": {"state": "normal"},
                    },
                ],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    exported = module.build_external_manifest(manifest_path, tmp_path / "out", "external-field")

    assert exported["schema_version"] == 1
    assert exported["sample_set"] == "external-field"
    assert [item["id"] for item in exported["samples"]] == ["indicator-on", "meter-high"]
    assert [item["roi"]["id"] for item in exported["samples"]] == ["indicator-on", "meter-high"]
    assert len({item["image"] for item in exported["samples"]}) == 1
    assert exported["conversion"]["source_total"] == 5
    assert exported["conversion"]["exported"] == 2
    assert exported["conversion"]["skipped"] == 3
    assert exported["conversion"]["isolation"]["writes_business_data"] is False
    assert exported["conversion"]["isolation"]["imports_visionos_modules"] is False
    assert {
        item["reason"] for item in exported["conversion"]["skipped_samples"]
    } == {
        "unsupported_roi_type",
        "multi_frame_sample_not_supported_by_external_batch",
        "optional_asset_missing",
    }


def test_export_field_roi_manifest_can_crop_each_roi_image(tmp_path):
    module = _load_script_module()
    import cv2
    import numpy as np

    image_dir = tmp_path / "images"
    image_dir.mkdir()
    ok, encoded = cv2.imencode(".png", np.zeros((2, 2, 3), dtype=np.uint8))
    assert ok
    (image_dir / "panel.png").write_bytes(encoded.tobytes())
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "sample_set": "field-source",
                "samples": [
                    {
                        "id": "indicator-on",
                        "roi_type": "indicator",
                        "image": "images/panel.png",
                        "roi": {"id": "same-roi", "x": 0, "y": 0, "width": 1, "height": 1},
                        "expected": {"state": "on"},
                    },
                    {
                        "id": "meter-high",
                        "roi_type": "meter",
                        "image": "images/panel.png",
                        "roi": {
                            "id": "same-roi",
                            "x": 0,
                            "y": 0,
                            "width": 1,
                            "height": 1,
                            "meter_type": "analog",
                            "center_x": 0.5,
                            "center_y": 0.5,
                        },
                        "expected": {"state": "high", "value": 90},
                    },
                ],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    exported = module.build_external_manifest(
        manifest_path,
        tmp_path / "out",
        "external-field-cropped",
        crop_roi_images=True,
    )

    assert exported["conversion"]["isolation"]["crops_roi_images"] is True
    assert len({item["image"] for item in exported["samples"]}) == 2
    assert all((tmp_path / "out" / item["image"]).exists() for item in exported["samples"])
    assert all(item["roi"]["x"] == 0 and item["roi"]["y"] == 0 for item in exported["samples"])
    assert all(item["roi"]["width"] == 1 and item["roi"]["height"] == 1 for item in exported["samples"])


def test_export_field_roi_manifest_keeps_full_frame_for_relative_digital_display_crop(tmp_path):
    module = _load_script_module()
    import cv2
    import numpy as np

    image_dir = tmp_path / "images"
    image_dir.mkdir()
    ok, encoded = cv2.imencode(".png", np.zeros((12, 16, 3), dtype=np.uint8))
    assert ok
    (image_dir / "meter.png").write_bytes(encoded.tobytes())
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "sample_set": "field-source",
                "samples": [
                    {
                        "id": "meter-relative-display",
                        "roi_type": "meter",
                        "image": "images/meter.png",
                        "roi": {
                            "id": "meter-relative-display",
                            "x": 0,
                            "y": 0,
                            "width": 8,
                            "height": 6,
                            "meter_type": "digital",
                            "digital_display_crop_x": 0.25,
                            "digital_display_crop_y": 0.25,
                            "digital_display_crop_width": 0.5,
                            "digital_display_crop_height": 0.5,
                        },
                        "expected": {"state": "normal"},
                    }
                ],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    exported = module.build_external_manifest(
        manifest_path,
        tmp_path / "out",
        "external-field-cropped",
        crop_roi_images=True,
    )

    sample = exported["samples"][0]
    assert sample["source"]["roi_images_cropped"] is False
    assert sample["source"]["full_frame_digital_context"] is True
    assert sample["image"].startswith("images/")
    assert (tmp_path / "out" / sample["image"]).read_bytes() == (image_dir / "meter.png").read_bytes()
    assert sample["roi"]["width"] == 16
    assert sample["roi"]["height"] == 12
    assert sample["roi"]["digital_display_crop_width"] == 0.5


def test_export_field_roi_manifest_cli_writes_manifest_and_report(tmp_path):
    image_dir = tmp_path / "images"
    image_dir.mkdir()
    (image_dir / "panel.png").write_bytes(PNG_BYTES)
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "sample_set": "field-source",
                "samples": [
                    {
                        "id": "switch-auto",
                        "roi_type": "switch",
                        "image": "images/panel.png",
                        "roi": {"id": "switch", "x": 0, "y": 0, "width": 1, "height": 1},
                        "expected": {"state": "auto"},
                    }
                ],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    output_dir = tmp_path / "external"

    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT_PATH),
            "--source-manifest",
            str(manifest_path),
            "--output-dir",
            str(output_dir),
            "--sample-set",
            "external-field-cli",
        ],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        timeout=30,
    )

    assert result.returncode == 0, result.stdout + "\n" + result.stderr
    body = json.loads(result.stdout)
    assert body["ok"] is True
    assert body["exported"] == 1
    assert (output_dir / "manifest.json").exists()
    assert (output_dir / "conversion-report.json").exists()
    assert (output_dir / "conversion-report.md").exists()
    generated = json.loads((output_dir / "manifest.json").read_text(encoding="utf-8"))
    assert generated["samples"][0]["id"] == "switch-auto"
    assert generated["samples"][0]["image"].startswith("images/")
