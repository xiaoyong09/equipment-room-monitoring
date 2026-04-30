import test from 'node:test'
import assert from 'node:assert/strict'

import {
  buildCameraDetailPollingPlan,
  buildCameraDetailRoiPayload,
  buildSceneConfigPatch,
  validateCameraDetailRoiPayloads,
  shouldFetchCameraRuntime,
  MONITOR_REALTIME_EVENT,
  formatThresholdRange,
  getAlarmRoiSummary,
  isCameraDetailNotFoundError,
  getSeverityBorderColor,
  getRoiRuntimeHint,
  getWaterLeakBaselineActionText,
  getWaterLeakBaselineText,
  sortRoiResults
} from './roiRealtime.js'
import * as roiRealtime from './roiRealtime.js'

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

test('buildSceneConfigPatch keeps only scene template fields', () => {
  assert.deepEqual(
    buildSceneConfigPatch({
      scene_name: 'A01进线柜',
      cabinet_name: '1号低压进线柜',
      primary_task: 'cabinet-status',
      room_type: 'power_distribution',
      risk_profile: 'fire_smoke_intrusion',
      scene_notes: '聚焦转换开关',
      ignored: 'x'
    }),
    {
      scene_name: 'A01进线柜',
      cabinet_name: '1号低压进线柜',
      primary_task: 'cabinet-status',
      room_type: 'power_distribution',
      risk_profile: 'fire_smoke_intrusion',
      scene_notes: '聚焦转换开关'
    }
  )
})

test('buildCameraDetailRoiPayload preserves switch and indicator semantic fields', () => {
  const indicatorPayload = buildCameraDetailRoiPayload(
    [
      {
        id: 'indicator-1',
        name: '运行灯',
        x: 1,
        y: 2,
        width: 3,
        height: 4,
        on_meaning: '运行',
        off_meaning: '停止',
        normal_state: 'on'
      }
    ],
    'indicator'
  )

  const switchPayload = buildCameraDetailRoiPayload(
    [
      {
        id: 'switch-1',
        name: '转换开关',
        x: 5,
        y: 6,
        width: 7,
        height: 8,
        switch_type: 'selector',
        detect_mode: 'angle',
        normal_state: 'auto',
        states_text: JSON.stringify([
          { code: 'auto', label: '自动', angle: 90 },
          { code: 'manual', label: '手动', angle: 270 }
        ])
      }
    ],
    'switch'
  )

  assert.equal(indicatorPayload[0].on_meaning, '运行')
  assert.equal(indicatorPayload[0].normal_state, 'on')
  assert.equal(switchPayload[0].switch_type, 'selector')
  assert.equal(switchPayload[0].states[1].code, 'manual')
  assert.equal(switchPayload[0].normal_state, 'auto')
})

test('buildCameraDetailRoiPayload preserves water leak roi threshold fields', () => {
  const payload = buildCameraDetailRoiPayload(
    [
      {
        id: 'water-1',
        name: 'Pump Floor',
        x: 1,
        y: 2,
        width: 30,
        height: 40,
        diff_threshold: 18,
        change_ratio_threshold: 0.25,
        alarm_severity: 'critical',
        baseline_image_path: '/tmp/baseline.png',
        baseline_captured_at: '2026-04-29T10:30:00'
      }
    ],
    'water_leak'
  )

  assert.equal(payload[0].diff_threshold, 18)
  assert.equal(payload[0].change_ratio_threshold, 0.25)
  assert.equal(payload[0].alarm_severity, 'critical')
  assert.equal(payload[0].baseline_image_path, '/tmp/baseline.png')
  assert.equal(payload[0].baseline_captured_at, '2026-04-29T10:30:00')
})

test('buildCameraDetailRoiPayload preserves meter needle hsv calibration fields', () => {
  const payload = buildCameraDetailRoiPayload(
    [
      {
        id: 'meter-1',
        name: 'Blue Pointer Meter',
        x: 1,
        y: 2,
        width: 30,
        height: 40,
        needle_hsv_lower: [100, 80, 80],
        needle_hsv_upper: [130, 255, 255]
      }
    ],
    'meter'
  )

  assert.deepEqual(payload[0].needle_hsv_lower, [100, 80, 80])
  assert.deepEqual(payload[0].needle_hsv_upper, [130, 255, 255])
})

