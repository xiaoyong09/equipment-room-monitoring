export const MONITOR_REALTIME_EVENT = 'monitor-realtime'

const severityRank = {
  critical: 4,
  error: 3,
  warning: 2,
  info: 1,
  normal: 0
}

export function sortRoiResults(items = []) {
  return [...items].sort((left, right) => {
    const abnormalDelta = Number(Boolean(right?.is_abnormal)) - Number(Boolean(left?.is_abnormal))
    if (abnormalDelta !== 0) {
      return abnormalDelta
    }

    const severityDelta = (severityRank[right?.severity] ?? -1) - (severityRank[left?.severity] ?? -1)
    if (severityDelta !== 0) {
      return severityDelta
    }

    return String(left?.roi_name || left?.roi_id || '').localeCompare(String(right?.roi_name || right?.roi_id || ''))
  })
}

export function formatThresholdRange(item = {}) {
  const min = item.threshold_min ?? item.threshold?.min ?? null
  const max = item.threshold_max ?? item.threshold?.max ?? null

  if (min == null && max == null) {
    return '-'
  }
  if (min == null) {
    return `<= ${max}`
  }
  if (max == null) {
    return `>= ${min}`
  }
  return `${min} - ${max}`
}

export function formatRoiValue(value) {
  if (value == null || value === '') {
    return '-'
  }
  return typeof value === 'number' ? value.toFixed(2) : String(value)
}

export function getSeverityText(severity) {
  const mapping = {
    normal: '正常',
    info: '提示',
    warning: '警告',
    error: '错误',
    critical: '严重'
  }
  return mapping[severity] || severity || '-'
}

export function getSeverityTagType(severity) {
  const mapping = {
    normal: 'success',
    info: 'info',
    warning: 'warning',
    error: 'danger',
    critical: 'danger'
  }
  return mapping[severity] || 'info'
}

export function getSeverityBorderColor(severity) {
  const mapping = {
    normal: '#38bdf8',
    info: '#94a3b8',
    warning: '#facc15',
    error: '#fb923c',
    critical: '#ef4444'
  }
  return mapping[severity] || mapping.normal
}

export function getSeverityFillColor(severity) {
  const mapping = {
    normal: 'rgba(56, 189, 248, 0.12)',
    info: 'rgba(148, 163, 184, 0.12)',
    warning: 'rgba(250, 204, 21, 0.16)',
    error: 'rgba(251, 146, 60, 0.18)',
    critical: 'rgba(239, 68, 68, 0.18)'
  }
  return mapping[severity] || mapping.normal
}

export function getWaterLeakBaselineText(roi = {}) {
  return roi?.baseline_captured_at ? '已采集' : '未采集'
}

export function getWaterLeakBaselineActionText(roi = {}) {
  return roi?.baseline_captured_at ? '重采干燥基线' : '采集干燥基线'
}

export function getRoiRuntimeHint(item = {}) {
  return [item?.baseline_message, item?.diagnostic_message]
    .filter(value => typeof value === 'string' && value.trim())
    .join(' | ')
}

export function getAlarmRoiSummary(alarm = {}) {
  const roi = alarm?.data?.roi || {}
  return {
    name: roi.roi_name || roi.roi_id || '-',
    value: formatRoiValue(roi.current_value),
    threshold: formatThresholdRange(roi),
    severity: roi.severity || ''
  }
}

export function isCameraDetailNotFoundError(error) {
  return error?.response?.status === 404
}

export function createSingleFlightRunner(task) {
  let inFlight = null
  return (...args) => {
    if (inFlight) {
      return inFlight
    }
    try {
      inFlight = Promise.resolve(task(...args))
    } catch (error) {
      inFlight = Promise.reject(error)
    }
    inFlight = inFlight.finally(() => {
      inFlight = null
    })
    return inFlight
  }
}

export function buildCameraDetailPollingPlan({
  status,
  visible,
  snapshotUnavailable,
  statsUnavailable
} = {}) {
  const shouldPoll = shouldFetchCameraRuntime(status) && Boolean(visible)
  return {
    shouldPoll,
    pollSnapshot: shouldPoll && !snapshotUnavailable,
    pollStats: shouldPoll && !statsUnavailable
  }
}

export function shouldFetchCameraRuntime(status) {
  return status === 'analyzing'
}

export function buildSceneConfigPatch(scene = {}) {
  return {
    scene_name: String(scene.scene_name || ''),
    cabinet_name: String(scene.cabinet_name || ''),
    primary_task: String(scene.primary_task || ''),
    room_type: String(scene.room_type || ''),
    risk_profile: String(scene.risk_profile || ''),
    scene_notes: String(scene.scene_notes || '')
  }
}

