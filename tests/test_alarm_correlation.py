from datetime import datetime, timedelta

from backend.models.alarm import Alarm, AlarmLevel, AlarmType
from backend.models.config import SystemConfig
from backend.services.alarm_service import AlarmService
from backend.services.database import DatabaseService


def make_alarm(alarm_id, source_type, room, occurred_at):
    alarm_type = AlarmType.WATER_LEAK_SENSOR if source_type == "sensor" else AlarmType.WATER_LEAK
    return Alarm(
        id=alarm_id,
        alarm_type=alarm_type,
        level=AlarmLevel.WARNING,
        title="test alarm",
        source_type=source_type,
        source_id=f"{source_type}-source",
        source_name=f"{source_type} source",
        room=room,
        occurred_at=occurred_at,
    )


def test_same_room_cross_source_alarms_are_confirmed_and_escalated(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    service = AlarmService(
        db,
        SystemConfig(alarm_correlation_window_seconds=120, alarm_correlation_min_sources=2),
    )
    now = datetime.now()
    sensor_alarm = make_alarm("sensor-1", "sensor", "A01", now)
    camera_alarm = make_alarm("camera-1", "camera", "A01", now + timedelta(seconds=30))

    assert service.create_alarm(sensor_alarm, cooldown=0)
    assert sensor_alarm.data["correlation"]["evidence_state"] == "single_source_pending"
    assert sensor_alarm.level == AlarmLevel.WARNING

    assert service.create_alarm(camera_alarm, cooldown=0)
    for alarm in (sensor_alarm, camera_alarm):
        correlation = alarm.data["correlation"]
        assert correlation["evidence_state"] == "multi_source_confirmed"
        assert correlation["source_types"] == ["camera", "sensor"]
        assert len(correlation["evidence"]) == 2
        assert alarm.level == AlarmLevel.ERROR

    persisted_sensor = db.get_alarm(sensor_alarm.id)
    assert persisted_sensor is not None
    assert persisted_sensor.level == AlarmLevel.ERROR
    assert persisted_sensor.data["correlation"]["evidence_state"] == "multi_source_confirmed"


def test_same_source_or_different_room_cannot_confirm(tmp_path):
    service = AlarmService(DatabaseService(str(tmp_path / "monitor.db")), SystemConfig())
    now = datetime.now()
    sensor_first = make_alarm("sensor-1", "sensor", "A01", now)
    sensor_second = make_alarm("sensor-2", "sensor", "A01", now + timedelta(seconds=10))
    other_room_camera = make_alarm("camera-1", "camera", "B01", now + timedelta(seconds=20))

    for alarm in (sensor_first, sensor_second, other_room_camera):
        assert service.create_alarm(alarm, cooldown=0)
        assert alarm.data["correlation"]["evidence_state"] == "single_source_pending"
        assert alarm.level == AlarmLevel.WARNING


def test_different_risk_categories_cannot_confirm_each_other(tmp_path):
    service = AlarmService(DatabaseService(str(tmp_path / "monitor.db")), SystemConfig())
    now = datetime.now()
    sensor_alarm = Alarm(
        id="sensor-temperature",
        alarm_type=AlarmType.TEMP_HIGH,
        level=AlarmLevel.WARNING,
        title="temperature high",
        source_type="sensor",
        source_id="sensor-1",
        room="A01",
        occurred_at=now,
    )
    camera_alarm = make_alarm("camera-water", "camera", "A01", now + timedelta(seconds=10))

    assert service.create_alarm(sensor_alarm, cooldown=0)
    assert service.create_alarm(camera_alarm, cooldown=0)
    assert sensor_alarm.data["correlation"]["category"] == "environment"
    assert camera_alarm.data["correlation"]["category"] == "water_leak"
    assert sensor_alarm.data["correlation"]["evidence_state"] == "single_source_pending"
    assert camera_alarm.data["correlation"]["evidence_state"] == "single_source_pending"


def test_alarm_without_room_is_not_correlated(tmp_path):
    service = AlarmService(DatabaseService(str(tmp_path / "monitor.db")), SystemConfig())
    now = datetime.now()
    sensor_alarm = make_alarm("sensor-1", "sensor", "", now)
    camera_alarm = make_alarm("camera-1", "camera", "", now + timedelta(seconds=10))

    assert service.create_alarm(sensor_alarm, cooldown=0)
    assert service.create_alarm(camera_alarm, cooldown=0)
    assert "correlation" not in sensor_alarm.data
    assert "correlation" not in camera_alarm.data


def test_alarm_correlation_config_round_trips():
    config = SystemConfig.from_dict(
        {
            "alarm_correlation_enabled": "true",
            "alarm_correlation_window_seconds": "180",
            "alarm_correlation_min_sources": "3",
            "alarm_correlation_require_category_match": "true",
            "alarm_delivery_require_confirmation": "true",
            "alarm_delivery_confirmation_alarm_types": [" fire ", "smoke"],
        }
    )

    assert config.alarm_correlation_enabled is True
    assert config.alarm_correlation_window_seconds == 180
    assert config.alarm_correlation_min_sources == 3
    assert config.alarm_correlation_require_category_match is True
    assert config.alarm_delivery_require_confirmation is True
    assert config.alarm_delivery_confirmation_alarm_types == ["fire", "smoke"]
    assert config.to_dict()["alarm_correlation_window_seconds"] == 180


def test_sound_anomaly_correlates_with_same_room_temperature_evidence(tmp_path):
    service = AlarmService(DatabaseService(str(tmp_path / "monitor.db")), SystemConfig())
    now = datetime.now()
    sound = Alarm(
        id="audio-bearing",
        alarm_type=AlarmType.SOUND_ANOMALY,
        level=AlarmLevel.WARNING,
        title="bearing sound",
        source_type="audio",
        source_id="audio-1",
        room="pump-room",
        occurred_at=now,
    )
    temperature = Alarm(
        id="sensor-bearing-temp",
        alarm_type=AlarmType.TEMP_HIGH,
        level=AlarmLevel.WARNING,
        title="bearing temperature",
        source_type="sensor",
        source_id="temp-1",
        room="pump-room",
        occurred_at=now + timedelta(seconds=10),
    )
    assert service.create_alarm(sound, cooldown=0)
    assert service.create_alarm(temperature, cooldown=0)
    assert sound.data["correlation"]["evidence_state"] == "multi_source_confirmed"
    assert temperature.data["correlation"]["source_types"] == ["audio", "sensor"]


def test_quality_bad_camera_evidence_cannot_confirm_sensor_alarm(tmp_path):
    service = AlarmService(DatabaseService(str(tmp_path / "monitor.db")), SystemConfig())
    now = datetime.now()
    sensor_alarm = make_alarm("sensor-1", "sensor", "A01", now)
    camera_alarm = make_alarm("camera-quality-bad", "camera", "A01", now + timedelta(seconds=10))
    camera_alarm.data = {"detections": [{"frame_quality_status": "quality_bad"}]}

    assert service.create_alarm(sensor_alarm, cooldown=0)
    assert service.create_alarm(camera_alarm, cooldown=0)

    assert sensor_alarm.data["correlation"]["evidence_state"] == "single_source_pending"
    assert sensor_alarm.level == AlarmLevel.WARNING
    correlation = camera_alarm.data["correlation"]
    assert correlation["evidence_state"] == "quality_rejected"
    assert correlation["quality_rejection_reason"] == "quality_bad"
    assert correlation["source_types"] == ["sensor"]
    assert camera_alarm.level == AlarmLevel.WARNING


def test_audio_acquisition_fault_cannot_confirm_sensor_alarm(tmp_path):
    service = AlarmService(DatabaseService(str(tmp_path / "monitor.db")), SystemConfig())
    now = datetime.now()
    sensor_alarm = Alarm(
        id="sensor-temperature",
        alarm_type=AlarmType.TEMP_HIGH,
        level=AlarmLevel.WARNING,
        title="temperature high",
        source_type="sensor",
        source_id="sensor-1",
        room="pump-room",
        occurred_at=now,
    )
    audio_alarm = Alarm(
        id="audio-no-signal",
        alarm_type=AlarmType.SOUND_ANOMALY,
        level=AlarmLevel.WARNING,
        title="audio acquisition fault",
        source_type="audio",
        source_id="audio-1",
        room="pump-room",
        occurred_at=now + timedelta(seconds=10),
        data={"signal_status": "no_signal"},
    )

    assert service.create_alarm(sensor_alarm, cooldown=0)
    assert service.create_alarm(audio_alarm, cooldown=0)

    assert sensor_alarm.data["correlation"]["evidence_state"] == "single_source_pending"
    assert audio_alarm.data["correlation"]["evidence_state"] == "quality_rejected"
    assert audio_alarm.data["correlation"]["quality_rejection_reason"] == "no_signal"


def test_high_quality_multi_source_evidence_remains_confirmable(tmp_path):
    service = AlarmService(DatabaseService(str(tmp_path / "monitor.db")), SystemConfig())
    now = datetime.now()
    sensor_alarm = make_alarm("sensor-good", "sensor", "A01", now)
    camera_alarm = make_alarm("camera-good", "camera", "A01", now + timedelta(seconds=10))
    camera_alarm.data = {"detections": [{"frame_quality_status": "good"}]}

    assert service.create_alarm(sensor_alarm, cooldown=0)
    assert service.create_alarm(camera_alarm, cooldown=0)

    for alarm in (sensor_alarm, camera_alarm):
        assert alarm.data["correlation"]["evidence_state"] == "multi_source_confirmed"
        assert alarm.level == AlarmLevel.ERROR


def test_low_confidence_candidate_remains_pre_alert_fusion_pending(tmp_path):
    service = AlarmService(DatabaseService(str(tmp_path / "monitor.db")), SystemConfig())
    now = datetime.now()
    sensor_alarm = make_alarm("sensor-good", "sensor", "A01", now)
    camera_alarm = make_alarm("camera-low-confidence", "camera", "A01", now + timedelta(seconds=10))
    camera_alarm.data = {"detections": [{"confidence": 0.05, "frame_quality_status": "good"}]}

    assert service.create_alarm(sensor_alarm, cooldown=0)
    assert service.create_alarm(camera_alarm, cooldown=0)

    assert sensor_alarm.data["correlation"]["evidence_state"] == "single_source_pending"
    correlation = camera_alarm.data["correlation"]
    assert correlation["evidence_state"] == "fusion_pending"
    assert correlation["pre_alert_fusion"]["ready"] is False
    assert camera_alarm.level == AlarmLevel.WARNING