test('validateCameraDetailRoiPayloads rejects invalid dimensions and hsv ranges', () => {
  const result = validateCameraDetailRoiPayloads({
    indicators: buildCameraDetailRoiPayload([
      {
        id: 'indicator-1',
        name: '运行灯',
        width: 0,
        height: 10,
        hsv_lower: [180, 60, 60],
        hsv_upper: [95, 255, 255]
      }
    ], 'indicator'),
    meters: buildCameraDetailRoiPayload([
      {
        id: 'meter-1',
        name: 'A相电流表',
        width: 30,
        height: 40,
        needle_hsv_lower: [100, 80, 80],
        needle_hsv_upper: [130, 256, 255]
      }
    ], 'meter')
  })

  assert.equal(result.ok, false)
  assert.match(result.message, /ROI width\/height must be greater than 0/)
  assert.match(result.message, /HSV H must be between 0 and 179/)
  assert.match(result.message, /HSV S\/V must be between 0 and 255/)
})

test('validateCameraDetailRoiPayloads rejects invalid switch state anchors', () => {
  const result = validateCameraDetailRoiPayloads({
    switches: buildCameraDetailRoiPayload([
      {
        id: 'switch-1',
        name: '转换开关',
        width: 20,
        height: 20,
        states_text: JSON.stringify([
          { code: 'auto', label: '自动', angle: 90 },
          { code: 'auto', label: '重复', angle: 361 }
        ])
      }
    ], 'switch')
  })

  assert.equal(result.ok, false)
  assert.match(result.message, /switch states code must be unique/)
  assert.match(result.message, /switch state angle must be between -360 and 360/)
})

test('validateCameraDetailRoiPayloads accepts empty meter hsv arrays as default red pointer', () => {
  const result = validateCameraDetailRoiPayloads({
    meters: buildCameraDetailRoiPayload([
      {
        id: 'meter-1',
        name: '红色指针表',
        width: 30,
        height: 40,
        needle_hsv_lower: [],
        needle_hsv_upper: []
      }
    ], 'meter')
  })

  assert.equal(result.ok, true)
  assert.deepEqual(result.issues, [])
})

test('water leak baseline helpers return captured and uncaptured labels', () => {
  assert.equal(getWaterLeakBaselineText({ baseline_captured_at: '2026-04-29T10:30:00' }), '已采集')
  assert.equal(getWaterLeakBaselineText({}), '未采集')
  assert.equal(getWaterLeakBaselineActionText({ baseline_captured_at: '2026-04-29T10:30:00' }), '重采干燥基线')
  assert.equal(getWaterLeakBaselineActionText({}), '采集干燥基线')
})

test('getRoiRuntimeHint combines baseline and quality hints', () => {
  assert.equal(
    getRoiRuntimeHint({
      baseline_message: '基线文件缺失',
      diagnostic_message: 'ROI is too dark for reliable recognition.'
    }),
    '基线文件缺失 | ROI is too dark for reliable recognition.'
  )
  assert.equal(getRoiRuntimeHint({ baseline_message: '基线尺寸不匹配' }), '基线尺寸不匹配')
  assert.equal(getRoiRuntimeHint({}), '')
})

test('shouldFetchCameraRuntime only enables runtime requests for analyzing cameras', () => {
  assert.equal(shouldFetchCameraRuntime('analyzing'), true)
  assert.equal(shouldFetchCameraRuntime('online'), false)
  assert.equal(shouldFetchCameraRuntime('error'), false)
})

test('createSingleFlightRunner coalesces overlapping calls into one request', async () => {
  const { createSingleFlightRunner } = roiRealtime
  assert.equal(typeof createSingleFlightRunner, 'function')

  let resolveTask
  let invocations = 0
  const run = createSingleFlightRunner(() => {
    invocations += 1
    return new Promise(resolve => {
      resolveTask = resolve
    })
  })

  const first = run()
  const second = run()

  assert.equal(invocations, 1)
  assert.equal(first, second)

  resolveTask('done')

  assert.equal(await first, 'done')
  assert.equal(await second, 'done')
})

test('createSingleFlightRunner starts a new request after the previous one settles', async () => {
  const { createSingleFlightRunner } = roiRealtime
  assert.equal(typeof createSingleFlightRunner, 'function')

  let invocations = 0
  const run = createSingleFlightRunner(async () => {
    invocations += 1
    return invocations
  })

  assert.equal(await run(), 1)
  assert.equal(await run(), 2)
})