function parseSwitchStates(source) {
  if (Array.isArray(source)) {
    return source.map(item => ({ ...item }))
  }
  if (typeof source !== 'string' || !source.trim()) {
    return []
  }
  try {
    const parsed = JSON.parse(source)
    return Array.isArray(parsed) ? parsed.map(item => ({ ...item })) : []
  } catch {
    return []
  }
}

function buildRoiIssue(kind, roi, field, messageZh, messageEn) {
  const name = roi?.name || roi?.id || field
  return {
    kind,
    roi_id: roi?.id || '',
    roi_name: name,
    field,
    message_zh: messageZh,
    message_en: messageEn,
    message: `${messageZh} / ${messageEn}`
  }
}

function isNumeric(value) {
  return typeof value === 'number' && Number.isFinite(value)
}

function validateRoiDimensions(kind, roi, issues) {
  if (!isNumeric(Number(roi?.width)) || Number(roi?.width) <= 0 || !isNumeric(Number(roi?.height)) || Number(roi?.height) <= 0) {
    issues.push(buildRoiIssue(
      kind,
      roi,
      'width_height',
      `${roi?.name || roi?.id || kind} 的 ROI 宽高必须大于 0。`,
      `${roi?.name || roi?.id || kind} ROI width/height must be greater than 0.`
    ))
  }
}

function validateHsvArray(kind, roi, field, issues, { allowEmpty = false } = {}) {
  const value = roi?.[field]
  const name = roi?.name || roi?.id || kind
  if (allowEmpty && Array.isArray(value) && value.length === 0) {
    return
  }
  if (!Array.isArray(value) || value.length !== 3 || value.some(item => !isNumeric(Number(item)))) {
    issues.push(buildRoiIssue(
      kind,
      roi,
      field,
      `${name} 的 ${field} 必须是 3 个数字组成的 HSV 数组。`,
      `${name} ${field} must be an HSV array with exactly 3 numeric values.`
    ))
    return
  }
  const [h, s, v] = value.map(Number)
  if (h < 0 || h > 179) {
    issues.push(buildRoiIssue(
      kind,
      roi,
      `${field}.h`,
      `${name} 的 ${field} H 值必须在 0 到 179 之间。`,
      `${name} ${field} HSV H must be between 0 and 179.`
    ))
  }
  if (s < 0 || s > 255 || v < 0 || v > 255) {
    issues.push(buildRoiIssue(
      kind,
      roi,
      `${field}.sv`,
      `${name} 的 ${field} S/V 值必须在 0 到 255 之间。`,
      `${name} ${field} HSV S/V must be between 0 and 255.`
    ))
  }
}

function validateMeterHsvPair(roi, issues) {
  const lower = roi?.needle_hsv_lower
  const upper = roi?.needle_hsv_upper
  if (Array.isArray(lower) && lower.length === 0 && Array.isArray(upper) && upper.length === 0) {
    return
  }
  if ((Array.isArray(lower) && lower.length === 0) || (Array.isArray(upper) && upper.length === 0)) {
    const name = roi?.name || roi?.id || 'meter'
    issues.push(buildRoiIssue(
      'meter',
      roi,
      'needle_hsv_pair',
      `${name} 的指针 HSV lower/upper 必须同时为空或同时填写。`,
      `${name} needle HSV lower/upper must both be empty or both be filled.`
    ))
    return
  }
  validateHsvArray('meter', roi, 'needle_hsv_lower', issues)
  validateHsvArray('meter', roi, 'needle_hsv_upper', issues)
}

function validateSwitchStates(roi, issues) {
  const states = Array.isArray(roi?.states) ? roi.states : []
  const name = roi?.name || roi?.id || 'switch'
  if (states.length < 2) {
    issues.push(buildRoiIssue(
      'switch',
      roi,
      'states',
      `${name} 至少需要 2 个 states。`,
      `${name} must define at least 2 states.`
    ))
    return
  }
  const seenCodes = new Set()
  states.forEach((state, index) => {
    const code = String(state?.code || '').trim()
    if (!code) {
      issues.push(buildRoiIssue(
        'switch',
        roi,
        `states[${index}].code`,
        `${name} 的每个 state 都必须填写 code。`,
        `${name} every state must define code.`
      ))
    } else if (seenCodes.has(code)) {
      issues.push(buildRoiIssue(
        'switch',
        roi,
        `states[${index}].code`,
        `${name} 的 states code 不能重复：${code}。`,
        `${name} switch states code must be unique: ${code}.`
      ))
    }
    seenCodes.add(code)

    const angle = Number(state?.angle)
    if (!Number.isFinite(angle) || angle < -360 || angle > 360) {
      issues.push(buildRoiIssue(
        'switch',
        roi,
        `states[${index}].angle`,
        `${name} 的 state angle 必须在 -360 到 360 之间。`,
        `${name} switch state angle must be between -360 and 360.`
      ))
    }
  })
}

