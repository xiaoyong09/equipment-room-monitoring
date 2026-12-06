from types import SimpleNamespace

import numpy as np
import pytest

import main
from backend.core.video_processor import ProcessorConfig, VideoProcessor
from backend.core.roi_alarm_rules import evaluate_roi_alarm_rules
from backend.services.camera_service import CameraService


def processor(hold=3, **kwargs):
    meter = {"id": "meter", "name": "测试仪表", "x": 0, "y": 0, "width": 20, "height": 20,
             "meter_type": "digital", "digital_display_crop_required": False, "threshold_max": 50,
             "meter_hold_last_good_frames": hold,
             "alarm_rules": [{"id": "high", "condition": "value_gt", "threshold": 50},
                             {"id": "missing", "condition": "unavailable", "confirmation_frames": 2}], **kwargs}
    return VideoProcessor(ProcessorConfig(meters=[meter], detect_types=[], meter_confirmation_frames=1)), meter


def use_reader(monkeypatch, values):
    iterator = iter(values)
    def read(*args):
        value = next(iterator)
        return None if value is None else {"value": value, "raw_text": str(value)}
    monkeypatch.setattr("backend.core.video_processor.detect_meter_reading", read)


def sample(detector):
    return detector._evaluate_indicator_meter(np.full((20, 20, 3), 80, dtype=np.uint8))[0]


def test_unreadable_history_is_reference_only_and_recovery_uses_new_reading(monkeypatch):
    detector, _ = processor(hold=2)
    now = [100.0]
    monkeypatch.setattr("backend.core.video_processor.time.monotonic", lambda: now[0])
    use_reader(monkeypatch, [20, None, None, None, 40])
    assert sample(detector)["value"] == 20
    now[0] = 109
    first = sample(detector)
    assert first["value"] is None and first["state"] == "unavailable" and first["meter_reference_only"]
    assert first["meter_reference_value"] == 20 and first["meter_reference_age_seconds"] == 9
    assert first["rule_id"] == "missing" and not first["confirmed"]
    assert sample(detector)["confirmed"]
    expired = sample(detector)
    assert expired["meter_reference_expired"] and expired["meter_reference_value"] is None
    assert not detector._meter_last_good and not detector._meter_value_histories
    recovered = sample(detector)
    assert recovered["value"] == 40 and recovered["state"] != "unavailable"


def test_rejected_changes_cannot_pin_old_normal_value_forever(monkeypatch):
    detector, _ = processor(hold=2, meter_max_delta=5)
    use_reader(monkeypatch, [20, 80, 80, 80, 80])
    sample(detector)
    for _ in range(2):
        rejected = sample(detector)
        assert rejected["value"] is None and rejected["rule_id"] == "missing"
        assert rejected["meter_rejected_value"] == 80 and rejected["meter_reference_value"] == 20
    assert sample(detector)["meter_reference_expired"]
    new_value = sample(detector)
    assert new_value["value"] == 80 and new_value["rule_id"] == "high" and new_value["confirmed"]


def test_unavailable_count_and_duration_start_while_reference_is_retained(monkeypatch):
    detector, meter = processor(hold=10)
    meter["alarm_rules"][1]["duration_seconds"] = 5
    now = [100.0]
    monkeypatch.setattr("backend.core.video_processor.time.monotonic", lambda: now[0])
    use_reader(monkeypatch, [20, None, None, None])
    sample(detector)
    now[0] = 101
    assert not sample(detector)["confirmed"]
    now[0] = 105
    assert not sample(detector)["confirmed"]
    now[0] = 107
    alert = sample(detector)
    assert alert["confirmed"] and alert["meter_reference_value"] == 20
    assert alert["abnormal_duration_seconds"] == 6 and alert["alarm_category"] == "recognition_unavailable"


def test_zero_reference_limit_is_honored_at_runtime_and_save_preview_api(client, monkeypatch):
    detector, meter = processor(hold=0)
    use_reader(monkeypatch, [20, None, 40])
    sample(detector)
    assert sample(detector)["value"] is None
    assert not detector._meter_last_good
    assert sample(detector)["value"] == 40
    camera = main.camera_service.create_camera(name="零参考测试", ip="192.0.2.61")
    response = client.post(f"/api/cameras/{camera.id}/meters", json=[meter])
    assert response.status_code == 200
    assert main.camera_service.get_camera(camera.id).meters[0].meter_hold_last_good_frames == 0
    preview = client.post(f"/api/cameras/{camera.id}/roi-preview", json={"meters": [meter]})
    assert preview.status_code == 200 and preview.json()["meters"][0]["meter_hold_last_good_frames"] == 0


@pytest.mark.parametrize("bad", [float("inf"), float("nan"), True, "ERR"])
def test_nonfinite_or_nonnumeric_reading_never_poisons_meter_history(monkeypatch, bad):
    detector, _ = processor()
    use_reader(monkeypatch, [20, bad, 40])
    sample(detector)
    assert sample(detector)["value"] is None
    assert not detector._meter_last_good and not detector._meter_value_histories
    assert sample(detector)["value"] == 40


