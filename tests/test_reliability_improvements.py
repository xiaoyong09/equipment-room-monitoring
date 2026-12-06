import subprocess
from collections import deque
from datetime import datetime, timedelta

import numpy as np

from backend.core.video_processor import ProcessorConfig, VideoProcessor
from backend.models.audio import AudioSourceStatus
from backend.models.config import SystemConfig
from backend.models.sensor import Sensor, SensorType
from backend.services.audio_service import AudioSourceService
from backend.services.database import DatabaseService
from backend.services.sensor_service import SensorService


class CapturingAlarmService:
    def __init__(self):
        self.created = []

    def create_alarm(self, alarm, cooldown=60, **_kwargs):
        self.created.append(alarm)
        return True


def test_sensor_mad_filter_rejects_single_spike_but_adapts_to_stable_shift(tmp_path):
    service = SensorService(DatabaseService(str(tmp_path / "mad.db")), CapturingAlarmService())
    sensor = Sensor(id="sensor-mad", name="Temperature", sensor_type=SensorType.TEMPERATURE, device_serial="T-1")
    start = datetime(2026, 11, 24, 10, 0, 0)

    assert service._median_mad_filter(sensor, 20.0, start) == (20.0, "")
    service._median_mad_filter(sensor, 20.1, start + timedelta(seconds=30))
    service._median_mad_filter(sensor, 19.9, start + timedelta(seconds=60))
    assert service._median_mad_filter(sensor, 35.0, start + timedelta(seconds=90))[1] == "mad_outlier"
    assert service._median_mad_filter(sensor, 35.0, start + timedelta(seconds=120))[1] == "mad_outlier"
    shifted, reason = service._median_mad_filter(sensor, 35.0, start + timedelta(seconds=150))

    assert (shifted, reason) == (35.0, "")


def test_sensor_mad_filter_resets_after_long_sample_gap(tmp_path):
    service = SensorService(DatabaseService(str(tmp_path / "mad-gap.db")), CapturingAlarmService())
    sensor = Sensor(id="sensor-gap", name="Temperature", sensor_type=SensorType.TEMPERATURE, device_serial="T-2")
    start = datetime(2026, 11, 24, 10, 0, 0)
    sensor.last_value_time = start
    service._value_histories[sensor.id] = deque([20.0, 20.1, 19.9], maxlen=5)

    value, reason = service._median_mad_filter(sensor, 32.0, start + timedelta(minutes=10))

    assert (value, reason) == (32.0, "")


def test_indicator_blink_and_normal_state_are_evaluated(monkeypatch):
    processor = VideoProcessor(
        ProcessorConfig(
            camera_id="indicator-reliability",
            indicators=[
                {
                    "id": "run-light",
                    "name": "Run light",
                    "x": 0,
                    "y": 0,
                    "width": 4,
                    "height": 4,
                    "blink_enabled": True,
                    "blink_min_hz": 1.0,
                    "blink_max_hz": 3.0,
                    "hsv_lower": [0, 80, 80],
                    "hsv_upper": [15, 255, 255],
                    "hsv_calibrated": True,
                    "normal_state": "on",
                    "alarm_severity": "critical",
                }
            ],
        )
    )
    states = iter(["on", "off", "on"])
    moments = [0.0]
    monkeypatch.setattr("backend.core.video_processor.detect_indicator_state", lambda *_args, **_kwargs: next(states))
    monkeypatch.setattr("backend.core.video_processor.time.monotonic", lambda: moments[0])
    monkeypatch.setattr(processor.motion_detector, "detect", lambda _frame: (False, 0.0))

    processor.process_frame(np.zeros((8, 8, 3), dtype=np.uint8))
    moments[0] = 0.5
    processor.process_frame(np.zeros((8, 8, 3), dtype=np.uint8))
    moments[0] = 1.0
    result = processor.process_frame(np.zeros((8, 8, 3), dtype=np.uint8))
    roi = result.roi_results[0]

    assert roi["state"] == "blink"
    assert roi["normal_state"] == "on"
    assert roi["is_abnormal"] is True
    assert roi["severity"] == "critical"


