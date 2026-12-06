import assert from 'node:assert/strict'
import test from 'node:test'

import {
  AUDIO_OPERATING_CONDITION_VALUES,
  FIELD_AUDIO_BASELINE_MIN_SECONDS,
  buildAudioBaselineOptions,
  normalizeAudioCoverageTags
} from './audioOperatingConditions.js'

test('audio operating conditions retain legacy modes and separate pump normal states', () => {
  assert.deepEqual(AUDIO_OPERATING_CONDITION_VALUES.slice(0, 8), [
    'day', 'night', 'no_load', 'full_load',
    'pump_start_stop', 'fan_start_stop',
    'air_conditioner_start_stop', 'normal_inspection'
  ])
  for (const condition of ['pump_idle', 'pump_starting', 'pump_running', 'pump_stopping',
    'water_filling', 'check_valve_closing', 'pump_running_with_filling']) {
    assert.ok(AUDIO_OPERATING_CONDITION_VALUES.includes(condition))
  }
})

test('field audio baseline requests enforce 30 minutes and retain the selected condition tag', () => {
  const options = buildAudioBaselineOptions({
    operatingCondition: 'day',
    coverageTags: ['no_load', 'day'],
    confirmedNormal: true,
    captureMode: 'field',
    durationSeconds: 120
  })

  assert.equal(options.durationSeconds, FIELD_AUDIO_BASELINE_MIN_SECONDS)
  assert.equal(options.enforceFieldCoverage, true)
  assert.deepEqual(options.coverageTags, ['day', 'no_load'])
})

test('debug audio baseline requests allow short captures without field coverage enforcement', () => {
  const options = buildAudioBaselineOptions({
    operatingCondition: 'fan_start_stop',
    confirmedNormal: true,
    captureMode: 'debug',
    durationSeconds: 12
  })

  assert.equal(options.durationSeconds, 12)
  assert.equal(options.enforceFieldCoverage, false)
  assert.deepEqual(normalizeAudioCoverageTags('fan_start_stop'), ['fan_start_stop'])
})
