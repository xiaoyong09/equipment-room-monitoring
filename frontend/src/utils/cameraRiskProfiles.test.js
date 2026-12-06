import test from 'node:test'
import assert from 'node:assert/strict'

import {
  applyRiskProfileDefaults,
  buildCameraConfigDraft,
  buildCameraGroupingSummary,
  defaultRiskProfileForRoomType,
  filterCamerasByGrouping,
  getCameraStatusTag,
  getCameraStatusText,
  getRoomMonitoringGuide,
  summarizeDetectTypes,
  recommendedDetectTypesForRiskProfile
} from './cameraRiskProfiles.js'

test('defaultRiskProfileForRoomType maps water pump rooms to water intrusion', () => {
  assert.equal(defaultRiskProfileForRoomType('water_pump'), 'water_intrusion')
  assert.equal(defaultRiskProfileForRoomType('power_distribution'), 'fire_smoke_intrusion')
})

test('recommendedDetectTypesForRiskProfile returns fire smoke intrusion set', () => {
  assert.deepEqual(recommendedDetectTypesForRiskProfile('fire_smoke_intrusion'), ['fire', 'smoke', 'intrusion'])
})

test('room monitoring guidance covers camera and sound roles without enabling tasks', () => {
  const guide = getRoomMonitoringGuide('water_pump')
  assert.match(guide.focus, /压力/)
  assert.ok(guide.roiTypes.includes('water_leak'))
  assert.match(getRoomMonitoringGuide('power_distribution').cameraPlan, /近景/)
  assert.deepEqual(getRoomMonitoringGuide('invalid-room').roiTypes, [])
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

test('applyRiskProfileDefaults keeps custom cameras empty until detect types are chosen', () => {
  assert.deepEqual(
    applyRiskProfileDefaults({
      room_type: 'custom',
      risk_profile: 'custom',
      detect_types: []
    }),
    {
      room_type: 'custom',
      risk_profile: 'custom',
      detect_types: []
    }
  )
})

test('buildCameraConfigDraft backfills legacy room type cameras for the edit form', () => {
  assert.deepEqual(
    buildCameraConfigDraft({
      room_type: 'water_pump',
      risk_profile: '',
      detect_types: []
    }),
    {
      room_type: 'water_pump',
      risk_profile: 'water_intrusion',
      detect_types: ['water_leak', 'intrusion']
    }
  )
})

test('buildCameraConfigDraft keeps untouched custom cameras empty for commissioning', () => {
  assert.deepEqual(
    buildCameraConfigDraft({
      room_type: 'custom',
      risk_profile: 'custom',
      detect_types: []
    }),
    {
      room_type: 'custom',
      risk_profile: 'custom',
      detect_types: []
    }
  )
})

test('camera status helpers show commissioning instead of hard offline during grace period', () => {
  const camera = {
    status: 'offline',
    offline_risk_code: 'commissioning',
    is_offline_risk: false
  }

  assert.equal(getCameraStatusText(camera), '调试中')
  assert.equal(getCameraStatusTag(camera), 'warning')
})

test('filterCamerasByGrouping narrows cameras by room type, risk profile, and detect task', () => {
  const cameras = [
    {
      id: 'cam-power',
      config: {
        room_type: 'power_distribution',
        risk_profile: 'fire_smoke_intrusion',
        detect_types: ['fire', 'smoke', 'intrusion']
      }
    },
    {
      id: 'cam-pump',
      config: {
        room_type: 'water_pump',
        risk_profile: 'water_intrusion',
        detect_types: ['water_leak', 'intrusion']
      }
    },
    {
      id: 'cam-mixed',
      config: {
        room_type: 'air_conditioning',
        risk_profile: 'mixed_risk',
        detect_types: ['fire', 'smoke', 'water_leak', 'intrusion']
      }
    }
  ]

  assert.deepEqual(
    filterCamerasByGrouping(cameras, { roomType: 'water_pump' }).map(item => item.id),
    ['cam-pump']
  )
  assert.deepEqual(
    filterCamerasByGrouping(cameras, { riskProfile: 'mixed_risk' }).map(item => item.id),
    ['cam-mixed']
  )
  assert.deepEqual(
    filterCamerasByGrouping(cameras, { detectType: 'water_leak' }).map(item => item.id),
    ['cam-pump', 'cam-mixed']
  )
})

test('buildCameraGroupingSummary counts cameras for field grouping filters', () => {
  const summary = buildCameraGroupingSummary([
    {
      id: 'cam-1',
      config: {
        room_type: 'power_distribution',
        risk_profile: 'fire_smoke_intrusion',
        detect_types: ['fire', 'smoke', 'intrusion']
      }
    },
    {
      id: 'cam-2',
      config: {
        room_type: 'power_distribution',
        risk_profile: 'fire_smoke_intrusion',
        detect_types: ['fire', 'intrusion']
      }
    },
    {
      id: 'cam-3',
      config: {
        room_type: 'water_pump',
        risk_profile: 'water_intrusion',
        detect_types: ['water_leak', 'intrusion']
      }
    }
  ])

  assert.deepEqual(summary.roomTypes, [
    { value: 'power_distribution', label: '配电房', count: 2 },
    { value: 'water_pump', label: '水泵房', count: 1 }
  ])
  assert.deepEqual(summary.riskProfiles, [
    { value: 'fire_smoke_intrusion', label: '火烟优先', count: 2 },
    { value: 'water_intrusion', label: '积水优先', count: 1 }
  ])
  assert.deepEqual(summary.detectTypes, [
    { value: 'fire', label: '火灾', count: 2 },
    { value: 'smoke', label: '烟雾', count: 1 },
    { value: 'water_leak', label: '积水', count: 1 },
    { value: 'intrusion', label: '入侵', count: 3 }
  ])
})

test('summarizeDetectTypes formats a stable human readable summary', () => {
  assert.equal(
    summarizeDetectTypes(['intrusion', 'water_leak', 'water_leak']),
    '积水 / 入侵'
  )
})
