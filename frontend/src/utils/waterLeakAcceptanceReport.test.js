import test from 'node:test'
import assert from 'node:assert/strict'

import {
  buildWaterLeakAcceptanceReport,
  buildWaterLeakAcceptanceRefreshDraft,
  createDefaultWaterLeakAcceptanceChecklist,
  renderWaterLeakAcceptanceReportMarkdown,
  restoreWaterLeakAcceptanceDraft,
} from './waterLeakAcceptanceReport.js'

test('buildWaterLeakAcceptanceReport aggregates summary rows and checklist results', () => {
  const report = buildWaterLeakAcceptanceReport({
    metadata: {
      report_name: 'Pump Room Batch A',
      room_name: 'Pump Room',
      operator: 'field-user',
      reviewer: 'qa-user',
      checked_at: '2026-04-29T13:30:00Z',
      notes: 'Night shift commissioning run.',
    },
    commissioningSummary: {
      requested: 2,
      processed: 2,
      failed: 0,
      items: [
        {
          camera_id: 'cam-1',
          camera_name: 'Pump Camera 1',
          room: 'pump-room',
          location: 'north',
          rois: [
            {
              roi_id: 'water-1',
              roi_name: 'North Floor',
              enabled: true,
              baseline_status: 'captured',
              baseline_captured_at: '2026-04-29T13:00:00Z',
              diff_threshold: 18,
              change_ratio_threshold: 0.25,
              alarm_severity: 'critical',
            },
          ],
        },
        {
          camera_id: 'cam-2',
          camera_name: 'Pump Camera 2',
          room: 'pump-room',
          location: 'south',
          rois: [
            {
              roi_id: 'water-2',
              roi_name: 'South Floor',
              enabled: true,
              baseline_status: 'captured',
              baseline_captured_at: '2026-04-29T13:05:00Z',
              diff_threshold: 20,
              change_ratio_threshold: 0.12,
              alarm_severity: 'warning',
            },
          ],
        },
      ],
    },
    checklist: [
      { id: 'dry_baseline', label: '干态基线已采集', status: 'pass' },
      { id: 'wet_alarm', label: '湿态样本报警已核验', status: 'pass' },
      { id: 'dry_recovery', label: '干态恢复已核验', status: 'pass' },
      { id: 'baseline_warning', label: '基线告警已清除', status: 'pass' },
    ],
  })

  assert.equal(report.overall_status, 'pass')
  assert.equal(report.summary.selected_camera_count, 2)
  assert.equal(report.summary.total_roi_count, 2)
  assert.equal(report.summary.captured_roi_count, 2)
  assert.equal(report.summary.pending_roi_count, 0)
  assert.equal(report.summary.file_missing_count, 0)
  assert.equal(report.checklist.length, 4)
  assert.equal(report.rows[1].roi_name, 'South Floor')
  assert.equal(report.metadata.operator, 'field-user')
})

test('createDefaultWaterLeakAcceptanceChecklist uses Chinese operator-facing labels', () => {
  assert.deepEqual(
    createDefaultWaterLeakAcceptanceChecklist().map(item => item.label),
    ['干态基线已采集', '湿态样本报警已核验', '干态恢复已核验', '基线告警已清除']
  )
})

test('buildWaterLeakAcceptanceReport marks manual pending when checklist is incomplete', () => {
  const report = buildWaterLeakAcceptanceReport({
    metadata: { room_name: 'Pump Room' },
    commissioningSummary: {
      requested: 1,
      processed: 1,
      failed: 0,
      items: [
        {
          camera_id: 'cam-1',
          camera_name: 'Pump Camera 1',
          room: 'pump-room',
          location: 'north',
          rois: [
            {
              roi_id: 'water-1',
              roi_name: 'North Floor',
              enabled: true,
              baseline_status: 'captured',
            },
          ],
        },
      ],
    },
    checklist: [
      { id: 'dry_baseline', label: '干态基线已采集', status: 'pass' },
      { id: 'wet_alarm', label: '湿态样本报警已核验', status: 'pending' },
    ],
  })

  assert.equal(report.overall_status, 'manual_pending')
})

