import assert from 'node:assert/strict'
import test from 'node:test'

import { getAlarmSnapshotEmptyText, getNotificationStatusText, normalizeAlarmDetail } from './alarmDetail.js'

test('normalizeAlarmDetail fills missing sections with stable defaults', () => {
  const detail = normalizeAlarmDetail()

  assert.deepEqual(detail.alarm, {})
  assert.equal(detail.workOrder, null)
  assert.deepEqual(detail.notifications, [])
})

test('getAlarmSnapshotEmptyText explains missing captured snapshots', () => {
  assert.equal(
    getAlarmSnapshotEmptyText({ alarm: { data: { snapshot_status: 'snapshot_unavailable' } } }),
    'Alarm created, but no live snapshot was available at that moment.'
  )
  assert.equal(
    getAlarmSnapshotEmptyText({ alarm: { source_type: 'sensor', data: { snapshot_status: 'not_camera' } } }),
    'This alarm source does not provide an on-site image.'
  )
})

test('getNotificationStatusText maps delivery states to stable labels', () => {
  assert.equal(getNotificationStatusText('sent'), 'Delivered')
  assert.equal(getNotificationStatusText('failed'), 'Failed')
  assert.equal(getNotificationStatusText('skipped'), 'Skipped')
  assert.equal(getNotificationStatusText('unknown'), 'Pending')
})
