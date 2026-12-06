from copy import deepcopy
from datetime import datetime
from types import SimpleNamespace

import numpy as np
import pytest

import main
from backend.core.roi_freshness import project_roi_freshness
from backend.core.video_processor import ProcessorConfig, VideoProcessor


def processor():
    meter = {"id": "meter", "x": 0, "y": 0, "width": 20, "height": 20, "meter_type": "digital",
             "digital_display_crop_required": False, "threshold_max": 50}
    return VideoProcessor(ProcessorConfig(meters=[meter], detect_types=[], meter_confirmation_frames=2))


def test_fresh_age_stales_without_rewriting_cache_or_generating_alert(monkeypatch):
    now = [100.0]
    monkeypatch.setattr("backend.core.video_processor.time.monotonic", lambda: now[0])
    monkeypatch.setattr("backend.core.video_processor.detect_meter_reading", lambda *args: {"value": 80})
    detector = processor()
    image = np.full((20, 20, 3), 80, dtype=np.uint8)
    detector.process_frame(image)
    detector.process_frame(image)
    before = deepcopy(detector._latest_roi_results)
    assert detector.get_latest_roi_results()[0]["confirmed"]
    camera = SimpleNamespace(id="cam", name="机位", config=SimpleNamespace(cabinet_name="", scene_name=""),
                             indicators=[], meters=[], switches=[], rois=[])
    from backend.services.camera_service import CameraService
    payload = CameraService._build_roi_alarm_payload(camera, detector.get_latest_roi_results()[0])
    assert payload["roi_freshness"] == "fresh" and payload["roi_observed_at"]
    now[0] = 115
    assert detector.get_latest_roi_results()[0]["roi_freshness"] == "fresh"
    now[0] = 115.01
    stale = detector.get_latest_roi_results()[0]
    assert stale["roi_freshness"] == "stale" and stale["value"] is None
    assert stale["state"] == "stale" and not stale["confirmed"] and not stale["is_abnormal"]
    assert detector._latest_roi_results == before
    assert stale["roi_observed_at"].endswith("+00:00")
    stale["fields"]["test"] = 1
    assert detector._latest_roi_results == before


def test_new_frames_after_gap_restart_equipment_confirmation_and_meter_history(monkeypatch):
    now = [100.0]
    monkeypatch.setattr("backend.core.video_processor.time.monotonic", lambda: now[0])
    monkeypatch.setattr("backend.core.video_processor.detect_meter_reading", lambda *args: {"value": 80})
    detector = processor()
    image = np.full((20, 20, 3), 80, dtype=np.uint8)
    assert not detector.process_frame(image).roi_results[0]["confirmed"]
    now[0] = 140
    restarted = detector.process_frame(image).roi_results[0]
    assert restarted["confirmation_count"] == 1 and not restarted["confirmed"]
    assert len(detector._meter_value_histories["meter"]) == 1
    now[0] = 141
    assert detector.process_frame(image).roi_results[0]["confirmed"]


def test_gap_does_not_count_toward_unavailable_duration(monkeypatch):
    now = [100.0]
    monkeypatch.setattr("backend.core.video_processor.time.monotonic", lambda: now[0])
    detector = VideoProcessor(ProcessorConfig(detect_types=[], indicator_confirmation_frames=1,
        indicators=[{"id": "lamp", "width": 20, "height": 20, "hsv_calibrated": False,
                     "alarm_rules": [{"id": "missing", "condition": "unavailable", "duration_seconds": 5}]}]))
    image = np.full((20, 20, 3), 80, dtype=np.uint8)
    detector.process_frame(image)
    now[0] = 140
    resumed = detector.process_frame(image).roi_results[0]
    assert resumed["abnormal_duration_seconds"] == 0 and not resumed["confirmed"]
    now[0] = 146
    assert detector.process_frame(image).roi_results[0]["confirmed"]


def test_recent_input_frames_cannot_refresh_stalled_roi_processing(monkeypatch):
    now = [100.0]
    monkeypatch.setattr("backend.core.video_processor.time.monotonic", lambda: now[0])
    monkeypatch.setattr("backend.core.video_processor.detect_meter_reading", lambda *args: {"value": 20})
    detector = processor()
    detector.process_frame(np.full((20, 20, 3), 80, dtype=np.uint8))
    now[0] = 140
    detector._stats["last_frame_at"] = datetime.now().isoformat()
    detector._stats["last_analyze_at"] = datetime.now().isoformat()
    assert detector.get_latest_roi_results()[0]["state"] == "stale"


def test_slow_processing_of_an_old_frame_does_not_publish_fresh_or_alarm(monkeypatch):
    now = [100.0]
    monkeypatch.setattr("backend.core.video_processor.time.monotonic", lambda: now[0])
    def slow_read(*args):
        now[0] = 140
        return {"value": 80}
    monkeypatch.setattr("backend.core.video_processor.detect_meter_reading", slow_read)
    detector = processor()
    detector.config.meter_confirmation_frames = 1
    callback = []
    detector.alert_callback = lambda *args: callback.append(args)
    result = detector.process_frame(np.full((20, 20, 3), 80, dtype=np.uint8))
    assert result.roi_results[0]["roi_freshness"] == "stale" and result.detections == [] and not callback
    assert not detector._meter_value_histories


@pytest.mark.parametrize("age", [None, -1, float("inf"), float("nan")])
def test_unknown_age_cannot_prove_a_result_is_current(age):
    result = project_roi_freshness({"roi_type": "meter", "value": 220, "state": "normal", "confirmed": True}, age)
    assert result["roi_freshness"] == "unverified" and result["value"] is None


def test_api_no_processor_cache_is_inactive_even_if_previous_result_was_fresh(client, monkeypatch):
    service = main.camera_service
    camera = service.create_camera(name="时效测试", ip="192.0.2.70")
    detector = processor()
    monkeypatch.setattr("backend.core.video_processor.detect_meter_reading", lambda *args: {"value": 20})
    detector.process_frame(np.full((20, 20, 3), 80, dtype=np.uint8))
    service._processors[camera.id] = detector
    try:
        response = client.get(f"/api/cameras/{camera.id}/roi-results")
        assert response.status_code == 200 and response.json()["items"][0]["value"] == 20
        service._processors.pop(camera.id)
        cached = client.get(f"/api/cameras/{camera.id}/roi-results").json()["items"][0]
        assert cached["roi_freshness"] == "inactive" and cached["value"] is None
    finally:
        service._processors.pop(camera.id, None)


def test_legacy_processor_without_age_is_unverified(client):
    service = main.camera_service
    camera = service.create_camera(name="旧结果", ip="192.0.2.71")
    service._processors[camera.id] = SimpleNamespace(get_latest_roi_results=lambda: [{"roi_id": "lamp", "state": "on", "value": 1}])
    try:
        item = client.get(f"/api/cameras/{camera.id}/roi-results").json()["items"][0]
        assert item["roi_freshness"] == "unverified" and item["value"] is None
    finally:
        service._processors.pop(camera.id, None)
