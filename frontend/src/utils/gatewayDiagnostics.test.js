import test from 'node:test'
import assert from 'node:assert/strict'

import {
  buildGatewayIngestSample,
  buildGatewayCollectionDiagnostic,
  formatGatewayIngestSampleCurl,
  getGatewayHeartbeatSuccessMessage,
  getGatewayPollSuccessMessage
} from './gatewayDiagnostics.js'

test('buildGatewayCollectionDiagnostic distinguishes heartbeat from missing poll data on active gateways', () => {
  const diagnostic = buildGatewayCollectionDiagnostic(
    {
      last_seen: '2026-05-07T10:00:00',
      last_poll_at: '',
      last_poll_status: '',
      last_poll_message: ''
    },
    {
      polling_supported: true
    }
  )

  assert.equal(diagnostic.status, 'poll_pending')
  assert.equal(diagnostic.dataReady, false)
  assert.equal(diagnostic.severity, 'warning')
  assert.match(diagnostic.summary, /online|sensor data/i)
  assert.match(diagnostic.detail, /poll test|live sensor/i)
})

test('buildGatewayCollectionDiagnostic surfaces latest poll failures on active gateways', () => {
  const diagnostic = buildGatewayCollectionDiagnostic(
    {
      last_seen: '2026-05-07T10:05:00',
      last_poll_at: '2026-05-07T10:04:00',
      last_poll_status: 'error',
      last_poll_message: 'timeout',
      consecutive_poll_failures: 3
    },
    {
      polling_supported: true
    }
  )

  assert.equal(diagnostic.status, 'poll_failed')
  assert.equal(diagnostic.dataReady, false)
  assert.equal(diagnostic.severity, 'danger')
  assert.match(diagnostic.summary, /poll failed/i)
  assert.match(diagnostic.detail, /timeout/i)
  assert.match(diagnostic.detail, /consecutive failures:\s*3/i)
})

test('buildGatewayCollectionDiagnostic explains passive gateways as heartbeat-only', () => {
  const diagnostic = buildGatewayCollectionDiagnostic(
    {
      last_seen: '2026-05-07T10:05:00',
      last_poll_at: '',
      last_poll_status: '',
      last_poll_message: ''
    },
    {
      polling_supported: false
    }
  )

  assert.equal(diagnostic.status, 'heartbeat_only')
  assert.equal(diagnostic.dataReady, false)
  assert.equal(diagnostic.severity, 'warning')
  assert.match(diagnostic.summary, /online|sensor data/i)
  assert.match(diagnostic.detail, /heartbeat alone|register map|polling protocol/i)
})

test('buildGatewayCollectionDiagnostic explains heartbeat-only gateways need protocol mapping before sensor data appears', () => {
  const diagnostic = buildGatewayCollectionDiagnostic(
    {
      last_seen: '2026-06-12T10:05:00',
      protocol_type: 'http-json',
      last_poll_at: '',
      last_poll_status: '',
      last_poll_message: ''
    },
    {
      key: 'http-json',
      polling_supported: false
    }
  )

  assert.equal(diagnostic.status, 'heartbeat_only')
  assert.equal(diagnostic.dataReady, false)
  assert.match(diagnostic.summary, /online|sensor data/i)
  assert.match(diagnostic.detail, /active reporting|polling protocol|register map/i)
})

test('buildGatewayCollectionDiagnostic marks successful polling as sensor-data ready', () => {
  const diagnostic = buildGatewayCollectionDiagnostic(
    {
      last_seen: '2026-05-07T10:05:00',
      last_poll_at: '2026-05-07T10:04:00',
      last_poll_status: 'success',
      last_poll_message: 'Processed 2 sensor reports.'
    },
    {
      polling_supported: true
    }
  )

  assert.equal(diagnostic.status, 'ready')
  assert.equal(diagnostic.dataReady, true)
  assert.equal(diagnostic.severity, 'success')
})

