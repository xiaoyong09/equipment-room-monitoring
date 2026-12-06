const INDICATOR_COLOR_HSV = {
  green: {
    hsv_lower: [35, 60, 60],
    hsv_upper: [95, 255, 255]
  },
  red: {
    hsv_lower: [0, 80, 60],
    hsv_upper: [10, 255, 255]
  },
  yellow: {
    hsv_lower: [15, 80, 70],
    hsv_upper: [40, 255, 255]
  },
  blue: {
    hsv_lower: [95, 70, 60],
    hsv_upper: [130, 255, 255]
  },
  white: {
    hsv_lower: [0, 0, 160],
    hsv_upper: [179, 60, 255]
  }
}

const SWITCH_STATE_PRESETS = {
  auto_manual: [
    { code: 'auto', label: '自动', angle: 90 },
    { code: 'manual', label: '手动', angle: 270 }
  ],
  auto_manual_stop: [
    { code: 'auto', label: '自动', angle: 90 },
    { code: 'manual', label: '手动', angle: 270 },
    { code: 'stop', label: '停止', angle: 180 }
  ],
  open_close: [
    { code: 'open', label: '开', angle: 90 },
    { code: 'close', label: '关', angle: 270 }
  ]
}

const FIELD_CALIBRATION_PROFILES = {
  indicator: {
    signalRole: 'run',
    activeColor: 'green',
    normalState: 'on',
    alarmSeverity: 'warning',
    brightnessMin: 40
  },
  meter: {
    meterForm: 'analog',
    unit: '',
    scaleMin: 0,
    scaleMax: 100,
    normalMin: 20,
    normalMax: 80,
    alarmLow: 20,
    alarmHigh: 80,
    displayPrecision: 1,
    angleMin: 45,
    angleMax: 315,
    pointerProfile: 'legacy_farthest_point',
    digitalBackend: 'opencv_digit',
    requireDecimalPoint: false
  },
  switch: {
    statePreset: 'auto_manual_stop',
    normalState: 'auto',
    alarmSeverity: 'warning',
    labelHint: ''
  },
  water_leak: {
    diffThreshold: 20,
    changeRatioThreshold: 0.12,
    alarmSeverity: 'critical'
  }
}

function toNumber(value, fallback = 0) {
  const parsed = Number(value)
  return Number.isFinite(parsed) ? parsed : fallback
}

function firstDefined(...values) {
  return values.find(value => value !== undefined && value !== null && value !== '')
}

function cloneStates(states = []) {
  return states.map(state => ({ ...state }))
}

function sameHsvRange(roi = {}, preset = {}) {
  return Array.isArray(roi.hsv_lower)
    && Array.isArray(roi.hsv_upper)
    && roi.hsv_lower.join(',') === preset.hsv_lower.join(',')
    && roi.hsv_upper.join(',') === preset.hsv_upper.join(',')
}

function resolveIndicatorColor(roi = {}, fallback = 'green') {
  const versionMatch = String(roi.calibration_version || '').match(/^field-color:(green|red|yellow|blue|white)$/)
  if (versionMatch) return versionMatch[1]
  const exact = Object.keys(INDICATOR_COLOR_HSV).find(color => sameHsvRange(roi, INDICATOR_COLOR_HSV[color]))
  if (exact) return exact
  if (!Array.isArray(roi.hsv_lower) || !Array.isArray(roi.hsv_upper)) return fallback
  const [lowH, lowS] = roi.hsv_lower.map(Number)
  const [highH, highS] = roi.hsv_upper.map(Number)
  if (highS < 60) return 'white'
  if (lowS < 40) return fallback
  const hue = (lowH + ((highH - lowH + 180) % 180) / 2) % 180
  if (hue <= 12 || hue >= 170) return 'red'
  if (hue >= 15 && hue < 40) return 'yellow'
  if (hue >= 40 && hue < 95) return 'green'
  if (hue >= 95 && hue <= 130) return 'blue'
  return fallback
}

export function getFieldCalibrationProfile(roiKind = 'indicator') {
  return { ...(FIELD_CALIBRATION_PROFILES[roiKind] || FIELD_CALIBRATION_PROFILES.indicator) }
}