def test_uncalibrated_indicator_is_unknown_and_does_not_alarm(monkeypatch):
    processor = VideoProcessor(
        ProcessorConfig(
            camera_id="indicator-uncalibrated",
            indicators=[{"id": "lamp", "name": "Lamp", "x": 0, "y": 0, "width": 4, "height": 4, "normal_state": "off"}],
        )
    )
    monkeypatch.setattr("backend.core.video_processor.detect_indicator_state", lambda *_args, **_kwargs: "on")
    monkeypatch.setattr(processor.motion_detector, "detect", lambda _frame: (False, 0.0))

    result = processor.process_frame(np.full((8, 8, 3), 120, dtype=np.uint8)).roi_results[0]
    assert result["state"] == "unknown"
    assert result["is_abnormal"] is False


def test_dark_calibrated_indicator_is_unknown_and_does_not_alarm(monkeypatch):
    processor = VideoProcessor(
        ProcessorConfig(
            camera_id="indicator-dark",
            indicators=[
                {
                    "id": "lamp", "name": "Lamp", "x": 0, "y": 0, "width": 4, "height": 4,
                    "hsv_lower": [0, 80, 80], "hsv_upper": [15, 255, 255], "hsv_calibrated": True,
                    "quality_min_brightness": 10, "normal_state": "off",
                }
            ],
        )
    )
    monkeypatch.setattr("backend.core.video_processor.detect_indicator_state", lambda *_args, **_kwargs: "on")
    monkeypatch.setattr(processor.motion_detector, "detect", lambda _frame: (False, 0.0))

    result = processor.process_frame(np.zeros((8, 8, 3), dtype=np.uint8)).roi_results[0]
    assert result["state"] == "unknown"
    assert result["is_abnormal"] is False


def test_indicator_brightness_hysteresis_keeps_on_between_thresholds(monkeypatch):
    processor = VideoProcessor(ProcessorConfig(camera_id="indicator-hysteresis"))
    indicator = {
        "id": "lamp", "hsv_lower": [0, 80, 80], "hsv_upper": [15, 255, 255], "hsv_calibrated": True,
        "brightness_on_threshold": 150, "brightness_off_threshold": 100,
    }
    monkeypatch.setattr(
        "backend.core.video_processor.detect_indicator_state",
        lambda *_args, **kwargs: "on" if kwargs["brightness_min"] <= 100 else "off",
    )
    frame = np.full((8, 8, 3), 120, dtype=np.uint8)

    assert processor._resolve_indicator_hysteresis_state(indicator, frame) == "off"
    processor._indicator_hysteresis_states["lamp"] = "on"
    assert processor._resolve_indicator_hysteresis_state(indicator, frame) == "on"


def test_roi_alarm_rule_waits_for_configured_duration(monkeypatch):
    processor = VideoProcessor(
        ProcessorConfig(
            camera_id="indicator-duration",
            indicators=[
                {
                    "id": "run-light",
                    "name": "Run light",
                    "x": 0,
                    "y": 0,
                    "width": 4,
                    "height": 4,
                    "alarm_rules": [
                        {
                            "id": "run-light-off",
                            "condition": "state_is",
                            "state": "off",
                            "duration_seconds": 10,
                            "severity": "warning",
                        }
                    ],
                    "hsv_lower": [0, 80, 80],
                    "hsv_upper": [15, 255, 255],
                    "hsv_calibrated": True,
                }
            ],
        )
    )
    moments = [0.0]
    monkeypatch.setattr("backend.core.video_processor.detect_indicator_state", lambda *_args, **_kwargs: "off")
    monkeypatch.setattr("backend.core.video_processor.time.monotonic", lambda: moments[0])
    monkeypatch.setattr(processor.motion_detector, "detect", lambda _frame: (False, 0.0))

    first = processor.process_frame(np.zeros((8, 8, 3), dtype=np.uint8))
    moments[0] = 9.9
    second = processor.process_frame(np.zeros((8, 8, 3), dtype=np.uint8))
    moments[0] = 10.0
    third = processor.process_frame(np.zeros((8, 8, 3), dtype=np.uint8))

    assert first.detections == []
    assert second.detections == []
    assert third.detections[0]["roi_id"] == "run-light"
    assert third.roi_results[0]["duration_confirmed"] is True
    assert third.roi_results[0]["abnormal_duration_seconds"] == 10.0


def test_meter_uses_normal_and_warning_bands():
    processor = VideoProcessor(ProcessorConfig(camera_id="meter-reliability"))
    meter = {
        "id": "pressure",
        "name": "Pressure",
        "normal_min": 20.0,
        "normal_max": 80.0,
        "warning_min": 10.0,
        "warning_max": 90.0,
    }

    warning = processor._build_meter_roi_result(meter, 15.0)
    critical = processor._build_meter_roi_result(meter, 5.0)

    assert warning["state"] == "low"
    assert warning["severity"] == "warning"
    assert warning["is_abnormal"] is True
    assert critical["severity"] == "critical"
    assert critical["threshold_min"] == 10.0


