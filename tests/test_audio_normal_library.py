"""Software checks for onsite normal recordings; synthetic audio is not field acceptance."""

import hashlib
import json
import subprocess
import wave
from datetime import datetime, timedelta

import pytest

import main
from tests.test_audio_monitor_continuity import setup_service, runner
from tests.test_audio_source_service import make_sine_pcm


def test_explicit_zero_smoothing_survives_database_reload(tmp_path):
    service, source, _ = setup_service(tmp_path)
    service.update_audio_source(source.id, {'smoothing_seconds': 0, 'consecutive_seconds': 0})
    stored = service.get_audio_source(source.id)
    assert stored.smoothing_seconds == stored.consecutive_seconds == 0


def test_normal_pcm_saved_and_replayable_with_integrity_and_condition(tmp_path):
    service, source, _ = setup_service(tmp_path)
    pcm = make_sine_pcm(seconds=4)
    profile = service.capture_baseline_profile(source.id, duration_seconds=4, min_samples=3,
        operating_condition='pump_idle', required_operating_conditions=['pump_idle', 'pump_running'], runner=runner(pcm))
    record = profile['normal_recording']
    listed = service.list_normal_recordings(source.id)
    assert len(listed) == 1 and listed[0]['audio_available']
    assert record['actual_duration_seconds'] == record['requested_duration_seconds'] == 4
    assert record['operating_condition'] == 'pump_idle'
    path = service.get_normal_recording_path(source.id, record['id'])
    assert record['sha256'] == hashlib.sha256(path.read_bytes()).hexdigest()
    with wave.open(str(path)) as audio:
        assert audio.getframerate() == 16000
        assert audio.getnchannels() == 1
        assert audio.readframes(audio.getnframes()) == pcm
    stored = service.get_audio_source(source.id)
    assert stored.baseline_profile['operating_profiles']['pump_idle']['normal_recording']['id'] == record['id']
    assert profile['required_operating_conditions'] == ['pump_idle', 'pump_running']
    with pytest.raises(LookupError):
        service.get_normal_recording_path(source.id, '../outside')
    path.write_bytes(path.read_bytes() + b'tampered')
    with pytest.raises(ValueError, match='integrity_failed'):
        service.get_normal_recording_path(source.id, record['id'])


def test_capture_uses_actual_audio_duration_for_field_coverage(tmp_path):
    service, source, _ = setup_service(tmp_path)
    profile = service.capture_baseline_profile(source.id, duration_seconds=1800, min_samples=3,
        operating_condition='pump_running', required_operating_conditions=['pump_running'],
        coverage_tags=['pump_running'], enforce_field_coverage=True, runner=runner(make_sine_pcm(seconds=4)))
    assert profile['status'] == 'collecting'
    assert profile['capture_duration_seconds'] == 4
    assert profile['insufficient_duration_operating_conditions'] == ['pump_running']
    assert profile['normal_recording']['requested_duration_seconds'] == 1800


def test_project_conditions_persist_and_labels_cannot_replace_profiles(tmp_path):
    service, source, _ = setup_service(tmp_path)
    rows = [{'rms': 0.1}, {'rms': 0.11}, {'rms': 0.09}]
    conditions = ['pump_idle', 'pump_running']
    first = service.update_baseline_profile(source.id, rows, operating_condition='pump_idle',
        coverage_tags=conditions, required_operating_conditions=conditions,
        capture_duration_seconds=1800, enforce_field_coverage=True)
    assert first['status'] == 'collecting'
    assert first['missing_operating_conditions'] == ['pump_running']
    second = service.update_baseline_profile(source.id, rows, operating_condition='pump_running',
        coverage_tags=['pump_running'], capture_duration_seconds=1800, enforce_field_coverage=True)
    assert second['status'] == 'ready'
    assert second['required_operating_conditions'] == conditions
    assert not second['missing_operating_conditions']


@pytest.mark.parametrize('conditions', [[], 'pump_idle', [''], [None], ['x' * 81]])
def test_invalid_required_conditions_rejected_before_capture(tmp_path, conditions):
    service, source, _ = setup_service(tmp_path)
    def never(*args, **kwargs):
        pytest.fail('invalid conditions must not start ffmpeg')
    with pytest.raises(ValueError, match='required_operating_conditions'):
        service.capture_baseline_profile(source.id, required_operating_conditions=conditions, runner=never)