export function buildFieldCalibrationDraft(roiKind = 'indicator', roi = {}) {
  const profile = getFieldCalibrationProfile(roiKind)
  if (roiKind === 'indicator') {
    return {
      ...profile,
      name: roi.name || '',
      signalRole: !roi.on_meaning || (roi.on_meaning === '运行' && roi.off_meaning === '停止') ? 'run'
        : roi.on_meaning === '故障' && roi.off_meaning === '正常' ? 'fault' : 'custom',
      onMeaning: roi.on_meaning || '运行',
      offMeaning: roi.off_meaning || '停止',
      blinkMeaning: roi.blink_meaning || '状态闪烁',
      activeColor: resolveIndicatorColor(roi, profile.activeColor),
      normalState: roi.normal_state || profile.normalState,
      alarmSeverity: roi.alarm_severity || profile.alarmSeverity,
      brightnessMin: toNumber(roi.brightness_min, profile.brightnessMin),
      brightnessOnThreshold: toNumber(firstDefined(roi.brightness_on_threshold, roi.brightness_min), profile.brightnessMin),
      brightnessOffThreshold: toNumber(firstDefined(roi.brightness_off_threshold, roi.brightness_min), profile.brightnessMin)
    }
  }

  if (roiKind === 'meter') {
    return {
      ...profile,
      name: roi.name || '',
      meterForm: roi.meter_type || profile.meterForm,
      unit: roi.unit || profile.unit,
      scaleMin: toNumber(roi.scale_min, profile.scaleMin),
      scaleMax: toNumber(roi.scale_max, profile.scaleMax),
      normalMin: toNumber(firstDefined(roi.normal_min, roi.threshold_min), profile.normalMin),
      normalMax: toNumber(firstDefined(roi.normal_max, roi.threshold_max), profile.normalMax),
      alarmLow: toNumber(firstDefined(roi.threshold_min, roi.warning_min), profile.alarmLow),
      alarmHigh: toNumber(firstDefined(roi.threshold_max, roi.warning_max), profile.alarmHigh),
      displayPrecision: toNumber(roi.display_precision, profile.displayPrecision),
      angleMin: toNumber(roi.angle_min, profile.angleMin),
      angleMax: toNumber(roi.angle_max, profile.angleMax),
      pointerProfile: roi.pointer_backend || profile.pointerProfile,
      digitalBackend: roi.ocr_backend || profile.digitalBackend,
      requireDecimalPoint: Boolean(roi.digital_require_decimal_point)
    }
  }

  if (roiKind === 'switch') {
    return {
      ...profile,
      name: roi.name || '',
      normalState: roi.normal_state || profile.normalState,
      alarmSeverity: roi.alarm_severity || profile.alarmSeverity,
      labelHint: roi.label_hint || profile.labelHint
    }
  }

  if (roiKind === 'water_leak') {
    return {
      ...profile,
      name: roi.name || '',
      diffThreshold: toNumber(roi.diff_threshold, profile.diffThreshold),
      changeRatioThreshold: toNumber(roi.change_ratio_threshold, profile.changeRatioThreshold),
      alarmSeverity: roi.alarm_severity || profile.alarmSeverity
    }
  }

  return { ...profile, name: roi.name || '' }
}

