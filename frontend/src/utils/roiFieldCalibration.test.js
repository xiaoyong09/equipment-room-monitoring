import test from 'node:test'
import assert from 'node:assert/strict'

import {
  applyFieldCalibrationToRoi,
  buildFieldCalibrationChecklist,
  buildFieldCalibrationDraft
} from './roiFieldCalibration.js'

test('field calibration applies indicator color and meanings', () => {
  const draft = buildFieldCalibrationDraft('indicator', {
    id: 'indicator-1',
    name: '运行灯'
  })
  draft.activeColor = 'green'
  draft.signalRole = 'run'
  draft.normalState = 'on'

  const roi = applyFieldCalibrationToRoi({ id: 'indicator-1' }, 'indicator', draft)

  assert.deepEqual(roi.hsv_lower, [35, 60, 60])
  assert.deepEqual(roi.hsv_upper, [95, 255, 255])
  assert.equal(roi.normal_state, 'on')
  assert.equal(roi.on_meaning, '运行')
  assert.equal(roi.off_meaning, '停止')
})

test('field calibration restores saved indicator color and dual-state thresholds', () => {
  for (const [color, lower, upper] of [
    ['yellow', [15, 80, 70], [40, 255, 255]],
    ['red', [0, 80, 60], [10, 255, 255]],
    ['white', [0, 0, 160], [179, 60, 255]]
  ]) {
    const draft = buildFieldCalibrationDraft('indicator', {
      calibration_version: `field-color:${color}`,
      hsv_lower: lower,
      hsv_upper: upper,
      brightness_min: 90,
      brightness_on_threshold: 150,
      brightness_off_threshold: 95
    })

    assert.equal(draft.activeColor, color)
    assert.equal(draft.brightnessOnThreshold, 150)
    assert.equal(draft.brightnessOffThreshold, 95)

    const saved = applyFieldCalibrationToRoi({}, 'indicator', draft)
    assert.equal(saved.brightness_on_threshold, 150)
    assert.equal(saved.brightness_off_threshold, 95)
  }
})

test('field calibration infers indicator color from saved HSV when version is absent', () => {
  const draft = buildFieldCalibrationDraft('indicator', {
    hsv_lower: [15, 80, 70],
    hsv_upper: [40, 255, 255]
  })

  assert.equal(draft.activeColor, 'yellow')
})

test('field calibration applies digital meter constraints', () => {
  const draft = buildFieldCalibrationDraft('meter', {})
  draft.name = '出水压力'
  draft.meterForm = 'digital'
  draft.unit = 'MPa'
  draft.scaleMin = 0
  draft.scaleMax = 2.5
  draft.normalMin = 0.3
  draft.normalMax = 1.8
  draft.alarmLow = 0.2
  draft.alarmHigh = 2.0
  draft.digitalBackend = 'red_led_segment_field_v2'
  draft.requireDecimalPoint = true

  const roi = applyFieldCalibrationToRoi({ id: 'meter-1' }, 'meter', draft)

  assert.equal(roi.name, '出水压力')
  assert.equal(roi.meter_type, 'digital')
  assert.equal(roi.unit, 'MPa')
  assert.equal(roi.threshold_min, 0.2)
  assert.equal(roi.threshold_max, 2)
  assert.equal(roi.ocr_enabled, true)
  assert.equal(roi.ocr_backend, 'red_led_segment_field_v2')
  assert.equal(roi.digital_require_decimal_point, true)
})

test('field calibration applies switch preset states', () => {
  const draft = buildFieldCalibrationDraft('switch', {})
  draft.name = '模式旋钮'
  draft.statePreset = 'auto_manual_stop'
  draft.normalState = 'auto'

  const roi = applyFieldCalibrationToRoi({ id: 'switch-1' }, 'switch', draft)

  assert.equal(roi.name, '模式旋钮')
  assert.equal(roi.states.length, 3)
  assert.deepEqual(roi.states.map(item => item.code), ['auto', 'manual', 'stop'])
  assert.equal(roi.normal_state, 'auto')
  assert.equal(roi.detect_mode, 'angle')
})

test('field calibration checklist flags invalid meter range', () => {
  const draft = buildFieldCalibrationDraft('meter', {})
  draft.name = '电流'
  draft.scaleMin = 100
  draft.scaleMax = 0

  const checklist = buildFieldCalibrationChecklist('meter', draft)

  assert.equal(checklist.ok, false)
  assert.equal(checklist.items.find(item => item.key === 'scale').ok, false)
})

test('editing a fault lamp preserves its signal role and blinking requirement', () => {
  const original = { id: 'fault', on_meaning: '故障', off_meaning: '正常', blink_enabled: true }
  const draft = buildFieldCalibrationDraft('indicator', original)
  assert.equal(draft.signalRole, 'fault')
  const updated = applyFieldCalibrationToRoi(original, 'indicator', draft)
  assert.equal(updated.on_meaning, '故障')
  assert.equal(updated.off_meaning, '正常')
  assert.equal(updated.blink_enabled, true)
})

test('custom signal meanings survive parameter editing without claiming sample calibration', () => {
  const original = { on_meaning: '高温报警', off_meaning: '温度正常', blink_meaning: '传感器故障',
    hsv_calibrated: true, calibration_proposal_id: 'old-camera', calibrated_by: 'old-operator' }
  const draft = buildFieldCalibrationDraft('indicator', original)
  assert.equal(draft.signalRole, 'custom')
  const updated = applyFieldCalibrationToRoi(original, 'indicator', draft)
  assert.equal(updated.on_meaning, '高温报警')
  assert.equal(updated.off_meaning, '温度正常')
  assert.equal(updated.blink_meaning, '传感器故障')
  assert.equal(updated.hsv_calibrated, false)
  assert.equal(updated.calibration_proposal_id, '')
  assert.equal(updated.calibrated_by, '')
})

test('changing meter range clears an earlier sample mapping', () => {
  const roi = { id: 'meter', meter_type: 'analog', unit: 'MPa', scale_min: 0, scale_max: 10,
    angle_min: 0, angle_max: 180, pointer_backend: 'line_pointer', angle_calibration_origin: 350,
    angle_calibration_outside_policy: 'unavailable', angle_calibration_points: [{ angle: 350, value: 0 }, { angle: 450, value: 10 }] }
  const draft = buildFieldCalibrationDraft('meter', roi)
  const unchanged = applyFieldCalibrationToRoi(roi, 'meter', draft)
  assert.equal(unchanged.angle_calibration_outside_policy, 'unavailable')
  draft.scaleMax = 2.5
  const changed = applyFieldCalibrationToRoi(roi, 'meter', draft)
  assert.equal(changed.angle_calibration_origin, null)
  assert.equal(changed.angle_calibration_outside_policy, 'clamp')
  assert.deepEqual(changed.angle_calibration_points, [])
})

test('sample-fitted HSV restores wrapped red and tight green instead of changing lamp colour', () => {
  const red = buildFieldCalibrationDraft('indicator', { hsv_lower: [175, 220, 100], hsv_upper: [5, 255, 255] })
  assert.equal(red.activeColor, 'red')
  const green = buildFieldCalibrationDraft('indicator', { hsv_lower: [56, 220, 100], hsv_upper: [64, 255, 255] })
  assert.equal(green.activeColor, 'green')
})