def test_normal_recordings_are_isolated_per_source_and_fail_closed_on_save_error(tmp_path, monkeypatch):
    service, source, _ = setup_service(tmp_path)
    profile = service.capture_baseline_profile(source.id, duration_seconds=4, min_samples=3, runner=runner(make_sine_pcm(seconds=4)))
    other = service.create_audio_source(name='other')
    assert not service.list_normal_recordings(other.id)
    with pytest.raises(LookupError):
        service.get_normal_recording_path(other.id, profile['normal_recording']['id'])
    def fail(*args):
        raise OSError('disk full')
    monkeypatch.setattr(service, '_save_normal_recording', fail)
    with pytest.raises(RuntimeError, match='save_failed'):
        service.capture_baseline_profile(source.id, duration_seconds=4, min_samples=3, runner=runner(make_sine_pcm(seconds=4)))
    assert service.get_audio_source(source.id).baseline_status == 'failed'
    assert service.get_audio_source(source.id).current_score is None
    assert not service._baseline_capture_ids


def test_invalid_pcm_and_concurrent_baseline_capture_rejected(tmp_path):
    service, source, _ = setup_service(tmp_path)
    with pytest.raises(ValueError, match='alignment'):
        service.capture_baseline_profile(source.id, duration_seconds=4, runner=runner(b'odd'))
    def nested(command, **kwargs):
        with pytest.raises(RuntimeError, match='already_running'):
            service.capture_baseline_profile(source.id, runner=runner())
        return subprocess.CompletedProcess(command, 0, make_sine_pcm(seconds=4), b'')
    service.capture_baseline_profile(source.id, duration_seconds=4, min_samples=3, runner=nested)
    assert len(service.list_normal_recordings(source.id)) == 1


def test_bad_quality_condition_cannot_complete_project_coverage(tmp_path):
    service, source, _ = setup_service(tmp_path)
    conditions = ['pump_idle', 'pump_running']
    service.update_baseline_profile(source.id, [{'rms': 0}] * 3, operating_condition='pump_idle',
        required_operating_conditions=conditions, coverage_tags=conditions,
        capture_duration_seconds=1800, enforce_field_coverage=True)
    profile = service.update_baseline_profile(source.id, [{'rms': .1}] * 3, operating_condition='pump_running',
        capture_duration_seconds=1800, enforce_field_coverage=True)
    assert profile['status'] == 'collecting'
    assert profile['invalid_operating_conditions'] == ['pump_idle']


def test_normal_library_api_lists_downloads_and_blocks_tampering(client):
    service = main.audio_source_service
    source = service.create_audio_source(name='录音回听', stream_url='rtsp://192.0.2.85/audio')
    profile = service.capture_baseline_profile(source.id, duration_seconds=4, min_samples=3,
        operating_condition='water_filling', runner=runner(make_sine_pcm(seconds=4)))
    base = f'/api/audio-sources/{source.id}/normal-recordings'
    listed = client.get(base)
    assert listed.status_code == 200 and len(listed.json()) == 1
    recording_id = listed.json()[0]['id']
    audio = client.get(f'{base}/{recording_id}/audio')
    assert audio.status_code == 200 and audio.content[:4] == b'RIFF'
    assert audio.headers['content-type'] == 'audio/wav'
    path = service.get_normal_recording_path(source.id, recording_id)
    metadata = json.loads(path.with_suffix('.json').read_text(encoding='utf-8'))
    assert metadata['operating_condition'] == 'water_filling'
    assert recording_id == profile['normal_recording']['id']
    path.write_bytes(b'broken')
    assert client.get(f'{base}/{recording_id}/audio').status_code == 409
    assert client.get('/api/audio-sources/missing/normal-recordings').status_code == 404


def test_capture_compares_persisted_database_revision_and_rejects_real_edits(tmp_path, monkeypatch):
    service, source, _ = setup_service(tmp_path)
    class DatabaseClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.now(tz) + timedelta(seconds=1)
    monkeypatch.setattr('backend.services.database.datetime', DatabaseClock)
    service.capture_baseline_profile(source.id, duration_seconds=4, min_samples=3,
        runner=runner(make_sine_pcm(seconds=4)))
    def edited(command, **kwargs):
        service.update_audio_source(source.id, {'location': 'changed during recording'})
        return subprocess.CompletedProcess(command, 0, make_sine_pcm(seconds=4), b'')
    with pytest.raises(RuntimeError, match='context_changed'):
        service.capture_baseline_profile(source.id, duration_seconds=4, min_samples=3, runner=edited)
    assert len(service.list_normal_recordings(source.id)) == 1


def test_running_monitor_must_be_stopped_before_normal_capture(tmp_path):
    from types import SimpleNamespace
    service, source, _ = setup_service(tmp_path)
    service._monitor_threads[source.id] = SimpleNamespace(is_alive=lambda: True)
    with pytest.raises(ValueError, match='停止'):
        service.capture_baseline_profile(source.id, duration_seconds=4, runner=runner())
    assert not service._baseline_capture_ids
