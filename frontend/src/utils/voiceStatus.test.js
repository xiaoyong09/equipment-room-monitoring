import assert from 'node:assert/strict'
import test from 'node:test'

import { summarizeVoiceStatus } from './voiceStatus.js'

test('summarizeVoiceStatus treats disabled voice as optional auxiliary capability', () => {
  const summary = summarizeVoiceStatus({
    target: 'host_tts',
    camera_delivery_supported: false,
    status: {
      enabled: false,
      engine_available: false,
      queue_size: 0,
      last_error: '',
    },
  })

  assert.equal(summary.type, 'info')
  assert.equal(summary.enabled, false)
  assert.equal(summary.cameraDeliverySupported, false)
  assert.match(summary.text, /默认关闭/)
  assert.equal(summary.targetText, '服务器本机 TTS')
})

test('summarizeVoiceStatus warns when enabled host TTS is unavailable', () => {
  const summary = summarizeVoiceStatus({
    target: 'host_tts',
    camera_delivery_supported: false,
    status: {
      enabled: true,
      engine_available: false,
      queue_size: 2,
      last_error: 'TTS engine unavailable',
    },
  })

  assert.equal(summary.type, 'warning')
  assert.equal(summary.queueSize, 2)
  assert.match(summary.text, /TTS engine unavailable/)
})
