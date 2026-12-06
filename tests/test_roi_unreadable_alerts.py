from types import SimpleNamespace

import numpy as np
import pytest

from backend.core.roi_alarm_rules import evaluate_roi_alarm_rules
from backend.core.video_processor import ProcessorConfig, VideoProcessor
from backend.models.alarm import AlarmType, create_ai_alarm
from backend.services.alarm_service import AlarmService
from backend.services.camera_service import CameraService
from backend.services.database import DatabaseService


def _rules(duration=5, frames=2):
    return [
        {"id": "stopped", "enabled": True, "condition": "state_not", "state": "on", "severity": "critical", "confirmation_frames": 1},
        {"id": "unreadable", "enabled": True, "condition": "unavailable", "severity": "warning",
         "duration_seconds": duration, "confirmation_frames": frames, "message": "持续无法识别，请人工检查"},
    ]


@pytest.mark.parametrize("state", ["unknown", "unavailable", "unstable", "stale"])
def test_unreadable_state_never_matches_equipment_state_not_rule(state):
    result = evaluate_roi_alarm_rules({"roi_type": "indicator", "state": state, "value": 0, "is_abnormal": False}, _rules())
    assert result["rule_id"] == "unreadable"
    assert result["alarm_category"] == "recognition_unavailable"
    without = evaluate_roi_alarm_rules({"roi_type": "indicator", "state": state, "value": 0, "is_abnormal": False}, _rules()[:1])
    assert without["is_abnormal"] is False


def test_state_only_switch_is_readable_and_nonfinite_meter_is_not():
    switch = evaluate_roi_alarm_rules({"roi_type": "switch", "state": "auto", "value": None, "is_abnormal": False}, _rules()[1:])
    assert switch["is_abnormal"] is False
    meter = evaluate_roi_alarm_rules({"roi_type": "meter", "state": "normal", "value": float("nan")}, _rules()[1:])
    assert meter["rule_condition"] == "unavailable"


def _processor(duration=5, frames=2):
    indicator = {"id": "lamp", "x": 0, "y": 0, "width": 20, "height": 20,
                 "hsv_calibrated": False, "alarm_rules": _rules(duration, frames)}
    return VideoProcessor(ProcessorConfig(camera_id="cam", detect_types=[], indicators=[indicator],
        indicator_confirmation_frames=1, indicator_confirmation_window=1, indicator_recovery_frames=1)), indicator


def _result(processor, config, state="unknown", quality=None):
    raw = {"roi_id": "lamp", "roi_type": "indicator", "state": state,
           "value": 0 if state != "on" else 1, "is_abnormal": False, "severity": "normal"}
    return processor._attach_roi_runtime_metadata(processor._apply_roi_alarm_rules(raw, config), quality)


def test_unreadable_duration_and_rule_confirmation_are_both_required(monkeypatch):
    processor, config = _processor()
    now = [10.0]
    monkeypatch.setattr("backend.core.video_processor.time.monotonic", lambda: now[0])
    first = _result(processor, config)
    now[0] = 14.9
    second = _result(processor, config)
    now[0] = 15.1
    third = _result(processor, config)
    assert not first["confirmed"] and not second["confirmed"] and third["confirmed"]
    assert third["required_confirmation_count"] == 2 and third["confirmation_window"] == 2
    assert third["value"] is None and third["recognition_available"] is False
    _result(processor, config, "on")
    now[0] = 30
    resumed = _result(processor, config)
    assert resumed["abnormal_duration_seconds"] == 0 and not resumed["confirmed"]


def test_quality_bad_can_only_trigger_explicit_unavailable_rule(monkeypatch):
    processor, config = _processor(duration=3, frames=1)
    quality = {"quality_ok": False, "quality_status": "too_bright", "quality_score": 0.1, "diagnostic_message": "反光"}
    now = [100.0]
    monkeypatch.setattr("backend.core.video_processor.time.monotonic", lambda: now[0])
    first = _result(processor, config, "off", quality)
    now[0] = 103.1
    confirmed = _result(processor, config, "off", quality)
    assert first["rule_id"] == "unreadable" and not first["confirmed"]
    assert confirmed["confirmed"] and confirmed["is_abnormal"]
    assert confirmed["quality_ok"] is False and confirmed["operational_status"] == "quality_bad"
    assert confirmed["state"] == "unavailable" and confirmed["value"] is None
    processor.config.indicators[0]["alarm_rules"] = _rules()[:1]
    blocked = _result(processor, config, "off", quality)
    assert not blocked["is_abnormal"] and not blocked["confirmed"]


