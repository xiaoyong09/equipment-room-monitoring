export const AUDIO_OPERATING_CONDITIONS = [
  { value: 'day', label: '白天' },
  { value: 'night', label: '夜间' },
  { value: 'no_load', label: '空载' },
  { value: 'full_load', label: '满载' },
  { value: 'pump_start_stop', label: '水泵启停' },
  { value: 'fan_start_stop', label: '风机启停' },
  { value: 'air_conditioner_start_stop', label: '空调启停' },
  { value: 'normal_inspection', label: '正常巡检噪声' },
  { value: 'pump_idle', label: '水泵停机背景声' },
  { value: 'pump_starting', label: '水泵启动瞬态' },
  { value: 'pump_running', label: '水泵稳定运行' },
  { value: 'pump_stopping', label: '水泵停机瞬态' },
  { value: 'water_filling', label: '水池进水' },
  { value: 'check_valve_closing', label: '止回阀关闭瞬态' },
  { value: 'pump_running_with_filling', label: '水泵运行与进水混合声' }
]

export const AUDIO_OPERATING_CONDITION_VALUES = AUDIO_OPERATING_CONDITIONS.map(item => item.value)
export const FIELD_AUDIO_BASELINE_MIN_SECONDS = 1800
export const LEGACY_FIELD_AUDIO_CONDITIONS = AUDIO_OPERATING_CONDITION_VALUES.slice(0, 8)

export function normalizeAudioCoverageTags(operatingCondition, coverageTags = []) {
  return [...new Set([
    String(operatingCondition || '').trim(),
    ...((Array.isArray(coverageTags) ? coverageTags : []).map(item => String(item || '').trim()))
  ].filter(Boolean))]
}

export function buildAudioBaselineOptions({
  operatingCondition,
  coverageTags,
  confirmedNormal,
  captureMode = 'field',
  durationSeconds,
  requiredOperatingConditions
} = {}) {
  const fieldAcceptance = captureMode !== 'debug'
  const requestedSeconds = Number(durationSeconds) || 0
  return {
    operatingCondition: String(operatingCondition || '').trim(),
    coverageTags: normalizeAudioCoverageTags(operatingCondition, coverageTags),
    confirmedNormal: Boolean(confirmedNormal),
    requiredOperatingConditions,
    enforceFieldCoverage: fieldAcceptance,
    durationSeconds: fieldAcceptance
      ? Math.max(FIELD_AUDIO_BASELINE_MIN_SECONDS, requestedSeconds)
      : Math.max(3, requestedSeconds || 30)
  }
}

export const buildAudioFieldOptions = buildAudioBaselineOptions

export function getAudioOperatingConditionLabel(value) {
  return AUDIO_OPERATING_CONDITIONS.find(item => item.value === value)?.label || value || '未选择'
}
