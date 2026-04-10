export const DEFAULT_WATCHBOARD_VIEW = {
  watchboard_page_size: 4,
  watchboard_rotation_seconds: 8,
  watchboard_priority_mode: 'risk_first',
  watchboard_group_mode: 'all',
  watchboard_filter_mode: 'all',
  watchboard_risk_type_filter: 'all',
  watchboard_saved_room: ''
}

export const WATCHBOARD_QUERY_KEYS = [
  'priority',
  'group',
  'filter',
  'risk',
  'size',
  'rotation',
  'room'
]

const VALID_PRIORITY = new Set(['risk_first', 'analyzing_first', 'all'])
const VALID_GROUP = new Set(['all', 'room', 'status'])
const VALID_FILTER = new Set(['all', 'risk_only', 'analyzing_only'])
const VALID_RISK = new Set(['all', 'offline', 'error', 'stale_frame', 'no_frame'])
const VALID_SIZE = new Set([2, 4, 6])
const VALID_ROTATION = new Set([3, 8, 15])

function firstValue(value) {
  return Array.isArray(value) ? value[0] : value
}

function parseNumber(value) {
  const parsed = Number(firstValue(value))
  return Number.isFinite(parsed) ? parsed : null
}

export function applyWatchboardRouteQuery(baseConfig = DEFAULT_WATCHBOARD_VIEW, query = {}) {
  const next = {
    ...DEFAULT_WATCHBOARD_VIEW,
    ...baseConfig
  }

  const priority = firstValue(query.priority)
  if (VALID_PRIORITY.has(priority)) {
    next.watchboard_priority_mode = priority
  }

  const group = firstValue(query.group)
  if (VALID_GROUP.has(group)) {
    next.watchboard_group_mode = group
  }

  const filter = firstValue(query.filter)
  if (VALID_FILTER.has(filter)) {
    next.watchboard_filter_mode = filter
  }

  const risk = firstValue(query.risk)
  if (VALID_RISK.has(risk)) {
    next.watchboard_risk_type_filter = risk
  }

  const size = parseNumber(query.size)
  if (VALID_SIZE.has(size)) {
    next.watchboard_page_size = size
  }

  const rotation = parseNumber(query.rotation)
  if (VALID_ROTATION.has(rotation)) {
    next.watchboard_rotation_seconds = rotation
  }

  const room = firstValue(query.room)
  if (typeof room === 'string') {
    next.watchboard_saved_room = room.trim()
  }

  return next
}

export function buildWatchboardRouteQuery(config = DEFAULT_WATCHBOARD_VIEW) {
  const normalized = {
    ...DEFAULT_WATCHBOARD_VIEW,
    ...config
  }
  const query = {
    priority: normalized.watchboard_priority_mode,
    group: normalized.watchboard_group_mode,
    filter: normalized.watchboard_filter_mode,
    risk: normalized.watchboard_risk_type_filter,
    size: String(normalized.watchboard_page_size),
    rotation: String(normalized.watchboard_rotation_seconds)
  }

  if (normalized.watchboard_saved_room) {
    query.room = normalized.watchboard_saved_room
  }

  return query
}

export function stripWatchboardRouteQuery(query = {}) {
  return Object.fromEntries(
    Object.entries(query).filter(([key]) => !WATCHBOARD_QUERY_KEYS.includes(key))
  )
}