def test_old_high_reference_does_not_trigger_equipment_alarm_and_payload_preserves_context(monkeypatch):
    detector, _ = processor()
    use_reader(monkeypatch, [80, None, None])
    assert sample(detector)["rule_id"] == "high"
    first = sample(detector)
    assert first["rule_id"] == "missing" and first["value"] is None and not first["confirmed"]
    alert = sample(detector)
    camera = SimpleNamespace(id="camera", name="机位", indicators=[], meters=[], switches=[], rois=[],
                             config=SimpleNamespace(cabinet_name="测试柜", scene_name=""))
    payload = CameraService._build_roi_alarm_payload(camera, alert)
    assert payload["current_value"] is None and payload["meter_reference_value"] == 80
    assert payload["meter_reference_only"] and payload["alarm_category"] == "recognition_unavailable"


def test_legacy_referenced_result_cannot_match_numeric_equipment_rules():
    raw = {"roi_type": "meter", "value": 80, "state": "normal", "meter_value_status": "held_last_good"}
    matched = evaluate_roi_alarm_rules(raw, [{"condition": "value_gt", "threshold": 50}, {"condition": "unavailable"}])
    assert matched["rule_condition"] == "unavailable"


def test_mad_rejection_expires_and_allows_next_new_window(monkeypatch):
    detector, _ = processor(hold=1, meter_mad_multiplier=3, meter_mad_min_delta=1)
    use_reader(monkeypatch, [20, 20.1, 19.9, 80, 80, 80])
    for _ in range(3):
        sample(detector)
    first = sample(detector)
    assert first["meter_value_status"] == "rejected_mad_outlier" and first["value"] is None
    assert sample(detector)["meter_reference_expired"]
    assert sample(detector)["value"] == 80


def test_bad_quality_cannot_seed_last_good_history(monkeypatch):
    detector, _ = processor()
    use_reader(monkeypatch, [20, 999, 40])
    sample(detector)
    quality = {"quality_ok": False, "quality_status": "too_bright", "quality_score": 0,
               "diagnostic_message": "画面过曝"}
    monkeypatch.setattr(detector, "_build_roi_quality_metadata", lambda *args: quality)
    assert sample(detector)["value"] is None
    assert not detector._meter_last_good and not detector._meter_value_histories
    monkeypatch.setattr(detector, "_build_roi_quality_metadata", lambda *args: None)
    assert sample(detector)["value"] == 40


def test_zero_reference_limit_clears_history_on_rejected_spike(monkeypatch):
    detector, _ = processor(hold=0, meter_max_delta=5)
    use_reader(monkeypatch, [20, 80, 80])
    sample(detector)
    result = sample(detector)
    assert result["value"] is None and result["meter_reference_expired"]
    assert result["meter_reference_value"] is None and not detector._meter_last_good
    assert sample(detector)["value"] == 80


def test_old_reference_only_evidence_cannot_pass_a_numeric_review(client, monkeypatch):
    import base64
    from datetime import datetime
    import cv2
    from backend.models.camera import CameraMeter

    service = main.camera_service
    camera = service.create_camera(name="历史样本核对", ip="192.0.2.62")
    camera.meters = [CameraMeter(id="meter", name="仪表", x=0, y=0, width=20, height=20,
                                 meter_type="digital", scale_min=0, scale_max=100, digital_display_crop_required=False)]
    service.update_camera(camera)
    service._processors[camera.id] = SimpleNamespace(get_stats=lambda: {"last_frame_at": datetime.now().isoformat()})
    _, encoded = cv2.imencode(".jpg", np.full((20, 20, 3), 80, dtype=np.uint8))
    monkeypatch.setattr(service, "capture_snapshot", lambda camera_id: base64.b64encode(encoded).decode())
    monkeypatch.setattr("backend.core.video_processor.detect_meter_reading", lambda *args: {"value": 20, "raw_text": "20"})
    try:
        url = f"/api/cameras/{camera.id}/point-verification/meter/meter"
        signature = client.get(url).json()["configuration_signature"]
        captured = client.post(url + "/capture", json={"configuration_signature": signature})
        assert captured.status_code == 200
        record = captured.json()
        # Simulate a persisted result from the former runtime contract.
        record["result"].update(meter_value_status="held_last_good", meter_reference_only=True)
        main.db_service.save_roi_point_observation(record)
        reviewed = client.post(url + f"/review/{record['id']}", json={"operator": "测试工程师",
            "semantics_confirmed": True, "actual_value": 20, "tolerance": 0.1})
        assert reviewed.status_code == 200
        assert reviewed.json()["failed_count"] == 1 and reviewed.json()["passed_count"] == 0
    finally:
        service._processors.pop(camera.id, None)