def test_low_confidence_switch_is_unknown_and_does_not_alarm():
    processor = VideoProcessor(ProcessorConfig(camera_id="switch-reliability"))
    result = processor._build_switch_roi_result(
        {"id": "mode", "name": "Mode", "normal_state": "auto", "min_confidence": 0.8},
        {"state": "manual", "state_label": "Manual", "angle": 270.0, "confidence": 0.5},
    )

    assert result["state"] == "unknown"
    assert result["is_abnormal"] is False


def test_low_switch_confidence_margin_is_unknown_and_does_not_alarm():
    processor = VideoProcessor(ProcessorConfig(camera_id="switch-margin-reliability"))
    result = processor._build_switch_roi_result(
        {"id": "mode", "name": "Mode", "normal_state": "auto", "min_confidence_margin": 0.2},
        {"state": "manual", "state_label": "Manual", "angle": 270.0, "confidence": 0.9, "confidence_margin": 0.1},
    )

    assert result["state"] == "unknown"
    assert result["is_abnormal"] is False
    assert "confidence margin" in result["diagnostic_message"]
    assert "below the configured minimum" in result["diagnostic_message"]


def test_roi_motion_suppression_returns_unavailable_without_business_alarm(monkeypatch):
    processor = VideoProcessor(
        ProcessorConfig(
            camera_id="motion-suppression",
            indicators=[
                {
                    "id": "run-light", "name": "Run", "x": 0, "y": 0, "width": 4, "height": 4,
                    "normal_state": "on", "motion_suppression_threshold": 0.1,
                }
            ],
        )
    )
    monkeypatch.setattr("backend.core.video_processor.detect_indicator_state", lambda *_args, **_kwargs: "off")
    monkeypatch.setattr(processor.motion_detector, "detect", lambda _frame: (True, 0.2))

    roi = processor.process_frame(np.full((8, 8, 3), 100, dtype=np.uint8)).roi_results[0]

    assert roi["state"] == "unavailable"
    assert roi["quality_status"] == "camera_motion"
    assert roi["is_abnormal"] is False


def test_switch_state_hold_defers_transient_state_change(monkeypatch):
    processor = VideoProcessor(ProcessorConfig(camera_id="switch-hold"))
    switch = {"id": "mode", "state_hold_seconds": 5.0}
    moments = iter([0.0, 1.0, 6.0])
    monkeypatch.setattr("backend.core.video_processor.time.monotonic", lambda: next(moments))

    assert processor._apply_switch_state_hold(switch, {"state": "auto"})["state"] == "auto"
    pending = processor._apply_switch_state_hold(switch, {"state": "manual"})
    assert pending["state"] == "unknown"
    assert pending["state_hold_pending"] is True
    assert processor._apply_switch_state_hold(switch, {"state": "manual"})["state"] == "manual"


def test_fire_smoke_exclusion_mask_filters_detection_center():
    processor = VideoProcessor(
        ProcessorConfig(
            camera_id="fire-mask",
            fire_smoke_exclusion_masks=[{"x": 0.0, "y": 0.0, "width": 0.5, "height": 0.5}],
        )
    )

    assert processor._is_fire_smoke_excluded(10, 10, 30, 30, (100, 100, 3)) is True
    assert processor._is_fire_smoke_excluded(60, 60, 80, 80, (100, 100, 3)) is False


