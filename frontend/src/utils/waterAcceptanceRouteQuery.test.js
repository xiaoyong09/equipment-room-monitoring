import test from 'node:test'
import assert from 'node:assert/strict'

import * as waterAcceptanceRouteQuery from './waterAcceptanceRouteQuery.js'

const {
  buildWaterAcceptanceRouteQuery,
  parseWaterAcceptanceRouteQuery,
  stripWaterAcceptanceRouteQuery
} = waterAcceptanceRouteQuery

test('parseWaterAcceptanceRouteQuery normalizes room and accepts supported views', () => {
  assert.deepEqual(
    parseWaterAcceptanceRouteQuery({
      room: [' Pump Room A '],
      waterView: 'summary',
      waterAction: 'refresh_report',
      waterReportId: [' report-1 ']
    }),
    {
      room: 'Pump Room A',
      waterView: 'summary',
      waterAction: 'refresh_report',
      waterReportId: 'report-1'
    }
  )
})

test('parseWaterAcceptanceRouteQuery ignores unsupported drill-down views', () => {
  assert.deepEqual(
    parseWaterAcceptanceRouteQuery({
      room: 'Pump Room A',
      waterView: 'invalid',
      waterAction: 'invalid',
      waterReportId: 'report-1'
    }),
    {
      room: 'Pump Room A',
      waterView: '',
      waterAction: '',
      waterReportId: 'report-1'
    }
  )
})

test('buildWaterAcceptanceRouteQuery merges clean drill-down params with unrelated query state', () => {
  assert.deepEqual(
    buildWaterAcceptanceRouteQuery({
      room: 'Pump Room A',
      waterView: 'history',
      waterAction: 'refresh_report',
      waterReportId: 'report-2',
      extraQuery: {
        debug: '1',
        room: 'Old Room',
        waterView: 'summary',
        waterAction: 'refresh_report',
        waterReportId: 'old-report'
      }
    }),
    {
      debug: '1',
      room: 'Pump Room A',
      waterView: 'history',
      waterAction: 'refresh_report',
      waterReportId: 'report-2'
    }
  )
})

test('stripWaterAcceptanceRouteQuery preserves unrelated params only', () => {
  assert.deepEqual(
    stripWaterAcceptanceRouteQuery({
      room: 'Pump Room A',
      waterView: 'summary',
      waterAction: 'refresh_report',
      waterReportId: 'report-1',
      redirect: '/dashboard'
    }),
    {
      redirect: '/dashboard'
    }
  )
})

test('buildWaterAcceptanceReportRefreshRoute carries room and source report context for refresh flow', () => {
  assert.equal(typeof waterAcceptanceRouteQuery.buildWaterAcceptanceReportRefreshRoute, 'function')

  assert.deepEqual(
    waterAcceptanceRouteQuery.buildWaterAcceptanceReportRefreshRoute({
      room: 'Pump Room A',
      reportId: 'report-9',
      extraQuery: {
        debug: '1',
        waterRoom: 'Old Room',
        waterIssue: 'baseline_missing'
      }
    }),
    {
      path: '/cameras',
      query: {
        debug: '1',
        room: 'Pump Room A',
        waterAction: 'refresh_report',
        waterReportId: 'report-9'
      }
    }
  )
})

test('buildWaterAcceptanceReportRefreshRouteForRoom uses latest stale report context', () => {
  assert.equal(typeof waterAcceptanceRouteQuery.buildWaterAcceptanceReportRefreshRouteForRoom, 'function')

  assert.deepEqual(
    waterAcceptanceRouteQuery.buildWaterAcceptanceReportRefreshRouteForRoom({
      room_name: 'Pump Room A',
      latest_report_id: 'report-10',
      report_needs_refresh: true
    }, {
      debug: '1',
      room: 'Old Room',
      waterView: 'history'
    }),
    {
      path: '/cameras',
      query: {
        debug: '1',
        room: 'Pump Room A',
        waterAction: 'refresh_report',
        waterReportId: 'report-10'
      }
    }
  )
})

