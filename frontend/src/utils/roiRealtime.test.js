import test from 'node:test'
import assert from 'node:assert/strict'

import {
  buildCameraDetailPollingPlan,
  shouldFetchCameraRuntime,
  MONITOR_REALTIME_EVENT,
  formatThresholdRange,
  getAlarmRoiSummary,
  isCameraDetailNotFoundError,
  getSeverityBorderColor,
  sortRoiResults
} from './roiRealtime.js'

test('monitor realtime event name is stable', () => {
  assert.equal(MONITOR_REALTIME_EVENT, 'monitor-realtime')
})

test('sortRoiResults keeps abnormal and higher severity items first', () => {
  const sorted = sortRoiResults([
    { roi_id: 'normal', roi_name: 'Normal', is_abnormal: false, severity: 'normal' },
    { roi_id: 'warning', roi_name: 'Warning', is_abnormal: true, severity: 'warning' },
    { roi_id: 'critical', roi_name: 'Critical', is_abnormal: true, severity: 'critical' }
  ])

  assert.deepEqual(sorted.map(item => item.roi_id), ['critical', 'warning', 'normal'])
})

test('formatThresholdRange formats min and max bounds', () => {
  assert.equal(formatThresholdRange({ threshold_min: 10, threshold_max: 80 }), '10 - 80')
  assert.equal(formatThresholdRange({ threshold_min: 10, threshold_max: null }), '>= 10')
  assert.equal(formatThresholdRange({ threshold_min: null, threshold_max: 80 }), '<= 80')
})

test('getAlarmRoiSummary extracts ROI info for the alarm table', () => {
  const summary = getAlarmRoiSummary({
    data: {
      roi: {
        roi_name: 'Line Meter',
        current_value: 88.4,
        threshold: { min: 10, max: 80 },
        severity: 'error'
      }
    }
  })

  assert.deepEqual(summary, {
    name: 'Line Meter',
    value: '88.40',
    threshold: '10 - 80',
    severity: 'error'
  })
})

test('getSeverityBorderColor maps critical to red accent', () => {
  assert.equal(getSeverityBorderColor('critical'), '#ef4444')
})

test('isCameraDetailNotFoundError only matches 404 responses', () => {
  assert.equal(isCameraDetailNotFoundError({ response: { status: 404 } }), true)
  assert.equal(isCameraDetailNotFoundError({ response: { status: 500 } }), false)
  assert.equal(isCameraDetailNotFoundError(null), false)
})

test('buildCameraDetailPollingPlan disables unavailable resources', () => {
  const plan = buildCameraDetailPollingPlan({
    status: 'analyzing',
    visible: true,
    snapshotUnavailable: true,
    statsUnavailable: false
  })

  assert.deepEqual(plan, {
    shouldPoll: true,
    pollSnapshot: false,
    pollStats: true
  })
})

test('buildCameraDetailPollingPlan stops all polling when page is hidden', () => {
  const plan = buildCameraDetailPollingPlan({
    status: 'analyzing',
    visible: false,
    snapshotUnavailable: false,
    statsUnavailable: false
  })

  assert.deepEqual(plan, {
    shouldPoll: false,
    pollSnapshot: false,
    pollStats: false
  })
})

test('shouldFetchCameraRuntime only enables runtime requests for analyzing cameras', () => {
  assert.equal(shouldFetchCameraRuntime('analyzing'), true)
  assert.equal(shouldFetchCameraRuntime('online'), false)
  assert.equal(shouldFetchCameraRuntime('error'), false)
})
