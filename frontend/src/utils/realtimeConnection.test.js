import assert from 'node:assert/strict'
import test from 'node:test'

import {
  MONITOR_REALTIME_EVENT,
  buildRealtimeUrl,
  createRealtimeConnectionController
} from './realtimeConnection.js'

test('buildRealtimeUrl picks websocket protocol from page protocol', () => {
  assert.equal(buildRealtimeUrl({ protocol: 'https:', host: 'monitor.local' }), 'wss://monitor.local/ws')
  assert.equal(buildRealtimeUrl({ protocol: 'http:', host: '127.0.0.1:8000' }), 'ws://127.0.0.1:8000/ws')
})

test('createRealtimeConnectionController emits messages and reconnects when enabled', () => {
  const events = []
  const scheduled = []
  const sockets = []

  class FakeWebSocket {
    static CLOSED = 3

    constructor(url) {
      this.url = url
      this.readyState = 1
      sockets.push(this)
    }

    close() {
      this.readyState = FakeWebSocket.CLOSED
      this.onclose?.()
    }
  }

  const controller = createRealtimeConnectionController({
    location: { protocol: 'http:', host: 'localhost:8000' },
    WebSocketImpl: FakeWebSocket,
    dispatch: (event) => events.push(event),
    setTimeoutFn: (callback, delay) => scheduled.push({ callback, delay }),
    onAlarmEvent: (message) => events.push({ type: 'alarm-store', message })
  })

  controller.setEnabled(true)
  sockets[0].onmessage({ data: JSON.stringify({ type: 'alarm_created', alarm: { id: 'a1' } }) })
  sockets[0].onclose()

  assert.equal(sockets[0].url, 'ws://localhost:8000/ws')
  assert.equal(events[0].type, MONITOR_REALTIME_EVENT)
  assert.deepEqual(events[0].detail, { type: 'alarm_created', alarm: { id: 'a1' } })
  assert.equal(events[1].type, 'alarm-store')
  assert.equal(scheduled[0].delay, 3000)
})

test('createRealtimeConnectionController closes without reconnect when disabled', () => {
  const scheduled = []
  const sockets = []

  class FakeWebSocket {
    static CLOSED = 3

    constructor() {
      this.readyState = 1
      sockets.push(this)
    }

    close() {
      this.readyState = FakeWebSocket.CLOSED
      this.onclose?.()
    }
  }

  const controller = createRealtimeConnectionController({
    WebSocketImpl: FakeWebSocket,
    location: { protocol: 'http:', host: 'localhost:8000' },
    dispatch: () => {},
    setTimeoutFn: (callback, delay) => scheduled.push({ callback, delay })
  })

  controller.setEnabled(true)
  controller.setEnabled(false)

  assert.equal(controller.getSocket(), null)
  assert.equal(scheduled.length, 0)
})

test('createRealtimeConnectionController stops reconnecting on auth close code', () => {
  const scheduled = []
  const authEvents = []
  const sockets = []

  class FakeWebSocket {
    static CLOSED = 3

    constructor() {
      this.readyState = 1
      sockets.push(this)
    }
  }

  const controller = createRealtimeConnectionController({
    WebSocketImpl: FakeWebSocket,
    location: { protocol: 'http:', host: 'localhost:8000' },
    dispatch: () => {},
    setTimeoutFn: (callback, delay) => scheduled.push({ callback, delay }),
    onAuthExpired: (event) => authEvents.push(event)
  })

  controller.setEnabled(true)
  sockets[0].onclose({ code: 4401, reason: 'Authentication required.' })

  assert.equal(controller.getSocket(), null)
  assert.equal(scheduled.length, 0)
  assert.deepEqual(authEvents, [{ code: 4401, reason: 'Authentication required.' }])
})