test('buildGatewayCollectionDiagnostic treats zero processed sensor reports as data-not-ready warning', () => {
  const diagnostic = buildGatewayCollectionDiagnostic(
    {
      last_seen: '2026-05-07T10:05:00',
      last_poll_at: '2026-05-07T10:04:00',
      last_poll_status: 'warning',
      last_poll_message: 'Processed 0 sensor reports.',
      consecutive_poll_failures: 0
    },
    {
      polling_supported: true
    }
  )

  assert.equal(diagnostic.status, 'data_missing')
  assert.equal(diagnostic.dataReady, false)
  assert.equal(diagnostic.severity, 'warning')
  assert.match(diagnostic.summary, /zero sensor reports/i)
  assert.match(diagnostic.detail, /register_map|active reporting|sensor addressing/i)
})

test('gateway success messages explain the difference between heartbeat and polling', () => {
  assert.equal(
    getGatewayHeartbeatSuccessMessage(),
    'Gateway heartbeat was refreshed. This action does not fetch live sensor values; run a poll test or verify device-side reporting next.'
  )
  assert.equal(
    getGatewayPollSuccessMessage(),
    'Gateway poll completed and sensor values were refreshed.'
  )
})

test('buildGatewayIngestSample creates a copyable HTTP JSON sensor report', () => {
  const sample = buildGatewayIngestSample(
    {
      id: 'gw-http-1',
      name: 'HTTP Gateway',
      room: 'A01',
      protocol_type: 'http-json'
    },
    {
      key: 'http-json',
      polling_supported: false
    }
  )

  assert.equal(sample.method, 'POST')
  assert.equal(sample.endpoint, '/api/gateways/gw-http-1/ingest')
  assert.equal(sample.payload.sensors[0].device_serial, 'gw-http-1-TEMP-01')
  assert.equal(sample.payload.sensors[0].room, 'A01')
  assert.equal(sample.payload.sensors[0].value, 26.5)
  assert.equal(sample.payload.sensors[0].name, 'Gateway Sample Temperature')
  assert.match(sample.guidance, /passive http json gateway pushing sensor data/i)
})

test('buildGatewayIngestSample creates a Modbus register-map simulation payload', () => {
  const sample = buildGatewayIngestSample(
    {
      id: 'gw-modbus-1',
      name: 'Modbus Gateway',
      protocol_type: 'modbus-tcp',
      protocol_config: {
        register_map: [
          {
            register: '40001',
            device_serial: 'MODBUS-TEMP-01',
            scale: 0.1
          },
          {
            register: '40002',
            device_serial: 'MODBUS-HUM-01'
          }
        ]
      }
    },
    {
      key: 'modbus-tcp',
      polling_supported: true
    }
  )

  assert.equal(sample.endpoint, '/api/gateways/gw-modbus-1/ingest')
  assert.deepEqual(sample.payload.registers, {
    '40001': 265,
    '40002': 265
  })
  assert.match(sample.guidance, /active poll test/i)
})

test('formatGatewayIngestSampleCurl builds a copyable PowerShell curl command', () => {
  const sample = {
    method: 'POST',
    endpoint: '/api/gateways/gw-http-1/ingest',
    payload: {
      reported_at: '2026-05-08T10:00:00+08:00',
      sensors: [
        {
          device_serial: 'gw-http-1-TEMP-01',
          name: "Operator's Temperature",
          value: 26.5
        }
      ]
    }
  }

  const command = formatGatewayIngestSampleCurl(sample, {
    baseUrl: 'http://127.0.0.1:8000/'
  })

  assert.match(command, /^curl\.exe -X POST /)
  assert.match(command, /"http:\/\/127\.0\.0\.1:8000\/api\/gateways\/gw-http-1\/ingest"/)
  assert.match(command, /-H "Content-Type: application\/json"/)
  assert.match(command, /--data-raw '/)
  assert.match(command, /Operator''s Temperature/)
})