def test_switching_equipment_and_unreadable_rules_does_not_share_confirmation():
    processor, config = _processor(duration=0, frames=3)
    fault = _result(processor, config, "off")
    assert fault["confirmed"] and fault["rule_id"] == "stopped"
    unreadable = _result(processor, config)
    assert not unreadable["confirmed"] and unreadable["confirmation_count"] == 1
    assert _result(processor, config)["confirmed"] is False
    assert _result(processor, config)["confirmed"] is True


def test_invalid_crop_reports_unreadable_but_disabled_points_do_not_alarm():
    processor, config = _processor(duration=0, frames=1)
    config["x"] = 100
    results = processor._evaluate_indicator_meter(np.zeros((20, 20, 3), dtype=np.uint8))
    assert len(results) == 1 and results[0]["confirmed"]
    assert results[0]["rule_condition"] == "unavailable"
    config["enabled"] = False
    assert processor._evaluate_indicator_meter(np.zeros((20, 20, 3), dtype=np.uint8)) == []


def test_updated_rules_reset_duration_and_confirmation_state(monkeypatch):
    processor, config = _processor(duration=5, frames=1)
    now = [100.0]
    monkeypatch.setattr("backend.core.video_processor.time.monotonic", lambda: now[0])
    _result(processor, config)
    changed = {**config, "alarm_rules": _rules(duration=10, frames=1)}
    processor.update_config(indicators=[changed])
    now[0] = 120
    fresh = _result(processor, changed)
    assert fresh["abnormal_duration_seconds"] == 0 and not fresh["confirmed"]


def test_process_frame_emits_only_confirmed_unreadable_event(monkeypatch):
    processor, _ = _processor(duration=3, frames=2)
    now = [1.0]
    monkeypatch.setattr("backend.core.video_processor.time.monotonic", lambda: now[0])
    monkeypatch.setattr(processor.motion_detector, "detect", lambda frame: (False, 0))
    frame = np.full((20, 20, 3), 80, dtype=np.uint8)
    assert processor.process_frame(frame).detections == []
    now[0] = 4.1
    result = processor.process_frame(frame)
    events = [item for item in result.detections if item.get("roi_id") == "lamp"]
    assert len(events) == 1 and events[0]["alarm_category"] == "recognition_unavailable"


def test_unreadable_alarm_payload_description_dedupe_and_correlation(tmp_path):
    processor, config = _processor(duration=0, frames=1)
    result = _result(processor, config)
    camera = SimpleNamespace(id="cam", name="机位", config=SimpleNamespace(cabinet_name="测试柜", scene_name=""),
                             indicators=[], meters=[], switches=[], rois=[])
    payload = CameraService._build_roi_alarm_payload(camera, result)
    missing = create_ai_alarm("cam", "机位", AlarmType.ABNORMAL, [result], roi_payload=payload)
    equipment = create_ai_alarm("cam", "机位", AlarmType.ABNORMAL, [], roi_payload={**payload,
        "alarm_category": "equipment_state", "rule_condition": "state_not", "state": "off", "current_value": 0})
    assert "识别不可用提示" in missing.title and "需人工检查" in missing.description
    assert "超出阈值" not in missing.description
    assert missing.id != equipment.id
    db = DatabaseService(str(tmp_path / "monitor.db"))
    service = AlarmService(db)
    assert service.create_alarm(missing, cooldown=60, dedupe_open=True)
    assert service.create_alarm(equipment, cooldown=60, dedupe_open=True)
    assert service._build_alarm_cache_key(missing) != service._build_alarm_cache_key(equipment)
    assert service._correlation_evidence_quality(missing) == (False, "recognition_unavailable")
