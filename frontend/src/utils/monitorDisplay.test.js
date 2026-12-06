import test from 'node:test'
import assert from 'node:assert/strict'

import {
  filterDisplayCameras,
  getDisplayAudioSourceName,
  getDisplayCameraName,
  getDisplayCountText,
  getDisplayLabel,
  getDisplayLocationName,
  getDisplayRoomName,
  getDisplaySensorName,
  isSuppressedCameraForOverview,
  isUnknownDisplayName,
  sortDisplayCameras,
  sortDisplaySensors
} from './monitorDisplay.js'

test('isUnknownDisplayName marks empty and placeholder names as unknown', () => {
  assert.equal(isUnknownDisplayName(''), true)
  assert.equal(isUnknownDisplayName('??????'), true)
  assert.equal(isUnknownDisplayName('  '), true)
  assert.equal(isUnknownDisplayName('配电房东侧摄像头'), false)
})

test('isSuppressedCameraForOverview hides obvious test cameras', () => {
  assert.equal(isSuppressedCameraForOverview({ name: 'site-e2e-camera-20260618105852' }), true)
  assert.equal(isSuppressedCameraForOverview({ name: 'cam', room: '', location: '' }), true)
  assert.equal(isSuppressedCameraForOverview({ name: 'cam', room: 'A01', location: '' }), false)
  assert.equal(isSuppressedCameraForOverview({ name: '配电房摄像头' }), false)
})

test('filterDisplayCameras removes suppressed demo cameras', () => {
  const filtered = filterDisplayCameras([
    { id: '1', name: 'cam', room: '', location: '' },
    { id: '2', name: 'site-e2e-camera-20260618105852', room: 'E2E', location: '' },
    { id: '3', name: '配电房摄像头', room: 'A01', location: '东侧' }
  ])

  assert.deepEqual(filtered.map(item => item.id), ['3'])
})

test('display helpers normalize missing labels for dashboard and watchboard', () => {
  assert.equal(getDisplayCameraName({ name: '????' }), '未命名摄像头')
  assert.equal(getDisplayCameraName({ name: 'cam' }), '未命名摄像头')
  assert.equal(getDisplayCameraName({ name: '水泵房摄像头' }), '水泵房摄像头')
  assert.equal(getDisplaySensorName({ name: '????' }), '未命名传感器')
  assert.equal(getDisplayAudioSourceName({ name: '????' }), '未命名声纹点位')
  assert.equal(getDisplayRoomName(''), '未分组')
  assert.equal(getDisplayRoomName('??????'), '未分组')
  assert.equal(getDisplayRoomName('A01'), 'A01')
  assert.equal(getDisplayLocationName(''), '位置未配置')
  assert.equal(getDisplayLocationName('???'), '位置未配置')
  assert.equal(getDisplayLocationName('东侧墙角'), '东侧墙角')
  assert.equal(getDisplayLabel('????', '待处理问题'), '待处理问题')
})

test('display count text keeps large dashboard counters compact', () => {
  assert.equal(getDisplayCountText(0), '0')
  assert.equal(getDisplayCountText(8), '8')
  assert.equal(getDisplayCountText(100), '99+')
})

test('sortDisplayCameras keeps risky and complete devices ahead of placeholders', () => {
  const sorted = sortDisplayCameras([
    { id: '3', name: '未命名', status: 'online', is_offline_risk: false, room: '', location: '' },
    { id: '1', name: '配电房摄像头', status: 'analyzing', is_offline_risk: true, room: 'A01', location: '东侧' },
    { id: '2', name: '水泵房摄像头', status: 'analyzing', is_offline_risk: false, room: 'B01', location: '西侧' }
  ])

  assert.deepEqual(sorted.map(item => item.id), ['1', '2', '3'])
})

test('sortDisplaySensors keeps risky and complete sensors ahead of placeholders', () => {
  const sorted = sortDisplaySensors([
    { id: '3', name: '温度传感器C', is_offline_risk: false, room: '', location: '' },
    { id: '1', name: '温度传感器A', is_offline_risk: true, room: 'A01', location: '东侧' },
    { id: '2', name: '温度传感器B', is_offline_risk: false, room: 'B01', location: '西侧' }
  ])

  assert.deepEqual(sorted.map(item => item.id), ['1', '2', '3'])
})