def test_sensor_confirmation_hysteresis_and_bad_quality_do_not_create_false_alarm(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    alarms = CapturingAlarmService()
    service = SensorService(
        db,
        alarms,
        system_config=SystemConfig(
            sensor_confirmation_samples=2,
            sensor_recovery_samples=2,
            sensor_hysteresis=1.0,
            sensor_max_change_per_minute=2.0,
        ),
    )
    sensor = service.create_sensor(
        name="Room temperature",
        sensor_type=SensorType.TEMPERATURE,
        warning_high=30.0,
    )
    now = datetime.now()

    assert service.report_value(sensor.id, 31.0, timestamp=now) is None
    alarm = service.report_value(sensor.id, 31.0, timestamp=now + timedelta(seconds=1))
    assert alarm is not None
    assert len(alarms.created) == 1

    # 29.5 is inside the one-degree recovery hysteresis and remains abnormal.
    assert service._confirmed_threshold_event(db.get_sensor(sensor.id), 29.5) is not None
    assert service._confirmed_threshold_event(db.get_sensor(sensor.id), 28.0) is None
    assert service._threshold_states[sensor.id]["active"] is not None
    assert service._confirmed_threshold_event(db.get_sensor(sensor.id), 28.0) is None
    assert service._threshold_states[sensor.id]["active"] is None

    before = db.get_sensor(sensor.id).current_value
    assert service.report_value(sensor.id, 99.0, timestamp=now + timedelta(seconds=2), quality="bad") is None
    assert db.get_sensor(sensor.id).current_value == before
    assert service.get_history(sensor.id, limit=10)[0].quality == "bad"


def test_sensor_reliability_overrides_take_precedence_and_persist(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    alarms = CapturingAlarmService()
    service = SensorService(
        db,
        alarms,
        system_config=SystemConfig(
            sensor_confirmation_samples=3,
            sensor_recovery_samples=3,
            sensor_max_change_per_minute=1.0,
        ),
    )
    sensor = service.create_sensor(
        name="Cooling water temperature",
        sensor_type=SensorType.TEMPERATURE,
        warning_high=30.0,
        confirmation_samples_override=2,
        recovery_samples_override=2,
        hysteresis_override=0.5,
        max_change_per_minute_override=0.0,
    )
    persisted = db.get_sensor(sensor.id)
    assert persisted.confirmation_samples_override == 2
    assert persisted.recovery_samples_override == 2
    assert persisted.hysteresis_override == 0.5
    assert persisted.max_change_per_minute_override == 0.0

    now = datetime.now()
    assert service.report_value(sensor.id, 31.0, timestamp=now) is None
    alarm = service.report_value(sensor.id, 31.0, timestamp=now + timedelta(seconds=1))
    assert alarm is not None
    assert len(alarms.created) == 1


def test_sensor_timestamp_quality_isolated_from_live_values_and_alarms(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    alarms = CapturingAlarmService()
    service = SensorService(
        db,
        alarms,
        system_config=SystemConfig(
            sensor_max_past_skew_seconds=60,
            sensor_max_future_skew_seconds=10,
        ),
    )
    sensor = service.create_sensor(
        name="Room temperature",
        sensor_type=SensorType.TEMPERATURE,
        warning_high=30.0,
    )
    now = datetime.now()

    assert service.report_value(sensor.id, 25.0, timestamp=now) is None
    assert service.report_value(sensor.id, 99.0, timestamp=now - timedelta(seconds=61)) is None
    assert service.report_value(sensor.id, 99.0, timestamp=now + timedelta(seconds=11)) is None
    assert service.report_value(sensor.id, 99.0, timestamp=now - timedelta(seconds=1)) is None

    persisted = db.get_sensor(sensor.id)
    assert persisted.current_value == 25.0
    assert persisted.last_value_time == now
    assert alarms.created == []
    qualities = {item.quality for item in service.get_history(sensor.id, limit=10)}
    assert {"good", "stale", "clock_skew", "out_of_order"}.issubset(qualities)


def test_sensor_history_preserves_raw_value_and_quality_reason(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    service = SensorService(db, CapturingAlarmService())
    sensor = service.create_sensor(name="Room temperature", sensor_type=SensorType.TEMPERATURE)
    now = datetime.now()

    service.report_value(sensor.id, 24.5, raw_value=25.0, quality_reason="gateway_offset", timestamp=now)
    service.report_value(sensor.id, 99.0, timestamp=now - timedelta(seconds=1))

    history = service.get_history(sensor.id, limit=10)
    accepted = next(item for item in history if item.quality == "good")
    rejected = next(item for item in history if item.quality == "out_of_order")
    assert accepted.value == 24.5
    assert accepted.raw_value == 25.0
    assert accepted.quality_reason == "gateway_offset"
    assert rejected.raw_value == 99.0
    assert rejected.quality_reason == "out_of_order"


def test_sensor_raw_conversion_calibration_chain_persists_and_updates_live_value(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    alarms = CapturingAlarmService()
    service = SensorService(db, alarms)
    sensor = service.create_sensor(
        name="Supply temperature",
        sensor_type=SensorType.TEMPERATURE,
        physical_min_value=0.0,
        physical_max_value=50.0,
        calibration_scale=2.0,
        calibration_offset=1.0,
        calibration_version="2026-Q3",
        calibrated_at=datetime(2026, 7, 1),
        calibration_interval_days=180,
        register_mapping_quality="verified",
    )

    service.report_value(
        sensor.id,
        10.0,
        raw_value=100.0,
        converted_value=10.0,
        source_quality="verified",
    )

    persisted = db.get_sensor(sensor.id)
    history = service.get_history(sensor.id, limit=1)[0]
    assert persisted.current_value == 21.0
    assert persisted.calibrated_at == datetime(2026, 7, 1)
    assert persisted.calibration_interval_days == 180
    assert history.value == 21.0
    assert history.raw_value == 100.0
    assert history.converted_value == 10.0
    assert history.calibrated_value == 21.0
    assert history.calibration_version == "2026-Q3"
    assert history.source_quality == "verified"


def test_sensor_calibration_schedule_round_trips_through_api(client):
    created = client.post(
        "/api/sensors",
        json={
            "name": "Calibration schedule sensor",
            "sensor_type": "temperature",
            "calibration_version": "2026-Q3",
            "calibrated_at": "2026-07-01T08:30:00",
            "calibration_interval_days": 180,
        },
    )
    assert created.status_code == 200
    sensor_id = created.json()["id"]
    assert created.json()["calibrated_at"] == "2026-07-01T08:30:00"
    assert created.json()["calibration_interval_days"] == 180

    updated = client.put(
        f"/api/sensors/{sensor_id}",
        json={"calibrated_at": "2026-07-15T09:00:00", "calibration_interval_days": 90},
    )
    assert updated.status_code == 200
    assert updated.json()["calibrated_at"] == "2026-07-15T09:00:00"
    assert updated.json()["calibration_interval_days"] == 90


def test_sensor_invalid_mapping_and_physical_range_are_diagnostic_only(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    alarms = CapturingAlarmService()
    service = SensorService(db, alarms)
    sensor = service.create_sensor(
        name="Room temperature",
        sensor_type=SensorType.TEMPERATURE,
        warning_high=30.0,
        physical_min_value=0.0,
        physical_max_value=50.0,
    )
    service.report_value(sensor.id, 25.0)

    service.report_value(sensor.id, 99.0)
    service.report_value(sensor.id, 35.0, source_quality="mapping_error")

    assert db.get_sensor(sensor.id).current_value == 25.0
    assert alarms.created == []
    history = service.get_history(sensor.id, limit=3)
    by_reason = {item.quality_reason: item for item in history}
    assert by_reason["physical_range"].quality == "uncertain"
    assert by_reason["register_mapping_quality"].quality == "uncertain"


def test_sensor_timestamp_skew_config_round_trips():
    config = SystemConfig.from_dict(
        {
            "sensor_max_past_skew_seconds": "120",
            "sensor_max_future_skew_seconds": "30",
        }
    )

    assert config.sensor_max_past_skew_seconds == 120
    assert config.sensor_max_future_skew_seconds == 30
    assert config.to_dict()["sensor_max_past_skew_seconds"] == 120
    assert config.to_dict()["sensor_max_future_skew_seconds"] == 30


def test_roi_quality_recommends_recalibration_after_consecutive_failures(monkeypatch):
    processor = VideoProcessor(
        ProcessorConfig(
            camera_id="quality-recalibration",
            enable_roi_diagnostics=True,
            roi_dark_threshold=10,
            roi_quality_failure_frames=2,
            indicators=[
                {"id": "run-light", "name": "Run", "x": 0, "y": 0, "width": 4, "height": 4}
            ],
        )
    )
    monkeypatch.setattr("backend.core.video_processor.detect_indicator_state", lambda *_args, **_kwargs: "off")
    monkeypatch.setattr(processor.motion_detector, "detect", lambda _frame: (False, 0.0))

    first = processor.process_frame(np.zeros((8, 8, 3), dtype=np.uint8)).roi_results[0]
    second = processor.process_frame(np.zeros((8, 8, 3), dtype=np.uint8)).roi_results[0]
    recovered = processor.process_frame(np.full((8, 8, 3), 80, dtype=np.uint8)).roi_results[0]

    assert first["quality_score"] == 0.0
    assert first["quality_issue_count"] == 1
    assert first["calibration_recommended"] is False
    assert second["quality_issue_count"] == 2
    assert second["calibration_recommended"] is True
    assert recovered["quality_ok"] is True
    assert recovered["quality_issue_count"] == 0
    assert recovered["calibration_recommended"] is False


def test_silent_audio_monitoring_is_unavailable_not_a_sound_anomaly(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    alarms = CapturingAlarmService()
    service = AudioSourceService(db, alarm_service=alarms)
    source = service.create_audio_source(name="Fan audio", stream_url="rtsp://example.invalid/audio")
    service.update_baseline_profile(
        source.id,
        [
            {"rms": 0.1, "peak": 0.2},
            {"rms": 0.11, "peak": 0.21},
            {"rms": 0.09, "peak": 0.19},
        ],
        min_samples=3,
    )

    result = service.monitor_once(
        source.id,
        duration_seconds=1,
        runner=lambda command, **_kwargs: subprocess.CompletedProcess(command, 0, b"\x00\x00" * 16000, b""),
    )

    assert result["severity"] == "unavailable"
    assert result["signal_status"] == "no_signal"
    assert alarms.created == []
    assert service.get_audio_source(source.id).status == AudioSourceStatus.ERROR


def test_clipped_audio_monitoring_is_unavailable_not_a_sound_anomaly(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    alarms = CapturingAlarmService()
    service = AudioSourceService(db, alarm_service=alarms)
    source = service.create_audio_source(name="Fan audio", stream_url="rtsp://example.invalid/audio")
    service.update_baseline_profile(
        source.id,
        [{"rms": 0.1, "peak": 0.2}, {"rms": 0.11, "peak": 0.21}, {"rms": 0.09, "peak": 0.19}],
        min_samples=3,
    )
    samples = np.tile(np.asarray([32767, -32768], dtype="<i2"), 8000).tobytes()

    result = service.monitor_once(
        source.id,
        duration_seconds=1,
        runner=lambda command, **_kwargs: subprocess.CompletedProcess(command, 0, samples, b""),
    )

    assert result["severity"] == "unavailable"
    assert result["signal_status"] == "clipped"
    assert result["features"]["clipping_ratio"] == 1.0
    assert alarms.created == []


def test_low_energy_audio_monitoring_is_unavailable_not_a_sound_anomaly(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    alarms = CapturingAlarmService()
    service = AudioSourceService(db, alarm_service=alarms)
    source = service.create_audio_source(name="Fan audio", stream_url="rtsp://example.invalid/audio")
    service.update_baseline_profile(
        source.id,
        [{"rms": 0.1, "peak": 0.2}, {"rms": 0.11, "peak": 0.21}, {"rms": 0.09, "peak": 0.19}],
        min_samples=3,
    )
    barely_audible = b"\x01\x00" + (b"\x00\x00" * 15999)

    result = service.monitor_once(
        source.id,
        duration_seconds=1,
        runner=lambda command, **_kwargs: subprocess.CompletedProcess(command, 0, barely_audible, b""),
    )

    assert result["severity"] == "unavailable"
    assert result["signal_status"] == "low_energy"
    assert alarms.created == []


def test_audio_operating_condition_baselines_and_frequency_rules_are_isolated(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    service = AudioSourceService(db, alarm_service=CapturingAlarmService())
    source = service.create_audio_source(name="Fan audio")
    service.update_baseline_profile(
        source.id,
        [{"rms": 0.1, "peak": 0.2}, {"rms": 0.11, "peak": 0.21}, {"rms": 0.09, "peak": 0.19}],
        min_samples=3,
        operating_condition="high_load",
    )

    profile, condition = service._select_baseline_profile(db.get_audio_source(source.id), "high_load")
    samples = np.sin(2 * np.pi * 1000 * np.arange(1600) / 16000).astype(np.float32)
    band = service._frequency_band_features(
        samples,
        16000,
        [{"name": "fan", "low_hz": 900, "high_hz": 1100, "min_ratio": 0.8}],
    )

    assert condition == "high_load"
    assert profile["status"] == "ready"
    assert band["frequency_band_ratios"]["fan"] > 0.8
    assert band["frequency_band_violations"] == []


def test_audio_aggregate_autoencoder_is_explicit_condition_fallback(tmp_path):
    source = type("Source", (), {
        "baseline_profile": {
            "autoencoder": {"status": "ready", "model_path": str(tmp_path / "aggregate.npz")},
            "operating_profiles": {},
        }
    })()

    profile, selected = AudioSourceService._select_baseline_profile(source, "high_load")

    assert selected == "aggregate_fallback"
    assert profile["baseline_selection"] == "aggregate_fallback"
    assert profile["fallback_from_condition"] == "high_load"
