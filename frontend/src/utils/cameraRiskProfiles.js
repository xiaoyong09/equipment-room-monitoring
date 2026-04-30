export const detectionOptions = [
  { label: '火灾', value: 'fire' },
  { label: '烟雾', value: 'smoke' },
  { label: '积水', value: 'water_leak' },
  { label: '入侵', value: 'intrusion' }
]

export const roomTypeOptions = [
  { label: '自定义', value: 'custom' },
  { label: '配电房', value: 'power_distribution' },
  { label: '发电机房', value: 'generator' },
  { label: '电梯机房', value: 'elevator' },
  { label: '水泵房', value: 'water_pump' },
  { label: '消防泵房', value: 'fire_pump' },
  { label: '空调机房', value: 'air_conditioning' },
  { label: '控制室/值班室', value: 'control_room' }
]

export const riskProfileOptions = [
  { label: '自定义', value: 'custom' },
  { label: '火烟优先', value: 'fire_smoke_intrusion' },
  { label: '积水优先', value: 'water_intrusion' },
  { label: '混合风险', value: 'mixed_risk' }
]

const profileDetectTypes = {
  fire_smoke_intrusion: ['fire', 'smoke', 'intrusion'],
  water_intrusion: ['water_leak', 'intrusion'],
  mixed_risk: ['fire', 'smoke', 'water_leak', 'intrusion']
}

const roomTypeDefaultProfiles = {
  power_distribution: 'fire_smoke_intrusion',
  generator: 'fire_smoke_intrusion',
  elevator: 'fire_smoke_intrusion',
  water_pump: 'water_intrusion',
  fire_pump: 'water_intrusion',
  air_conditioning: 'mixed_risk',
  control_room: 'fire_smoke_intrusion'
}

function normalizeSelection(value, validValues, fallback = 'custom') {
  const candidate = String(value || '').trim()
  return validValues.includes(candidate) ? candidate : fallback
}

export function defaultRiskProfileForRoomType(roomType) {
  const normalizedRoomType = normalizeSelection(
    roomType,
    roomTypeOptions.map(item => item.value)
  )
  return roomTypeDefaultProfiles[normalizedRoomType] || 'custom'
}

export function recommendedDetectTypesForRiskProfile(riskProfile) {
  const normalizedRiskProfile = normalizeSelection(
    riskProfile,
    riskProfileOptions.map(item => item.value)
  )
  return [...(profileDetectTypes[normalizedRiskProfile] || [])]
}

export function applyRiskProfileDefaults(config = {}) {
  const normalizedRoomType = normalizeSelection(
    config.room_type,
    roomTypeOptions.map(item => item.value)
  )
  const explicitRiskProfile = normalizeSelection(
    config.risk_profile,
    riskProfileOptions.map(item => item.value)
  )
  const riskProfile = explicitRiskProfile !== 'custom'
    ? explicitRiskProfile
    : defaultRiskProfileForRoomType(normalizedRoomType)

  const explicitDetectTypes = Array.isArray(config.detect_types)
    ? [...config.detect_types]
    : []

  const detectTypes = explicitDetectTypes.length > 0
    ? explicitDetectTypes
    : recommendedDetectTypesForRiskProfile(riskProfile)

  return {
    room_type: normalizedRoomType,
    risk_profile: riskProfile,
    detect_types: detectTypes.length > 0
      ? detectTypes
      : detectionOptions.map(item => item.value)
  }
}

export function getRiskProfileLabel(riskProfile) {
  return riskProfileOptions.find(item => item.value === riskProfile)?.label || riskProfile || '-'
}

export function getRoomTypeLabel(roomType) {
  return roomTypeOptions.find(item => item.value === roomType)?.label || roomType || '-'
}
