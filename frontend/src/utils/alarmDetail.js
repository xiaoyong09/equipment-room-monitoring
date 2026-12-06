export function normalizeAlarmDetail(payload = {}) {
  return {
    alarm: payload?.alarm || {},
    workOrder: payload?.work_order || null,
    notifications: Array.isArray(payload?.notifications) ? payload.notifications : []
  }
}

export function filterAlarmEvidence(items = [], filters = {}) {
  const evidenceItems = Array.isArray(items) ? items.filter(item => item && typeof item === 'object') : []
  const typeFilter = String(filters.type || '').trim().toLowerCase()
  const keywordFilter = String(filters.keyword || '').trim().toLowerCase()

  return evidenceItems.filter(item => {
    if (typeFilter && String(item.type || '').trim().toLowerCase() !== typeFilter) {
      return false
    }

    if (!keywordFilter) {
      return true
    }

    const haystack = [
      item.label,
      item.note,
      item.uri,
      item.captured_by,
      JSON.stringify(item.metadata || {})
    ]
      .filter(Boolean)
      .join(' ')
      .toLowerCase()

    return haystack.includes(keywordFilter)
  })
}

export function getAlarmSnapshotEmptyText(detail = {}) {
  const status = detail?.alarm?.data?.snapshot_status || ''
  if (status === 'captured' && detail?.alarm?.image_url) {
    return ''
  }
  if (status === 'not_camera') {
    return '该报警来源不提供现场图片。'
  }
  if (status === 'snapshot_unavailable') {
    return '报警已生成，但当时未能保留现场快照。'
  }
  return '当前报警没有可用的留存快照。'
}

export function getAlarmAudioEmptyText(detail = {}) {
  if (detail?.alarm?.audio_url) {
    return ''
  }
  if (detail?.alarm?.alarm_type !== 'sound_anomaly') {
    return '该报警类型暂不提供录音证据。'
  }
  if (detail?.alarm?.data?.audio_clip_status === 'unavailable') {
    return '该次声音告警未留存到可回放录音，请检查音频流和监测任务状态。'
  }
  return '当前声音告警没有可用的留存录音。'
}

export function getNotificationStatusText(status) {
  const normalized = String(status || '').toLowerCase()
  if (normalized === 'sent') {
    return '已送达'
  }
  if (normalized === 'failed') {
    return '发送失败'
  }
  if (normalized === 'skipped') {
    return '已跳过'
  }
  return '待发送'
}

export function getWorkOrderStatusText(status) {
  const normalized = String(status || '').toLowerCase()
  const map = {
    open: '待处理',
    in_progress: '处理中',
    resolved: '已解决',
    closed: '已关闭'
  }
  return map[normalized] || (status || '-')
}

export function getWorkOrderPriorityText(priority) {
  const normalized = String(priority || '').toLowerCase()
  const map = {
    critical: '严重',
    warning: '警告',
    info: '提示'
  }
  return map[normalized] || (priority || '-')
}
