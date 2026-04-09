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
