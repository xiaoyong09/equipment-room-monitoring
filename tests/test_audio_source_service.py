import os
from datetime import datetime, timedelta
from pathlib import Path
import subprocess
import wave

import numpy as np

from backend.models.alarm import AlarmType
from backend.models.audio import AudioSource, AudioSourceStatus
from backend.models.camera import Camera, CameraType
from backend.models.config import SystemConfig
from backend.services.audio_service import AudioSourceService
from backend.services.database import DatabaseService


class CapturingAlarmService:
    def __init__(self):
        self.created = []
        self._open_alarms = {}

    def create_alarm(self, alarm, cooldown=60, *, dedupe_open=False):
        cache_key = f"{alarm.source_type}:{alarm.source_id}:{alarm.alarm_type.value}:"
        if dedupe_open and cache_key in self._open_alarms:
            existing = self._open_alarms[cache_key]
            existing.data = dict(alarm.data)
            existing.updated_at = alarm.updated_at
            return False
        self.created.append(
            {
                "alarm": alarm,
                "cooldown": cooldown,
                "dedupe_open": dedupe_open,
            }
        )
        self._open_alarms[cache_key] = alarm
        return True

    def get_open_alarm_for(self, alarm):
        cache_key = f"{alarm.source_type}:{alarm.source_id}:{alarm.alarm_type.value}:"
        return self._open_alarms.get(cache_key)


def make_sine_pcm(sample_rate=16000, seconds=4, amplitude=0.2, frequency=120):
    timeline = np.arange(sample_rate * seconds, dtype=np.float32) / sample_rate
    samples = amplitude * np.sin(2 * np.pi * frequency * timeline)
    return np.asarray(samples * 32767, dtype="<i2").tobytes()


def write_sine_wav(path, sample_rate=16000, seconds=4, amplitude=0.2, frequency=120):
    pcm = make_sine_pcm(
        sample_rate=sample_rate,
        seconds=seconds,
        amplitude=amplitude,
        frequency=frequency,
    )
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(pcm)
    return path


