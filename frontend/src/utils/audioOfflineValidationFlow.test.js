import test from 'node:test'
import assert from 'node:assert/strict'

import { runAudioOfflineValidationFlow } from './audioOfflineValidationFlow.js'

test('runAudioOfflineValidationFlow generates samples trains model scores normal and abnormal then builds report', async () => {
  const calls = []
  const api = {
    async generateOfflineSamples(options) {
      calls.push(['generate', options])
      return {
        normal_files: [
          'samples/audio-offline/normal_motor_120hz.wav',
          'samples/audio-offline/normal_motor_125hz.wav',
        ],
        abnormal_file: 'samples/audio-offline/abnormal_high_frequency_2400hz.wav',
      }
    },
    async trainAutoencoderModelFromFiles(sourceId, files, options) {
      calls.push(['train', sourceId, files, options])
      return { id: sourceId }
    },
    async scoreAutoencoderFile(sourceId, filePath, options) {
      calls.push(['score', sourceId, filePath, options])
      if (filePath.includes('abnormal')) {
        return {
          file_path: filePath,
          anomaly_score: 1.42,
          severity: 'critical',
          score_method: 'autoencoder_file',
          alarm_created: true,
        }
      }
      return {
        file_path: filePath,
        anomaly_score: 0.04,
        severity: 'normal',
        score_method: 'autoencoder_file',
        alarm_created: false,
      }
    },
  }

  const result = await runAudioOfflineValidationFlow({
    api,
    source: {
      id: 'audio-1',
      name: '1号配电柜声纹',
      room: '配电房',
      location: '1号柜左侧',
    },
    outputDir: 'samples/audio-offline',
    seconds: 3,
    thresholdSigma: 2.5,
    latentDim: 8,
  })

  assert.deepEqual(calls, [
    ['generate', { outputDir: 'samples/audio-offline', seconds: 3 }],
    [
      'train',
      'audio-1',
      [
        'samples/audio-offline/normal_motor_120hz.wav',
        'samples/audio-offline/normal_motor_125hz.wav',
      ],
      { thresholdSigma: 2.5, latentDim: 8 },
    ],
    ['score', 'audio-1', 'samples/audio-offline/normal_motor_120hz.wav', { allowAlarm: false }],
    ['score', 'audio-1', 'samples/audio-offline/normal_motor_125hz.wav', { allowAlarm: false }],
    ['score', 'audio-1', 'samples/audio-offline/abnormal_high_frequency_2400hz.wav', { allowAlarm: true }],
  ])
  assert.equal(result.normalFiles.length, 2)
  assert.equal(result.abnormalFile, 'samples/audio-offline/abnormal_high_frequency_2400hz.wav')
  assert.equal(result.normalScoreResults.every(item => item.severity === 'normal'), true)
  assert.equal(result.scoreResult.severity, 'critical')
  assert.equal(result.report.overall_status, 'pass')
  assert.match(result.reportText, /正常样本复测结果/)
  assert.match(result.reportText, /离线样本验证通过/)
})

test('runAudioOfflineValidationFlow validates required source and sample output', async () => {
  await assert.rejects(
    () => runAudioOfflineValidationFlow({ api: {}, source: null }),
    /请先选择声纹点位/
  )

  await assert.rejects(
    () => runAudioOfflineValidationFlow({
      api: {
        async generateOfflineSamples() {
          return { normal_files: [], abnormal_file: '' }
        },
      },
      source: { id: 'audio-1' },
    }),
    /未生成可用的正常和异常样本/
  )
})