test('getWaterAcceptanceRouteAction exposes refresh report actions only when a source report exists', () => {
  assert.equal(typeof waterAcceptanceRouteQuery.getWaterAcceptanceRouteAction, 'function')

  assert.deepEqual(
    waterAcceptanceRouteQuery.getWaterAcceptanceRouteAction({
      waterAction: 'refresh_report',
      waterReportId: ' report-10 '
    }),
    {
      type: 'refresh_report',
      reportId: 'report-10'
    }
  )

  assert.deepEqual(
    waterAcceptanceRouteQuery.getWaterAcceptanceRouteAction({
      waterAction: 'refresh_report'
    }),
    {
      type: '',
      reportId: ''
    }
  )
})

test('buildWaterAcceptanceRemediationRoute returns a camera detail route with remediation query context', () => {
  assert.equal(typeof waterAcceptanceRouteQuery.buildWaterAcceptanceRemediationRoute, 'function')

  const route = waterAcceptanceRouteQuery.buildWaterAcceptanceRemediationRoute({
    camera_id: 'cam-1',
    room_name: 'Pump Room A',
    roi_id: 'water-a',
    roi_type: 'water_leak',
    issue_code: 'baseline_missing'
  })

  assert.deepEqual(route, {
    name: 'CameraDetail',
    params: { id: 'cam-1' },
    query: {
      waterRoom: 'Pump Room A',
      waterRoi: 'water-a',
      waterRoiType: 'water_leak',
      waterIssue: 'baseline_missing',
      waterFocus: 'roi'
    }
  })
})

test('parseWaterAcceptanceRemediationQuery normalizes remediation query values', () => {
  assert.equal(typeof waterAcceptanceRouteQuery.parseWaterAcceptanceRemediationQuery, 'function')

  assert.deepEqual(
    waterAcceptanceRouteQuery.parseWaterAcceptanceRemediationQuery({
      waterRoom: [' Pump Room A '],
      waterRoi: [' water-a '],
      waterRoiType: 'water_leak',
      waterIssue: 'baseline_file_missing',
      waterFocus: 'roi'
    }),
    {
      room: 'Pump Room A',
      roiId: 'water-a',
      roiType: 'water_leak',
      issueCode: 'baseline_file_missing',
      focus: 'roi',
      hasTarget: true
    }
  )
})

test('buildWaterAcceptanceRemediationQueueState exposes current, previous, and next remediation targets', () => {
  assert.equal(typeof waterAcceptanceRouteQuery.buildWaterAcceptanceRemediationQueueState, 'function')

  const targets = [
    {
      camera_id: 'cam-file-missing',
      camera_name: 'pump-file-missing',
      roi_id: 'water-file-missing',
      roi_name: 'Drain File Missing',
      roi_type: 'water_leak',
      issue_code: 'baseline_file_missing',
      issue_label: '基线文件缺失',
      room_name: 'Pump Room A'
    },
    {
      camera_id: 'cam-missing',
      camera_name: 'pump-missing',
      roi_id: 'water-missing',
      roi_name: 'Drain Missing',
      roi_type: 'water_leak',
      issue_code: 'baseline_missing',
      issue_label: '待采集基线',
      room_name: 'Pump Room A'
    },
    {
      camera_id: 'cam-no-roi',
      camera_name: 'pump-no-roi',
      roi_id: '',
      roi_name: '',
      roi_type: 'water_leak',
      issue_code: 'no_roi',
      issue_label: '未配置积水 ROI',
      room_name: 'Pump Room A'
    }
  ]

  assert.deepEqual(
    waterAcceptanceRouteQuery.buildWaterAcceptanceRemediationQueueState({
      targets,
      currentCameraId: 'cam-missing',
      currentQuery: {
        room: 'Pump Room A',
        roiId: 'water-missing',
        roiType: 'water_leak',
        issueCode: 'baseline_missing'
      }
    }),
    {
      room: 'Pump Room A',
      hasQueue: true,
      total: 3,
      currentIndex: 1,
      currentTarget: targets[1],
      previousTarget: targets[0],
      nextTarget: targets[2]
    }
  )
})

