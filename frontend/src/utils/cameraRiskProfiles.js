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

export const roomMonitoringGuides = {
  power_distribution: {
    focus: '柜体指示灯、断路器位置、数字/指针表、烟火辅助和人员进入',
    cameraPlan: '全景机位覆盖门和通道；重点柜体使用固定近景 ROI。',
    audio: '可选监听柜体异常嗡鸣，但不能替代电气保护。',
    roiTypes: ['indicator', 'meter', 'switch']
  },
  generator: {
    focus: '控制面板、油压/水温/电池/燃油显示、泄漏、烟火辅助和人员进入',
    cameraPlan: '控制面板优先使用固定近景，告警时保留全景证据。',
    audio: '可选监听发动机和排风机异常声音。',
    roiTypes: ['indicator', 'meter']
  },
  elevator: {
    focus: '控制柜指示灯、显示屏、机房环境和人员进入',
    cameraPlan: '控制柜近景配合机房全景，不接入电梯控制写入。',
    audio: '声音仅作为辅助，不替代电梯控制器和安全回路。',
    roiTypes: ['indicator', 'meter']
  },
  water_pump: {
    focus: '泵组指示灯、压力/真空表、阀门、地面积水、人员进入和泵声',
    cameraPlan: '首选一台全景加一台泵组/控制柜近景，优先复用现有音频。',
    audio: '建议建立停机、运行、启停和负载变化的正常声音基线。',
    roiTypes: ['indicator', 'meter', 'switch', 'water_leak']
  },
  fire_pump: {
    focus: '消防泵控制柜、压力表、阀门、启泵/故障指示和积水',
    cameraPlan: '控制柜和压力表近景配合全景；消防主机和联动保持独立。',
    audio: '可选监听启泵和运行声音，不能替代消防系统。',
    roiTypes: ['indicator', 'meter', 'switch', 'water_leak']
  },
  air_conditioning: {
    focus: '温度/压力/流量表、风机/水泵状态、冷凝水和积水',
    cameraPlan: '控制柜和表组使用近景，地面保留固定积水 ROI。',
    audio: '按停机、正常负载、启停和变频工况分别建基线。',
    roiTypes: ['indicator', 'meter', 'switch', 'water_leak']
  },
  control_room: {
    focus: '告警屏、监控主机、人员进入和环境状态',
    cameraPlan: '全景覆盖人员和门，告警屏使用近景 ROI。',
    audio: '声音监测为可选辅助能力。',
    roiTypes: ['indicator', 'meter']
  },
  custom: {
    focus: '先完成风险清单，再选择必要识别任务。',
    cameraPlan: '未明确机房类型时不默认启用全量识别。',
    audio: '只有确认音轨和正常工况后才启用声音异常监测。',
    roiTypes: []
  }
}

const detectionTypeValues = detectionOptions.map(item => item.value)
const roomTypeValues = roomTypeOptions.map(item => item.value)
const riskProfileValues = riskProfileOptions.map(item => item.value)
const detectionLabelMap = new Map(detectionOptions.map(item => [item.value, item.label]))
const roomTypeLabelMap = new Map(roomTypeOptions.map(item => [item.value, item.label]))
const riskProfileLabelMap = new Map(riskProfileOptions.map(item => [item.value, item.label]))

function normalizeSelection(value, validValues, fallback = 'custom') {
  const candidate = String(value || '').trim()
  return validValues.includes(candidate) ? candidate : fallback
}

function normalizeOptionalSelection(value, validValues) {
  const candidate = String(value || '').trim()
  return validValues.includes(candidate) ? candidate : ''
}

function normalizeDetectTypes(values) {
  const normalized = []
  for (const value of Array.isArray(values) ? values : []) {
    const candidate = String(value || '').trim()
    if (!detectionTypeValues.includes(candidate) || normalized.includes(candidate)) {
      continue
    }
    normalized.push(candidate)
  }
  return normalized
}

export function defaultRiskProfileForRoomType(roomType) {
  const normalizedRoomType = normalizeSelection(
    roomType,
    roomTypeValues
  )
  return roomTypeDefaultProfiles[normalizedRoomType] || 'custom'
}

export function getRoomMonitoringGuide(roomType) {
  const normalizedRoomType = normalizeSelection(roomType, roomTypeValues)
  return roomMonitoringGuides[normalizedRoomType] || roomMonitoringGuides.custom
}

export function recommendedDetectTypesForRiskProfile(riskProfile) {
  const normalizedRiskProfile = normalizeSelection(
    riskProfile,
    riskProfileValues
  )
  return [...(profileDetectTypes[normalizedRiskProfile] || [])]
}

export function applyRiskProfileDefaults(config = {}) {
  const normalizedRoomType = normalizeSelection(
    config.room_type,
    roomTypeValues
  )
  const explicitRiskProfile = normalizeSelection(
    config.risk_profile,
    riskProfileValues
  )
  const riskProfile = explicitRiskProfile !== 'custom'
    ? explicitRiskProfile
    : defaultRiskProfileForRoomType(normalizedRoomType)

  const explicitDetectTypes = normalizeDetectTypes(config.detect_types)

  const detectTypes = explicitDetectTypes.length > 0
    ? explicitDetectTypes
    : recommendedDetectTypesForRiskProfile(riskProfile)

  return {
    room_type: normalizedRoomType,
    risk_profile: riskProfile,
    detect_types: detectTypes.length > 0
      ? detectTypes
      : []
  }
}

