import assert from 'node:assert/strict'
import test from 'node:test'

import {
  filterAlarmEvidence,
  getAlarmAudioEmptyText,
  getAlarmSnapshotEmptyText,
  getNotificationStatusText,
  getWorkOrderPriorityText,
  getWorkOrderStatusText,
  normalizeAlarmDetail
} from './alarmDetail.js'

test('normalizeAlarmDetail fills missing sections with stable defaults', () => {
  const detail = normalizeAlarmDetail()

  assert.deepEqual(detail.alarm, {})
  assert.equal(detail.workOrder, null)
  assert.deepEqual(detail.notifications, [])
})

test('filterAlarmEvidence filters evidence by type and keyword', () => {
  const evidence = [
    { type: 'snapshot', label: '现场抓拍', note: 'A01 机房', uri: '/api/a', captured_by: 'shift-a' },
    { type: 'photo', label: '处置照片', note: 'already resolved', uri: '/api/b', captured_by: 'shift-b' },
    { type: 'note', label: '复盘备注', note: '巡检记录', uri: '', captured_by: 'qa-user', metadata: { source: 'review-panel' } }
  ]

  assert.deepEqual(filterAlarmEvidence(evidence, { type: 'photo' }), [evidence[1]])
  assert.deepEqual(filterAlarmEvidence(evidence, { keyword: 'review-panel' }), [evidence[2]])
  assert.deepEqual(filterAlarmEvidence(evidence, { keyword: 'A01' }), [evidence[0]])
})

test('getAlarmSnapshotEmptyText explains missing captured snapshots', () => {
  assert.equal(
    getAlarmSnapshotEmptyText({ alarm: { data: { snapshot_status: 'snapshot_unavailable' } } }),
    '报警已生成，但当时未能保留现场快照。'
  )
  assert.equal(
    getAlarmSnapshotEmptyText({ alarm: { source_type: 'sensor', data: { snapshot_status: 'not_camera' } } }),
    '该报警来源不提供现场图片。'
  )
})

test('getAlarmAudioEmptyText explains when alarm audio is unavailable', () => {
  assert.equal(
    getAlarmAudioEmptyText({ alarm: { alarm_type: 'sensor_offline' } }),
    '该报警类型暂不提供录音证据。'
  )
  assert.equal(
    getAlarmAudioEmptyText({ alarm: { alarm_type: 'sound_anomaly', data: { audio_clip_status: 'unavailable' } } }),
    '该次声音告警未留存到可回放录音，请检查音频流和监测任务状态。'
  )
})

test('getNotificationStatusText maps delivery states to stable labels', () => {
  assert.equal(getNotificationStatusText('sent'), '已送达')
  assert.equal(getNotificationStatusText('failed'), '发送失败')
  assert.equal(getNotificationStatusText('skipped'), '已跳过')
  assert.equal(getNotificationStatusText('unknown'), '待发送')
})

test('work order helpers map common status and priority values to Chinese text', () => {
  assert.equal(getWorkOrderStatusText('open'), '待处理')
  assert.equal(getWorkOrderStatusText('in_progress'), '处理中')
  assert.equal(getWorkOrderStatusText('resolved'), '已解决')
  assert.equal(getWorkOrderStatusText('closed'), '已关闭')
  assert.equal(getWorkOrderPriorityText('critical'), '严重')
  assert.equal(getWorkOrderPriorityText('warning'), '警告')
  assert.equal(getWorkOrderPriorityText('info'), '提示')
})
