import test from 'node:test'
import assert from 'node:assert/strict'

import { buildAlarmNotificationSummary } from './alarmNotificationStats.js'

test('buildAlarmNotificationSummary aggregates delivery outcomes and retries', () => {
  const summary = buildAlarmNotificationSummary([
    { status: 'sent', attempt_count: 1 },
    { status: 'failed', attempt_count: 3 },
    { status: 'skipped', attempt_count: 1 },
    { status: 'failed', attempt_count: 2 }
  ])

  assert.deepEqual(summary, {
    total: 4,
    sent_total: 1,
    failed_total: 2,
    skipped_total: 1,
    retry_total: 3,
    attempt_total: 7,
    average_attempt_count: 7 / 4
  })
})

test('buildAlarmNotificationSummary handles missing and invalid notifications', () => {
  assert.deepEqual(buildAlarmNotificationSummary(null), {
    total: 0,
    sent_total: 0,
    failed_total: 0,
    skipped_total: 0,
    retry_total: 0,
    attempt_total: 0,
    average_attempt_count: 0
  })
})
