import test from 'node:test'
import assert from 'node:assert/strict'

import {
  buildAudioOfflineValidationReport,
  renderAudioOfflineValidationReportMarkdown,
} from './audioOfflineValidationReport.js'

test('buildAudioOfflineValidationReport normalizes offline audio validation evidence', () => {
  const report = buildAudioOfflineValidationReport({
    source: {
      id: 'audio-1',
      name: '1号配电柜声纹',
      room: '配电房',
      location: '1号柜左侧',
    },
    normalFiles: ['samples/audio-offline/normal_motor_120hz.wav'],
    abnormalFile: 'samples/audio-offline/abnormal_high_frequency_2400hz.wav',
    thresholdSigma: 2.5,
    normalScoreResults: [
      {
        file_path: 'samples/audio-offline/normal_motor_120hz.wav',
        anomaly_score: 0.04,
        severity: 'normal',
        score_method: 'autoencoder_file',
        alarm_created: false,
      },
    ],
    scoreResult: {
      anomaly_score: 0.83,
      severity: 'critical',
      score_method: 'autoencoder_file',
      alarm_created: true,
    },
    checkedAt: '2026-05-22T13:30:00Z',
  })

  assert.equal(report.source_name, '1号配电柜声纹')
  assert.equal(report.room, '配电房')
  assert.equal(report.threshold_sigma, 2.5)
  assert.equal(report.overall_status, 'pass')
  assert.equal(report.normal_score_results.length, 1)
  assert.equal(report.normal_score_results[0].severity_text, '正常')
  assert.equal(report.normal_check_status, 'pass')
  assert.equal(report.score_result.severity_text, '严重')
  assert.equal(report.score_result.alarm_text, '已触发')
})

test('renderAudioOfflineValidationReportMarkdown includes operator-facing Chinese evidence', () => {
  const report = buildAudioOfflineValidationReport({
    source: {
      name: '离线声纹点',
      room: '水泵房',
      location: '1号泵',
    },
    normalFiles: [
      'samples/audio-offline/normal_motor_120hz.wav',
      'samples/audio-offline/normal_motor_125hz.wav',
    ],
    abnormalFile: 'samples/audio-offline/abnormal_high_frequency_2400hz.wav',
    thresholdSigma: 3,
    normalScoreResults: [
      {
        file_path: 'samples/audio-offline/normal_motor_120hz.wav',
        anomaly_score: 0.03,
        severity: 'normal',
        score_method: 'autoencoder_file',
        alarm_created: false,
      },
      {
        file_path: 'samples/audio-offline/normal_motor_125hz.wav',
        anomaly_score: 0.05,
        severity: 'normal',
        score_method: 'autoencoder_file',
        alarm_created: false,
      },
    ],
    scoreResult: {
      anomaly_score: 1.24,
      severity: 'warning',
      score_method: 'autoencoder_file',
      alarm_created: false,
    },
    checkedAt: '2026-05-22T13:30:00Z',
  })

  const markdown = renderAudioOfflineValidationReportMarkdown(report)

  assert.match(markdown, /# 声纹离线样本验证报告/)
  assert.match(markdown, /离线声纹点/)
  assert.match(markdown, /正常样本路径/)
  assert.match(markdown, /异常样本路径/)
  assert.match(markdown, /normal_motor_120hz\.wav/)
  assert.match(markdown, /abnormal_high_frequency_2400hz\.wav/)
  assert.match(markdown, /正常样本复测结果/)
  assert.match(markdown, /误报校验通过/)
  assert.match(markdown, /异常分数/)
  assert.match(markdown, /预警/)
  assert.match(markdown, /未触发/)
})

test('buildAudioOfflineValidationReport asks for review when normal samples are scored abnormal', () => {
  const report = buildAudioOfflineValidationReport({
    normalScoreResults: [
      {
        file_path: 'samples/audio-offline/normal_motor_120hz.wav',
        anomaly_score: 0.72,
        severity: 'warning',
        score_method: 'autoencoder_file',
        alarm_created: false,
      },
    ],
    scoreResult: {
      anomaly_score: 1.33,
      severity: 'critical',
      score_method: 'autoencoder_file',
      alarm_created: true,
    },
  })

  assert.equal(report.normal_check_status, 'manual_review')
  assert.equal(report.overall_status, 'manual_review')
})