export function applyFieldCalibrationToRoi(roi = {}, roiKind = 'indicator', draft = {}) {
  const next = { ...roi }
  const name = String(draft.name || '').trim()
  if (name) {
    next.name = name
  }

  if (roiKind === 'indicator') {
    const hsv = INDICATOR_COLOR_HSV[draft.activeColor] || INDICATOR_COLOR_HSV.green
    next.hsv_lower = [...hsv.hsv_lower]
    next.hsv_upper = [...hsv.hsv_upper]
    // A color preset configures parameters; only sample calibration supplies
    // empirical HSV evidence. Do not inherit a previous calibration claim.
    next.hsv_calibrated = false
    next.calibration_version = `field-color:${draft.activeColor || 'green'}`
    next.calibrated_by = ''
    next.calibrated_at = ''
    next.calibration_proposal_id = ''
    next.calibration_replay_report_path = ''
    next.brightness_min = toNumber(draft.brightnessMin, 40)
    next.brightness_on_threshold = toNumber(draft.brightnessOnThreshold, next.brightness_min)
    next.brightness_off_threshold = toNumber(draft.brightnessOffThreshold, next.brightness_min)
    next.normal_state = draft.normalState || 'on'
    next.alarm_severity = draft.alarmSeverity || 'warning'
    next.on_meaning = draft.signalRole === 'custom' ? draft.onMeaning : draft.signalRole === 'fault' ? '故障' : '运行'
    next.off_meaning = draft.signalRole === 'custom' ? draft.offMeaning : draft.signalRole === 'fault' ? '正常' : '停止'
    next.blink_meaning = draft.signalRole === 'custom' ? draft.blinkMeaning : draft.signalRole === 'fault' ? '故障闪烁' : '状态闪烁'
    next.blink_enabled = Boolean(roi.blink_enabled || next.normal_state === 'blink')
  } else if (roiKind === 'meter') {
    next.meter_type = draft.meterForm || 'analog'
    next.unit = draft.unit || ''
    next.scale_min = toNumber(draft.scaleMin, 0)
    next.scale_max = toNumber(draft.scaleMax, 100)
    next.normal_min = toNumber(draft.normalMin, next.scale_min)
    next.normal_max = toNumber(draft.normalMax, next.scale_max)
    next.threshold_min = toNumber(draft.alarmLow, next.normal_min)
    next.threshold_max = toNumber(draft.alarmHigh, next.normal_max)
    next.display_precision = toNumber(draft.displayPrecision, 1)
    if (next.meter_type === 'digital') {
      next.ocr_enabled = true
      next.ocr_backend = draft.digitalBackend || 'opencv_digit'
      next.digital_require_decimal_point = Boolean(draft.requireDecimalPoint)
      next.digital_display_crop_x = toNumber(next.digital_display_crop_x, 0)
      next.digital_display_crop_y = toNumber(next.digital_display_crop_y, 0)
      next.digital_display_crop_width = toNumber(next.digital_display_crop_width, 1)
      next.digital_display_crop_height = toNumber(next.digital_display_crop_height, 1)
    } else {
      next.pointer_backend = draft.pointerProfile || 'legacy_farthest_point'
      next.angle_min = toNumber(draft.angleMin, 45)
      next.angle_max = toNumber(draft.angleMax, 315)
      next.ocr_enabled = false
    }
    if (['meter_type', 'unit', 'scale_min', 'scale_max', 'angle_min', 'angle_max', 'pointer_backend']
      .some(key => next[key] !== roi[key])) {
      next.angle_calibration_points = []
      next.angle_calibration_origin = null
      next.angle_calibration_outside_policy = 'clamp'
    }
  } else if (roiKind === 'switch') {
    next.switch_type = 'selector'
    next.detect_mode = 'angle'
    next.states = cloneStates(SWITCH_STATE_PRESETS[draft.statePreset] || SWITCH_STATE_PRESETS.auto_manual_stop)
    next.normal_state = draft.normalState || next.states[0]?.code || ''
    next.alarm_severity = draft.alarmSeverity || 'warning'
    next.label_hint = draft.labelHint || ''
  } else if (roiKind === 'water_leak') {
    next.diff_threshold = toNumber(draft.diffThreshold, 20)
    next.change_ratio_threshold = toNumber(draft.changeRatioThreshold, 0.12)
    next.alarm_severity = draft.alarmSeverity || 'critical'
  }

  return next
}

export function buildFieldCalibrationChecklist(roiKind = 'indicator', draft = {}) {
  const items = [
    {
      key: 'name',
      label: '命名(可选)',
      ok: true
    }
  ]

  if (roiKind === 'meter') {
    items.push(
      { key: 'scale', label: '量程', ok: toNumber(draft.scaleMax, 0) > toNumber(draft.scaleMin, 0) },
      { key: 'normal', label: '正常范围', ok: toNumber(draft.normalMax, 0) >= toNumber(draft.normalMin, 0) },
      { key: 'alarm', label: '报警阈值', ok: toNumber(draft.alarmHigh, 0) >= toNumber(draft.alarmLow, 0) }
    )
    if (draft.meterForm !== 'digital') {
      items.push({
        key: 'angle',
        label: '起止角',
        ok: Number.isFinite(Number(draft.angleMin))
          && Number.isFinite(Number(draft.angleMax))
          && Number(draft.angleMin) !== Number(draft.angleMax)
      })
    }
  } else if (roiKind === 'switch') {
    const states = SWITCH_STATE_PRESETS[draft.statePreset] || []
    items.push({ key: 'states', label: '档位', ok: states.length >= 2 })
  } else if (roiKind === 'water_leak') {
    items.push({ key: 'threshold', label: '变化阈值', ok: toNumber(draft.changeRatioThreshold, 0) > 0 })
  } else {
    items.push({ key: 'color', label: '颜色', ok: Boolean(INDICATOR_COLOR_HSV[draft.activeColor]) })
  }

  return {
    ok: items.every(item => item.ok),
    items
  }
}