test('renderWaterLeakAcceptanceReportMarkdown includes summary and checklist sections', () => {
  const report = buildWaterLeakAcceptanceReport({
    metadata: {
      report_name: 'Pump Room Batch A',
      room_name: 'Pump Room',
      operator: 'field-user',
      checked_at: '2026-04-29T13:30:00Z',
    },
    commissioningSummary: {
      requested: 1,
      processed: 1,
      failed: 0,
      items: [
        {
          camera_id: 'cam-1',
          camera_name: 'Pump Camera 1',
          room: 'pump-room',
          location: 'north',
          rois: [
            {
              roi_id: 'water-1',
              roi_name: 'North Floor',
              enabled: true,
              baseline_status: 'file_missing',
            },
          ],
        },
      ],
    },
    checklist: createDefaultWaterLeakAcceptanceChecklist().map((item, index) => ({
      ...item,
      status: index === 0 ? 'fail' : 'pass',
    })),
  })

  const markdown = renderWaterLeakAcceptanceReportMarkdown(report)

  assert.match(markdown, /# 积水验收报告/)
  assert.match(markdown, /总体状态：`不通过`/)
  assert.match(markdown, /报告名称：`Pump Room Batch A`/)
  assert.match(markdown, /机房名称：`Pump Room`/)
  assert.match(markdown, /## 核查清单/)
  assert.match(markdown, /- 干态基线已采集 \[不通过\]/)
  assert.match(markdown, /已选摄像头数：`1`/)
  assert.match(markdown, /## ROI 汇总/)
  assert.match(markdown, /Pump Camera 1/)
  assert.match(markdown, /基线文件缺失/)
  assert.doesNotMatch(markdown, /Report Name|Room Name|Overall Status|selected_camera_count|Missing Baseline File|\[fail\]|\[pass\]|\[pending\]/)
})

test('restoreWaterLeakAcceptanceDraft rehydrates saved report content for later editing', () => {
  const restored = restoreWaterLeakAcceptanceDraft({
    record: {
      report_id: 'wla-20260429T133000Z-abcdef12',
      report_name: 'Pump Room Batch A',
    },
    report: {
      checked_at: '2026-04-29T13:30:00Z',
      metadata: {
        report_name: 'Pump Room Batch A',
        room_name: 'Pump Room',
        operator: 'field-user',
        reviewer: 'qa-user',
        notes: 'Re-opened after field review.',
      },
      commissioning_summary: {
        requested: 1,
        processed: 1,
        failed: 0,
        items: [
          {
            camera_id: 'cam-1',
            camera_name: 'Pump Camera 1',
            room: 'pump-room',
            location: 'north',
            rois: [
              {
                roi_id: 'water-1',
                roi_name: 'North Floor',
                enabled: true,
                baseline_status: 'captured',
              },
            ],
          },
        ],
      },
      checklist: [
        { id: 'dry_baseline', label: '干态基线已采集', status: 'pass', note: '' },
        { id: 'wet_alarm', label: '湿态样本报警已核验', status: 'pending', note: '需要夜间复测' },
      ],
    },
  })

  assert.equal(restored.reportId, 'wla-20260429T133000Z-abcdef12')
  assert.equal(restored.checkedAt, '2026-04-29T13:30:00Z')
  assert.equal(restored.metadata.room_name, 'Pump Room')
  assert.equal(restored.checklist[1].note, '需要夜间复测')
  assert.equal(restored.commissioningSummary.items[0].camera_name, 'Pump Camera 1')
})

test('buildWaterLeakAcceptanceRefreshDraft keeps prior metadata and checklist while swapping in the latest summary', () => {
  const refreshed = buildWaterLeakAcceptanceRefreshDraft({
    saved: {
      record: {
        report_id: 'wla-20260429T133000Z-abcdef12',
      },
      report: {
        checked_at: '2026-04-29T13:30:00Z',
        metadata: {
          report_name: 'Pump Room Batch A',
          room_name: 'Pump Room',
          operator: 'field-user',
          reviewer: 'qa-user',
          notes: 'Reuse the previous notes.',
        },
        checklist: [
          { id: 'dry_baseline', label: '干态基线已采集', status: 'pass', note: '' },
          { id: 'wet_alarm', label: '湿态样本报警已核验', status: 'pending', note: '需要夜间复测' },
        ],
      },
    },
    commissioningSummary: {
      requested: 2,
      processed: 2,
      failed: 0,
      items: [
        {
          camera_id: 'cam-9',
          camera_name: 'Pump Camera 9',
          room: 'Pump Room',
          location: 'south',
          rois: [
            {
              roi_id: 'water-9',
              roi_name: 'South Floor',
              enabled: true,
              baseline_status: 'captured',
            },
          ],
        },
      ],
    },
    checkedAt: '2026-04-30T08:00:00Z',
  })

  assert.equal(refreshed.reportId, '')
  assert.equal(refreshed.sourceReportId, 'wla-20260429T133000Z-abcdef12')
  assert.equal(refreshed.checkedAt, '2026-04-30T08:00:00Z')
  assert.equal(refreshed.metadata.report_name, 'Pump Room Batch A')
  assert.equal(refreshed.metadata.operator, 'field-user')
  assert.equal(refreshed.checklist[1].note, '需要夜间复测')
  assert.equal(refreshed.commissioningSummary.items[0].camera_name, 'Pump Camera 9')
})
