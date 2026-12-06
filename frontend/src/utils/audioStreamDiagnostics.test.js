import assert from 'node:assert/strict'
import test from 'node:test'
import { audioMonitoringDisplay } from './audioMonitoringStatus.js'

import {
  buildAttemptedStreamReviewNote,
  getAudioProbeStatusText,
  getAudioSignalSummary,
  getAudioStreamResolutionText,
  getAudioStreamSourceText
} from './audioStreamDiagnostics.js'

test('audio running thread cannot make failed stale or unscored monitoring look normal', () => {
  const source = { is_enabled: true, baseline_status: 'ready', current_score: 1.5,
    monitoring: { running: true, score_available: true, score_age_seconds: 0, score_max_age_seconds: 15, last_severity: 'normal' } }
  assert.equal(audioMonitoringDisplay(source).text, '当前样本未越限')
  assert.equal(audioMonitoringDisplay(source, 16).score, null)
  assert.equal(audioMonitoringDisplay(source, 16).text, '结果已失效')
  assert.equal(audioMonitoringDisplay({ ...source, monitoring: { ...source.monitoring, last_error: 'audio_no_signal' } }).text, '监测不可用')
  assert.equal(audioMonitoringDisplay({ ...source, monitoring: { running: true } }).text, '等待评分')
  assert.equal(audioMonitoringDisplay({ ...source, monitoring: { running: false } }).score, null)
})

test('audio unavailable baseline and maintenance modes have explicit user feedback', () => {
  assert.match(audioMonitoringDisplay({ is_enabled: true, baseline_status: 'none' }).detail, /正常声音基线/)
  const source = { is_enabled: true, current_score: 0, monitoring: { running: true, score_available: true,
    last_error: 'operating_condition_baseline_missing' } }
  assert.match(audioMonitoringDisplay(source).detail, /当前工况缺少/)
  assert.equal(audioMonitoringDisplay({ ...source, monitoring: { ...source.monitoring, last_error: '', score_age_seconds: 0 },
    maintenance_suppressed_until: '2099-01-01T00:00:00Z' }).text, '维护抑制')
})

test('getAudioStreamResolutionText explains when the system falls back to a linked camera sub stream', () => {
  const text = getAudioStreamResolutionText({
    stream_resolution: {
      source: 'linked_camera_sub',
      linked_camera_name: 'A01东侧摄像机'
    }
  })

  assert.match(text, /子码流/)
  assert.match(text, /A01东侧摄像机/)
})

test('getAudioStreamSourceText labels linked camera main and sub streams distinctly', () => {
  assert.equal(
    getAudioStreamSourceText({ source: 'linked_camera_main', linked_camera_name: '机柜摄像机' }),
    '联动摄像机机柜摄像机主码流'
  )
  assert.equal(
    getAudioStreamSourceText({ source: 'linked_camera_sub', linked_camera_name: '机柜摄像机' }),
    '联动摄像机机柜摄像机子码流'
  )
})

test('getAudioSignalSummary distinguishes no audio track from silent audio samples', () => {
  assert.match(
    getAudioSignalSummary({
      audio_stream_present: false,
      signal_detected: false
    }),
    /未识别到音轨/
  )

  assert.match(
    getAudioSignalSummary({
      audio_stream_present: true,
      signal_detected: false
    }),
    /接近静音/
  )
})

test('buildAttemptedStreamReviewNote tells operators to compare preview audio with the final matched probe stream', () => {
  const note = buildAttemptedStreamReviewNote({
    stream_resolution: {
      source: 'linked_camera_sub',
      linked_camera_name: 'A01东侧摄像机'
    },
    attempted_streams: [
      {
        source: 'linked_camera_main',
        linked_camera_name: 'A01东侧摄像机',
        status: 'error',
        diagnosis_code: 'no_audio_stream'
      },
      {
        source: 'linked_camera_sub',
        linked_camera_name: 'A01东侧摄像机',
        status: 'ok',
        diagnosis_code: 'audio_signal_detected'
      }
    ]
  })

  assert.match(note, /主码流/)
  assert.match(note, /子码流/)
  assert.match(note, /最终命中/)
  assert.match(note, /手机|网页|预览/)
})

test('getAudioProbeStatusText keeps field-facing labels stable', () => {
  assert.equal(getAudioProbeStatusText('ok'), '检测通过')
  assert.equal(getAudioProbeStatusText('silent'), '有音轨但接近静音')
})