def test_audio_source_roundtrip_and_database_persistence(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    source = AudioSource(
        id="audio-1",
        name="1号配电柜声纹",
        source_kind="ipc_audio",
        stream_url="rtsp://192.0.2.10/Streaming/Channels/101",
        room="配电房",
        location="1号柜左侧",
        linked_camera_id="cam-1",
        status=AudioSourceStatus.ONLINE,
        baseline_status="ready",
        baseline_profile={"feature_keys": ["rms", "peak"], "sample_count": 8},
        warning_threshold=2.5,
        critical_threshold=4.5,
        current_score=1.2,
    )

    assert db.save_audio_source(source) is True
    loaded = db.get_audio_source("audio-1")

    assert loaded is not None
    assert loaded.name == "1号配电柜声纹"
    assert loaded.status == AudioSourceStatus.ONLINE
    assert loaded.baseline_profile["sample_count"] == 8
    assert loaded.warning_threshold == 2.5
    assert db.get_all_audio_sources(room="配电房")[0].id == "audio-1"


def test_audio_source_service_creates_updates_and_deletes_source(tmp_path):
    service = AudioSourceService(
        DatabaseService(str(tmp_path / "monitor.db")),
        alarm_service=CapturingAlarmService(),
    )

    created = service.create_audio_source(
        name="水泵房声纹",
        source_kind="ip_audio_encoder",
        stream_url="rtsp://192.0.2.20/audio",
        room="水泵房",
        linked_camera_id="cam-pump",
    )
    updated = service.update_audio_source(created.id, {"location": "1号泵旁", "is_enabled": False})

    assert created.id
    assert updated is not None
    assert updated.location == "1号泵旁"
    assert updated.is_enabled is False
    assert service.delete_audio_source(created.id) is True
    assert service.get_audio_source(created.id) is None


def test_audio_source_service_update_ignores_runtime_only_fields(tmp_path):
    service = AudioSourceService(
        DatabaseService(str(tmp_path / "monitor.db")),
        alarm_service=CapturingAlarmService(),
    )
    created = service.create_audio_source(
        name="音频点位",
        stream_url="rtsp://192.0.2.201/audio",
    )

    updated = service.update_audio_source(
        created.id,
        {
            "location": "北侧",
            "status": "error",
            "baseline_status": "failed",
            "baseline_profile": {"status": "failed"},
            "monitoring": {"running": True},
            "last_error": "forced",
        },
    )

    assert updated is not None
    assert updated.location == "北侧"
    assert updated.status == AudioSourceStatus.OFFLINE
    assert updated.baseline_status == "none"
    assert updated.baseline_profile == {}
    assert updated.last_error == ""


def test_audio_source_service_updates_baseline_and_raises_sound_alarm(tmp_path):
    alarm_service = CapturingAlarmService()
    service = AudioSourceService(
        DatabaseService(str(tmp_path / "monitor.db")),
        alarm_service=alarm_service,
        system_config=SystemConfig(alarm_cooldown=7),
    )
    source = service.create_audio_source(
        name="2号配电柜声纹",
        source_kind="rtsp",
        stream_url="rtsp://192.0.2.30/audio",
        room="配电房",
        location="2号柜",
        linked_camera_id="cam-2",
    )

    baseline = service.update_baseline_profile(
        source.id,
        [
            {"rms": 0.20, "peak": 0.40, "zero_crossing_rate": 0.05, "high_band_ratio": 0.10},
            {"rms": 0.21, "peak": 0.41, "zero_crossing_rate": 0.052, "high_band_ratio": 0.11},
            {"rms": 0.19, "peak": 0.39, "zero_crossing_rate": 0.048, "high_band_ratio": 0.09},
            {"rms": 0.205, "peak": 0.405, "zero_crossing_rate": 0.051, "high_band_ratio": 0.105},
        ],
        threshold_sigma=2.0,
    )

    result = service.record_score(
        source.id,
        features={"rms": 0.45, "peak": 0.90, "zero_crossing_rate": 0.20, "high_band_ratio": 0.55},
    )

    assert baseline["status"] == "ready"
    assert result["severity"] == "critical"
    assert result["alarm_created"] is True
    assert alarm_service.created[0]["cooldown"] == 7
    assert alarm_service.created[0]["dedupe_open"] is True
    alarm = alarm_service.created[0]["alarm"]
    assert alarm.alarm_type == AlarmType.SOUND_ANOMALY
    assert alarm.source_type == "audio"
    assert alarm.data["linked_camera_id"] == "cam-2"
    assert alarm.trigger_value == result["anomaly_score"]


def test_audio_source_maintenance_suppression_records_score_without_alarm(tmp_path):
    alarm_service = CapturingAlarmService()
    service = AudioSourceService(DatabaseService(str(tmp_path / "monitor.db")), alarm_service=alarm_service)
    source = service.create_audio_source(
        name="Maintenance fan audio",
        stream_url="rtsp://192.0.2.50/audio",
        maintenance_suppressed_until=datetime.now() + timedelta(minutes=10),
    )
    service.update_baseline_profile(
        source.id,
        [{"rms": 0.2, "peak": 0.4}, {"rms": 0.21, "peak": 0.41}, {"rms": 0.19, "peak": 0.39}],
    )

    result = service.record_score(source.id, score=99.0, allow_alarm=True)
    persisted = service.get_audio_source(source.id)

    assert result["severity"] == "critical"
    assert result["maintenance_suppressed"] is True
    assert result["alarm_created"] is False
    assert alarm_service.created == []
    assert persisted.current_score == 99.0


def test_audio_service_builds_ffmpeg_probe_command_without_running_network(tmp_path):
    service = AudioSourceService(
        DatabaseService(str(tmp_path / "monitor.db")),
        alarm_service=CapturingAlarmService(),
    )
    source = service.create_audio_source(
        name="测试声纹",
        source_kind="rtsp",
        stream_url="rtsp://192.0.2.40/audio",
    )

    result = service.build_stream_probe(source.id)

    assert result["status"] == "configured"
    assert result["stream_url"] == "rtsp://192.0.2.40/audio"
    assert "ffmpeg" in result["command"][0].lower()
    assert "-vn" in result["command"]


def test_audio_service_prefers_bundled_ffmpeg_executable_when_present(tmp_path):
    bundled_ffmpeg = tmp_path / "runtime" / "bin" / "ffmpeg.exe"
    bundled_ffmpeg.parent.mkdir(parents=True)
    bundled_ffmpeg.write_bytes(b"ffmpeg")

    service = AudioSourceService(
        DatabaseService(str(tmp_path / "monitor.db")),
        alarm_service=CapturingAlarmService(),
        system_config=SystemConfig(ffmpeg_path=str(bundled_ffmpeg)),
    )
    source = service.create_audio_source(
        name="带包内 ffmpeg 的音频流",
        source_kind="rtsp",
        stream_url="rtsp://192.0.2.40/audio",
    )

    result = service.build_stream_probe(source.id)

    assert result["status"] == "configured"
    assert result["command"][0] == str(bundled_ffmpeg)


def test_audio_service_probe_falls_back_to_linked_camera_main_stream_when_source_url_missing(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    service = AudioSourceService(
        db,
        alarm_service=CapturingAlarmService(),
    )
    camera = Camera(
        id="cam-audio-1",
        name="配电房摄像头",
        ip="192.0.2.88",
        camera_type=CameraType.HIKVISION,
        username="admin",
        password="123456",
        rtsp_url="rtsp://192.0.2.88/Streaming/Channels/101",
        rtsp_main="rtsp://192.0.2.88/Streaming/Channels/101",
        rtsp_sub="rtsp://192.0.2.88/Streaming/Channels/102",
    )
    db.save_camera(camera)
    source = service.create_audio_source(
        name="联动摄像头声纹",
        source_kind="ipc_audio",
        stream_url="",
        linked_camera_id="cam-audio-1",
    )

    result = service.build_stream_probe(source.id)

    assert result["status"] == "configured"
    assert result["stream_url"] == "rtsp://192.0.2.88/Streaming/Channels/101"
    assert result["resolved_stream_url"] == "rtsp://192.0.2.88/Streaming/Channels/101"
    assert result["stream_resolution"]["source"] == "linked_camera_main"
    assert "-i" in result["command"]
    assert result["command"][result["command"].index("-i") + 1] == "rtsp://192.0.2.88/Streaming/Channels/101"


def test_audio_service_executes_ffmpeg_probe_with_injected_runner(tmp_path):
    calls = []

    def fake_runner(command, capture_output, text, timeout, check):
        calls.append(
            {
                "command": command,
                "capture_output": capture_output,
                "text": text,
                "timeout": timeout,
                "check": check,
            }
        )
        return subprocess.CompletedProcess(
            args=command,
            returncode=0,
            stdout=make_sine_pcm(seconds=1, amplitude=0.2, frequency=440),
            stderr=b"Input #0, rtsp, from 'rtsp://192.0.2.50/audio':\n  Stream #0:1: Audio: pcm_s16le\n",
        )

    service = AudioSourceService(
        DatabaseService(str(tmp_path / "monitor.db")),
        alarm_service=CapturingAlarmService(),
    )
    source = service.create_audio_source(
        name="可执行诊断声纹",
        source_kind="rtsp",
        stream_url="rtsp://192.0.2.50/audio",
    )

    result = service.test_stream(source.id, execute=True, runner=fake_runner, timeout_seconds=4)
    stored = service.get_audio_source(source.id)

    assert result["status"] == "ok"
    assert result["executed"] is True
    assert result["returncode"] == 0
    assert result["diagnosis_code"] == "audio_signal_detected"
    assert result["audio_stream_present"] is True
    assert result["signal_detected"] is True
    assert result["pcm_bytes"] > 0
    assert result["audio_level_rms"] > 0
    assert "Audio:" in result["stderr_excerpt"]
    assert calls[0]["timeout"] == 4
    assert calls[0]["check"] is False
    assert calls[0]["text"] is False
    assert stored is not None
    assert stored.status == AudioSourceStatus.ONLINE
    assert stored.last_error == ""


def test_audio_service_reports_silent_audio_stream_with_hardware_guidance(tmp_path):
    def fake_runner(command, capture_output, text, timeout, check):
        return subprocess.CompletedProcess(
            args=command,
            returncode=0,
            stdout=(b"\x00\x00" * 16000),
            stderr=b"Input #0, rtsp, from 'rtsp://192.0.2.59/audio':\n  Stream #0:1: Audio: aac\n",
        )

    service = AudioSourceService(
        DatabaseService(str(tmp_path / "monitor.db")),
        alarm_service=CapturingAlarmService(),
    )
    source = service.create_audio_source(
        name="静音音频流诊断",
        source_kind="rtsp",
        stream_url="rtsp://192.0.2.59:554/Streaming/Channels/101",
    )

    result = service.test_stream(source.id, execute=True, runner=fake_runner)
    stored = service.get_audio_source(source.id)

    assert result["status"] == "silent"
    assert result["diagnosis_code"] == "audio_stream_silent"
    assert result["audio_stream_present"] is True
    assert result["signal_detected"] is False
    assert result["audio_level_rms"] == 0.0
    assert any("拾音器" in item for item in result["recommendations"])
    assert any("海康" in item for item in result["recommendations"])
    assert stored is not None
    assert stored.status == AudioSourceStatus.ERROR
    assert "静音" in stored.last_error


def test_audio_service_reports_probe_when_rtsp_stream_has_no_audio_track(tmp_path):
    def fake_runner(command, capture_output, text, timeout, check):
        return subprocess.CompletedProcess(
            args=command,
            returncode=1,
            stdout=b"",
            stderr=b"Output file #0 does not contain any stream\n",
        )

    service = AudioSourceService(
        DatabaseService(str(tmp_path / "monitor.db")),
        alarm_service=CapturingAlarmService(),
    )
    source = service.create_audio_source(
        name="无音轨诊断",
        source_kind="rtsp",
        stream_url="rtsp://192.0.2.59:554/Streaming/Channels/101",
    )

    result = service.test_stream(source.id, execute=True, runner=fake_runner)
    stored = service.get_audio_source(source.id)

    assert result["status"] == "error"
    assert result["diagnosis_code"] == "no_audio_stream"
    assert result["audio_stream_present"] is False
    assert result["signal_detected"] is False
    assert any("RTSP" in item for item in result["recommendations"])
    assert stored is not None
    assert stored.status == AudioSourceStatus.ERROR
    assert stored.last_error == result["diagnosis_summary"]


def test_audio_service_probe_for_file_source_uses_generic_audio_wording(tmp_path):
    def fake_runner(command, capture_output, text, timeout, check):
        return subprocess.CompletedProcess(
            args=command,
            returncode=0,
            stdout=make_sine_pcm(seconds=1, amplitude=0.2, frequency=440),
            stderr=b"Input #0, wav, from 'C:/samples/normal.wav':\n  Stream #0:0: Audio: pcm_s16le\n",
        )

    service = AudioSourceService(
        DatabaseService(str(tmp_path / "monitor.db")),
        alarm_service=CapturingAlarmService(),
    )
    source = service.create_audio_source(
        name="链路验证文件音源",
        source_kind="file",
        stream_url="C:/samples/normal.wav",
    )

    result = service.test_stream(source.id, execute=True, runner=fake_runner)

    assert result["status"] == "ok"
    assert "RTSP" not in result["diagnosis_summary"]
    assert all("RTSP" not in item for item in result["recommendations"])


def test_audio_service_probe_tries_linked_camera_sub_stream_when_main_stream_has_no_audio(tmp_path):
    calls = []

    def fake_runner(command, capture_output, text, timeout, check):
        stream_url = command[command.index("-i") + 1]
        calls.append(stream_url)
        if stream_url.endswith("/101"):
            return subprocess.CompletedProcess(
                args=command,
                returncode=1,
                stdout=b"",
                stderr=b"Output file #0 does not contain any stream\n",
            )
        return subprocess.CompletedProcess(
            args=command,
            returncode=0,
            stdout=make_sine_pcm(seconds=1, amplitude=0.2, frequency=440),
            stderr=b"Input #0, rtsp, from 'rtsp://192.0.2.88/Streaming/Channels/102':\n  Stream #0:1: Audio: aac\n",
        )

    db = DatabaseService(str(tmp_path / "monitor.db"))
    service = AudioSourceService(
        db,
        alarm_service=CapturingAlarmService(),
    )
    db.save_camera(
        Camera(
            id="cam-audio-fallback",
            name="声纹联动摄像头",
            ip="192.0.2.88",
            camera_type=CameraType.HIKVISION,
            username="admin",
            password="123456",
            rtsp_url="rtsp://192.0.2.88/Streaming/Channels/101",
            rtsp_main="rtsp://192.0.2.88/Streaming/Channels/101",
            rtsp_sub="rtsp://192.0.2.88/Streaming/Channels/102",
        )
    )
    source = service.create_audio_source(
        name="主码流无音轨回退测试",
        source_kind="ipc_audio",
        stream_url="",
        linked_camera_id="cam-audio-fallback",
    )

    result = service.test_stream(source.id, execute=True, runner=fake_runner, timeout_seconds=4)

    assert result["status"] == "ok"
    assert result["diagnosis_code"] == "audio_signal_detected"
    assert result["resolved_stream_url"] == "rtsp://192.0.2.88/Streaming/Channels/102"
    assert result["stream_resolution"]["source"] == "linked_camera_sub"
    assert result["stream_resolution"]["attempted_sources"] == ["linked_camera_main", "linked_camera_sub"]
    assert result["attempted_streams"][0]["diagnosis_code"] == "no_audio_stream"
    assert result["attempted_streams"][1]["diagnosis_code"] == "audio_signal_detected"
    assert calls == [
        "rtsp://192.0.2.88/Streaming/Channels/101",
        "rtsp://192.0.2.88/Streaming/Channels/102",
    ]


def test_audio_service_probe_reports_attempted_streams_when_all_linked_camera_candidates_fail(tmp_path):
    def fake_runner(command, capture_output, text, timeout, check):
        stream_url = command[command.index("-i") + 1]
        if stream_url.endswith("/101"):
            return subprocess.CompletedProcess(
                args=command,
                returncode=1,
                stdout=b"",
                stderr=b"Output file #0 does not contain any stream\n",
            )
        return subprocess.CompletedProcess(
            args=command,
            returncode=0,
            stdout=(b"\x00\x00" * 16000),
            stderr=b"Input #0, rtsp, from 'rtsp://192.0.2.89/Streaming/Channels/102':\n  Stream #0:1: Audio: aac\n",
        )

    db = DatabaseService(str(tmp_path / "monitor.db"))
    service = AudioSourceService(
        db,
        alarm_service=CapturingAlarmService(),
    )
    db.save_camera(
        Camera(
            id="cam-audio-failover",
            name="全候选失败联动摄像头",
            ip="192.0.2.89",
            camera_type=CameraType.HIKVISION,
            username="admin",
            password="123456",
            rtsp_url="rtsp://192.0.2.89/Streaming/Channels/101",
            rtsp_main="rtsp://192.0.2.89/Streaming/Channels/101",
            rtsp_sub="rtsp://192.0.2.89/Streaming/Channels/102",
        )
    )
    source = service.create_audio_source(
        name="全候选失败流诊断",
        source_kind="ipc_audio",
        stream_url="",
        linked_camera_id="cam-audio-failover",
    )

    result = service.test_stream(source.id, execute=True, runner=fake_runner, timeout_seconds=4)

    assert result["status"] == "silent"
    assert result["resolved_stream_url"] == "rtsp://192.0.2.89/Streaming/Channels/102"
    assert result["stream_resolution"]["source"] == "linked_camera_sub"
    assert result["stream_resolution"]["attempted_sources"] == ["linked_camera_main", "linked_camera_sub"]
    assert len(result["attempted_streams"]) == 2
    assert result["attempted_streams"][0]["diagnosis_code"] == "no_audio_stream"
    assert result["attempted_streams"][1]["diagnosis_code"] == "audio_stream_silent"
    assert any("主码流" in item or "子码流" in item for item in result["recommendations"])


def test_audio_service_reports_ffmpeg_probe_failure(tmp_path):
    def fake_runner(command, capture_output, text, timeout, check):
        return subprocess.CompletedProcess(
            args=command,
            returncode=1,
            stdout="",
            stderr="Connection refused",
        )

    service = AudioSourceService(
        DatabaseService(str(tmp_path / "monitor.db")),
        alarm_service=CapturingAlarmService(),
    )
    source = service.create_audio_source(
        name="异常诊断声纹",
        source_kind="rtsp",
        stream_url="rtsp://192.0.2.51/audio",
    )

    result = service.test_stream(source.id, execute=True, runner=fake_runner)

    assert result["status"] == "error"
    assert result["executed"] is True
    assert result["returncode"] == 1
    assert result["stderr_excerpt"] == "Connection refused"


def test_audio_service_captures_stream_pcm_and_updates_baseline_profile(tmp_path):
    calls = []

    def fake_runner(command, capture_output, text, timeout, check):
        calls.append(
            {
                "command": command,
                "capture_output": capture_output,
                "text": text,
                "timeout": timeout,
                "check": check,
            }
        )
        return subprocess.CompletedProcess(
            args=command,
            returncode=0,
            stdout=make_sine_pcm(seconds=4),
            stderr=b"",
        )

    service = AudioSourceService(
        DatabaseService(str(tmp_path / "monitor.db")),
        alarm_service=CapturingAlarmService(),
    )
    source = service.create_audio_source(
        name="基线采集声纹",
        source_kind="ipc_audio",
        stream_url="rtsp://192.0.2.60/audio",
        sample_rate=16000,
        channel_count=1,
    )

    profile = service.capture_baseline_profile(
        source.id,
        duration_seconds=4,
        window_seconds=1.0,
        threshold_sigma=2.0,
        min_samples=3,
        runner=fake_runner,
        timeout_seconds=7,
    )
    stored = service.get_audio_source(source.id)

    assert profile["status"] == "ready"
    assert profile["sample_count"] == 4
    assert "rms" in profile["feature_keys"]
    assert stored.baseline_status == "ready"
    assert stored.status == AudioSourceStatus.ONLINE
    assert stored.last_error == ""
    assert calls[0]["text"] is False
    assert calls[0]["capture_output"] is True
    assert calls[0]["timeout"] == 7
    assert "-t" in calls[0]["command"]
    assert calls[0]["command"][calls[0]["command"].index("-t") + 1] == "4"


def test_audio_service_capture_baseline_uses_linked_camera_stream_when_source_url_missing(tmp_path):
    calls = []

    def fake_runner(command, capture_output, text, timeout, check):
        calls.append(
            {
                "command": command,
                "capture_output": capture_output,
                "text": text,
                "timeout": timeout,
                "check": check,
            }
        )
        return subprocess.CompletedProcess(
            args=command,
            returncode=0,
            stdout=make_sine_pcm(seconds=4),
            stderr=b"",
        )

    db = DatabaseService(str(tmp_path / "monitor.db"))
    service = AudioSourceService(
        db,
        alarm_service=CapturingAlarmService(),
    )
    db.save_camera(
        Camera(
            id="cam-audio-2",
            name="2号联动摄像头",
            ip="192.0.2.89",
            camera_type=CameraType.HIKVISION,
            username="admin",
            password="123456",
            rtsp_url="rtsp://192.0.2.89/Streaming/Channels/101",
            rtsp_main="rtsp://192.0.2.89/Streaming/Channels/101",
            rtsp_sub="rtsp://192.0.2.89/Streaming/Channels/102",
        )
    )
    source = service.create_audio_source(
        name="复用联动摄像头采集基线",
        source_kind="ipc_audio",
        stream_url="",
        linked_camera_id="cam-audio-2",
        sample_rate=16000,
        channel_count=1,
    )

    profile = service.capture_baseline_profile(
        source.id,
        duration_seconds=4,
        window_seconds=1.0,
        threshold_sigma=2.0,
        min_samples=3,
        runner=fake_runner,
        timeout_seconds=7,
    )

    assert profile["status"] == "ready"
    assert calls[0]["command"][calls[0]["command"].index("-i") + 1] == "rtsp://192.0.2.89/Streaming/Channels/101"


def test_audio_service_marks_capture_failure_on_ffmpeg_error(tmp_path):
    def fake_runner(command, capture_output, text, timeout, check):
        return subprocess.CompletedProcess(
            args=command,
            returncode=1,
            stdout=b"",
            stderr=b"Connection refused",
        )

    service = AudioSourceService(
        DatabaseService(str(tmp_path / "monitor.db")),
        alarm_service=CapturingAlarmService(),
    )
    source = service.create_audio_source(
        name="失败基线采集声纹",
        source_kind="rtsp",
        stream_url="rtsp://192.0.2.61/audio",
    )

    try:
        service.capture_baseline_profile(source.id, runner=fake_runner)
        assert False, "capture_baseline_profile should fail when FFmpeg returns non-zero"
    except RuntimeError as exc:
        assert "Connection refused" in str(exc)

    stored = service.get_audio_source(source.id)
    assert stored.baseline_status == "failed"
    assert stored.status == AudioSourceStatus.ERROR
    assert "Connection refused" in stored.last_error


def test_audio_service_monitor_once_waits_for_consecutive_abnormal_seconds(tmp_path):
    calls = []

    def fake_runner(command, capture_output, text, timeout, check):
        calls.append(command)
        return subprocess.CompletedProcess(
            args=command,
            returncode=0,
            stdout=make_sine_pcm(seconds=1, amplitude=0.5, frequency=900),
            stderr=b"",
        )

    alarm_service = CapturingAlarmService()
    service = AudioSourceService(
        DatabaseService(str(tmp_path / "monitor.db")),
        alarm_service=alarm_service,
    )
    source = service.create_audio_source(
        name="连续超限声纹",
        source_kind="rtsp",
        stream_url="rtsp://192.0.2.62/audio",
    )
    service.update_baseline_profile(
        source.id,
        [
            {"rms": 0.010, "peak": 0.020},
            {"rms": 0.011, "peak": 0.021},
            {"rms": 0.009, "peak": 0.019},
            {"rms": 0.0105, "peak": 0.0205},
            {"rms": 0.0102, "peak": 0.0202},
            {"rms": 0.0098, "peak": 0.0198},
        ],
        threshold_sigma=2.0,
    )
    service.update_audio_source(
        source.id,
        {
            "critical_threshold": 4.0,
            "consecutive_seconds": 2.0,
        },
    )

    first = service.monitor_once(
        source.id,
        duration_seconds=1,
        window_seconds=1.0,
        runner=fake_runner,
        timeout_seconds=4,
    )
    second = service.monitor_once(
        source.id,
        duration_seconds=1,
        window_seconds=1.0,
        runner=fake_runner,
        timeout_seconds=4,
    )

    assert first["severity"] == "critical"
    assert first["alarm_created"] is False
    assert first["consecutive_abnormal_seconds"] == 1.0
    assert second["severity"] == "critical"
    assert second["alarm_created"] is True
    assert second["consecutive_abnormal_seconds"] == 2.0
    assert alarm_service.created[0]["alarm"].alarm_type == AlarmType.SOUND_ANOMALY
    assert calls[0][calls[0].index("-t") + 1] == "1"


def test_audio_service_persists_alarm_audio_clip_from_monitor_buffer(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))

    class PersistingAlarmService(CapturingAlarmService):
        def create_alarm(self, alarm, cooldown=60, *, dedupe_open=False):
            created = super().create_alarm(alarm, cooldown=cooldown, dedupe_open=dedupe_open)
            db.save_alarm(alarm)
            return created

    captures = [
        make_sine_pcm(seconds=1, amplitude=0.2, frequency=120),
        make_sine_pcm(seconds=1, amplitude=0.5, frequency=1800),
        make_sine_pcm(seconds=1, amplitude=0.45, frequency=2200),
    ]

    def fake_runner(command, capture_output, text, timeout, check):
        return subprocess.CompletedProcess(
            args=command,
            returncode=0,
            stdout=captures.pop(0),
            stderr=b"",
        )

    alarm_service = PersistingAlarmService()
    config = SystemConfig(
        alarm_snapshot_dir=str(tmp_path / "alarm_snapshots"),
        alarm_audio_dir=str(tmp_path / "alarm_audio"),
        alarm_audio_postroll_seconds=1,
        alarm_cooldown=1,
    )
    service = AudioSourceService(
        db,
        alarm_service=alarm_service,
        system_config=config,
    )
    source = service.create_audio_source(
        name="sound-evidence-source",
        source_kind="rtsp",
        stream_url="rtsp://192.0.2.162/audio",
        sample_rate=16000,
        channel_count=1,
    )
    service.update_baseline_profile(
        source.id,
        [
            {"rms": 0.010, "peak": 0.020},
            {"rms": 0.011, "peak": 0.021},
            {"rms": 0.009, "peak": 0.019},
            {"rms": 0.0105, "peak": 0.0205},
        ],
        threshold_sigma=2.0,
    )
    service.update_audio_source(
        source.id,
        {
            "critical_threshold": 4.0,
            "consecutive_seconds": 2.0,
        },
    )

    service.monitor_once(source.id, duration_seconds=1, runner=fake_runner, timeout_seconds=4)
    second = service.monitor_once(source.id, duration_seconds=1, runner=fake_runner, timeout_seconds=4)

    assert second["alarm_created"] is True
    alarm = db.get_alarm(alarm_service.created[0]["alarm"].id)
    assert alarm is not None
    clip_path = Path(alarm.data["audio_clip_path"])
    assert clip_path.exists()
    assert alarm.data["audio_clip_status"] == "captured"
    assert alarm.data["audio_clip_format"] == "wav"
    assert alarm.data["audio_sample_rate"] == 16000
    assert alarm.data["audio_channel_count"] == 1
    assert alarm.data["audio_capture_mode"] == "monitor_buffer_postroll"
    assert alarm.data["audio_postroll_seconds"] >= 0.9
    assert alarm.data["audio_clip_seconds"] >= 2.9

    with wave.open(str(clip_path), "rb") as wav_file:
        assert wav_file.getframerate() == 16000
        assert wav_file.getnchannels() == 1
        assert wav_file.getsampwidth() == 2
        assert wav_file.getnframes() >= 48000


def test_audio_service_cleanup_alarm_audio_clips_applies_retention_days_and_storage_limit(tmp_path):
    config = SystemConfig(
        alarm_audio_dir=str(tmp_path / "alarm_audio"),
        alarm_audio_retention_days=7,
        alarm_audio_max_storage_mb=1,
    )
    service = AudioSourceService(
        DatabaseService(str(tmp_path / "monitor.db")),
        alarm_service=CapturingAlarmService(),
        system_config=config,
    )

    root = Path(config.alarm_audio_dir)
    root.mkdir(parents=True, exist_ok=True)
    (root / "20260101").mkdir(parents=True, exist_ok=True)
    (root / "20260102").mkdir(parents=True, exist_ok=True)
    (root / "20260103").mkdir(parents=True, exist_ok=True)
    old_clip = write_sine_wav(root / "20260101" / "old.wav", seconds=1)
    oversized_older = write_sine_wav(root / "20260102" / "older.wav", seconds=18)
    oversized_newer = write_sine_wav(root / "20260103" / "newer.wav", seconds=18)

    old_timestamp = (datetime.now() - timedelta(days=30)).timestamp()
    os.utime(old_clip, (old_timestamp, old_timestamp))

    older_timestamp = (datetime.now() - timedelta(days=2)).timestamp()
    newer_timestamp = (datetime.now() - timedelta(days=1)).timestamp()
    os.utime(oversized_older, (older_timestamp, older_timestamp))
    os.utime(oversized_newer, (newer_timestamp, newer_timestamp))

    result = service.cleanup_alarm_audio_clips()

    assert result["removed_count"] >= 2
    assert old_clip.exists() is False
    assert oversized_older.exists() is False
    assert oversized_newer.exists() is True


def test_audio_service_start_and_stop_monitoring_changes_runtime_state(tmp_path):
    service = AudioSourceService(
        DatabaseService(str(tmp_path / "monitor.db")),
        alarm_service=CapturingAlarmService(),
    )
    source = service.create_audio_source(
        name="启动监测声纹",
        source_kind="rtsp",
        stream_url="rtsp://192.0.2.63/audio",
    )
    service.update_baseline_profile(
        source.id,
        [
            {"rms": 0.010, "peak": 0.020},
            {"rms": 0.011, "peak": 0.021},
            {"rms": 0.009, "peak": 0.019},
            {"rms": 0.0105, "peak": 0.0205},
            {"rms": 0.0102, "peak": 0.0202},
            {"rms": 0.0098, "peak": 0.0198},
        ],
        threshold_sigma=2.0,
    )
    service.update_audio_source(
        source.id,
        {
            "critical_threshold": 4.0,
        },
    )

    started = service.start_monitoring(
        source.id,
        interval_seconds=60,
        sample_seconds=1,
        runner=lambda *args, **kwargs: subprocess.CompletedProcess(args=args[0], returncode=0, stdout=b"", stderr=b""),
    )
    status = service.get_monitoring_status(source.id)
    stopped = service.stop_monitoring(source.id)

    assert started["running"] is True
    assert status["running"] is True
    assert status["interval_seconds"] == 60
    assert stopped["running"] is False
    assert service.get_monitoring_status(source.id)["running"] is False


def test_audio_service_start_ready_sources_skips_unbaselined_points(tmp_path):
    service = AudioSourceService(
        DatabaseService(str(tmp_path / "monitor.db")),
        alarm_service=CapturingAlarmService(),
    )
    source = service.create_audio_source(
        name="未完成基线声纹",
        source_kind="rtsp",
        stream_url="rtsp://192.0.2.64/audio",
    )

    result = service.start_ready_sources()

    assert result["started"] == []
    assert result["skipped"] == [{"source_id": source.id, "reason": "baseline_not_ready"}]


def test_audio_service_trains_autoencoder_and_uses_it_for_monitoring(tmp_path):
    captures = [
        make_sine_pcm(seconds=5, amplitude=0.2, frequency=120),
        make_sine_pcm(seconds=1, amplitude=0.5, frequency=2200),
        make_sine_pcm(seconds=1, amplitude=0.5, frequency=2200),
    ]

    def fake_runner(command, capture_output, text, timeout, check):
        return subprocess.CompletedProcess(
            args=command,
            returncode=0,
            stdout=captures.pop(0),
            stderr=b"",
        )

    alarm_service = CapturingAlarmService()
    service = AudioSourceService(
        DatabaseService(str(tmp_path / "monitor.db")),
        alarm_service=alarm_service,
    )
    source = service.create_audio_source(
        name="自编码声纹",
        source_kind="rtsp",
        stream_url="rtsp://192.0.2.64/audio",
    )
    service.update_audio_source(source.id, {"consecutive_seconds": 2.0})

    profile = service.train_autoencoder_model(
        source.id,
        duration_seconds=5,
        model_dir=tmp_path / "models",
        runner=fake_runner,
        threshold_sigma=2.0,
    )
    first = service.monitor_once(source.id, duration_seconds=1, runner=fake_runner)
    second = service.monitor_once(source.id, duration_seconds=1, runner=fake_runner)
    stored = service.get_audio_source(source.id)

    assert profile["status"] == "ready"
    assert profile["model_kind"] == "numpy_linear_autoencoder"
    assert Path(profile["model_path"]).exists()
    assert stored.baseline_profile["autoencoder"]["status"] == "ready"
    assert first["score_method"] == "autoencoder"
    assert first["alarm_created"] is False
    assert second["score_method"] == "autoencoder"
    assert second["alarm_created"] is True
    assert alarm_service.created[0]["alarm"].data["features"]["score_method"] == "autoencoder"


def test_audio_service_trains_and_scores_autoencoder_from_offline_wav_samples(tmp_path):
    alarm_service = CapturingAlarmService()
    service = AudioSourceService(
        DatabaseService(str(tmp_path / "monitor.db")),
        alarm_service=alarm_service,
    )
    source = service.create_audio_source(
        name="离线样本声纹",
        source_kind="file",
        stream_url="",
        sample_rate=16000,
        channel_count=1,
    )
    service.update_audio_source(source.id, {"consecutive_seconds": 0.0})
    normal_files = [
        write_sine_wav(tmp_path / "normal-a.wav", seconds=3, amplitude=0.2, frequency=120),
        write_sine_wav(tmp_path / "normal-b.wav", seconds=3, amplitude=0.21, frequency=125),
    ]
    abnormal_file = write_sine_wav(tmp_path / "abnormal.wav", seconds=2, amplitude=0.6, frequency=2400)

    profile = service.train_autoencoder_model_from_files(
        source.id,
        normal_files,
        model_dir=tmp_path / "models",
        threshold_sigma=2.0,
    )
    result = service.score_autoencoder_file(
        source.id,
        abnormal_file,
        allow_alarm=True,
    )
    stored = service.get_audio_source(source.id)

    assert profile["status"] == "ready"
    assert profile["training_source"] == "offline_files"
    assert profile["file_count"] == 2
    assert Path(profile["model_path"]).exists()
    assert stored.baseline_status == "ready"
    assert result["score_method"] == "autoencoder_file"
    assert result["file_path"] == str(abnormal_file)
    assert result["severity"] in {"warning", "critical"}
    assert result["alarm_created"] is True
    assert alarm_service.created[0]["alarm"].data["features"]["score_method"] == "autoencoder_file"


def test_audio_service_scores_offline_file_without_alarm_when_disabled_for_normal_recheck(tmp_path):
    alarm_service = CapturingAlarmService()
    service = AudioSourceService(
        DatabaseService(str(tmp_path / "monitor.db")),
        alarm_service=alarm_service,
    )
    source = service.create_audio_source(
        name="离线复测声纹",
        source_kind="file",
        stream_url="",
        sample_rate=16000,
        channel_count=1,
    )
    service.update_audio_source(source.id, {"consecutive_seconds": 0.0})
    normal_files = [
        write_sine_wav(tmp_path / "normal-a.wav", seconds=3, amplitude=0.2, frequency=120),
        write_sine_wav(tmp_path / "normal-b.wav", seconds=3, amplitude=0.21, frequency=125),
    ]
    abnormal_file = write_sine_wav(tmp_path / "abnormal.wav", seconds=2, amplitude=0.6, frequency=2400)

    service.train_autoencoder_model_from_files(
        source.id,
        normal_files,
        model_dir=tmp_path / "models",
        threshold_sigma=2.0,
    )
    result = service.score_autoencoder_file(
        source.id,
        abnormal_file,
        allow_alarm=False,
    )

    assert result["score_method"] == "autoencoder_file"
    assert result["file_path"] == str(abnormal_file)
    assert result["severity"] in {"warning", "critical"}
    assert result["alarm_created"] is False
    assert alarm_service.created == []


def test_record_score_persists_audio_clip_even_when_open_alarm_is_deduped(tmp_path):
    alarm_service = CapturingAlarmService()
    db = DatabaseService(str(tmp_path / "monitor.db"))
    service = AudioSourceService(
        db,
        alarm_service=alarm_service,
        system_config=SystemConfig(alarm_cooldown=7),
    )
    source = service.create_audio_source(
        name="dedupe-audio-source",
        source_kind="rtsp",
        stream_url="rtsp://192.0.2.80/audio",
        room="A01",
    )

    service.update_baseline_profile(
        source.id,
        [
            {"rms": 0.010, "peak": 0.020},
            {"rms": 0.011, "peak": 0.021},
            {"rms": 0.009, "peak": 0.019},
            {"rms": 0.0105, "peak": 0.0205},
        ],
        threshold_sigma=2.0,
    )

    first = service.record_score(
        source.id,
        features={"rms": 0.30, "peak": 0.60},
        raw_pcm=make_sine_pcm(seconds=1, amplitude=0.4, frequency=600),
        pre_roll_pcm=make_sine_pcm(seconds=1, amplitude=0.1, frequency=300),
    )
    second = service.record_score(
        source.id,
        features={"rms": 0.32, "peak": 0.62},
        raw_pcm=make_sine_pcm(seconds=1, amplitude=0.4, frequency=700),
        pre_roll_pcm=make_sine_pcm(seconds=1, amplitude=0.1, frequency=350),
    )

    assert first["alarm_created"] is True
    assert second["alarm_created"] is False
    assert second["alarm"]["data"]["audio_clip_status"] == "captured"
    clip_path = Path(second["alarm"]["data"]["audio_clip_path"])
    assert clip_path.exists()
    assert clip_path.stat().st_size > 44


def test_audio_baseline_rejects_unconfirmed_normal_samples(tmp_path):
    service = AudioSourceService(DatabaseService(str(tmp_path / "monitor.db")), alarm_service=CapturingAlarmService())
    source = service.create_audio_source(name="Baseline approval")
    try:
        service.update_baseline_profile(
            source.id,
            [{"rms": 0.1}, {"rms": 0.11}, {"rms": 0.09}],
            confirmed_normal=False,
        )
        assert False, "unconfirmed baseline must be rejected"
    except ValueError as exc:
        assert "confirmed_normal" in str(exc)


def test_audio_field_baseline_stays_collecting_until_duration_and_coverage_are_complete(tmp_path):
    service = AudioSourceService(DatabaseService(str(tmp_path / "monitor.db")), alarm_service=CapturingAlarmService())
    source = service.create_audio_source(name="Field baseline")
    profile = service.update_baseline_profile(
        source.id,
        [{"rms": 0.1}, {"rms": 0.11}, {"rms": 0.09}],
        confirmed_normal=True,
        coverage_tags=["day", "no_load"],
        capture_duration_seconds=120,
        enforce_field_coverage=True,
    )
    assert profile["status"] == "collecting"
    assert "night" in profile["missing_coverage_tags"]
    assert "night" in profile["missing_operating_conditions"]
    assert "baseline_duration_insufficient" in profile["quality"]["reasons"]
    assert "operating_condition_baseline_incomplete" in profile["quality"]["reasons"]


def test_audio_field_baseline_requires_all_eight_real_operating_profiles(tmp_path):
    service = AudioSourceService(DatabaseService(str(tmp_path / "monitor.db")), alarm_service=CapturingAlarmService())
    source = service.create_audio_source(name="Eight operating conditions")
    rows = [{"rms": 0.1}, {"rms": 0.11}, {"rms": 0.09}]

    for condition in sorted(AudioSourceService.FIELD_REQUIRED_OPERATING_CONDITIONS - {"normal_inspection"}):
        profile = service.update_baseline_profile(
            source.id,
            rows,
            confirmed_normal=True,
            operating_condition=condition,
            coverage_tags=[condition],
            capture_duration_seconds=1800,
            enforce_field_coverage=True,
        )
        assert profile["status"] == "collecting"

    profile = service.update_baseline_profile(
        source.id,
        rows,
        confirmed_normal=True,
        operating_condition="normal_inspection",
        coverage_tags=["normal_inspection"],
        capture_duration_seconds=1800,
        enforce_field_coverage=True,
    )

    assert profile["status"] == "ready"
    assert profile["missing_operating_conditions"] == []
    assert service.get_audio_source(source.id).baseline_status == "ready"


def test_audio_field_baseline_rejects_short_capture_in_any_operating_condition(tmp_path):
    service = AudioSourceService(DatabaseService(str(tmp_path / "monitor.db")), alarm_service=CapturingAlarmService())
    source = service.create_audio_source(name="Per-condition duration guard")
    rows = [{"rms": 0.1}, {"rms": 0.11}, {"rms": 0.09}]

    for condition in sorted(AudioSourceService.FIELD_REQUIRED_OPERATING_CONDITIONS - {"normal_inspection"}):
        service.update_baseline_profile(
            source.id,
            rows,
            confirmed_normal=True,
            operating_condition=condition,
            coverage_tags=[condition],
            capture_duration_seconds=60,
            enforce_field_coverage=True,
        )

    profile = service.update_baseline_profile(
        source.id,
        rows,
        confirmed_normal=True,
        operating_condition="normal_inspection",
        coverage_tags=["normal_inspection"],
        capture_duration_seconds=1800,
        enforce_field_coverage=True,
    )

    assert profile["status"] == "collecting"
    assert "day" in profile["insufficient_duration_operating_conditions"]
    assert "baseline_duration_insufficient" in profile["quality"]["reasons"]
    assert service.get_audio_source(source.id).baseline_status == "collecting"


def test_audio_monitor_missing_operating_baseline_is_unavailable_without_mechanical_alarm(tmp_path):
    db = DatabaseService(str(tmp_path / "monitor.db"))
    alarms = CapturingAlarmService()
    service = AudioSourceService(db, alarm_service=alarms)
    source = service.create_audio_source(name="Condition guard", stream_url="rtsp://example.invalid/audio")
    service.update_baseline_profile(
        source.id,
        [{"rms": 0.1, "peak": 0.2}, {"rms": 0.11, "peak": 0.21}, {"rms": 0.09, "peak": 0.19}],
        min_samples=3,
        operating_condition="night",
    )

    result = service.monitor_once(
        source.id,
        duration_seconds=1,
        operating_condition="day",
        runner=lambda command, **_kwargs: subprocess.CompletedProcess(
            command, 0, make_sine_pcm(seconds=1, amplitude=0.2, frequency=500), b""
        ),
    )

    assert result["severity"] == "unavailable"
    assert result["signal_status"] == "baseline_missing"
    assert result["operating_condition"] == "day"
    assert alarms.created == []
    assert service.get_monitoring_status(source.id)["last_error"] == "operating_condition_baseline_missing"


def test_audio_harmonic_rule_reports_motor_whine_pattern():
    sample_rate = 16000
    time_axis = np.arange(sample_rate, dtype=np.float32) / sample_rate
    samples = (
        np.sin(2 * np.pi * 500 * time_axis)
        + 0.8 * np.sin(2 * np.pi * 1000 * time_axis)
        + 0.6 * np.sin(2 * np.pi * 1500 * time_axis)
    ).astype(np.float32)
    result = AudioSourceService._harmonic_features(
        samples,
        sample_rate,
        [{"name": "motor_whine", "fundamental_hz": 500, "harmonic_count": 3, "bandwidth_hz": 10, "max_ratio": 0.5}],
    )
    assert result["harmonic_ratios"]["motor_whine"] > 0.5
    assert result["harmonic_violations"] == ["motor_whine"]