export function buildCameraConfigDraft(config = {}) {
  const normalizedRoomType = normalizeSelection(config.room_type, roomTypeValues)
  const explicitRiskProfileRaw = String(config.risk_profile || '').trim()
  const riskProfile = explicitRiskProfileRaw
    ? normalizeSelection(explicitRiskProfileRaw, riskProfileValues)
    : defaultRiskProfileForRoomType(normalizedRoomType)

  const explicitDetectTypes = normalizeDetectTypes(config.detect_types)
  const recommendedDetectTypes = riskProfile !== 'custom'
    ? recommendedDetectTypesForRiskProfile(riskProfile)
    : []

  return {
    room_type: normalizedRoomType,
    risk_profile: riskProfile,
    detect_types: explicitDetectTypes.length > 0
      ? explicitDetectTypes
      : recommendedDetectTypes
  }
}

export function filterCamerasByGrouping(cameras = [], filters = {}) {
  const roomType = normalizeOptionalSelection(filters.roomType, roomTypeValues)
  const riskProfile = normalizeOptionalSelection(filters.riskProfile, riskProfileValues)
  const detectType = normalizeOptionalSelection(filters.detectType, detectionTypeValues)

  return (Array.isArray(cameras) ? cameras : []).filter(camera => {
    const config = buildCameraConfigDraft(camera?.config || {})
    if (roomType && config.room_type !== roomType) {
      return false
    }
    if (riskProfile && config.risk_profile !== riskProfile) {
      return false
    }
    if (detectType && !config.detect_types.includes(detectType)) {
      return false
    }
    return true
  })
}

function buildGroupedCounts(options, counts, labelMap) {
  return options
    .map(item => ({
      value: item.value,
      label: labelMap.get(item.value) || item.label,
      count: counts.get(item.value) || 0
    }))
    .filter(item => item.count > 0)
}

export function buildCameraGroupingSummary(cameras = []) {
  const roomTypeCounts = new Map()
  const riskProfileCounts = new Map()
  const detectTypeCounts = new Map()

  for (const camera of Array.isArray(cameras) ? cameras : []) {
    const config = buildCameraConfigDraft(camera?.config || {})
    roomTypeCounts.set(config.room_type, (roomTypeCounts.get(config.room_type) || 0) + 1)
    riskProfileCounts.set(config.risk_profile, (riskProfileCounts.get(config.risk_profile) || 0) + 1)
    for (const detectType of config.detect_types) {
      detectTypeCounts.set(detectType, (detectTypeCounts.get(detectType) || 0) + 1)
    }
  }

  return {
    roomTypes: buildGroupedCounts(roomTypeOptions, roomTypeCounts, roomTypeLabelMap),
    riskProfiles: buildGroupedCounts(riskProfileOptions, riskProfileCounts, riskProfileLabelMap),
    detectTypes: buildGroupedCounts(detectionOptions, detectTypeCounts, detectionLabelMap)
  }
}

export function getDetectTypeLabels(detectTypes) {
  const normalizedDetectTypes = normalizeDetectTypes(detectTypes)
  return detectionTypeValues
    .filter(item => normalizedDetectTypes.includes(item))
    .map(item => detectionLabelMap.get(item) || item)
}

export function summarizeDetectTypes(detectTypes) {
  const labels = getDetectTypeLabels(detectTypes)
  return labels.length > 0 ? labels.join(' / ') : '未选择'
}

function normalizeCameraStatusInput(cameraOrStatus) {
  if (typeof cameraOrStatus === 'string') {
    return {
      status: cameraOrStatus,
      commissioning: false
    }
  }
  const camera = cameraOrStatus || {}
  return {
    status: String(camera.status || ''),
    commissioning: camera.offline_risk_code === 'commissioning' && camera.is_offline_risk !== true
  }
}

export function getCameraStatusTag(cameraOrStatus) {
  const { status, commissioning } = normalizeCameraStatusInput(cameraOrStatus)
  if (commissioning) {
    return 'warning'
  }
  const map = { online: 'success', offline: 'info', analyzing: 'warning', error: 'danger' }
  return map[status] || 'info'
}

export function getCameraStatusText(cameraOrStatus) {
  const { status, commissioning } = normalizeCameraStatusInput(cameraOrStatus)
  if (commissioning) {
    return '调试中'
  }
  const map = { online: '在线', offline: '离线', analyzing: '分析中', error: '异常' }
  return map[status] || status
}

export function getRiskProfileLabel(riskProfile) {
  return riskProfileLabelMap.get(riskProfile) || riskProfile || '-'
}

export function getRoomTypeLabel(roomType) {
  return roomTypeLabelMap.get(roomType) || roomType || '-'
}
