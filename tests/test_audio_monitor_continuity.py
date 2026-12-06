import subprocess
from types import SimpleNamespace

import pytest

import main
from backend.services.audio_service import AudioSourceService
from backend.services.database import DatabaseService
from backend.models.config import SystemConfig
from tests.test_audio_source_service import CapturingAlarmService, make_sine_pcm


def setup_service(tmp_path):
    alarms = CapturingAlarmService()
    service = AudioSourceService(DatabaseService(str(tmp_path / 'monitor.db')), alarms,
        SystemConfig(log_path=str(tmp_path / 'logs'), alarm_audio_postroll_seconds=0))
    source = service.create_audio_source(name='水泵声音', stream_url='rtsp://192.0.2.80/audio')
    service.update_baseline_profile(source.id, [{'rms': 0.01, 'peak': 0.02}] * 5)
    service.update_audio_source(source.id, {'consecutive_seconds': 2, 'smoothing_seconds': 30})
    return service, source, alarms


def runner(samples=None, error=False):
    def capture(command, **kwargs):
        if error:
            raise subprocess.TimeoutExpired(command, 2)
        return subprocess.CompletedProcess(command, 0, samples if samples is not None else make_sine_pcm(seconds=1), b'')
    return capture


def test_capture_failure_clears_score_history_and_consecutive_evidence(tmp_path):
    service, source, alarms = setup_service(tmp_path)
    first = service.monitor_once(source.id, runner=runner())
    assert first['consecutive_abnormal_seconds'] == 1
    with pytest.raises(RuntimeError):
        service.monitor_once(source.id, runner=runner(error=True))
    state = service.get_monitoring_status(source.id)
    assert state['last_score'] is None and state['consecutive_abnormal_seconds'] == 0
    assert source.id not in service._score_histories
    assert service.get_audio_source(source.id).current_score is None
    resumed = service.monitor_once(source.id, runner=runner())
    assert resumed['consecutive_abnormal_seconds'] == 1 and not resumed['alarm_created']
    assert alarms.created == []


def test_condition_switch_uses_independent_duration_and_smoothing(tmp_path):
    service, source, _ = setup_service(tmp_path)
    current = service.get_audio_source(source.id)
    current.baseline_profile['operating_profiles'] = {key: dict(current.baseline_profile) for key in ('day', 'night')}
    service.db.save_audio_source(current)
    first = service.monitor_once(source.id, runner=runner(), operating_condition='day')
    second = service.monitor_once(source.id, runner=runner(), operating_condition='night')
    assert first['consecutive_abnormal_seconds'] == second['consecutive_abnormal_seconds'] == 1
    assert second['features']['smoothing_window_count'] == 1
    assert not second['alarm_created']


def test_short_pcm_counts_actual_duration_not_requested_duration(tmp_path):
    service, source, _ = setup_service(tmp_path)
    service.update_audio_source(source.id, {'consecutive_seconds': 5})
    pcm = make_sine_pcm(seconds=1)  # Capture returned 1 second despite requesting 2.
    for _ in range(3):
        result = service.monitor_once(source.id, duration_seconds=2, runner=runner(pcm))
        assert not result['alarm_created']
    assert result['consecutive_abnormal_seconds'] == 3
    assert result['features']['observed_audio_seconds'] == 1
    assert result['features']['requested_audio_seconds'] == 2


def test_long_gap_resets_the_sampled_evidence(tmp_path, monkeypatch):
    service, source, _ = setup_service(tmp_path)
    now = [100.0]
    monkeypatch.setattr('backend.services.audio_service.time.monotonic', lambda: now[0])
    service.monitor_once(source.id, runner=runner())
    now[0] = 140
    resumed = service.monitor_once(source.id, runner=runner())
    assert resumed['consecutive_abnormal_seconds'] == 1 and not resumed['alarm_created']
    assert resumed['features']['smoothing_window_count'] == 1


def test_implicit_missing_active_condition_is_not_silently_scored_against_aggregate(tmp_path):
    service, source, _ = setup_service(tmp_path)
    current = service.get_audio_source(source.id)
    current.baseline_profile['active_condition'] = 'missing'
    service.db.save_audio_source(current)
    result = service.monitor_once(source.id, runner=runner())
    assert result['severity'] == 'unavailable' and result['signal_status'] == 'baseline_missing'
    assert service.get_audio_source(source.id).current_score is None


def test_invalid_pcm_or_stale_capture_cannot_generate_anomaly(tmp_path, monkeypatch):
    service, source, alarms = setup_service(tmp_path)
    with pytest.raises(ValueError, match='alignment'):
        service.monitor_once(source.id, runner=runner(b'x'))
    now = [100.0]
    monkeypatch.setattr('backend.services.audio_service.time.monotonic', lambda: now[0])
    def delayed(command, **kwargs):
        now[0] += 20
        return runner()(command)
    with pytest.raises(ValueError, match='stale'):
        service.monitor_once(source.id, runner=delayed)
    assert not alarms.created and service.get_audio_source(source.id).current_score is None


def test_query_live_thread_does_not_show_failed_or_stale_scores_as_current(tmp_path, monkeypatch):
    service, source, _ = setup_service(tmp_path)
    now = [100.0]
    monkeypatch.setattr('backend.services.audio_service.time.monotonic', lambda: now[0])
    service._monitor_threads[source.id] = SimpleNamespace(is_alive=lambda: True)
    service._monitor_states[source.id] = {**service._new_monitor_state(source.id), 'running': True}
    service.monitor_once(source.id, runner=runner())
    assert service.get_monitoring_status(source.id)['score_available']
    now[0] = 120
    stale = service.get_monitoring_status(source.id)
    assert stale['result_status'] == 'stale' and stale['last_score'] is None
    service._mark_monitor_failed(service.get_audio_source(source.id), 'capture failed')
    assert service.get_monitoring_status(source.id)['result_status'] == 'unavailable'


def test_context_change_during_capture_discards_old_sample(tmp_path):
    service, source, alarms = setup_service(tmp_path)
    def changed(command, **kwargs):
        service.update_audio_source(source.id, {'warning_threshold': 900})
        return runner()(command)
    with pytest.raises(ValueError, match='context_changed'):
        service.monitor_once(source.id, runner=changed)
    assert not alarms.created and service.get_audio_source(source.id).current_score is None


def test_api_hides_persisted_score_without_monitoring_process(client):
    service = main.audio_source_service
    source = service.create_audio_source(name='旧分数', stream_url='rtsp://192.0.2.82/audio')
    source.current_score = 1.23
    service.db.save_audio_source(source)
    row = client.get(f'/api/audio-sources/{source.id}').json()
    assert row['current_score'] is None and row['monitoring']['result_status'] == 'inactive'
    assert service.get_audio_source(source.id).current_score == 1.23


def test_editing_threshold_clears_displayed_score_before_next_sample(tmp_path):
    service, source, _ = setup_service(tmp_path)
    service.monitor_once(source.id, runner=runner())
    assert service.get_audio_source(source.id).current_score is not None
    service.update_audio_source(source.id, {'consecutive_seconds': 4})
    assert service.get_audio_source(source.id).current_score is None
    assert source.id not in service._score_histories


def test_nonfinite_explicit_score_is_never_saved_or_alarmed(tmp_path):
    service, source, alarms = setup_service(tmp_path)
    with pytest.raises(ValueError, match='not_finite'):
        service.record_score(source.id, score=float('nan'))
    assert not alarms.created and service.get_audio_source(source.id).current_score is None
