import test from 'node:test'
import assert from 'node:assert/strict'

import { buildHealthRows, hasHealthBlockingIssues } from './systemHealth.js'

test('buildHealthRows exposes delivery checks for health page', () => {
  const rows = buildHealthRows({
    checks: {
      model_exists: true,
      model_path: 'C:/monitor/assets/models/yolov8n.pt',
      frontend_built: true,
      frontend_build_current: true,
      websocket_runtime_supported: true,
      websocket_runtime_provider: 'websockets',
      auth_enabled: true,
      disk_free_gb: 120.5,
      disk_free_warning_gb: 5,
      backup_path_writable: true,
      backup_path: 'C:/monitor/backups'
    }
  })

  assert.deepEqual(rows.map(row => row.key), [
    'model_exists',
    'frontend_build_current',
    'websocket_runtime_supported',
    'auth_enabled',
    'disk_free',
    'backup_path_writable'
  ])
  assert.equal(rows.every(row => row.ok), true)
  assert.equal(rows.find(row => row.key === 'disk_free').value, '120.5 GB')
})

test('hasHealthBlockingIssues reports readiness issue state', () => {
  assert.equal(hasHealthBlockingIssues({ issues: [] }), false)
  assert.equal(hasHealthBlockingIssues({ issues: [{ check: 'model_exists' }] }), true)
})
