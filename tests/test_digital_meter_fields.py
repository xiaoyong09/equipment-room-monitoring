from copy import deepcopy

import numpy as np
import pytest

import main
import backend.core.meter_detector as meters
from backend.core.digital_meter_fields import validate_digital_meter_fields
from backend.core.video_processor import ProcessorConfig, VideoProcessor


def config():
    return {"id": "multi", "name": "综合仪表", "x": 0, "y": 0, "width": 120, "height": 80,
            "meter_type": "digital", "unit": "V", "scale_min": 0, "scale_max": 500,
            "digital_display_crop_x": 0.2, "digital_display_crop_width": 0.5,
            "sub_displays": [{"name": "status", "x": 0, "width": 0.2, "field_text_only": True},
                             {"name": "voltage", "x": 0.2, "width": 0.4, "is_primary": True},
                             {"name": "energy", "x": 0.6, "width": 0.4}],
            "alarm_rules": [{"id": "missing", "condition": "unavailable"}]}


def reader(monkeypatch, readings):
    calls = []
    def detect(frame, field):
        calls.append((frame.shape, field))
        value = readings.get(field["name"])
        return None if value is None else {"value": value, "raw_text": str(value), "recognition_source": "test"}
    monkeypatch.setattr(meters, "_detect_digital_meter_reading", detect)
    return calls


@pytest.mark.parametrize("missing", [None, "ERR", float("nan"), float("inf"), True])
def test_primary_failure_never_substitutes_energy_or_status(monkeypatch, missing):
    cfg = config()
    calls = reader(monkeypatch, {"status": "RUN", "voltage": missing, "energy": 9999})
    result = meters.detect_meter_reading(np.zeros((80, 120, 3), dtype=np.uint8), "digital", cfg)
    assert result["primary_field"] == "voltage" and result["value"] is None
    assert result["fields"]["energy"]["value"] == 9999
    assert result["reading_status"] == "unavailable"
    assert calls[1][0][1] == 48
    assert calls[1][1]["digital_display_crop_required"] is False
    assert "digital_display_crop_x" not in calls[1][1]
    assert meters.detect_meter_value(np.zeros((80, 120, 3), dtype=np.uint8), "digital", cfg) is None


def test_main_reading_recovery_and_metadata_reach_runtime_without_holding_wrong_number(monkeypatch):
    values = {"status": "RUN", "voltage": 220, "energy": 9999}
    reader(monkeypatch, values)
    detector = VideoProcessor(ProcessorConfig(meters=[config()], detect_types=[], meter_confirmation_frames=1))
    image = np.full((80, 120, 3), 80, dtype=np.uint8)
    good = detector._evaluate_indicator_meter(image)[0]
    assert good["value"] == 220 and good["primary_field"] == "voltage"
    assert good["fields"]["status"]["value"] == "RUN"
    values["voltage"] = None
    missing = detector._evaluate_indicator_meter(image)[0]
    assert missing["value"] is None and missing["primary_field"] == "voltage"
    assert missing["alarm_category"] == "recognition_unavailable" and missing["confirmed"]
    values["voltage"] = 230
    recovered = detector._evaluate_indicator_meter(image)[0]
    assert recovered["state"] != "unavailable" and recovered["value"] is not None


def test_without_explicit_primary_uses_fixed_first_numeric_field(monkeypatch):
    cfg = config()
    cfg["sub_displays"][1].pop("is_primary")
    reader(monkeypatch, {"status": "RUN", "voltage": None, "energy": 9999})
    result = meters.detect_meter_reading(np.zeros((80, 120, 3), dtype=np.uint8), "digital", cfg)
    assert result["primary_field"] == "voltage" and result["value"] is None


def test_standalone_text_field_never_raises_numeric_conversion_error(monkeypatch):
    reader(monkeypatch, {"text": "RUN"})
    cfg = {**config(), "name": "text", "field_text_only": True, "sub_displays": []}
    detector = VideoProcessor(ProcessorConfig(meters=[cfg], detect_types=[]))
    result = detector._evaluate_indicator_meter(np.full((80, 120, 3), 80, dtype=np.uint8))[0]
    assert result["value"] is None and result["text_value"] == "RUN"


@pytest.mark.parametrize("fields", [[{"name": "same"}, {"name": "same"}], [{"width": 2}],
    [{"is_primary": True, "name": "a"}, {"is_primary": True, "name": "b"}],
    [{"is_primary": True, "field_text_only": True}], [{"width": None}], [{"x": True}]])
def test_invalid_fields_rejected_before_recognition(fields):
    with pytest.raises(ValueError):
        validate_digital_meter_fields({"sub_displays": fields})


def test_secondary_fields_do_not_inherit_numeric_primary_history(monkeypatch):
    cfg = {**config(), "_history_text": "220", "_last_good_value": 220}
    calls = reader(monkeypatch, {"status": "RUN", "voltage": 220, "energy": 9999})
    meters.detect_meter_reading(np.zeros((80, 120, 3), dtype=np.uint8), "digital", cfg)
    assert calls[1][1]["_history_text"] == "220"
    assert "_history_text" not in calls[2][1] and "_last_good_value" not in calls[0][1]


def test_api_roundtrip_preserves_fields_and_rejects_invalid_replacement(client):
    camera = main.camera_service.create_camera(name="综合表", ip="192.0.2.50")
    cfg = config()
    cfg.update(digital_meter_template_id="three-field-v1", ocr_timeout_seconds=12)
    url = f"/api/cameras/{camera.id}/meters"
    assert client.post(url, json=[cfg]).status_code == 200
    before = main.camera_service.get_camera(camera.id).to_dict()
    assert before["meters"][0]["sub_displays"] == cfg["sub_displays"]
    bad = deepcopy(cfg)
    bad["sub_displays"][0]["is_primary"] = True
    assert client.post(url, json=[bad]).status_code == 400
    assert client.post(f"/api/cameras/{camera.id}/roi-preview", json={"meters": [bad]}).status_code == 400
    assert client.post("/api/cabinet-roi-templates", json={"id": "bad", "meters": [bad]}).status_code == 400
    assert main.camera_service.get_camera(camera.id).to_dict() == before
