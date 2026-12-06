import test from 'node:test'
import assert from 'node:assert/strict'

import {
  buildWaterLeakCommissioningCsv,
  buildWaterLeakCommissioningRows,
  getWaterLeakCommissioningStatusText
} from './waterLeakCommissioning.js'

test('buildWaterLeakCommissioningRows flattens per-camera roi summary data', () => {
  const rows = buildWaterLeakCommissioningRows({
    items: [
      {
        camera_id: 'cam-1',
        camera_name: 'Pump Camera',
        room: 'pump-room',
        location: 'floor-1',
        rois: [
          {
            roi_id: 'water-1',
            roi_name: 'North Floor',
            enabled: true,
            baseline_status: 'captured',
            baseline_captured_at: '2026-04-29T10:30:00',
            diff_threshold: 18,
            change_ratio_threshold: 0.25,
            alarm_severity: 'critical',
            last_audit: {
              action: 'capture',
              operator: 'field-user',
              at: '2026-04-29T10:30:00',
            },
          },
        ],
      },
      {
        camera_id: 'cam-2',
        camera_name: 'Dry Camera',
        room: 'generator-room',
        location: 'floor-2',
        rois: [],
      },
    ],
  })

  assert.equal(rows.length, 2)
  assert.deepEqual(rows[0], {
    camera_id: 'cam-1',
    camera_name: 'Pump Camera',
    room: 'pump-room',
    location: 'floor-1',
    roi_id: 'water-1',
    roi_name: 'North Floor',
    enabled: true,
    baseline_status: 'captured',
    baseline_status_text: '已采集',
    baseline_captured_at: '2026-04-29T10:30:00',
    diff_threshold: 18,
    change_ratio_threshold: 0.25,
    alarm_severity: 'critical',
    last_audit_action: 'capture',
    last_audit_operator: 'field-user',
    last_audit_at: '2026-04-29T10:30:00',
  })
  assert.equal(rows[1].baseline_status, 'no_roi')
  assert.equal(rows[1].baseline_status_text, '未配置积水 ROI')
  assert.equal(rows[1].roi_name, '')
})

test('buildWaterLeakCommissioningCsv escapes commas and includes readable status text', () => {
  const csv = buildWaterLeakCommissioningCsv({
    items: [
      {
        camera_id: 'cam-1',
        camera_name: 'Pump, Camera',
        room: 'pump-room',
        location: 'floor-1',
        rois: [
          {
            roi_id: 'water-1',
            roi_name: 'North Floor',
            enabled: true,
            baseline_status: 'file_missing',
            baseline_captured_at: '',
            diff_threshold: 20,
            change_ratio_threshold: 0.12,
            alarm_severity: 'warning',
            last_audit: {
              action: 'capture',
              operator: 'field,user',
              at: '2026-04-29T09:00:00',
            },
          },
        ],
      },
    ],
  })

  const lines = csv.trim().split('\n')
  assert.equal(lines.length, 2)
  assert.match(lines[0], /camera_name,room,location,roi_id/)
  assert.match(lines[1], /"Pump, Camera"/)
  assert.match(lines[1], /基线文件缺失/)
  assert.match(lines[1], /"field,user"/)
})

test('getWaterLeakCommissioningStatusText maps known statuses to operator-friendly labels', () => {
  assert.equal(getWaterLeakCommissioningStatusText('captured'), '已采集')
  assert.equal(getWaterLeakCommissioningStatusText('missing'), '待采集基线')
  assert.equal(getWaterLeakCommissioningStatusText('file_missing'), '基线文件缺失')
  assert.equal(getWaterLeakCommissioningStatusText('disabled'), '已停用')
  assert.equal(getWaterLeakCommissioningStatusText('unknown-status'), 'unknown-status')
})
