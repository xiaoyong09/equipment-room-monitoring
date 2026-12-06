import {
  getDisplayLocationName,
  getDisplayRoomName
} from './monitorDisplay.js'

const STATUS_TEXT = {
  analyzing: '分析中',
  online: '在线待命',
  offline: '离线',
  error: '异常'
}

const RISK_LABEL_TEXT = {
  offline: '离线风险',
  error: '异常风险',
  stale_frame: '长时间无新帧',
  no_frame: '未建立有效帧'
}

export function getWatchboardRiskTypeLabel(riskType = 'all') {
  if (!riskType || riskType === 'all') {
    return '全部风险类型'
  }
  return RISK_LABEL_TEXT[riskType] || '风险'
}

export function buildWatchboardRiskFilterSummary({ riskType = 'all', filteredCount = 0, totalCount = 0 } = {}) {
  if (!riskType || riskType === 'all') {
    return ''
  }
  return `当前筛选：${getWatchboardRiskTypeLabel(riskType)} ${filteredCount} / ${totalCount}`
}

export function buildWatchboardRiskHeadline({ riskType = 'all', filteredCount = 0, totalCount = 0, overallCount = 0 } = {}) {
  if (!riskType || riskType === 'all') {
    return {
      label: '失联风险设备',
      value: String(overallCount),
      meta: ''
    }
  }
  return {
    label: '摄像头风险筛选',
    value: `${filteredCount} / ${totalCount}`,
    meta: getWatchboardRiskTypeLabel(riskType)
  }
}

export function buildWatchboardFilterScopeHint(riskType = 'all') {
  if (!riskType || riskType === 'all') {
    return ''
  }
  return `摄像头筛选：${getWatchboardRiskTypeLabel(riskType)}`
}

function getPosterReasonText(status, reason) {
  if (reason === 'snapshot_unavailable') {
    return '分析链路已启动，但当前未取得快照'
  }
  if (status === 'error') {
    return '当前摄像头状态异常，暂无实时快照'
  }
  if (status === 'offline') {
    return '当前摄像头已离线，暂无实时快照'
  }
  return '当前未处于分析中，暂无实时快照'
}

export function shouldRequestWatchboardSnapshot(camera = {}) {
  return camera?.status === 'analyzing'
}

export function getWatchboardCameraDetailRoute(camera = {}) {
  return camera?.id
    ? { name: 'CameraDetail', params: { id: camera.id } }
    : { name: 'Cameras' }
}

export function matchesWatchboardRiskType(camera = {}, riskType = 'all') {
  if (!riskType || riskType === 'all') {
    return true
  }
  const riskCode = camera?.offline_risk_code || (camera?.is_offline_risk ? camera?.status : '')
  return riskCode === riskType
}

export function buildWatchboardPosterState(camera = {}, snapshotState = null) {
  const status = String(camera?.status || '')
  const reason = snapshotState?.reason || (status === 'analyzing' ? 'snapshot_unavailable' : 'camera_not_analyzing')
  const frameReadFailures = Number(camera?.frame_read_failures || 0)
  const tone = camera?.is_offline_risk || ['offline', 'error'].includes(status)
    ? 'danger'
    : status === 'analyzing'
      ? 'warning'
      : 'info'
  const riskCode = camera?.offline_risk_code || (camera?.is_offline_risk ? status : '')
  const riskLabel = riskCode ? (RISK_LABEL_TEXT[riskCode] || '风险') : ''
  const riskSummary = camera?.offline_risk_reason || ''

  const metaItems = [
    { label: '房间', value: getDisplayRoomName(camera?.room), isTime: false },
    { label: '位置', value: getDisplayLocationName(camera?.location), isTime: false },
    { label: '最后帧', value: camera?.last_frame_at || '', isTime: true },
    { label: '最后分析', value: camera?.last_analyze_at || '', isTime: true }
  ]

  if (frameReadFailures > 0) {
    metaItems.push({ label: '读取失败', value: `${frameReadFailures} 次`, isTime: false })
  }

  return {
    tone,
    showRiskBadge: Boolean(camera?.is_offline_risk),
    statusText: STATUS_TEXT[status] || status || '-',
    reasonText: getPosterReasonText(status, reason),
    riskLabel,
    riskSummary,
    metaItems
  }
}

export function getCameraSnapshotEmptyText({ status, snapshotUnavailable } = {}) {
  if (status === 'analyzing' && snapshotUnavailable) {
    return '分析已启动，正在等待首帧或快照恢复'
  }
  if (status === 'error') {
    return '当前摄像头状态异常，暂无实时快照'
  }
  if (status === 'offline') {
    return '当前摄像头已离线，暂无实时快照'
  }
  if (status !== 'analyzing') {
    return '当前未启动分析，暂无实时快照'
  }
  return '暂无实时快照'
}
