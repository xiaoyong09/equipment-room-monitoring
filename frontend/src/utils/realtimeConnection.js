export const MONITOR_REALTIME_EVENT = 'monitor-realtime'
const AUTH_EXPIRED_CLOSE_CODES = new Set([4401])

export function buildRealtimeUrl(locationLike = window.location) {
  const protocol = locationLike.protocol === 'https:' ? 'wss:' : 'ws:'
  return `${protocol}//${locationLike.host}/ws`
}

function createRealtimeEvent(message) {
  if (typeof CustomEvent !== 'undefined') {
    return new CustomEvent(MONITOR_REALTIME_EVENT, { detail: message })
  }
  return { type: MONITOR_REALTIME_EVENT, detail: message }
}

export function createRealtimeConnectionController({
  location = window.location,
  WebSocketImpl = window.WebSocket,
  dispatch = (event) => window.dispatchEvent(event),
  setTimeoutFn = window.setTimeout,
  reconnectDelayMs = 3000,
  onAlarmEvent = () => {},
  onAuthExpired = () => {}
} = {}) {
  let socket = null
  let enabled = false

  function connect() {
    if (!enabled) {
      return
    }
    if (socket && socket.readyState !== WebSocketImpl.CLOSED) {
      return
    }

    socket = new WebSocketImpl(buildRealtimeUrl(location))

    socket.onmessage = (event) => {
      const message = JSON.parse(event.data)
      dispatch(createRealtimeEvent(message))
      onAlarmEvent(message)
    }

    socket.onclose = (event = {}) => {
      socket = null
      if (AUTH_EXPIRED_CLOSE_CODES.has(event.code)) {
        enabled = false
        onAuthExpired({ code: event.code, reason: event.reason || '' })
        return
      }
      if (enabled) {
        setTimeoutFn(connect, reconnectDelayMs)
      }
    }
  }

  function setEnabled(nextEnabled) {
    enabled = Boolean(nextEnabled)
    if (!enabled) {
      const current = socket
      socket = null
      current?.close()
      return
    }
    connect()
  }

  function close() {
    setEnabled(false)
  }

  return {
    setEnabled,
    close,
    getSocket: () => socket
  }
}
