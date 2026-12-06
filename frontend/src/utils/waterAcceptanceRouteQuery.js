export const WATER_ACCEPTANCE_QUERY_KEYS = [
  'room',
  'waterView',
  'waterAction',
  'waterReportId'
]

export const WATER_ACCEPTANCE_REMEDIATION_QUERY_KEYS = [
  'waterRoom',
  'waterRoi',
  'waterRoiType',
  'waterIssue',
  'waterFocus'
]

export const VALID_WATER_ACCEPTANCE_VIEWS = new Set([
  'summary',
  'history'
])

export const VALID_WATER_ACCEPTANCE_ACTIONS = new Set([
  'refresh_report'
])

const VALID_WATER_ACCEPTANCE_ROI_TYPES = new Set([
  'water_leak',
  'indicator',
  'meter',
  'switch'
])

const VALID_WATER_ACCEPTANCE_FOCUS = new Set([
  'roi'
])

const WATER_ACCEPTANCE_ISSUE_LABELS = {
  baseline_file_missing: '基线文件缺失',
  baseline_missing: '待采集基线',
  no_roi: '未配置积水 ROI',
}

function firstValue(value) {
  return Array.isArray(value) ? value[0] : value
}

export function normalizeWaterAcceptanceRoom(value) {
  const room = firstValue(value)
  return typeof room === 'string' ? room.trim() : ''
}

export function normalizeWaterAcceptanceView(value) {
  const view = firstValue(value)
  return VALID_WATER_ACCEPTANCE_VIEWS.has(view) ? view : ''
}

export function normalizeWaterAcceptanceAction(value) {
  const action = firstValue(value)
  return VALID_WATER_ACCEPTANCE_ACTIONS.has(action) ? action : ''
}

export function normalizeWaterAcceptanceReportId(value) {
  const reportId = firstValue(value)
  return typeof reportId === 'string' ? reportId.trim() : ''
}

export function parseWaterAcceptanceRouteQuery(query = {}) {
  return {
    room: normalizeWaterAcceptanceRoom(query.room),
    waterView: normalizeWaterAcceptanceView(query.waterView),
    waterAction: normalizeWaterAcceptanceAction(query.waterAction),
    waterReportId: normalizeWaterAcceptanceReportId(query.waterReportId)
  }
}

export function stripWaterAcceptanceRouteQuery(query = {}) {
  return Object.fromEntries(
    Object.entries(query).filter(([key]) => !WATER_ACCEPTANCE_QUERY_KEYS.includes(key))
  )
}

function normalizeWaterAcceptanceRoiType(value) {
  const roiType = firstValue(value)
  return VALID_WATER_ACCEPTANCE_ROI_TYPES.has(roiType) ? roiType : ''
}

function normalizeWaterAcceptanceFocus(value) {
  const focus = firstValue(value)
  return VALID_WATER_ACCEPTANCE_FOCUS.has(focus) ? focus : ''
}

function normalizeWaterAcceptanceIssue(value) {
  const issueCode = firstValue(value)
  return typeof issueCode === 'string' ? issueCode.trim() : ''
}

function getWaterAcceptanceIssueLabel(issueCode, issueLabel = '') {
  const normalizedCode = normalizeWaterAcceptanceIssue(issueCode)
  const normalizedLabel = normalizeWaterAcceptanceIssue(issueLabel)
  return WATER_ACCEPTANCE_ISSUE_LABELS[normalizedCode] || normalizedLabel
}

export function buildWaterAcceptanceRouteQuery({
  room = '',
  waterView = '',
  waterAction = '',
  waterReportId = '',
  extraQuery = {}
} = {}) {
  const query = {
    ...stripWaterAcceptanceRouteQuery(extraQuery)
  }
  const normalizedRoom = normalizeWaterAcceptanceRoom(room)
  const normalizedView = normalizeWaterAcceptanceView(waterView)
  const normalizedAction = normalizeWaterAcceptanceAction(waterAction)
  const normalizedReportId = normalizeWaterAcceptanceReportId(waterReportId)

  if (normalizedRoom) {
    query.room = normalizedRoom
  }

  if (normalizedView) {
    query.waterView = normalizedView
  }

  if (normalizedAction) {
    query.waterAction = normalizedAction
  }

  if (normalizedReportId) {
    query.waterReportId = normalizedReportId
  }

  return query
}

export function buildWaterAcceptanceRoomRoute({
  room = '',
  waterView = '',
  waterAction = '',
  waterReportId = '',
  extraQuery = {}
} = {}) {
  return {
    path: '/cameras',
    query: buildWaterAcceptanceRouteQuery({
      room,
      waterView,
      waterAction,
      waterReportId,
      extraQuery: stripWaterAcceptanceRemediationQuery(extraQuery)
    })
  }
}

export function buildWaterAcceptanceReportRefreshRoute({
  room = '',
  reportId = '',
  extraQuery = {}
} = {}) {
  return buildWaterAcceptanceRoomRoute({
    room,
    waterAction: 'refresh_report',
    waterReportId: reportId,
    extraQuery
  })
}

export function buildWaterAcceptanceReportRefreshRouteForRoom(room = {}, extraQuery = {}) {
  const roomName = normalizeWaterAcceptanceRoom(room?.room_name)
  const reportId = normalizeWaterAcceptanceReportId(room?.latest_report_id)

  return buildWaterAcceptanceReportRefreshRoute({
    room: roomName,
    reportId,
    extraQuery
  })
}

