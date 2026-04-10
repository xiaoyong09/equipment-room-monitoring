export function normalizeAlarmDetail(payload = {}) {
  return {
    alarm: payload?.alarm || {},
    workOrder: payload?.work_order || null,
    notifications: Array.isArray(payload?.notifications) ? payload.notifications : []
  }
}

export function getAlarmSnapshotEmptyText(detail = {}) {
  const status = detail?.alarm?.data?.snapshot_status || ''
  if (status === 'captured' && detail?.alarm?.image_url) {
    return ''
  }
  if (status === 'not_camera') {
    return 'This alarm source does not provide an on-site image.'
  }
  if (status === 'snapshot_unavailable') {
    return 'Alarm created, but no live snapshot was available at that moment.'
  }
  return 'No retained snapshot is available for this alarm.'
}

export function getNotificationStatusText(status) {
  const normalized = String(status || '').toLowerCase()
  if (normalized === 'sent') {
    return 'Delivered'
  }
  if (normalized === 'failed') {
    return 'Failed'
  }
  if (normalized === 'skipped') {
    return 'Skipped'
  }
  return 'Pending'
}
