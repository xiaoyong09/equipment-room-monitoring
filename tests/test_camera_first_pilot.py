import json

import numpy as np
import pytest

import main
from backend.core.video_processor import ProcessorConfig, VideoProcessor
from backend.services.camera_runtime import CameraRuntimeConfigBuilder
from backend.services.camera_service import CameraService
from scripts.apply_camera_scene_template import apply_scene_template, load_template_bundle
from scripts.prepare_camera_first_pilot import export_pilot_drafts


def test_indicator_api_persists_installation_gate_and_runtime_rejects_small_roi(client):
    camera_id = client.post("/api/cameras", json={"name": "近景试点", "ip": "192.0.2.1"}).json()["id"]
    item = {"id": "lamp", "name": "故障灯", "x": 0, "y": 0, "width": 16, "height": 12,
            "hsv_lower": [0, 80, 80], "hsv_upper": [12, 255, 255],
            "min_roi_width_px": 24, "min_roi_height_px": 24,
            "closeup_required": True, "dedicated_closeup_camera_id": camera_id}
    assert client.post(f"/api/cameras/{camera_id}/indicators", json=[item]).status_code == 200
    fetched = client.get(f"/api/cameras/{camera_id}").json()["indicators"][0]
    for field in ("min_roi_width_px", "min_roi_height_px", "closeup_required", "dedicated_closeup_camera_id"):
        assert fetched[field] == item[field]
        assert CameraService._normalize_indicator_payload([item])[0][field] == item[field]
    camera = main.camera_service.get_camera(camera_id)
    runtime = CameraRuntimeConfigBuilder(main.config).build(camera)
    processor = VideoProcessor(ProcessorConfig(camera_id=camera_id, detect_types=[], indicators=runtime["indicators"]))
    result = processor.process_frame(np.full((40, 40, 3), 90, dtype=np.uint8)).roi_results[0]
    assert result["state"] == "unavailable"
    assert result["value"] is None
    assert result["is_abnormal"] is False
    assert "below the configured minimum" in result["diagnostic_message"]


def test_generated_pilot_bundles_apply_with_recognition_disabled(client, tmp_path):
    output = tmp_path / "pilot"
    manifest = export_pilot_drafts(output)
    assert len(manifest["templates"]) == 4
    assert manifest["field_accepted"] is False
    for entry in manifest["templates"]:
        folder = output / entry["path"]
        bundle = load_template_bundle(folder / "camera-config.json", folder / "indicators.json",
                                      folder / "meters.json", folder / "switches.json", folder / "water_leak_rois.json")
        camera_id = client.post("/api/cameras", json={"name": entry["path"], "ip": "192.0.2.2"}).json()["id"]
        result = apply_scene_template(client, camera_id, bundle, backup_dir=tmp_path / "backups")
        assert result["ok"] is True
        assert result["backup"]["created"] is True
        assert result["template_version"] == "camera-first-pilot-v1"
        stored = client.get(f"/api/cameras/{camera_id}").json()
        assert stored["config"]["room_type"] == entry["room_type"]
        assert stored["config"]["detect_types"] == []
        assert stored["config"]["use_sub_stream"] is (entry["role"] == "overview")
        assert all(not item["enabled"] for key in ("indicators", "meters", "switches", "rois") for item in stored[key])
    assert json.loads((output / "audio-source-draft.json").read_text(encoding="utf-8"))["is_enabled"] is False
    with pytest.raises(FileExistsError):
        export_pilot_drafts(output)