export function getWaterAcceptanceRouteAction(query = {}) {
  const action = normalizeWaterAcceptanceAction(query.waterAction)
  const reportId = normalizeWaterAcceptanceReportId(query.waterReportId)

  if (action === 'refresh_report' && reportId) {
    return {
      type: action,
      reportId
    }
  }

  return {
    type: '',
    reportId: ''
  }
}

export function parseWaterAcceptanceRemediationQuery(query = {}) {
  const room = normalizeWaterAcceptanceRoom(query.waterRoom)
  const roiId = normalizeWaterAcceptanceRoom(query.waterRoi)
  const roiType = normalizeWaterAcceptanceRoiType(query.waterRoiType)
  const issueCode = normalizeWaterAcceptanceIssue(query.waterIssue)
  const focus = normalizeWaterAcceptanceFocus(query.waterFocus)

  return {
    room,
    roiId,
    roiType,
    issueCode,
    focus,
    hasTarget: Boolean(room || roiId || roiType || issueCode || focus)
  }
}

export function stripWaterAcceptanceRemediationQuery(query = {}) {
  return Object.fromEntries(
    Object.entries(query).filter(([key]) => !WATER_ACCEPTANCE_REMEDIATION_QUERY_KEYS.includes(key))
  )
}

export function buildWaterAcceptanceRemediationRoute(target = {}, extraQuery = {}) {
  const cameraId = typeof target?.camera_id === 'string' ? target.camera_id.trim() : ''
  if (!cameraId) {
    return { name: 'Cameras' }
  }

  const query = {
    ...stripWaterAcceptanceRemediationQuery(extraQuery)
  }
  const room = normalizeWaterAcceptanceRoom(target?.room_name)
  const roiId = normalizeWaterAcceptanceRoom(target?.roi_id)
  const roiType = normalizeWaterAcceptanceRoiType(target?.roi_type) || 'water_leak'
  const issueCode = normalizeWaterAcceptanceIssue(target?.issue_code)

  if (room) {
    query.waterRoom = room
  }
  if (roiId) {
    query.waterRoi = roiId
  }
  if (roiType) {
    query.waterRoiType = roiType
  }
  if (issueCode) {
    query.waterIssue = issueCode
  }
  query.waterFocus = 'roi'

  return {
    name: 'CameraDetail',
    params: { id: cameraId },
    query
  }
}

function normalizeWaterAcceptanceRemediationTarget(target = {}) {
  const cameraId = normalizeWaterAcceptanceRoom(target.camera_id)
  if (!cameraId) {
    return null
  }

  return {
    camera_id: cameraId,
    camera_name: normalizeWaterAcceptanceRoom(target.camera_name),
    roi_id: normalizeWaterAcceptanceRoom(target.roi_id),
    roi_name: normalizeWaterAcceptanceRoom(target.roi_name),
    roi_type: normalizeWaterAcceptanceRoiType(target.roi_type) || 'water_leak',
    issue_code: normalizeWaterAcceptanceIssue(target.issue_code),
    issue_label: getWaterAcceptanceIssueLabel(target.issue_code, target.issue_label),
    room_name: normalizeWaterAcceptanceRoom(target.room_name)
  }
}

export function buildWaterAcceptanceRemediationQueueState({
  targets = [],
  currentCameraId = '',
  currentQuery = {}
} = {}) {
  const normalizedTargets = (Array.isArray(targets) ? targets : [])
    .map(item => normalizeWaterAcceptanceRemediationTarget(item))
    .filter(Boolean)
  const normalizedCameraId = normalizeWaterAcceptanceRoom(currentCameraId)
  const normalizedRoiId = normalizeWaterAcceptanceRoom(currentQuery?.roiId)
  const normalizedIssueCode = normalizeWaterAcceptanceIssue(currentQuery?.issueCode)
  const room = normalizeWaterAcceptanceRoom(currentQuery?.room || normalizedTargets[0]?.room_name)

  const currentIndex = normalizedTargets.findIndex(target => {
    if (normalizedCameraId && target.camera_id !== normalizedCameraId) {
      return false
    }
    if (normalizedRoiId && target.roi_id !== normalizedRoiId) {
      return false
    }
    if (normalizedIssueCode && target.issue_code !== normalizedIssueCode) {
      return false
    }
    return true
  })

  return {
    room,
    hasQueue: normalizedTargets.length > 0,
    total: normalizedTargets.length,
    currentIndex,
    currentTarget: currentIndex >= 0 ? normalizedTargets[currentIndex] : null,
    previousTarget: currentIndex > 0 ? normalizedTargets[currentIndex - 1] : null,
    nextTarget: currentIndex >= 0 && currentIndex < normalizedTargets.length - 1 ? normalizedTargets[currentIndex + 1] : null
  }
}

export function buildWaterAcceptanceRemediationCompletionState({
  targets = [],
  currentCameraId = '',
  currentQuery = {}
} = {}) {
  const queueState = buildWaterAcceptanceRemediationQueueState({
    targets,
    currentCameraId,
    currentQuery
  })
  const currentTarget = normalizeWaterAcceptanceRemediationTarget({
    camera_id: currentCameraId,
    roi_id: currentQuery?.roiId,
    roi_type: currentQuery?.roiType,
    issue_code: currentQuery?.issueCode,
    room_name: currentQuery?.room
  })

  return {
    room: queueState.room,
    hasTarget: Boolean(currentTarget),
    resolved: Boolean(currentTarget) && queueState.currentIndex === -1,
    remainingCount: queueState.total,
    roomCleared: Boolean(currentTarget) && queueState.currentIndex === -1 && queueState.total === 0,
    nextTarget: queueState.hasQueue ? normalizeWaterAcceptanceRemediationTarget(targets[0]) : null,
    currentTarget
  }
}
