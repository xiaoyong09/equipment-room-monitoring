"""Isolated audio-state browser check with synthetic PCM; never connects RTSP."""

import argparse
from datetime import datetime
import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace

import numpy as np
from playwright.sync_api import sync_playwright, expect
import uvicorn

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import main
from backend.core.audio_anomaly import extract_audio_features
from backend.models.config import SystemConfig


def sine(amplitude=0.2, frequency=120):
    timeline = np.arange(16000, dtype=np.float32) / 16000
    return np.asarray(amplitude * np.sin(2 * np.pi * frequency * timeline) * 32767, dtype='<i2').tobytes()


def run(output):
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='audio-continuity-smoke-', ignore_cleanup_errors=True) as temp:
        config = SystemConfig(db_path=str(Path(temp) / 'monitor.db'), log_path=str(Path(temp) / 'logs'),
            backup_path=str(Path(temp) / 'backups'), model_path=str(Path(temp) / 'missing.pt'),
            alarm_audio_dir=str(Path(temp) / 'alarm_audio'),
            use_gpu=False, enable_voice=False, enable_push=False, auth_enabled=False, alarm_audio_postroll_seconds=0)
        main.SystemConfig.load = classmethod(lambda cls, path: config)
        with socket.socket() as listener:
            listener.bind(('127.0.0.1', 0))
            port = listener.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(main.app, host='127.0.0.1', port=port, log_level='error'))
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        errors = []
        service = None
        try:
            deadline = time.monotonic() + 30
            while not server.started:
                if not thread.is_alive() or time.monotonic() > deadline:
                    raise RuntimeError('isolated server failed to start')
                time.sleep(0.1)
            service = main.audio_source_service
            source = service.create_audio_source(name='合成水泵声音测试', stream_url='rtsp://192.0.2.90/audio', room='隔离测试机房')
            normal_pcm = sine()
            features = extract_audio_features(np.frombuffer(normal_pcm, dtype='<i2').astype(np.float32) / 32768, 16000)
            service.update_baseline_profile(source.id, [features] * 5)
            service.update_audio_source(source.id, {'consecutive_seconds': 2, 'smoothing_seconds': 0})
            # A liveness stub enables the UI's runtime branch without spawning
            # a capture thread or making a network/audio-device connection.
            service._monitor_threads[source.id] = SimpleNamespace(is_alive=lambda: True)
            service._monitor_states[source.id] = {**service._new_monitor_state(source.id), 'running': True,
                'interval_seconds': 5, 'sample_seconds': 1}
            def capture(pcm):
                return lambda command, **kwargs: subprocess.CompletedProcess(command, 0, pcm, b'')
            initial = service.monitor_once(source.id, runner=capture(normal_pcm))
            assert initial['severity'] == 'normal'
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(headless=True)
                page = browser.new_page(viewport={'width': 1440, 'height': 1000})
                page.set_default_timeout(10000)
                page.set_default_navigation_timeout(30000)
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(f'http://127.0.0.1:{port}/audio-sources')
                page.wait_for_load_state('networkidle')
                row = page.locator(f'.audio-monitor-card[data-source-id="{source.id}"]')
                expect(row.get_by_text('当前样本未越限', exact=True)).to_be_visible()
                row.screenshot(path=str(output / 'audio-normal-sample.png'))
                silent = service.monitor_once(source.id, runner=capture(b'\0\0' * 16000))
                assert silent['severity'] == 'unavailable'
                page.get_by_role('button', name='刷新', exact=True).click()
                expect(row.get_by_text('监测不可用', exact=True)).to_be_visible()
                expect(row.get_by_text('未检测到有效声音', exact=True)).to_be_visible()
                row.screenshot(path=str(output / 'audio-no-signal.png'))
                service.monitor_once(source.id, runner=capture(normal_pcm))
                page.get_by_role('button', name='刷新', exact=True).click()
                expect(row.get_by_text('当前样本未越限', exact=True)).to_be_visible()
                page.route('**/api/audio-sources', lambda route: route.abort())
                expect(row.get_by_text('结果已失效', exact=True)).to_be_visible(timeout=23000)
                assert service.get_monitoring_status(source.id)['result_status'] == 'stale'
                row.screenshot(path=str(output / 'audio-local-expiry.png'))
                page.unroute('**/api/audio-sources')
                abnormal_pcm = sine(0.5, 2400)
                first = service.monitor_once(source.id, runner=capture(abnormal_pcm))
                assert first['consecutive_abnormal_seconds'] == 1 and not first['alarm_created']
                second = service.monitor_once(source.id, runner=capture(abnormal_pcm))
                assert second['alarm_created']
                alarms = [alarm.to_dict() for alarm in main.alarm_service.get_active_alarms() if alarm.source_id == source.id]
                assert len(alarms) == 1
                assert alarms[0]['data']['features']['observed_audio_seconds'] == 1
                service.monitor_once(source.id, runner=capture(normal_pcm))
                # First normal sample after a long gap confirms recovery in UI;
                # smoothing is disabled here to isolate state handling.
                page.get_by_role('button', name='刷新', exact=True).click()
                expect(row.get_by_text('当前样本未越限', exact=True)).to_be_visible()
                service._monitor_threads.pop(source.id)
                page.get_by_role('button', name='刷新', exact=True).click()
                expect(row.get_by_text('未监测', exact=True)).to_be_visible()
                page.set_viewport_size({'width': 390, 'height': 844})
                row.screenshot(path=str(output / 'audio-inactive-mobile.png'))
                # Persist actual synthetic WAV through the collection service,
                # then verify its onsite review UI and actual audio route.
                profile = service.capture_baseline_profile(source.id, duration_seconds=4, min_samples=3,
                    operating_condition='pump_idle', required_operating_conditions=['pump_idle', 'pump_running'],
                    runner=capture(normal_pcm * 4))
                page.set_viewport_size({'width': 1440, 'height': 1100})
                page.get_by_role('button', name='刷新', exact=True).click()
                table_row = page.locator('.el-table__row').filter(has_text='合成水泵声音测试')
                table_row.get_by_role('button', name='正常基线', exact=True).click()
                dialog = page.get_by_role('dialog', name='正常基线配置')
                expect(dialog.get_by_text('现场正常录音（1 条）', exact=True)).to_be_visible()
                expect(dialog.get_by_text('本点必采工况', exact=True)).to_be_visible()
                audio = dialog.locator('audio')
                expect(audio).to_be_visible()
                response = page.request.get(f'http://127.0.0.1:{port}' + audio.get_attribute('src'))
                assert response.status == 200 and response.body()[:4] == b'RIFF'
                audio.evaluate('(element) => element.load()')
                page.wait_for_function('() => document.querySelector("audio")?.duration === 4')
                metadata = service.list_normal_recordings(source.id)[0]
                assert metadata['id'] == profile['normal_recording']['id']
                assert metadata['actual_duration_seconds'] == 4
                audio.scroll_into_view_if_needed()
                dialog.screenshot(path=str(output / 'audio-normal-library.png'))
                page.set_viewport_size({'width': 390, 'height': 844})
                audio.scroll_into_view_if_needed()
                expect(audio).to_be_visible()
                dialog.screenshot(path=str(output / 'audio-normal-library-mobile.png'))
                dialog.get_by_role('button', name='取消', exact=True).click()
                browser.close()
            assert not errors, errors
            (output / 'audio-continuity-result.json').write_text(json.dumps({'synthetic_only': True,
                'no_signal': silent, 'first_abnormal': first, 'confirmed_abnormal': second, 'alarms': alarms},
                ensure_ascii=False, indent=2), encoding='utf-8')
            report = {'passed': True, 'synthetic_only': True, 'page_errors': errors,
                'verified': ['normal sample state', 'no signal unavailable', 'real wait local and server expiry',
                             'gap resets duration', 'actual synthetic anomaly alarm persistence', 'inactive score hidden', 'desktop and mobile rendering',
                             'normal WAV persistence and replay UI', 'per-source required operating conditions']}
            (output / 'browser-smoke.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
            print(json.dumps(report, ensure_ascii=False))
        finally:
            if service:
                service._monitor_threads.clear()
                service._monitor_stop_events.clear()
            server.should_exit = True
            thread.join(timeout=15)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', type=Path, required=True)
    run(parser.parse_args().output_dir)
