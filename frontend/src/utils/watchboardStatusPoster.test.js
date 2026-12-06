import test from 'node:test'
import assert from 'node:assert/strict'

import {
  buildWatchboardFilterScopeHint,
  buildWatchboardRiskHeadline,
  buildWatchboardPosterState,
  buildWatchboardRiskFilterSummary,
  getWatchboardCameraDetailRoute,
  getWatchboardRiskTypeLabel,
  matchesWatchboardRiskType,
  getCameraSnapshotEmptyText,
  shouldRequestWatchboardSnapshot
} from './watchboardStatusPoster.js'

test('shouldRequestWatchboardSnapshot only requests live snapshots for analyzing cameras', () => {
  assert.equal(shouldRequestWatchboardSnapshot({ status: 'analyzing' }), true)
  assert.equal(shouldRequestWatchboardSnapshot({ status: 'online' }), false)
  assert.equal(shouldRequestWatchboardSnapshot({ status: 'offline' }), false)
})

test('buildWatchboardPosterState returns standby poster content for online non-analyzing cameras', () => {
  const poster = buildWatchboardPosterState(
    {
      name: 'Demo Camera',
      room: 'A01',
      location: 'North Rack',
      status: 'online',
      is_offline_risk: false,
      last_frame_at: null,
      last_analyze_at: null,
      frameReadFailures: 0
    },
    {
      available: false,
      reason: 'camera_not_analyzing'
    }
  )

  assert.equal(poster.tone, 'info')
  assert.equal(poster.statusText, '在线待命')
  assert.equal(poster.reasonText, '当前未处于分析中，暂无实时快照')
  assert.equal(poster.showRiskBadge, false)
  assert.deepEqual(
    poster.metaItems.slice(0, 2).map(({ label, value, isTime }) => ({ label, value, isTime })),
    [
      { label: '房间', value: 'A01', isTime: false },
      { label: '位置', value: 'North Rack', isTime: false }
    ]
  )
})

test('buildWatchboardPosterState marks unavailable analyzing snapshots as warning posters', () => {
  const poster = buildWatchboardPosterState(
    {
      name: 'Live Camera',
      room: '',
      location: '',
      status: 'analyzing',
      is_offline_risk: false,
      last_frame_at: '2026-04-09T08:00:00',
      last_analyze_at: '2026-04-09T08:00:02',
      frame_read_failures: 3
    },
    {
      available: false,
      reason: 'snapshot_unavailable'
    }
  )

  assert.equal(poster.tone, 'warning')
  assert.equal(poster.statusText, '分析中')
  assert.equal(poster.reasonText, '分析链路已启动，但当前未取得快照')
  assert.equal(poster.metaItems.at(-1).label, '读取失败')
  assert.equal(poster.metaItems.at(-1).value, '3 次')
})

test('buildWatchboardPosterState marks offline risks as danger posters', () => {
  const poster = buildWatchboardPosterState(
    {
      name: 'Offline Camera',
      room: 'B02',
      location: '',
      status: 'offline',
      is_offline_risk: true,
      offline_risk_reason: '设备状态为离线',
      last_frame_at: null,
      last_analyze_at: null,
      frame_read_failures: 0
    },
    {
      available: false,
      reason: 'camera_not_analyzing'
    }
  )

  assert.equal(poster.tone, 'danger')
  assert.equal(poster.showRiskBadge, true)
  assert.equal(poster.statusText, '离线')
  assert.equal(poster.riskLabel, '离线风险')
  assert.equal(poster.riskSummary, '设备状态为离线')
})

test('getCameraSnapshotEmptyText returns status-aware guidance', () => {
  assert.equal(getCameraSnapshotEmptyText({ status: 'online', snapshotUnavailable: false }), '当前未启动分析，暂无实时快照')
  assert.equal(getCameraSnapshotEmptyText({ status: 'analyzing', snapshotUnavailable: true }), '分析已启动，正在等待首帧或快照恢复')
  assert.equal(getCameraSnapshotEmptyText({ status: 'error', snapshotUnavailable: true }), '当前摄像头状态异常，暂无实时快照')
})

test('getWatchboardCameraDetailRoute returns the camera detail route object', () => {
  assert.deepEqual(getWatchboardCameraDetailRoute({ id: 'cam-1' }), {
    name: 'CameraDetail',
    params: { id: 'cam-1' }
  })
})

test('buildWatchboardPosterState maps stale frame risk to a focused label', () => {
  const poster = buildWatchboardPosterState(
    {
      id: 'cam-2',
      status: 'analyzing',
      is_offline_risk: true,
      offline_risk_code: 'stale_frame',
      offline_risk_reason: '最后一帧距今超过 30 秒'
    },
    {
      available: false,
      reason: 'snapshot_unavailable'
    }
  )

  assert.equal(poster.riskLabel, '长时间无新帧')
  assert.equal(poster.riskSummary, '最后一帧距今超过 30 秒')
})

test('matchesWatchboardRiskType filters cameras by offline risk code', () => {
  assert.equal(matchesWatchboardRiskType({ offline_risk_code: 'stale_frame' }, 'all'), true)
  assert.equal(matchesWatchboardRiskType({ offline_risk_code: 'stale_frame' }, 'stale_frame'), true)
  assert.equal(matchesWatchboardRiskType({ offline_risk_code: 'error' }, 'stale_frame'), false)
  assert.equal(matchesWatchboardRiskType({ status: 'offline', is_offline_risk: true }, 'offline'), true)
})

test('getWatchboardRiskTypeLabel returns user-facing filter names', () => {
  assert.equal(getWatchboardRiskTypeLabel('all'), '全部风险类型')
  assert.equal(getWatchboardRiskTypeLabel('stale_frame'), '长时间无新帧')
})

test('buildWatchboardRiskFilterSummary omits summary for all risks and formats filtered counts', () => {
  assert.equal(buildWatchboardRiskFilterSummary({ riskType: 'all', filteredCount: 3, totalCount: 3 }), '')
  assert.equal(
    buildWatchboardRiskFilterSummary({ riskType: 'stale_frame', filteredCount: 2, totalCount: 5 }),
    '当前筛选：长时间无新帧 2 / 5'
  )
})

test('buildWatchboardRiskHeadline keeps global totals for all risks and switches to filtered camera counts when narrowed', () => {
  assert.deepEqual(
    buildWatchboardRiskHeadline({ riskType: 'all', filteredCount: 3, totalCount: 5, overallCount: 8 }),
    { label: '失联风险设备', value: '8', meta: '' }
  )
  assert.deepEqual(
    buildWatchboardRiskHeadline({ riskType: 'stale_frame', filteredCount: 2, totalCount: 5, overallCount: 8 }),
    { label: '摄像头风险筛选', value: '2 / 5', meta: '长时间无新帧' }
  )
})

test('buildWatchboardFilterScopeHint is empty for all risks and formats scoped hints for narrowed camera views', () => {
  assert.equal(buildWatchboardFilterScopeHint('all'), '')
  assert.equal(buildWatchboardFilterScopeHint('stale_frame'), '摄像头筛选：长时间无新帧')
})
