"""Cross-camera reuse must not inherit source-site evidence or runtime state."""

from collections import deque
from copy import deepcopy

import main

from backend.core.cabinet_templates import reset_copied_point_site_state
from backend.core.video_processor import ProcessorConfig, VideoProcessor
from backend.models.camera import CameraIndicator, CameraMeter, CameraROI, CameraSwitch


def _source(service):
    camera = service.create_camera(name="源柜", ip="192.0.2.1")
    camera.indicators = [CameraIndicator(id="lamp", name="故障灯", x=10, y=10, width=40, height=40,
        hsv_calibrated=True, calibration_version="point-samples", calibrated_at="source-time", calibrated_by="源工程师",
        calibration_proposal_id="source-proposal", calibration_replay_report_path="source-report",
        brightness_on_threshold=180, brightness_off_threshold=80, dedicated_closeup_camera_id="source-closeup",
        on_meaning="故障", normal_state="off", alarm_rules=[{"id": "unreadable", "condition": "unavailable"}])]
    camera.meters = [CameraMeter(id="meter", name="压力", x=60, y=20, width=100, height=100, meter_type="analog",
        unit="MPa", scale_min=0, scale_max=10, dedicated_closeup_camera_id="source-closeup",
        angle_calibration_points=[{"angle": 30, "value": 2}, {"angle": 130, "value": 8}],
        angle_calibration_origin=30, angle_calibration_outside_policy="unavailable")]
    camera.switches = [CameraSwitch(id="selector", name="档位", x=10, y=80, width=30, height=30,
        electrical_sensor_id="source-sensor", electrical_state_map={"1": "auto"}, normal_state="auto")]
    camera.rois = [CameraROI(id="floor", name="地面", type="water_leak", x=0, y=150, width=150, height=50,
        config={"baseline_image_path": "source-dry", "baseline_captured_at": "dry-time",
                "wet_baseline_image_path": "source-wet", "wet_baseline_captured_at": "wet-time",
                "change_ratio_threshold": 0.2})]
    service.update_camera(camera)
    return service.get_camera(camera.id)


def test_roi_copy_api_clears_site_state_syncs_runtime_and_preserves_source(client):
    service = main.camera_service
    source = _source(service)
    source_before = source.to_dict()
    target = service.create_camera(name="目标柜", ip="192.0.2.2")
    detector = VideoProcessor(ProcessorConfig(camera_id=target.id, detect_types=[]))
    service._processors[target.id] = detector
    service._preview_sessions[target.id] = {"expires_at": "2099-01-01T00:00:00", "indicators": [{"id": "old"}]}
    try:
        result = client.post(f"/api/cameras/{source.id}/roi-copy", json={"target_ids": [source.id, target.id, target.id, "missing"]})
        assert result.status_code == 200 and result.json()["copied"] == 1
        copied = service.get_camera(target.id)
        lamp, meter, switch, floor = copied.indicators[0], copied.meters[0], copied.switches[0], copied.rois[0]
        assert not lamp.hsv_calibrated
        assert not any((lamp.calibration_version, lamp.calibrated_at, lamp.calibrated_by,
                        lamp.calibration_proposal_id, lamp.calibration_replay_report_path, lamp.dedicated_closeup_camera_id))
        assert lamp.brightness_on_threshold is None and lamp.brightness_off_threshold is None
        assert lamp.on_meaning == "故障" and lamp.normal_state == "off" and lamp.alarm_rules == source.indicators[0].alarm_rules
        assert meter.unit == "MPa" and meter.scale_max == 10 and meter.angle_calibration_points == []
        assert meter.angle_calibration_origin is None and meter.angle_calibration_outside_policy == "clamp"
        assert not meter.dedicated_closeup_camera_id and not switch.electrical_sensor_id and switch.electrical_state_map == {}
        assert switch.normal_state == "auto"
        assert floor.config["change_ratio_threshold"] == 0.2
        assert all(floor.config[key] == "" for key in ("baseline_image_path", "baseline_captured_at", "wet_baseline_image_path", "wet_baseline_captured_at"))
        assert copied.updated_at > target.updated_at
        assert service.get_roi_preview(target.id) is None
        assert detector.config.indicators[0]["hsv_calibrated"] is False
        assert detector.config.meters[0]["angle_calibration_points"] == []
        assert detector.config.water_leak_rois[0]["baseline_image_path"] == ""
        assert service.get_camera(source.id).to_dict() == source_before
    finally:
        service._processors.pop(target.id, None)


def test_copy_to_self_does_not_invalidate_source(client):
    source = _source(main.camera_service)
    before = source.to_dict()
    assert main.camera_service.copy_roi_profile(source.id, [source.id, source.id]) == 0
    assert main.camera_service.get_camera(source.id).to_dict() == before


def test_reuse_keeps_portable_scale_mapping_and_deep_copies_nested_parameters():
    source = {"angle_calibration_points": [{"angle": 45, "value": 0}, {"angle": 315, "value": 100}],
              "angle_calibration_outside_policy": "clamp", "alarm_rules": [{"state": "on"}]}
    before = deepcopy(source)
    result = reset_copied_point_site_state(source, "meter")
    assert result["angle_calibration_points"] == source["angle_calibration_points"]
    result["angle_calibration_points"][0]["value"] = 999
    result["alarm_rules"][0]["state"] = "off"
    assert source == before


def test_changed_roi_clears_previous_readings_holds_and_both_water_baselines():
    detector = VideoProcessor(ProcessorConfig())
    caches = (detector._meter_value_histories, detector._meter_last_good, detector._meter_hold_counts,
              detector._indicator_state_histories, detector._indicator_hysteresis_states,
              detector._switch_state_holds, detector._switch_state_confirmations,
              detector._water_reference_frames, detector._water_wet_reference_frames)
    for cache in caches:
        cache["same-id"] = deque([1])
    detector._latest_roi_results = [{"roi_id": "same-id", "value": 123}]
    detector.update_config(indicators=[{"id": "same-id"}], meters=[{"id": "same-id"}],
                           switches=[{"id": "same-id"}], water_leak_rois=[{"id": "same-id"}])
    assert all(not cache for cache in caches)
    assert detector.get_latest_roi_results() == []
    detector._meter_last_good["same-id"] = {"value": 8}
    detector.update_config(meters=[{"id": "same-id"}])
    assert detector._meter_last_good["same-id"]["value"] == 8  # Identical sync retains continuity.
