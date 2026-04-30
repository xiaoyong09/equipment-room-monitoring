import test from 'node:test'
import assert from 'node:assert/strict'

import {
  applyRiskProfileDefaults,
  defaultRiskProfileForRoomType,
  recommendedDetectTypesForRiskProfile
} from './cameraRiskProfiles.js'

test('defaultRiskProfileForRoomType maps water pump rooms to water intrusion', () => {
  assert.equal(defaultRiskProfileForRoomType('water_pump'), 'water_intrusion')
  assert.equal(defaultRiskProfileForRoomType('power_distribution'), 'fire_smoke_intrusion')
})

test('recommendedDetectTypesForRiskProfile returns fire smoke intrusion set', () => {
  assert.deepEqual(recommendedDetectTypesForRiskProfile('fire_smoke_intrusion'), ['fire', 'smoke', 'intrusion'])
})

test('applyRiskProfileDefaults derives recommended risk profile from room type', () => {
  assert.deepEqual(
    applyRiskProfileDefaults({
      room_type: 'air_conditioning',
      risk_profile: '',
      detect_types: []
    }),
    {
      room_type: 'air_conditioning',
      risk_profile: 'mixed_risk',
      detect_types: ['fire', 'smoke', 'water_leak', 'intrusion']
    }
  )
})

test('applyRiskProfileDefaults preserves explicit custom detect types', () => {
  assert.deepEqual(
    applyRiskProfileDefaults({
      room_type: 'custom',
      risk_profile: 'custom',
      detect_types: ['intrusion']
    }),
    {
      room_type: 'custom',
      risk_profile: 'custom',
      detect_types: ['intrusion']
    }
  )
})
