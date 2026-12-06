import test from 'node:test'
import assert from 'node:assert/strict'

import {
  buildCameraStreamQualityRows,
  buildOperationsSummaryRows
} from './operationsHealth.js'

test('buildOperationsSummaryRows exposes device totals and risk counts', () => {
  const rows = buildOperationsSummaryRows({
    cameras: [{ id: 'cam-1' }, { id: 'cam-2' }],
    sensors: [{ id: 'sensor-1' }],
    gateways: [{ id: 'gateway-1' }],
    offline_risks: {
      camera_count: 1,
      sensor_count: 0,
      gateway_count: 1
    }
  })

  assert.deepEqual(rows, [
    { key: 'cameras', label: '摄像头', total: 2, risk: 1 },
    { key: 'sensors', label: '传感器', total: 1, risk: 0 },
    { key: 'gateways', label: '网关', total: 1, risk: 1 }
  ])
})

test('buildCameraStreamQualityRows sorts risk cameras before normal cameras', () => {
  const rows = buildCameraStreamQualityRows({
    cameras: [
      { id: 'normal', name: 'Normal', frame_read_failures: 9, is_offline_risk: false },
      { id: 'risk', name: 'Risk', frame_read_failures: 1, is_offline_risk: true, offline_risk_reason: 'stale' },
      { id: 'normal-2', name: 'Normal 2', frame_read_failures: 3, is_offline_risk: false }
    ]
  }, 2)

  assert.equal(rows.length, 2)
  assert.equal(rows[0].id, 'risk')
  assert.equal(rows[0].reason, 'stale')
  assert.equal(rows[1].id, 'normal')
})