export function validateCameraDetailRoiPayloads({
  indicators = [],
  meters = [],
  switches = [],
  waterLeakRois = [],
  water_leak_rois = []
} = {}) {
  const issues = []
  indicators.forEach(roi => {
    validateRoiDimensions('indicator', roi, issues)
    validateHsvArray('indicator', roi, 'hsv_lower', issues)
    validateHsvArray('indicator', roi, 'hsv_upper', issues)
  })
  meters.forEach(roi => {
    validateRoiDimensions('meter', roi, issues)
    validateMeterHsvPair(roi, issues)
  })
  switches.forEach(roi => {
    validateRoiDimensions('switch', roi, issues)
    validateSwitchStates(roi, issues)
  })
  ;[...waterLeakRois, ...water_leak_rois].forEach(roi => {
    validateRoiDimensions('water_leak', roi, issues)
  })

  return {
    ok: issues.length === 0,
    issues,
    message: issues.map(issue => issue.message).join('\n')
  }
}

export function buildCameraDetailRoiPayload(items = [], kind = 'indicator') {
  return items.map((roi, index) => {
    const base = {
      id: roi.id || `${kind}-${index + 1}`,
      name: roi.name || `ROI ${index + 1}`,
      x: Math.round(Number(roi.x || 0)),
      y: Math.round(Number(roi.y || 0)),
      width: Math.round(Number(roi.width || 0)),
      height: Math.round(Number(roi.height || 0)),
      enabled: roi.enabled !== false
    }

    if (kind === 'meter') {
      return {
        ...base,
        meter_type: roi.meter_type || 'analog',
        scale_min: Number(roi.scale_min ?? 0),
        scale_max: Number(roi.scale_max ?? 100),
        threshold_min: roi.threshold_min ?? null,
        threshold_max: roi.threshold_max ?? null,
        unit: roi.unit || '',
        center_x: roi.center_x ?? null,
        center_y: roi.center_y ?? null,
        angle_min: roi.angle_min ?? null,
        angle_max: roi.angle_max ?? null,
        normal_min: roi.normal_min ?? null,
        normal_max: roi.normal_max ?? null,
        warning_min: roi.warning_min ?? null,
        warning_max: roi.warning_max ?? null,
        needle_hsv_lower: Array.isArray(roi.needle_hsv_lower) ? [...roi.needle_hsv_lower] : [],
        needle_hsv_upper: Array.isArray(roi.needle_hsv_upper) ? [...roi.needle_hsv_upper] : [],
        display_precision: Number(roi.display_precision ?? 0)
      }
    }

    if (kind === 'switch') {
      return {
        ...base,
        switch_type: roi.switch_type || 'selector',
        detect_mode: roi.detect_mode || 'angle',
        center_x: roi.center_x ?? null,
        center_y: roi.center_y ?? null,
        angle_min: roi.angle_min ?? null,
        angle_max: roi.angle_max ?? null,
        states: parseSwitchStates(roi.states_text ?? roi.states),
        normal_state: roi.normal_state || '',
        alarm_severity: roi.alarm_severity || 'warning',
        label_hint: roi.label_hint || ''
      }
    }

    if (kind === 'water_leak') {
      return {
        ...base,
        diff_threshold: Number(roi.diff_threshold ?? 20),
        change_ratio_threshold: Number(roi.change_ratio_threshold ?? 0.12),
        alarm_severity: roi.alarm_severity || 'warning',
        baseline_image_path: roi.baseline_image_path || '',
        baseline_captured_at: roi.baseline_captured_at || ''
      }
    }

    return {
      ...base,
      hsv_lower: Array.isArray(roi.hsv_lower) ? [...roi.hsv_lower] : [0, 0, 0],
      hsv_upper: Array.isArray(roi.hsv_upper) ? [...roi.hsv_upper] : [179, 255, 255],
      brightness_min: Number(roi.brightness_min ?? 0),
      blink_enabled: Boolean(roi.blink_enabled),
      blink_min_hz: Number(roi.blink_min_hz ?? 0),
      blink_max_hz: Number(roi.blink_max_hz ?? 0),
      threshold_min: roi.threshold_min ?? null,
      threshold_max: roi.threshold_max ?? null,
      on_meaning: roi.on_meaning || '',
      off_meaning: roi.off_meaning || '',
      blink_meaning: roi.blink_meaning || '',
      normal_state: roi.normal_state || '',
      alarm_severity: roi.alarm_severity || 'warning'
    }
  })
}