test('buildWaterAcceptanceRemediationCompletionState marks a target resolved and points to the next item', () => {
  assert.equal(typeof waterAcceptanceRouteQuery.buildWaterAcceptanceRemediationCompletionState, 'function')

  const remainingTargets = [
    {
      camera_id: 'cam-missing',
      camera_name: 'pump-missing',
      roi_id: 'water-missing',
      roi_name: 'Drain Missing',
      roi_type: 'water_leak',
      issue_code: 'baseline_missing',
      issue_label: '待采集基线',
      room_name: 'Pump Room A'
    },
    {
      camera_id: 'cam-no-roi',
      camera_name: 'pump-no-roi',
      roi_id: '',
      roi_name: '',
      roi_type: 'water_leak',
      issue_code: 'no_roi',
      issue_label: '未配置积水 ROI',
      room_name: 'Pump Room A'
    }
  ]

  assert.deepEqual(
    waterAcceptanceRouteQuery.buildWaterAcceptanceRemediationCompletionState({
      targets: remainingTargets,
      currentCameraId: 'cam-file-missing',
      currentQuery: {
        room: 'Pump Room A',
        roiId: 'water-file-missing',
        roiType: 'water_leak',
        issueCode: 'baseline_file_missing'
      }
    }),
    {
      room: 'Pump Room A',
      hasTarget: true,
      resolved: true,
      remainingCount: 2,
      roomCleared: false,
      nextTarget: remainingTargets[0],
      currentTarget: {
        camera_id: 'cam-file-missing',
        camera_name: '',
        roi_id: 'water-file-missing',
        roi_name: '',
        roi_type: 'water_leak',
        issue_code: 'baseline_file_missing',
        issue_label: '基线文件缺失',
        room_name: 'Pump Room A'
      }
    }
  )
})

test('buildWaterAcceptanceRemediationCompletionState reports room clear when no pending targets remain', () => {
  assert.deepEqual(
    waterAcceptanceRouteQuery.buildWaterAcceptanceRemediationCompletionState({
      targets: [],
      currentCameraId: 'cam-file-missing',
      currentQuery: {
        room: 'Pump Room A',
        roiId: 'water-file-missing',
        roiType: 'water_leak',
        issueCode: 'baseline_file_missing'
      }
    }),
    {
      room: 'Pump Room A',
      hasTarget: true,
      resolved: true,
      remainingCount: 0,
      nextTarget: null,
      currentTarget: {
        camera_id: 'cam-file-missing',
        camera_name: '',
        roi_id: 'water-file-missing',
        roi_name: '',
        roi_type: 'water_leak',
        issue_code: 'baseline_file_missing',
        issue_label: '基线文件缺失',
        room_name: 'Pump Room A'
      },
      roomCleared: true
    }
  )
})

test('buildWaterAcceptanceRemediationCompletionState keeps roomCleared false while room targets remain', () => {
  const completionState = waterAcceptanceRouteQuery.buildWaterAcceptanceRemediationCompletionState({
    targets: [
      {
        camera_id: 'cam-missing',
        camera_name: 'pump-missing',
        roi_id: 'water-missing',
        roi_name: 'Drain Missing',
        roi_type: 'water_leak',
        issue_code: 'baseline_missing',
        issue_label: '待采集基线',
        room_name: 'Pump Room A'
      }
    ],
    currentCameraId: 'cam-file-missing',
    currentQuery: {
      room: 'Pump Room A',
      roiId: 'water-file-missing',
      roiType: 'water_leak',
      issueCode: 'baseline_file_missing'
    }
  })

  assert.equal(completionState.roomCleared, false)
})

test('buildWaterAcceptanceRoomRoute strips remediation query state and opens the requested room workflow view', () => {
  assert.equal(typeof waterAcceptanceRouteQuery.buildWaterAcceptanceRoomRoute, 'function')

  assert.deepEqual(
    waterAcceptanceRouteQuery.buildWaterAcceptanceRoomRoute({
      room: 'Pump Room A',
      waterView: 'history',
      extraQuery: {
        debug: '1',
        waterRoom: 'Old Room',
        waterRoi: 'water-a',
        waterRoiType: 'water_leak',
        waterIssue: 'baseline_missing',
        waterFocus: 'roi'
      }
    }),
    {
      path: '/cameras',
      query: {
        debug: '1',
        room: 'Pump Room A',
        waterView: 'history'
      }
    }
  )
})
