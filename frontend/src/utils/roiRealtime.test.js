import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { preserveMeterAdvancedConfig, digitalMeterFieldsIssue } from './digitalMeterFields.js'
import { projectRoiForDisplay, mergeRoiResultReceipt } from './roiFreshness.js'
import { buildCabinetTemplateBinding, filterCabinetTemplates, formatCabinetTemplateLabel, normalizeCabinetIdentity, pruneCabinetTemplateBindings } from './cabinetIdentity.js'

import {
  CABINET_TEMPLATE_CATEGORY_OPTIONS,
  buildDefaultAlarmRule,
  buildRoiCalibrationSummary,
  buildRoiWizardSteps,
  buildCameraDetailRoiList,
  buildCameraDetailPollingPlan,
  buildCameraDetailRoiPayload,
  buildCabinetRoiTemplateDraft,
  buildCustomCabinetTemplateApplyPreview,
  buildTemplateCalibrationChecklist,
  buildTemplateCalibrationSaveState,
  buildRecommendedCabinetAlarmRule,
  buildCabinetAlarmRuleCoverage,
  applyCabinetTemplateAlarmRulesToRois,
  buildRoiAlarmRuleCopyResultSummary,
  buildRoiAlarmRuleCopyTargetGroups,
  buildRoiAlarmRuleCopyManualMappingRows,
  buildRoiAlarmRuleCopyTargetRoiOptions,
  serializeRoiAlarmRuleCopyMappings,
  buildCustomCabinetRoiTemplate,
  buildCustomCabinetRoiTemplateDraft,
  buildUnreadableCabinetAlarmRule,
  buildSceneConfigPatch,
  findCameraDetailRoiById,
  getCabinetIndicatorPreset,
  getCabinetMeterPreset,
  applyCabinetMeterPreset,
  getMeterDigitalOcrBackendGuide,
  getMeterDigitalOcrBackendOptions,
  getMeterPointerArchetypeOptions,
  buildAnalogMeterScaleCalibrationPoints,
  buildAnalogMeterScaleCalibrationPreview,
  summarizeAnalogMeterScaleCalibration,
  exportMeterPointerArchetypeTemplate,
  getMeterPointerBackendOptions,
  getMeterPointerBackendGuide,
  applyMeterDigitalOcrRecommendation,
  applyMeterPointerBackendRecommendation,
  deleteCustomCabinetRoiTemplate,
  exportCustomCabinetRoiTemplates,
  importCustomCabinetRoiTemplates,
  loadCustomCabinetRoiTemplates,
  parseCustomCabinetRoiTemplateImport,
  saveCustomCabinetRoiTemplate,
  validateCameraDetailRoiPayloads,
  shouldFetchCameraRuntime,
  MONITOR_REALTIME_EVENT,
  formatThresholdRange,
  getCameraDetailRoiListEmptyText,
  getCameraDetailRoiRuntimeEmptyText,
  formatRoiValue,
  getAlarmRoiSummary,
  isCameraDetailNotFoundError,
  getSeverityBorderColor,
  getRoiRuntimeHint,
  getWaterLeakBaselineActionText,
  getWaterLeakBaselineText,
  maskStreamCredential,
  normalizeAlarmRules,
  getSwitchStatePreset,
  sortRoiResults,
  summarizeRoiSaveResults
} from './roiRealtime.js'
import * as roiRealtime from './roiRealtime.js'

function createMemoryStorage(initial = {}) {
  const store = new Map(Object.entries(initial))
  return {
    getItem(key) {
      return store.has(key) ? store.get(key) : null
    },
    setItem(key, value) {
      store.set(key, String(value))
    },
    removeItem(key) {
      store.delete(key)
    }
  }
}

test('camera detail testing page keeps operator-facing ROI workflow copy in Chinese', () => {
  const source = readFileSync(new URL('../views/CameraDetail.vue', import.meta.url), 'utf8')
  const blockedEnglishPhrases = [
    'Copy Alarm Rules',
    'Copy ROI Profile',
    'Import Custom ROI Template',
    'Export Custom ROI Template',
    'Failed to save custom ROI template.',
    'No shared cabinet ROI templates found.',
    'Synced ',
    'Failed to save reliability config.',
    'Failed to save scene template.',
    'Failed to save ROI configuration.',
    'Failed to start ROI preview.',
    'Failed to load annotation projects.',
    'Failed to load copy targets.',
    'Select at least one target camera.',
    'Copied ROI profile to ',
    'Analysis started.',
    'Analysis stopped.',
    'Needs Calibration',
    'Rules Ready',
    'Too Dark',
    'Baseline file missing',
    'Confirmed'
  ]

  for (const phrase of blockedEnglishPhrases) {
    assert.equal(source.includes(phrase), false, `CameraDetail.vue still exposes English text: ${phrase}`)
  }
  assert.match(source, /复制报警规则/)
  assert.match(source, /导入自定义 ROI 模板/)
  assert.match(source, /至少选择一台目标摄像头/)
  assert.match(source, /查看模板 JSON/)
  assert.match(source, /复制模板 JSON/)
})

test('core testing pages keep common operator-facing labels in Chinese', () => {
  const viewPaths = [
    '../views/Dashboard.vue',
    '../views/Cameras.vue',
    '../views/Settings.vue',
    '../views/Sensors.vue',
    '../views/AudioSources.vue',
    '../views/Watchboard.vue',
    '../views/SystemHealth.vue',
    '../views/StartupWizard.vue'
  ]
  const source = viewPaths
    .map(path => readFileSync(new URL(path, import.meta.url), 'utf8'))
    .join('\n')
  const blockedEnglishPhrases = [
    'Pending Alarms',
    'Service Uptime',
    'System Health',
    'Risk Cameras',
    'No recent alarms',
    'Water Acceptance',
    'No water-risk rooms',
    'Water Leak Commissioning Summary',
    'Build Acceptance Report',
    'Water Leak Acceptance Report',
    'Saved Water Acceptance Reports',
    'Delete this saved report?',
    'Visual Model',
    'Active Model',
    'No registered visual models.',
    'Export Dataset',
    'Latest Dataset',
    'Dispatch Contacts',
    'Dispatch Rules',
    'WeChat (Reserved)',
    'Enable WeChat',
    'Water Report Keep',
    'Collection:',
    'Guidance:',
    'Operations Watchboard',
    "row.ok ? 'OK' : 'FAIL'",
    '{{ card.camera.status }}',
    '{{ room.report_status }}',
    '{{ room.acceptance_state }}',
    '{{ row.overall_status }}'
  ]

  for (const phrase of blockedEnglishPhrases) {
    assert.equal(source.includes(phrase), false, `Operator page still exposes English text: ${phrase}`)
  }
})

test('audio monitoring page and navigation keep field workflow copy in Chinese', () => {
  const pageSource = readFileSync(new URL('../views/AudioSources.vue', import.meta.url), 'utf8')
  const appSource = readFileSync(new URL('../App.vue', import.meta.url), 'utf8')
  const routerSource = readFileSync(new URL('../router/index.js', import.meta.url), 'utf8')

  for (const phrase of [
    'Audio Monitoring',
    'Sound Anomaly',
    'Test Stream',
    'Baseline',
    'Linked Camera',
    'Create Audio Source'
  ]) {
    assert.equal(pageSource.includes(phrase), false, `AudioSources.vue still exposes English text: ${phrase}`)
  }

  assert.match(pageSource, /声纹监测/)
  assert.match(pageSource, /音频流检测/)
  assert.match(pageSource, /采集正常声音/)
  assert.match(pageSource, /训练声纹模型/)
  assert.match(pageSource, /离线样本验证/)
  assert.match(pageSource, /生成示例样本/)
  assert.match(pageSource, /一键离线验证/)
  assert.match(pageSource, /验证正常样本/)
  assert.match(pageSource, /正常样本复测结果/)
  assert.match(pageSource, /正常样本路径/)
  assert.match(pageSource, /异常样本路径/)
  assert.match(pageSource, /生成验证报告/)
  assert.match(pageSource, /报告预览/)
  assert.match(pageSource, /开始监测/)
  assert.match(pageSource, /停止监测/)
  assert.match(pageSource, /正常基线/)
  assert.match(pageSource, /联动摄像头/)
  assert.match(appSource, /声纹监测/)
  assert.match(routerSource, /\/audio-sources/)
})

test('app shell keeps AI tools navigation routes visible for field operators', () => {
  const appSource = readFileSync(new URL('../App.vue', import.meta.url), 'utf8')
  const routerSource = readFileSync(new URL('../router/index.js', import.meta.url), 'utf8')

  assert.match(appSource, /\/audio-sources/)
  assert.match(appSource, /\/annotations/)
  assert.match(routerSource, /name:\s*'AudioSources'/)
  assert.match(routerSource, /name:\s*'AnnotationWorkspace'/)
})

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

test('buildCameraDetailRoiList can surface mixed ROI types when show all is enabled', () => {
  const items = buildCameraDetailRoiList({
    kind: 'indicator',
    showAll: true,
    indicators: [{ id: 'indicator-1', name: 'Run Lamp' }],
    meters: [{ id: 'meter-1', name: 'Current Meter' }],
    waterLeakRois: [{ id: 'water-1', name: 'Pump Floor' }]
  })

  assert.deepEqual(
    items.map(item => [item.id, item.roi_type]),
    [
      ['indicator-1', 'indicator'],
      ['meter-1', 'meter'],
      ['water-1', 'water_leak']
    ]
  )
})

test('findCameraDetailRoiById locates the owning ROI collection entry', () => {
  const match = findCameraDetailRoiById({
    roiId: 'water-1',
    indicators: [{ id: 'indicator-1', name: 'Run Lamp' }],
    waterLeakRois: [{ id: 'water-1', name: 'Pump Floor' }]
  })

  assert.deepEqual(match, {
    roi: { id: 'water-1', name: 'Pump Floor' },
    roi_type: 'water_leak'
  })
})

test('getCameraDetailRoiListEmptyText explains when only other ROI types exist', () => {
  assert.match(
    getCameraDetailRoiListEmptyText({
      kind: 'water_leak',
      showAll: false,
      totalCount: 2,
      scopedCount: 0
    }),
    /显示全部/
  )
})

test('getCameraDetailRoiRuntimeEmptyText explains why runtime is empty', () => {
  assert.equal(
    getCameraDetailRoiRuntimeEmptyText({
      status: 'offline',
      roiCount: 1
    }),
    '请启动分析后查看 ROI 实时数据。'
  )
  assert.match(
    getCameraDetailRoiRuntimeEmptyText({
      status: 'analyzing',
      roiCount: 0
    }),
    /新增 ROI/
  )
})

test('formatThresholdRange formats min and max bounds', () => {
  assert.equal(formatThresholdRange({ threshold_min: 10, threshold_max: 80 }), '10 - 80')
  assert.equal(formatThresholdRange({ threshold_min: 10, threshold_max: null }), '>= 10')
  assert.equal(formatThresholdRange({ threshold_min: null, threshold_max: 80 }), '<= 80')
})

test('formatRoiValue uses display value and precision from runtime metadata', () => {
  assert.equal(formatRoiValue({ value: 1.179, display_precision: 3 }), '1.179')
  assert.equal(formatRoiValue({ value: 4, display_value: '4.000' }), '4.000')
  assert.equal(formatRoiValue({ value: null }), '-')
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
    severity: 'error',
    expected: '',
    qualityStatus: ''
  })
})

test('getAlarmRoiSummary prefers semantic display values and normal state labels', () => {
  const summary = getAlarmRoiSummary({
    data: {
      roi: {
        roi_name: '地面积水点',
        display_value: '积水（25.0%）',
        normal_state_label: '干燥',
        quality_status: 'normal',
        severity: 'error'
      }
    }
  })

  assert.deepEqual(summary, {
    name: '地面积水点',
    value: '积水（25.0%）',
    threshold: '-',
    severity: 'error',
    expected: '干燥',
    qualityStatus: 'normal'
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
    pollStats: true,
    pauseSnapshot: false,
    snapshotIntervalMs: 2000,
    runtimeIntervalMs: 3000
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
    pollStats: false,
    pauseSnapshot: false,
    snapshotIntervalMs: 2000,
    runtimeIntervalMs: 3000
  })
})

test('buildCameraDetailPollingPlan pauses snapshots while drawing or editing ROI', () => {
  const plan = buildCameraDetailPollingPlan({
    status: 'analyzing',
    visible: true,
    snapshotUnavailable: false,
    statsUnavailable: false,
    drawMode: true,
    editingRoi: true
  })

  assert.deepEqual(plan, {
    shouldPoll: true,
    pollSnapshot: false,
    pollStats: true,
    pauseSnapshot: true,
    snapshotIntervalMs: 2000,
    runtimeIntervalMs: 3000
  })
})

test('buildCameraDetailPollingPlan keeps runtime polling during ROI preview without snapshot churn', () => {
  const plan = buildCameraDetailPollingPlan({
    status: 'analyzing',
    visible: true,
    snapshotUnavailable: false,
    statsUnavailable: false,
    previewActive: true
  })

  assert.deepEqual(plan, {
    shouldPoll: true,
    pollSnapshot: false,
    pollStats: true,
    pauseSnapshot: true,
    snapshotIntervalMs: 2000,
    runtimeIntervalMs: 1500
  })
})

test('buildSceneConfigPatch keeps only scene template fields', () => {
  assert.deepEqual(
    buildSceneConfigPatch({
      scene_name: 'A01进线柜',
      cabinet_name: '1号低压进线柜',
      primary_task: 'cabinet-status',
      cabinet_template_category: 'pump_control',
      room_type: 'power_distribution',
      risk_profile: 'fire_smoke_intrusion',
      scene_notes: '聚焦转换开关',
      ignored: 'x'
    }),
    {
      scene_name: 'A01进线柜',
      cabinet_name: '1号低压进线柜',
      primary_task: 'cabinet-status',
      cabinet_template_category: 'pump_control',
      room_type: 'power_distribution',
      risk_profile: 'fire_smoke_intrusion',
      scene_notes: '聚焦转换开关'
    }
  )
})

test('cabinet template category options cover field-selectable shared template groups', () => {
  assert.deepEqual(
    CABINET_TEMPLATE_CATEGORY_OPTIONS.map(item => item.value),
    [
      'generic_control',
      'power_distribution',
      'pump_control',
      'fire_pump_room',
      'fan_control',
      'elevator_machine_room'
    ]
  )
  assert.ok(CABINET_TEMPLATE_CATEGORY_OPTIONS.every(item => item.label && item.value))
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
        min_confidence: 0.7,
        min_confidence_margin: 0.2,
        state_confirmation_window: 5,
        state_confirmation_required: 3,
        state_hold_seconds: 2,
        electrical_sensor_id: 'sensor-aux-1',
        electrical_state_map: { '1': 'auto', '0': 'stop' },
        electrical_preferred: true,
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
  assert.equal(switchPayload[0].min_confidence, 0.7)
  assert.equal(switchPayload[0].min_confidence_margin, 0.2)
  assert.equal(switchPayload[0].state_confirmation_window, 5)
  assert.equal(switchPayload[0].state_confirmation_required, 3)
  assert.equal(switchPayload[0].state_hold_seconds, 2)
  assert.equal(switchPayload[0].electrical_sensor_id, 'sensor-aux-1')
  assert.deepEqual(switchPayload[0].electrical_state_map, { '1': 'auto', '0': 'stop' })
})

test('buildCameraDetailRoiPayload preserves temporal stability fields for indicators and meters', () => {
  const indicatorPayload = buildCameraDetailRoiPayload([
    {
      id: 'indicator-1',
      width: 20,
      height: 20,
      brightness_on_threshold: 140,
      brightness_off_threshold: 90,
      hsv_calibrated: true,
      active_region_shape: 'ellipse',
      active_region_ratio: 0.7,
      blink_window_frames: 20,
      abnormal_confirmation_frames: 3,
      quality_blur_threshold: 0,
      quality_min_brightness: 15,
      calibration_proposal_id: 'point-samples:case-1',
      calibration_replay_report_path: 'evidence/example.json',
      min_roi_width_px: 24,
      min_roi_height_px: 18,
      closeup_required: true,
      dedicated_closeup_camera_id: 'cam-indicator-close'
    }
  ], 'indicator')
  const meterPayload = buildCameraDetailRoiPayload([
    {
      id: 'meter-1',
      width: 40,
      height: 40,
      meter_type: 'analog',
      dial_radius: 18,
      pointer_min_confidence: 0.7,
      digital_display_crop_required: true,
      digital_forbidden_patterns: ['..'],
      meter_mad_multiplier: 3,
      meter_mad_min_delta: 1,
      meter_stability_window: 5,
      perspective_points: [
        { x: 0, y: 0 },
        { x: 1, y: 0 },
        { x: 1, y: 1 },
        { x: 0, y: 1 }
      ],
      angle_calibration_origin: 350,
      angle_calibration_outside_policy: 'unavailable',
      angle_calibration_points: [{ angle: 350, value: 0 }, { angle: 450, value: 100 }],
      closeup_required: true,
      dedicated_closeup_camera_id: 'cam-close'
    }
  ], 'meter')

  assert.equal(indicatorPayload[0].brightness_on_threshold, 140)
  assert.equal(indicatorPayload[0].brightness_off_threshold, 90)
  assert.equal(indicatorPayload[0].hsv_calibrated, true)
  assert.equal(indicatorPayload[0].min_roi_width_px, 24)
  assert.equal(indicatorPayload[0].min_roi_height_px, 18)
  assert.equal(indicatorPayload[0].closeup_required, true)
  assert.equal(indicatorPayload[0].dedicated_closeup_camera_id, 'cam-indicator-close')
  assert.equal(indicatorPayload[0].blink_window_frames, 20)
  assert.equal(indicatorPayload[0].abnormal_confirmation_frames, 3)
  assert.equal(indicatorPayload[0].quality_blur_threshold, 0)
  assert.equal(indicatorPayload[0].quality_min_brightness, 15)
  assert.equal(indicatorPayload[0].calibration_proposal_id, 'point-samples:case-1')
  assert.equal(indicatorPayload[0].calibration_replay_report_path, 'evidence/example.json')
  assert.equal(meterPayload[0].dial_radius, 18)
  assert.equal(meterPayload[0].pointer_min_confidence, 0.7)
  assert.equal(meterPayload[0].meter_mad_multiplier, 3)
  assert.equal(meterPayload[0].meter_mad_min_delta, 1)
  assert.equal(meterPayload[0].perspective_points.length, 4)
  assert.equal(meterPayload[0].angle_calibration_origin, 350)
  assert.equal(meterPayload[0].angle_calibration_outside_policy, 'unavailable')
  assert.equal(meterPayload[0].closeup_required, true)
  assert.equal(meterPayload[0].dedicated_closeup_camera_id, 'cam-close')
})

test('maskStreamCredential hides rtsp username and password in camera details', () => {
  assert.equal(
    maskStreamCredential('rtsp://admin:LIANG233@192.168.2.64:554/Streaming/Channels/101'),
    'rtsp://admin:******@192.168.2.64:554/Streaming/Channels/101'
  )
  assert.equal(maskStreamCredential('rtsp://192.168.2.64/live'), 'rtsp://192.168.2.64/live')
  assert.equal(maskStreamCredential(''), '-')
})

test('switch state presets give field staff editable state rows without JSON', () => {
  const preset = getSwitchStatePreset('auto_manual_stop')

  assert.deepEqual(preset.map(state => state.code), ['auto', 'manual', 'stop'])
  assert.deepEqual(preset.map(state => state.label), ['自动', '手动', '停止'])
  assert.deepEqual(preset.map(state => state.angle), [90, 270, 180])
})

test('buildCameraDetailRoiPayload prefers edited switch state rows over stale raw text', () => {
  const payload = buildCameraDetailRoiPayload(
    [
      {
        id: 'switch-1',
        width: 20,
        height: 20,
        states_text: JSON.stringify([
          { code: 'auto', label: '自动', angle: 90 },
          { code: 'manual', label: '手动', angle: 270 }
        ]),
        states: [
          { code: 'auto', label: '自动', angle: 90 },
          { code: 'manual', label: '手动', angle: 270 },
          { code: 'stop', label: '停止', angle: 180 }
        ],
        normal_state: 'auto'
      }
    ],
    'switch'
  )

  assert.deepEqual(payload[0].states.map(state => state.code), ['auto', 'manual', 'stop'])
  assert.equal(validateCameraDetailRoiPayloads({ switches: payload }).ok, true)
})

test('validateCameraDetailRoiPayloads rejects invalid switch minimum confidence', () => {
  const result = validateCameraDetailRoiPayloads({
    switches: buildCameraDetailRoiPayload([
      {
        id: 'switch-1',
        name: 'Switch',
        x: 1,
        y: 2,
        width: 30,
        height: 40,
        min_confidence: 1.2,
        states: [
          { code: 'auto', label: 'Auto', angle: 90 },
          { code: 'manual', label: 'Manual', angle: 270 }
        ]
      }
    ], 'switch')
  })

  assert.equal(result.ok, false)
  assert.ok(result.issues.some(issue => issue.field === 'min_confidence'))
})

test('buildCameraDetailRoiPayload preserves alarm rules for cabinet roi types', () => {
  const indicatorRules = [
    {
      id: 'indicator-fault-on',
      name: 'Fault light on',
      condition: 'state_is',
      state: 'on',
      severity: 'critical',
      message: 'Fault indicator is on.',
      enabled: true
    }
  ]
  const meterRules = [
    {
      id: 'meter-pressure-high',
      name: 'Pressure high',
      condition: 'value_gt',
      threshold: 80,
      severity: 'error',
      message: 'Pressure is above limit.',
      enabled: true
    }
  ]
  const switchRules = [
    {
      id: 'switch-stop',
      name: 'Selector stopped',
      condition: 'state_is',
      state: 'stop',
      severity: 'critical',
      message: 'Selector is in stop.',
      enabled: true
    }
  ]

  assert.deepEqual(
    buildCameraDetailRoiPayload([{ id: 'i1', alarm_rules: indicatorRules }], 'indicator')[0].alarm_rules,
    indicatorRules
  )
  assert.deepEqual(
    buildCameraDetailRoiPayload([{ id: 'm1', alarm_rules: meterRules }], 'meter')[0].alarm_rules,
    meterRules
  )
  assert.deepEqual(
    buildCameraDetailRoiPayload([{ id: 's1', alarm_rules: switchRules }], 'switch')[0].alarm_rules,
    switchRules
  )
})

test('alarm rule helpers create one disabled template for cabinet roi drafts', () => {
  for (const kind of ['indicator', 'meter', 'switch']) {
    const rule = buildDefaultAlarmRule(kind)
    assert.equal(rule.enabled, false)
    assert.equal(rule.severity, 'warning')
    assert.ok(rule.id.startsWith(`${kind}-rule-`))
    assert.deepEqual(normalizeAlarmRules([], kind), [rule])
    assert.deepEqual(
      buildCameraDetailRoiPayload([{ id: `${kind}-1` }], kind)[0].alarm_rules,
      [rule]
    )
  }
})

test('cabinet indicator presets configure common field meanings and alarm rules', () => {
  const fault = getCabinetIndicatorPreset('fault')
  assert.equal(fault.name, '故障指示灯')
  assert.equal(fault.on_meaning, '故障')
  assert.equal(fault.off_meaning, '正常')
  assert.equal(fault.normal_state, 'off')
  assert.equal(fault.alarm_rules[0].enabled, true)
  assert.equal(fault.alarm_rules[0].condition, 'state_is')
  assert.equal(fault.alarm_rules[0].state, 'on')
  assert.equal(fault.alarm_rules[0].severity, 'critical')

  const power = getCabinetIndicatorPreset('power')
  assert.equal(power.name, '电源指示灯')
  assert.equal(power.normal_state, 'on')
  assert.equal(power.alarm_rules[0].condition, 'state_not')
  assert.equal(power.alarm_rules[0].state, 'on')
})

test('cabinet meter presets provide editable ranges and default alarm rules', () => {
  const voltage = getCabinetMeterPreset('voltage')

  assert.equal(voltage.name, '电压表')
  assert.equal(voltage.unit, 'V')
  assert.equal(voltage.normal_min, 198)
  assert.equal(voltage.normal_max, 242)
  assert.equal(voltage.threshold_min, 187)
  assert.equal(voltage.threshold_max, 253)
  assert.equal(voltage.alarm_rules[0].condition, 'value_outside_range')
  assert.equal(voltage.alarm_rules[0].min, 187)
  assert.equal(voltage.alarm_rules[0].max, 253)

  const current = getCabinetMeterPreset('current')
  assert.equal(current.unit, 'A')
  assert.equal(current.alarm_rules[0].condition, 'value_gt')
  assert.equal(current.alarm_rules[0].threshold, 90)
})

test('cabinet roi templates create editable field drafts by cabinet type', () => {
  const template = buildCabinetRoiTemplateDraft('pump_control', {
    imageWidth: 640,
    imageHeight: 480,
    idPrefix: 'pump-a',
    startIndex: 3
  })

  assert.equal(template.template_key, 'pump_control')
  assert.equal(template.name, '水泵控制柜')
  assert.deepEqual(template.indicators.map(item => item.name), [
    '电源指示灯',
    '运行指示灯',
    '故障指示灯'
  ])
  assert.deepEqual(template.meters.map(item => item.unit), ['MPa', 'A'])
  assert.deepEqual(template.switches[0].states.map(state => state.code), ['auto', 'manual', 'stop'])
  assert.equal(template.switches[0].normal_state, 'auto')
  assert.equal(template.indicators[2].alarm_rules[0].condition, 'state_is')
  assert.equal(template.indicators[2].alarm_rules[0].severity, 'critical')
  assert.equal(template.meters[0].alarm_rules[0].condition, 'value_outside_range')
  assert.equal(template.switches[0].alarm_rules[0].condition, 'state_not')
  assert.equal(template.indicators[0].id, 'pump-a-indicator-3')
  assert.equal(template.meters[0].id, 'pump-a-meter-3')
  assert.equal(template.switches[0].id, 'pump-a-switch-3')
  assert.ok(template.indicators.every(item => item.width > 0 && item.height > 0))
  assert.ok(template.meters.every(item => item.x + item.width <= 640))
  assert.ok(template.switches.every(item => item.y + item.height <= 480))
})

test('cabinet roi templates fall back to a compact generic cabinet set', () => {
  const template = buildCabinetRoiTemplateDraft('unknown', {
    imageWidth: 320,
    imageHeight: 240
  })

  assert.equal(template.template_key, 'generic_control')
  assert.equal(template.indicators.length, 2)
  assert.equal(template.meters.length, 1)
  assert.equal(template.switches.length, 1)
  assert.equal(validateCameraDetailRoiPayloads({
    indicators: buildCameraDetailRoiPayload(template.indicators, 'indicator'),
    meters: buildCameraDetailRoiPayload(template.meters, 'meter'),
    switches: buildCameraDetailRoiPayload(template.switches, 'switch')
  }).ok, true)
})

test('custom cabinet roi templates preserve tuned semantics and scale boxes', () => {
  const template = buildCustomCabinetRoiTemplate({
    name: 'Pump A tuned template',
    sourceCameraName: 'Pump A Camera',
    imageWidth: 640,
    imageHeight: 480,
    createdAt: '2026-05-20T10:00:00Z',
    indicators: [
      {
        id: 'run',
        name: 'Run Lamp',
        x: 64,
        y: 48,
        width: 32,
        height: 24,
        on_meaning: 'Running',
        off_meaning: 'Stopped',
        normal_state: 'on',
        alarm_rules: [
          buildRecommendedCabinetAlarmRule('indicator', { name: 'Run Lamp', normal_state: 'on' })
        ]
      }
    ],
    meters: [
      {
        id: 'pressure',
        name: 'Pressure',
        x: 160,
        y: 120,
        width: 80,
        height: 80,
        unit: 'MPa',
        threshold_min: 0.1,
        threshold_max: 1,
        alarm_rules: [
          buildRecommendedCabinetAlarmRule('meter', { name: 'Pressure', threshold_min: 0.1, threshold_max: 1 })
        ]
      }
    ],
    switches: [
      {
        id: 'mode',
        name: 'Mode Switch',
        x: 320,
        y: 300,
        width: 64,
        height: 48,
        states: getSwitchStatePreset('auto_manual_stop'),
        normal_state: 'auto',
        alarm_rules: [
          buildRecommendedCabinetAlarmRule('switch', { name: 'Mode Switch', normal_state: 'auto' })
        ]
      }
    ]
  })

  assert.equal(template.name, 'Pump A tuned template')
  assert.equal(template.source_camera_name, 'Pump A Camera')
  assert.deepEqual(template.source_image, { width: 640, height: 480 })
  assert.equal(template.indicators[0].box_ratio.x, 0.1)
  assert.equal(template.meters[0].box_ratio.width, 0.125)
  assert.equal(template.switches[0].alarm_rules[0].state, 'auto')

  const draft = buildCustomCabinetRoiTemplateDraft(template, {
    imageWidth: 1280,
    imageHeight: 960,
    idPrefix: 'reuse',
    startIndex: 5
  })

  assert.equal(draft.template_key, template.id)
  assert.equal(draft.indicators[0].id, 'reuse-indicator-5')
  assert.deepEqual(
    {
      x: draft.indicators[0].x,
      y: draft.indicators[0].y,
      width: draft.indicators[0].width,
      height: draft.indicators[0].height
    },
    { x: 128, y: 96, width: 64, height: 48 }
  )
  assert.equal(draft.meters[0].unit, 'MPa')
  assert.equal(draft.meters[0].x, 320)
  assert.equal(draft.switches[0].normal_state, 'auto')
  assert.notEqual(draft.indicators[0].alarm_rules, template.indicators[0].alarm_rules)
})

test('custom cabinet template apply preview summarizes scaling and calibration work', () => {
  const template = buildCustomCabinetRoiTemplate({
    id: 'pump-template',
    name: 'Pump A tuned template',
    imageWidth: 640,
    imageHeight: 480,
    createdAt: '2026-05-20T10:00:00Z',
    indicators: [{ id: 'run', name: 'Run Lamp', x: 64, y: 48, width: 32, height: 24 }],
    meters: [{ id: 'pressure', name: 'Pressure', x: 160, y: 120, width: 80, height: 80 }],
    switches: [{ id: 'mode', name: 'Mode Switch', x: 320, y: 300, width: 64, height: 48 }],
    waterLeakRois: [{ id: 'floor', name: 'Floor leak area', x: 64, y: 360, width: 160, height: 60 }]
  })

  const preview = buildCustomCabinetTemplateApplyPreview(template, {
    imageWidth: 1280,
    imageHeight: 720
  })

  assert.equal(preview.template_key, 'pump-template')
  assert.equal(preview.name, 'Pump A tuned template')
  assert.deepEqual(preview.source_image, { width: 640, height: 480 })
  assert.deepEqual(preview.target_image, { width: 1280, height: 720 })
  assert.deepEqual(preview.counts, { indicators: 1, meters: 1, switches: 1, water_leak_rois: 1, total: 4 })
  assert.deepEqual(preview.scale, { x: 2, y: 1.5 })
  assert.equal(preview.status, 'needs_calibration')
  assert.equal(preview.has_blocking_issues, false)
  assert.deepEqual(preview.items.map(item => `${item.kind}:${item.name}`), [
    'indicator:Run Lamp',
    'meter:Pressure',
    'switch:Mode Switch',
    'water_leak:Floor leak area'
  ])
  assert.ok(preview.calibration_steps.some(item => item.key === 'meter'))
  assert.ok(preview.calibration_steps.some(item => item.key === 'water_leak' && item.status === 'process'))
  assert.equal(preview.items.find(item => item.kind === 'water_leak').status, 'capture_baseline')
  assert.ok(preview.messages.some(item => item.type === 'warning' && item.key === 'image_scale_changed'))
})

test('meter template reuse scales radius and pixel perspective points with its ROI', () => {
  const template = buildCustomCabinetRoiTemplate({ imageWidth: 640, imageHeight: 480,
    meters: [{ id: 'dial', x: 160, y: 120, width: 100, height: 80, center_x: 210, center_y: 160,
      dial_radius: 32, perspective_points: [{ x: 10, y: 8 }, { x: 90, y: 8 }, { x: 90, y: 72 }, { x: 10, y: 72 }] }] })
  const before = JSON.stringify(template)
  const meter = buildCustomCabinetRoiTemplateDraft(template, { imageWidth: 1280, imageHeight: 960 }).meters[0]
  assert.equal(meter.dial_radius, 64)
  assert.equal(meter.center_x, 420)
  assert.equal(meter.center_y, 320)
  assert.deepEqual(meter.perspective_points, [{ x: 0.1, y: 0.1 }, { x: 0.9, y: 0.1 }, { x: 0.9, y: 0.9 }, { x: 0.1, y: 0.9 }])
  assert.equal(JSON.stringify(template), before)
  assert.equal(validateCameraDetailRoiPayloads({ meters: [meter] }).ok, true)
})

test('meter template reuse keeps normalized corners and local center and warns about unequal scales', () => {
  const points = [{ x: 0, y: 0 }, { x: 1, y: 0 }, { x: 1, y: 1 }, { x: 0, y: 1 }]
  const template = buildCustomCabinetRoiTemplate({ imageWidth: 640, imageHeight: 480,
    meters: [{ id: 'dial', x: 160, y: 120, width: 100, height: 100, center_x: 50, center_y: 50,
      dial_radius: 40, perspective_points: points }] })
  const options = { imageWidth: 1280, imageHeight: 720 }
  const meter = buildCustomCabinetRoiTemplateDraft(template, options).meters[0]
  assert.equal(meter.dial_radius, 60)
  assert.equal(meter.center_x, 100)
  assert.equal(meter.center_y, 75)
  assert.deepEqual(meter.perspective_points, points)
  assert.notEqual(meter.perspective_points, points)
  assert.ok(buildCustomCabinetTemplateApplyPreview(template, options).messages.some(item => item.key === 'nonuniform_geometry_scale'))
})

test('legacy templates derive pixel geometry from source dimensions and clear radius when unavailable', () => {
  const legacy = { source_image: { width: 640, height: 480 }, meters: [{ id: 'old', box_ratio: { x: 0.2, y: 0.2, width: 0.25, height: 0.25 },
    dial_radius: 40, perspective_points: [{ x: 0, y: 0 }, { x: 160, y: 0 }, { x: 160, y: 120 }, { x: 0, y: 120 }] }] }
  const meter = buildCustomCabinetRoiTemplateDraft(legacy, { imageWidth: 1280, imageHeight: 960 }).meters[0]
  assert.equal(meter.dial_radius, 80)
  assert.deepEqual(meter.perspective_points[2], { x: 1, y: 1 })
  assert.equal(buildCustomCabinetTemplateApplyPreview(legacy).has_blocking_issues, false)
  const missing = { meters: [{ ...legacy.meters[0], perspective_points: [] }] }
  assert.equal(buildCustomCabinetRoiTemplateDraft(missing).meters[0].dial_radius, null)
  assert.ok(buildCustomCabinetTemplateApplyPreview(missing).messages.some(item => item.key === 'missing_meter_source_size'))
})

test('invalid perspective geometry and out of frame template boxes are blocked before apply or save', () => {
  const roi = { id: 'bad', x: 10, y: 10, width: 100, height: 100, needle_hsv_lower: [], needle_hsv_upper: [],
    perspective_points: [{ x: 0, y: 0 }, { x: 1, y: 1 }, { x: 1, y: 0 }, { x: 0, y: 1 }] }
  assert.equal(validateCameraDetailRoiPayloads({ meters: [roi] }).ok, false)
  const template = buildCustomCabinetRoiTemplate({ meters: [roi] })
  assert.equal(buildCustomCabinetTemplateApplyPreview(template).has_blocking_issues, true)
  const outside = buildCustomCabinetRoiTemplate({ imageWidth: 80, imageHeight: 80,
    indicators: [{ id: 'outside', x: 70, y: 0, width: 30, height: 30 }] })
  assert.equal(buildCustomCabinetTemplateApplyPreview(outside).has_blocking_issues, true)
})

test('digital composite meter configuration survives hydration payload and cabinet template reuse', () => {
  const source = { id: 'multi', name: '综合表', x: 10, y: 10, width: 100, height: 100, meter_type: 'digital',
    ocr_command: ['python', 'reader.py'], ocr_timeout_seconds: 12, digital_meter_template_id: 'multi-v1', field_text_only: false,
    sub_displays: [{ name: 'status', field_text_only: true, x: 0, y: 0, width: 0.2, height: 1 },
      { name: 'voltage', is_primary: true, x: 0.2, y: 0, width: 0.4, height: 1, custom_ocr: { profile: 'onsite' } },
      { name: 'energy', x: 0.6, y: 0, width: 0.4, height: 1 }] }
  const hydrated = { ...source, ...preserveMeterAdvancedConfig(source) }
  const payload = buildCameraDetailRoiPayload([hydrated], 'meter')[0]
  assert.deepEqual(payload.sub_displays, source.sub_displays)
  assert.deepEqual(payload.ocr_command, source.ocr_command)
  assert.equal(payload.digital_meter_template_id, 'multi-v1')
  assert.equal(payload.ocr_timeout_seconds, 12)
  const template = buildCustomCabinetRoiTemplate({ meters: [payload] })
  const draft = buildCustomCabinetRoiTemplateDraft(template).meters[0]
  assert.deepEqual(draft.sub_displays, source.sub_displays)
  hydrated.sub_displays[1].custom_ocr.profile = 'changed'
  assert.equal(source.sub_displays[1].custom_ocr.profile, 'onsite')
  assert.equal(digitalMeterFieldsIssue(source), '')
})

test('digital composite meter rejects duplicated names bad crop and text primary before save and template apply', () => {
  for (const fields of [
    [{ name: 'same' }, { name: 'same' }], [{ name: 'a', width: 2 }],
    [{ name: 'a', is_primary: true }, { name: 'b', is_primary: true }],
    [{ name: 'status', is_primary: true, field_text_only: true }]
  ]) {
    const roi = { id: 'multi', width: 100, height: 100, meter_type: 'digital', sub_displays: fields }
    assert.ok(digitalMeterFieldsIssue(roi))
    assert.equal(validateCameraDetailRoiPayloads({ meters: [roi] }).ok, false)
    assert.equal(buildCustomCabinetTemplateApplyPreview(buildCustomCabinetRoiTemplate({ meters: [roi] })).has_blocking_issues, true)
  }
})

test('reusing cabinet templates clears source-site calibration and device bindings', () => {
  const template = buildCustomCabinetRoiTemplate({
    id: 'source', imageWidth: 640, imageHeight: 480,
    indicators: [{ id: 'i1', width: 30, height: 30, hsv_calibrated: true,
      calibration_version: 'source-approved', brightness_on_threshold: 200,
      dedicated_closeup_camera_id: 'source-cam', on_meaning: '故障' }],
    meters: [{ id: 'm1', width: 120, height: 120, unit: 'MPa', dedicated_closeup_camera_id: 'source-cam',
      angle_calibration_points: [{ angle: 40, value: 2 }, { angle: 90, value: 8 }],
      angle_calibration_origin: 40, angle_calibration_outside_policy: 'unavailable' }],
    switches: [{ id: 's1', width: 50, height: 50, electrical_sensor_id: 'source-sensor', electrical_state_map: { 1: 'auto' } }],
    waterLeakRois: [{ id: 'w1', width: 80, height: 80, baseline_image_path: 'source-floor.png', baseline_captured_at: 'source-time' }]
  })
  const draft = buildCustomCabinetRoiTemplateDraft(template, { imageWidth: 640, imageHeight: 480 })
  assert.equal(draft.indicators[0].hsv_calibrated, false)
  assert.equal(draft.indicators[0].brightness_on_threshold, null)
  assert.equal(draft.indicators[0].calibration_version, '')
  assert.equal(draft.indicators[0].on_meaning, '故障')
  assert.equal(draft.meters[0].unit, 'MPa')
  assert.equal(draft.meters[0].dedicated_closeup_camera_id, '')
  assert.deepEqual(draft.meters[0].angle_calibration_points, [])
  assert.equal(draft.meters[0].angle_calibration_origin, null)
  assert.equal(draft.meters[0].angle_calibration_outside_policy, 'clamp')
  assert.equal(template.meters[0].angle_calibration_points.length, 2)
  assert.equal(draft.switches[0].electrical_sensor_id, '')
  assert.deepEqual(draft.switches[0].electrical_state_map, {})
  assert.equal(draft.water_leak_rois[0].baseline_image_path, '')
  assert.equal(draft.water_leak_rois[0].baseline_captured_at, '')
  assert.equal(template.indicators[0].hsv_calibrated, true)
  const preview = buildCustomCabinetTemplateApplyPreview(template, { imageWidth: 640, imageHeight: 480 })
  assert.equal(preview.status, 'needs_calibration')
})

test('custom cabinet template storage saves replaces loads and deletes templates', () => {
  const storage = createMemoryStorage()
  const first = buildCustomCabinetRoiTemplate({
    id: 'pump-template',
    name: 'Pump Template',
    imageWidth: 640,
    imageHeight: 480,
    createdAt: '2026-05-20T10:00:00Z',
    indicators: [{ id: 'i1', name: 'Power', width: 20, height: 20 }],
    meters: [],
    switches: []
  })
  const replacement = {
    ...first,
    name: 'Pump Template Updated'
  }

  assert.deepEqual(loadCustomCabinetRoiTemplates(storage), [])
  assert.equal(saveCustomCabinetRoiTemplate(first, storage).length, 1)
  assert.equal(saveCustomCabinetRoiTemplate(replacement, storage).length, 1)
  assert.equal(loadCustomCabinetRoiTemplates(storage)[0].name, 'Pump Template Updated')
  assert.deepEqual(deleteCustomCabinetRoiTemplate('pump-template', storage), [])

  const brokenStorage = createMemoryStorage({
    'monitor.customCabinetRoiTemplates.v1': '{broken json'
  })
  assert.deepEqual(loadCustomCabinetRoiTemplates(brokenStorage), [])
})

test('custom cabinet template export creates a portable selected-template envelope', () => {
  const first = buildCustomCabinetRoiTemplate({
    id: 'pump-template',
    name: 'Pump Template',
    imageWidth: 640,
    imageHeight: 480,
    createdAt: '2026-05-20T10:00:00Z',
    indicators: [{ id: 'i1', name: 'Power', width: 20, height: 20 }],
    meters: [],
    switches: []
  })
  const second = buildCustomCabinetRoiTemplate({
    id: 'power-template',
    name: 'Power Template',
    imageWidth: 800,
    imageHeight: 600,
    createdAt: '2026-05-20T10:10:00Z',
    indicators: [],
    meters: [{ id: 'm1', name: 'Voltage', width: 40, height: 40 }],
    switches: []
  })

  const exported = exportCustomCabinetRoiTemplates([first, second], {
    ids: ['power-template'],
    exportedAt: '2026-05-20T12:00:00Z'
  })
  const parsed = JSON.parse(exported)

  assert.equal(parsed.type, 'custom_cabinet_roi_templates')
  assert.equal(parsed.version, 1)
  assert.equal(parsed.exported_at, '2026-05-20T12:00:00Z')
  assert.deepEqual(parsed.templates.map(item => item.id), ['power-template'])
  assert.equal(parsed.templates[0].meters[0].name, 'Voltage')
})

test('custom cabinet template import accepts envelopes single objects arrays and invalid json safely', () => {
  const storage = createMemoryStorage()
  const existing = buildCustomCabinetRoiTemplate({
    id: 'pump-template',
    name: 'Pump Template Old',
    imageWidth: 640,
    imageHeight: 480,
    createdAt: '2026-05-20T10:00:00Z',
    indicators: [{ id: 'i1', name: 'Old Power', width: 20, height: 20 }],
    meters: [],
    switches: []
  })
  const replacement = {
    ...existing,
    name: 'Pump Template New'
  }
  const powerTemplate = buildCustomCabinetRoiTemplate({
    id: 'power-template',
    name: 'Power Template',
    imageWidth: 800,
    imageHeight: 600,
    createdAt: '2026-05-20T10:10:00Z',
    indicators: [],
    meters: [{ id: 'm1', name: 'Voltage', width: 40, height: 40 }],
    switches: []
  })

  saveCustomCabinetRoiTemplate(existing, storage)
  const envelope = exportCustomCabinetRoiTemplates([replacement, powerTemplate], {
    exportedAt: '2026-05-20T12:00:00Z'
  })
  const result = importCustomCabinetRoiTemplates(envelope, storage)

  assert.equal(result.ok, true)
  assert.equal(result.imported, 2)
  assert.deepEqual(result.imported_ids, ['pump-template', 'power-template'])
  assert.deepEqual(loadCustomCabinetRoiTemplates(storage).map(item => item.id), [
    'pump-template',
    'power-template'
  ])
  assert.equal(loadCustomCabinetRoiTemplates(storage)[0].name, 'Pump Template New')

  const single = parseCustomCabinetRoiTemplateImport(JSON.stringify(powerTemplate))
  assert.equal(single.ok, true)
  assert.deepEqual(single.templates.map(item => item.id), ['power-template'])

  const array = parseCustomCabinetRoiTemplateImport(JSON.stringify([replacement]))
  assert.equal(array.ok, true)
  assert.deepEqual(array.templates.map(item => item.id), ['pump-template'])

  const invalid = importCustomCabinetRoiTemplates('{broken json', storage)
  assert.equal(invalid.ok, false)
  assert.equal(invalid.imported, 0)
  assert.match(invalid.message, /无法识别/)
  assert.equal(loadCustomCabinetRoiTemplates(storage).length, 2)
})

test('cabinet identity survives portable template export and supports site selection', () => {
  const cabinetIdentity = normalizeCabinetIdentity({ manufacturer: ' 厂家甲 ', model: 'XL-21', layout_version: '双泵 A',
    template_version: '2.1', project_scope: '小区甲', room_type: 'water_pump' })
  const template = buildCustomCabinetRoiTemplate({ id: 'pump-a', name: '水泵柜', cabinetIdentity,
    indicators: [{ id: 'run', width: 30, height: 30, hsv_calibrated: true, on_meaning: '运行', off_meaning: '停止' }] })
  const parsed = parseCustomCabinetRoiTemplateImport(exportCustomCabinetRoiTemplates([template]))
  assert.deepEqual(parsed.templates[0].cabinet_identity, cabinetIdentity)
  assert.deepEqual(filterCabinetTemplates(parsed.templates, 'xl-21 小区甲').map(item => item.id), ['pump-a'])
  assert.equal(filterCabinetTemplates(parsed.templates, 'XL-21 未知型号').length, 0)
  assert.match(formatCabinetTemplateLabel(parsed.templates[0]), /厂家甲.*XL-21.*双泵 A.*v2.1/)
  assert.equal(buildCustomCabinetRoiTemplateDraft(parsed.templates[0]).indicators[0].hsv_calibrated, false)
  assert.equal(normalizeCabinetIdentity(null).template_version, '1.0')
})

test('applied template binding keeps a source snapshot and prunes only removed target points', () => {
  const template = { id: 'pump-a', name: '双泵柜', cabinet_identity: { model: 'XL-21', template_version: '1.2' } }
  const binding = buildCabinetTemplateBinding(template, [
    { roi_type: 'indicator', id: 'same-id' }, { roi_type: 'meter', id: 'same-id' }
  ], '2026-12-04T12:00:00Z')
  template.cabinet_identity.template_version = '2.0'
  assert.equal(binding.cabinet_identity.template_version, '1.2')
  const pruned = pruneCabinetTemplateBindings([binding], { meter: [{ id: 'same-id' }] })
  assert.deepEqual(pruned[0].point_refs, [{ roi_kind: 'meter', roi_id: 'same-id' }])
  assert.equal(binding.point_refs.length, 2)
  assert.deepEqual(pruneCabinetTemplateBindings([binding], {}), [])
})

test('bounded meter calibration validates policy and resets domain when choosing another pointer preset', () => {
  const roi = { id: 'm1', name: '压力表', meter_type: 'analog', x: 0, y: 0, width: 100, height: 100,
    needle_hsv_lower: [], needle_hsv_upper: [], angle_calibration_origin: 350,
    angle_calibration_outside_policy: 'unavailable', angle_calibration_points: [{ angle: 350, value: 0 }, { angle: 450, value: 10 }] }
  assert.equal(validateCameraDetailRoiPayloads({ meters: [roi] }).ok, true)
  assert.equal(validateCameraDetailRoiPayloads({ meters: [{ ...roi, angle_calibration_points: [] }] }).ok, false)
  assert.equal(validateCameraDetailRoiPayloads({ meters: [{ ...roi, angle_calibration_origin: 360 }] }).ok, false)
  const changed = applyMeterPointerBackendRecommendation(roi, 'round_pressure')
  assert.equal(changed.angle_calibration_origin, null)
  assert.equal(changed.angle_calibration_outside_policy, 'clamp')
})

test('custom cabinet template fallback and import feedback are Chinese', () => {
  const fallback = buildCustomCabinetRoiTemplate({
    createdAt: '2026-05-20T10:00:00Z'
  })
  assert.equal(fallback.name, '自定义控制柜模板')

  const draft = buildCustomCabinetRoiTemplateDraft({ id: 'fallback-template' })
  assert.equal(draft.name, '自定义控制柜模板')

  const preview = buildCustomCabinetTemplateApplyPreview({ id: 'fallback-template' })
  assert.equal(preview.name, '自定义控制柜模板')

  const invalid = parseCustomCabinetRoiTemplateImport('{broken json')
  assert.equal(invalid.message, '自定义控制柜模板 JSON 无法识别。')

  const empty = parseCustomCabinetRoiTemplateImport({ templates: [] })
  assert.equal(empty.message, '未找到有效的自定义控制柜模板。')

  const ready = parseCustomCabinetRoiTemplateImport({
    id: 'power-template',
    name: '配电柜模板',
    indicators: [],
    meters: [],
    switches: []
  })
  assert.equal(ready.message, '1 个自定义控制柜 ROI 模板可导入。')

  const storage = createMemoryStorage()
  const imported = importCustomCabinetRoiTemplates({
    id: 'power-template',
    name: '配电柜模板',
    indicators: [],
    meters: [],
    switches: []
  }, storage)
  assert.equal(imported.message, '1 个自定义控制柜 ROI 模板已导入。')
})

test('recommended cabinet alarm rules follow roi semantics and thresholds', () => {
  assert.deepEqual(
    buildRecommendedCabinetAlarmRule('indicator', { name: 'Run Lamp', normal_state: 'on' }, 2),
    {
      id: 'indicator-recommended-2',
      name: 'Run Lamp状态异常',
      enabled: true,
      condition: 'state_not',
      state: 'on',
      severity: 'warning',
      confirmation_frames: 2,
      duration_seconds: 0,
      message: 'Run Lamp不在正常状态。'
    }
  )

  const faultRule = buildRecommendedCabinetAlarmRule('indicator', {
    name: 'Fault Light',
    on_meaning: 'Fault',
    normal_state: 'off'
  })
  assert.equal(faultRule.condition, 'state_is')
  assert.equal(faultRule.state, 'on')
  assert.equal(faultRule.severity, 'critical')

  const meterRule = buildRecommendedCabinetAlarmRule('meter', {
    name: 'Pressure',
    threshold_min: 10,
    threshold_max: 80
  })
  assert.equal(meterRule.condition, 'value_outside_range')
  assert.equal(meterRule.min, 10)
  assert.equal(meterRule.max, 80)

  const switchRule = buildRecommendedCabinetAlarmRule('switch', {
    name: 'Mode Switch',
    normal_state: 'auto'
  })
  assert.equal(switchRule.condition, 'state_not')
  assert.equal(switchRule.state, 'auto')

  const unreadable = buildUnreadableCabinetAlarmRule('meter', { name: 'Voltage' }, 3)
  assert.equal(unreadable.id, 'meter-unreadable-3')
  assert.equal(unreadable.condition, 'unavailable')
  assert.equal(unreadable.enabled, true)
  assert.equal(unreadable.duration_seconds, 30)
})

test('unreadable runtime feedback never reports a normal preview', () => {
  for (const state of ['unknown', 'unavailable', 'stale']) {
    const summary = buildRoiCalibrationSummary({ roi: { id: 'lamp' }, runtime: { state, is_abnormal: false, quality_ok: true } })
    assert.equal(summary.state, state === 'stale' ? 'stale' : 'recognition_unavailable')
    assert.equal(summary.tagType, 'warning')
  }
  const alert = buildRoiCalibrationSummary({ roi: { id: 'lamp' }, runtime: {
    state: 'unavailable', quality_ok: false, alarm_category: 'recognition_unavailable', rule_message: '检查曝光'
  } })
  assert.equal(alert.title, '识别不可用提示')
  assert.equal(alert.detail, '检查曝光')
})

test('buildCabinetAlarmRuleCoverage summarizes cabinet roi rule readiness', () => {
  const coverage = buildCabinetAlarmRuleCoverage({
    indicators: [
      {
        id: 'run',
        name: 'Run Lamp',
        alarm_rules: [
          { id: 'run-rule', enabled: true, condition: 'state_not', state: 'on' }
        ]
      },
      {
        id: 'fault',
        name: 'Fault Lamp',
        alarm_rules: [
          { id: 'fault-rule', enabled: false, condition: 'state_is', state: 'on' }
        ]
      }
    ],
    meters: [
      {
        id: 'pressure',
        name: 'Pressure',
        alarm_rules: [
          { id: 'pressure-rule', enabled: true, condition: 'value_gt', threshold: '' }
        ]
      }
    ],
    switches: [
      { id: 'mode', name: 'Mode Switch', alarm_rules: [] }
    ],
    validationIssues: [
      {
        kind: 'meter',
        roi_id: 'pressure',
        field: 'alarm_rules[0].threshold',
        message_en: 'Pressure alarm rule threshold must be numeric.'
      }
    ]
  })

  assert.equal(coverage.status, 'needs_fix')
  assert.deepEqual(coverage.counts, {
    total: 4,
    covered: 1,
    missing: 2,
    invalid: 1,
    enabledRules: 2,
    totalRules: 3
  })
  assert.deepEqual(coverage.actions, {
    canApplyRecommended: true,
    canSave: false
  })
  assert.equal(coverage.message, '1 个 ROI 的报警规则无效；2 个 ROI 需要推荐规则。')
  assert.deepEqual(coverage.rows.map(item => [item.roi_id, item.status, item.enabled_rule_count, item.issue_count]), [
    ['run', 'covered', 1, 0],
    ['fault', 'missing', 0, 0],
    ['pressure', 'invalid', 1, 1],
    ['mode', 'missing', 0, 0]
  ])
  assert.equal(coverage.rows[1].detail, '仅存在未启用规则，请启用一条规则或应用推荐规则。')
  assert.equal(coverage.rows[2].detail, 'Pressure 的报警阈值必须是数字。')
})

test('applyCabinetTemplateAlarmRulesToRois copies template rules to matching missing roi only', () => {
  const template = {
    name: 'Pump Rules',
    indicators: [
      {
        id: 'tpl-run',
        name: 'Run Light',
        alarm_rules: [
          { id: 'tpl-run-rule', enabled: true, condition: 'state_not', state: 'on', severity: 'warning' }
        ]
      }
    ],
    meters: [
      {
        id: 'tpl-current',
        name: 'Current Meter',
        alarm_rules: [
          { id: 'tpl-current-rule', enabled: true, condition: 'value_gt', threshold: 90, severity: 'warning' }
        ]
      }
    ],
    switches: [
      {
        id: 'tpl-mode',
        name: 'Mode Switch',
        alarm_rules: [
          { id: 'tpl-mode-rule', enabled: true, condition: 'state_not', state: 'auto', severity: 'warning' }
        ]
      }
    ]
  }
  const activeRules = [
    { id: 'local-fault-rule', enabled: true, condition: 'state_is', state: 'on', severity: 'critical' }
  ]

  const result = applyCabinetTemplateAlarmRulesToRois({
    template,
    indicators: [
      { id: 'run-local', name: 'Run Light', x: 1, alarm_rules: [] },
      { id: 'fault-local', name: 'Fault Light', alarm_rules: activeRules },
      { id: 'spare-local', name: 'Spare Light', alarm_rules: [] }
    ],
    meters: [
      {
        id: 'current-local',
        name: 'Current Meter',
        center_x: 88,
        alarm_rules: [
          { id: 'disabled-meter-rule', enabled: false, condition: 'value_gt', threshold: 100 }
        ]
      }
    ],
    switches: [
      { id: 'mode-local', name: 'Mode Switch', normal_state: 'auto', alarm_rules: [] }
    ]
  })

  assert.deepEqual(result.counts, {
    applied: 3,
    skipped: 1,
    missingTemplate: 1,
    total: 5
  })
  assert.equal(result.message, '已为 3 个 ROI 应用模板报警规则；1 个 ROI 已有启用规则；1 个 ROI 没有匹配的模板规则。')
  assert.equal(result.indicators[0].alarm_rules[0].id, 'tpl-run-rule')
  assert.notEqual(result.indicators[0].alarm_rules, template.indicators[0].alarm_rules)
  assert.deepEqual(result.indicators[1].alarm_rules, activeRules)
  assert.equal(result.meters[0].center_x, 88)
  assert.equal(result.meters[0].alarm_rules[0].threshold, 90)
  assert.equal(result.switches[0].alarm_rules[0].state, 'auto')
})

test('buildRoiAlarmRuleCopyTargetGroups prepares same-room and same-cabinet quick selections', () => {
  const currentCamera = {
    id: 'source',
    room: 'Pump Room',
    config: { cabinet_template_category: 'pump_control' }
  }
  const candidates = [
    { id: 'source', name: 'Source', room: 'Pump Room', config: { cabinet_template_category: 'pump_control' } },
    { id: 'cam-a', name: 'Pump A', room: 'Pump Room', config: { cabinet_template_category: 'pump_control' } },
    { id: 'cam-b', name: 'Pump B', room: 'Pump Room', config: { cabinet_template_category: 'power_distribution' } },
    { id: 'cam-c', name: 'Generator', room: 'Generator Room', config: { cabinet_template_category: 'pump_control' } },
    { id: 'cam-d', name: 'Custom', room: '', config: {} }
  ]

  const groups = buildRoiAlarmRuleCopyTargetGroups({ currentCamera, candidates })

  assert.deepEqual(groups.all.ids, ['cam-a', 'cam-b', 'cam-c', 'cam-d'])
  assert.deepEqual(groups.sameRoom.ids, ['cam-a', 'cam-b'])
  assert.deepEqual(groups.sameCabinetType.ids, ['cam-a', 'cam-c'])
  assert.equal(groups.all.label, '全部目标 (4)')
  assert.equal(groups.sameRoom.label, '同机房 (2)')
  assert.equal(groups.sameCabinetType.label, '同柜体类型 (2)')
})

test('buildRoiAlarmRuleCopyResultSummary makes per-target copy feedback readable', () => {
  const summary = buildRoiAlarmRuleCopyResultSummary({
    copied: 1,
    totals: {
      applied: 3,
      skipped_existing: 1,
      missing_match: 2,
      missing_source_rules: 1
    },
    targets: [
      {
        camera_id: 'cam-a',
        camera_name: 'Pump A',
        status: 'updated',
        applied: 3,
        skipped_existing: 1,
        missing_match: 0,
        missing_source_rules: 0
      },
      {
        camera_id: 'cam-b',
        camera_name: 'Pump B',
        status: 'no_changes',
        applied: 0,
        skipped_existing: 0,
        missing_match: 2,
        missing_source_rules: 1
      }
    ]
  })

  assert.equal(summary.status, 'partial')
  assert.equal(summary.message, '已复制报警规则到 1 台摄像头；应用 3 条 ROI 规则；跳过 1 个已有 ROI；2 个 ROI 未匹配；1 个源 ROI 无规则。')
  assert.equal(summary.rows[0].camera_name, 'Pump A')
  assert.equal(summary.rows[0].status_text, '已更新')
  assert.equal(summary.rows[0].detail, '应用 3 条；跳过 1 个已有。')
  assert.equal(summary.rows[1].status_text, '无变化')
  assert.equal(summary.rows[1].detail, '2 个未匹配；1 个源 ROI 无规则。')
})

test('buildRoiAlarmRuleCopyResultSummary labels dry-run copy impact as preview', () => {
  const summary = buildRoiAlarmRuleCopyResultSummary({
    dry_run: true,
    copied: 1,
    totals: {
      applied: 1,
      skipped_existing: 0,
      missing_match: 0,
      missing_source_rules: 0
    },
    targets: [
      {
        camera_id: 'cam-a',
        camera_name: 'Pump A',
        status: 'preview',
        applied: 1,
        skipped_existing: 0,
        missing_match: 0,
        missing_source_rules: 0
      }
    ]
  })

  assert.equal(summary.status, 'preview')
  assert.equal(summary.message, '预览：将复制报警规则到 1 台摄像头；将应用 1 条 ROI 规则。')
  assert.equal(summary.rows[0].status_text, '将更新')
})

test('buildRoiAlarmRuleCopyManualMappingRows extracts unmatched source ROI rows', () => {
  const rows = buildRoiAlarmRuleCopyManualMappingRows({
    targets: [
      {
        camera_id: 'cam-a',
        camera_name: 'Pump A',
        rows: [
          {
            roi_type: 'indicator',
            source_roi_id: 'run-source',
            source_roi_name: 'Run Lamp',
            status: 'missing_match'
          },
          {
            roi_type: 'meter',
            source_roi_id: 'current',
            source_roi_name: 'Current Meter',
            status: 'applied',
            target_roi_id: 'current-local'
          },
          {
            roi_type: 'switch',
            source_roi_id: 'mode',
            source_roi_name: 'Mode Switch',
            status: 'missing_source_rules'
          }
        ]
      }
    ]
  })

  assert.deepEqual(rows, [
    {
      key: 'cam-a:indicator:run-source',
      camera_id: 'cam-a',
      camera_name: 'Pump A',
      roi_type: 'indicator',
      source_roi_id: 'run-source',
      source_roi_name: 'Run Lamp',
      target_roi_id: ''
    }
  ])
})

test('buildRoiAlarmRuleCopyTargetRoiOptions groups target ROI choices by camera and type', () => {
  const options = buildRoiAlarmRuleCopyTargetRoiOptions([
    {
      id: 'cam-a',
      indicators: [
        { id: 'run-local', name: 'Run Lamp' },
        { id: '', name: 'Invalid Lamp' }
      ],
      meters: [{ id: 'amp-local', name: 'Amp Meter' }],
      switches: [{ id: 'mode-local', name: 'Mode Switch' }]
    }
  ])

  assert.deepEqual(options['cam-a'].indicator, [
    { value: 'run-local', label: 'Run Lamp / run-local' }
  ])
  assert.deepEqual(options['cam-a'].meter, [
    { value: 'amp-local', label: 'Amp Meter / amp-local' }
  ])
  assert.deepEqual(options['cam-a'].switch, [
    { value: 'mode-local', label: 'Mode Switch / mode-local' }
  ])
})

test('serializeRoiAlarmRuleCopyMappings groups selected manual mappings for backend payload', () => {
  const mappings = serializeRoiAlarmRuleCopyMappings([
    {
      camera_id: 'cam-a',
      roi_type: 'indicator',
      source_roi_id: 'run-source',
      target_roi_id: 'run-local'
    },
    {
      camera_id: 'cam-a',
      roi_type: 'meter',
      source_roi_id: 'current-source',
      target_roi_id: ''
    },
    {
      camera_id: 'cam-b',
      roi_type: 'switch',
      source_roi_id: 'mode-source',
      target_roi_id: 'mode-local'
    }
  ])

  assert.deepEqual(mappings, {
    'cam-a': {
      indicator: {
        'run-source': 'run-local'
      }
    },
    'cam-b': {
      switch: {
        'mode-source': 'mode-local'
      }
    }
  })
})

test('validateCameraDetailRoiPayloads rejects enabled alarm rules with missing fields', () => {
  const result = validateCameraDetailRoiPayloads({
    indicators: buildCameraDetailRoiPayload([
      {
        id: 'indicator-1',
        name: 'Fault Light',
        width: 20,
        height: 20,
        alarm_rules: [
          {
            id: 'indicator-rule',
            enabled: true,
            name: 'Fault on',
            condition: 'state_is',
            state: ''
          }
        ]
      }
    ], 'indicator'),
    meters: buildCameraDetailRoiPayload([
      {
        id: 'meter-1',
        name: 'Pressure',
        width: 20,
        height: 20,
        alarm_rules: [
          {
            id: 'meter-rule',
            enabled: true,
            name: 'High pressure',
            condition: 'value_gt',
            threshold: ''
          }
        ]
      }
    ], 'meter'),
    switches: buildCameraDetailRoiPayload([
      {
        id: 'switch-1',
        name: 'Selector',
        width: 20,
        height: 20,
        states_text: JSON.stringify([
          { code: 'auto', label: 'Auto', angle: 90 },
          { code: 'stop', label: 'Stop', angle: 180 }
        ]),
        alarm_rules: [
          {
            id: 'switch-rule',
            enabled: true,
            name: 'Selector stopped',
            condition: 'unknown_rule'
          }
        ]
      }
    ], 'switch')
  })

  assert.equal(result.ok, false)
  assert.match(result.message, /报警规则状态不能为空/)
  assert.match(result.message, /报警阈值必须是数字/)
  assert.match(result.message, /报警规则条件不支持/)
})

test('validateCameraDetailRoiPayloads accepts disabled alarm rule templates', () => {
  const result = validateCameraDetailRoiPayloads({
    meters: buildCameraDetailRoiPayload([
      {
        id: 'meter-1',
        name: 'Pressure',
        width: 20,
        height: 20,
        alarm_rules: [
          {
            id: 'meter-template',
            enabled: false,
            condition: 'value_gt',
            threshold: ''
          }
        ]
      }
    ], 'meter')
  })

  assert.equal(result.ok, true)
})

test('buildRoiCalibrationSummary surfaces preview and rule match states', () => {
  assert.deepEqual(
    buildRoiCalibrationSummary({
      roi: { id: 'meter-1', name: 'Pressure' },
      runtime: null,
      cameraStatus: 'online',
      previewActive: false
    }),
    {
      state: 'idle',
      tagType: 'info',
      title: '等待预览',
      detail: '请开始分析或 ROI 预览后查看校准反馈。'
    }
  )

  assert.deepEqual(
    buildRoiCalibrationSummary({
      roi: { id: 'meter-1', name: 'Pressure' },
      runtime: {
        is_abnormal: true,
        severity: 'critical',
        rule_name: 'Pressure high',
        rule_message: 'Pressure is above limit.'
      },
      cameraStatus: 'analyzing',
      previewActive: true
    }),
    {
      state: 'rule_matched',
      tagType: 'danger',
      title: '规则命中：Pressure high',
      detail: 'Pressure is above limit.'
    }
  )

  assert.deepEqual(
    buildRoiCalibrationSummary({
      roi: { id: 'meter-1', name: 'Pressure' },
      runtime: {
        is_abnormal: false,
        severity: 'normal',
        quality_ok: true
      },
      cameraStatus: 'analyzing',
      previewActive: false
    }),
    {
      state: 'normal',
      tagType: 'success',
      title: '预览正常',
      detail: '当前 ROI 结果在配置规则和阈值范围内。'
    }
  )
})

test('buildTemplateCalibrationChecklist summarizes applied roi runtime and issues', () => {
  const checklist = buildTemplateCalibrationChecklist({
    templateName: 'Pump Template',
    rois: [
      { id: 'run', name: 'Run Lamp', roi_type: 'indicator' },
      { id: 'pressure', name: 'Pressure', roi_type: 'meter' },
      { id: 'mode', name: 'Mode Switch', roi_type: 'switch' },
      { id: 'spare', name: 'Spare Lamp', roi_type: 'indicator' }
    ],
    runtimeById: {
      run: { roi_id: 'run', severity: 'normal', quality_ok: true, is_abnormal: false, state: 'on' },
      pressure: {
        roi_id: 'pressure',
        severity: 'warning',
        quality_ok: true,
        is_abnormal: true,
        rule_name: 'Pressure high',
        rule_message: 'Pressure is above limit.'
      },
      mode: {
        roi_id: 'mode',
        severity: 'warning',
        quality_ok: false,
        diagnostic_message: 'Switch ROI is too dark.'
      }
    },
    validationIssues: [
      { roi_id: 'spare', roi_name: 'Spare Lamp', message_en: 'Spare Lamp alarm rule state is required.' }
    ],
    previewActive: true
  })

  assert.equal(checklist.template_name, 'Pump Template')
  assert.equal(checklist.status, 'blocked')
  assert.deepEqual(checklist.counts, {
    total: 4,
    passed: 1,
    waiting: 0,
    ruleHits: 1,
    qualityIssues: 1,
    configIssues: 1,
    needsAttention: 3
  })
  assert.deepEqual(checklist.rows.map(item => [item.roi_id, item.status]), [
    ['run', 'passed'],
    ['pressure', 'rule_hit'],
    ['mode', 'quality_issue'],
    ['spare', 'config_issue']
  ])
  assert.equal(checklist.rows[1].detail, 'Pressure is above limit.')
  assert.equal(checklist.rows[2].detail, 'Switch ROI is too dark.')
  assert.equal(checklist.rows[3].detail, 'Spare Lamp 的报警规则状态不能为空。')
})

test('buildTemplateCalibrationSaveState guides when calibrated template roi can be saved', () => {
  assert.deepEqual(buildTemplateCalibrationSaveState(null), {
    canSave: false,
    status: 'idle',
    tagType: 'info',
    buttonText: '保存 ROI 参数',
    message: '请先应用柜体模板，再保存 ROI 参数。'
  })

  assert.deepEqual(
    buildTemplateCalibrationSaveState({
      status: 'blocked',
      counts: {
        total: 3,
        passed: 1,
        waiting: 0,
        ruleHits: 0,
        qualityIssues: 0,
        configIssues: 2
      }
    }),
    {
      canSave: false,
      status: 'blocked',
      tagType: 'danger',
      buttonText: '先修正配置',
      message: '保存前请修正 2 个 ROI 配置问题。'
    }
  )

  assert.deepEqual(
    buildTemplateCalibrationSaveState({
      status: 'checking',
      counts: {
        total: 2,
        passed: 1,
        waiting: 1,
        ruleHits: 0,
        qualityIssues: 0,
        configIssues: 0
      }
    }),
    {
      canSave: false,
      status: 'checking',
      tagType: 'warning',
      buttonText: '等待预览',
      message: '保存前请等待 1 个 ROI 预览结果。'
    }
  )

  assert.deepEqual(
    buildTemplateCalibrationSaveState({
      status: 'needs_attention',
      counts: {
        total: 4,
        passed: 2,
        waiting: 0,
        ruleHits: 1,
        qualityIssues: 1,
        configIssues: 0
      }
    }),
    {
      canSave: true,
      status: 'needs_attention',
      tagType: 'warning',
      buttonText: '保存待核对参数',
      message: '请检查 1 个规则命中 和 1 个质量问题；保存参数后仍需逐点样本核对。'
    }
  )

  assert.deepEqual(
    buildTemplateCalibrationSaveState({
      status: 'passed',
      counts: {
        total: 3,
        passed: 3,
        waiting: 0,
        ruleHits: 0,
        qualityIssues: 0,
        configIssues: 0
      }
    }),
    {
      canSave: true,
      status: 'passed',
      tagType: 'success',
      buttonText: '保存 ROI 参数',
      message: '全部 3 个 ROI 预览结果正常，可保存参数并继续逐点核对。'
    }
  )
})

test('buildRoiWizardSteps guides field operators through roi setup', () => {
  assert.deepEqual(
    buildRoiWizardSteps({
      roi: null,
      roiKind: 'indicator',
      runtime: null,
      validationIssues: [],
      previewActive: false
    }).map(step => [step.key, step.status]),
    [
      ['draw', 'process'],
      ['type', 'wait'],
      ['calibration', 'wait'],
      ['rules', 'wait'],
      ['preview', 'wait'],
      ['save', 'wait']
    ]
  )

  const steps = buildRoiWizardSteps({
    roi: {
      id: 'meter-1',
      name: 'Pressure',
      alarm_rules: [
        {
          id: 'pressure-high',
          enabled: true,
          condition: 'value_gt',
          threshold: 80
        }
      ]
    },
    roiKind: 'meter',
    runtime: {
      value: 52.2,
      quality_ok: true,
      is_abnormal: false
    },
    validationIssues: [],
    previewActive: false
  })

  assert.deepEqual(steps.map(step => step.status), ['finish', 'finish', 'finish', 'finish', 'finish', 'finish'])
})

test('buildRoiWizardSteps keeps invalid rules visible before saving', () => {
  const steps = buildRoiWizardSteps({
    roi: {
      id: 'switch-1',
      name: 'Selector',
      alarm_rules: [
        {
          id: 'switch-stop',
          enabled: true,
          condition: 'state_is',
          state: ''
        }
      ]
    },
    roiKind: 'switch',
    runtime: {
      value: 180,
      quality_ok: false,
      diagnostic_message: 'ROI is too blurry for reliable recognition.'
    },
    validationIssues: [
      {
        field: 'alarm_rules[0].state',
        message_en: 'Selector alarm rule state is required.'
      }
    ],
    previewActive: true
  })

  assert.deepEqual(steps.map(step => [step.key, step.status]), [
    ['draw', 'finish'],
    ['type', 'finish'],
    ['calibration', 'error'],
    ['rules', 'error'],
    ['preview', 'finish'],
    ['save', 'error']
  ])
  assert.match(steps.find(step => step.key === 'rules').detail, /修正规则字段/)
})

test('buildCameraDetailRoiPayload normalizes field shorthand switch states', () => {
  const payload = buildCameraDetailRoiPayload(
    [
      {
        id: 'switch-1',
        name: 'Switch 1',
        x: 5,
        y: 6,
        width: 20,
        height: 20,
        states_text: '[\u81ea\u52a8]',
        normal_state: 'auto'
      }
    ],
    'switch'
  )

  assert.deepEqual(payload[0].states.map(state => state.code), ['auto', 'manual'])
  assert.deepEqual(payload[0].states.map(state => state.angle), [90, 270])

  const validation = validateCameraDetailRoiPayloads({ switches: payload })
  assert.equal(validation.ok, true)
})

test('buildCameraDetailRoiPayload normalizes paired field shorthand switch states', () => {
  const cases = [
    ['[\u81ea\u52a8/\u624b\u52a8]', ['auto', 'manual']],
    ['\u81ea\u52a8\uff0f\u624b\u52a8', ['auto', 'manual']],
    ['auto/manual', ['auto', 'manual']]
  ]

  for (const [statesText, expectedCodes] of cases) {
    const payload = buildCameraDetailRoiPayload(
      [
        {
          id: 'switch-1',
          name: 'Switch 1',
          x: 5,
          y: 6,
          width: 20,
          height: 20,
          states_text: statesText,
          normal_state: 'auto'
        }
      ],
      'switch'
    )

    assert.deepEqual(payload[0].states.map(state => state.code), expectedCodes)
    assert.equal(validateCameraDetailRoiPayloads({ switches: payload }).ok, true)
  }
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

test('buildCameraDetailRoiPayload uses conservative water leak defaults', () => {
  const payload = buildCameraDetailRoiPayload(
    [
      {
        id: 'water-1',
        name: 'Pump Floor',
        x: 1,
        y: 2,
        width: 30,
        height: 40
      }
    ],
    'water_leak'
  )

  assert.equal(payload[0].diff_threshold, 30)
  assert.equal(payload[0].change_ratio_threshold, 0.3)
})

test('summarizeRoiSaveResults reports full success when every ROI save request succeeds', () => {
  const summary = summarizeRoiSaveResults([
    { key: 'indicators', status: 'fulfilled' },
    { key: 'meters', status: 'fulfilled' },
    { key: 'switches', status: 'fulfilled' },
    { key: 'water_leak_rois', status: 'fulfilled' }
  ])

  assert.deepEqual(summary, {
    ok: true,
    message: 'ROI 配置已保存。',
    savedKeys: ['indicators', 'meters', 'switches', 'water_leak_rois'],
    failedKeys: []
  })
})

test('summarizeRoiSaveResults keeps switch save failures visible without hiding saved ROI types', () => {
  const summary = summarizeRoiSaveResults([
    { key: 'indicators', status: 'fulfilled' },
    { key: 'meters', status: 'fulfilled' },
    {
      key: 'switches',
      status: 'rejected',
      reason: {
        response: {
          data: {
            detail: 'State anchor JSON is invalid.'
          }
        }
      }
    },
    { key: 'water_leak_rois', status: 'fulfilled' }
  ])

  assert.equal(summary.ok, false)
  assert.deepEqual(summary.savedKeys, ['indicators', 'meters', 'water_leak_rois'])
  assert.deepEqual(summary.failedKeys, ['switches'])
  assert.equal(
    summary.message,
    '指示灯 ROI、仪表 ROI、积水 ROI 已保存。开关 ROI 保存失败：状态锚点配置无法识别。'
  )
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

test('buildCameraDetailRoiPayload preserves digital meter calibration fields', () => {
  const payload = buildCameraDetailRoiPayload(
    [
      {
        id: 'digital-meter-1',
        name: 'Digital Current',
        x: 1,
        y: 2,
        width: 30,
        height: 40,
        meter_type: 'digital',
        digital_decimal_places: 1,
        digital_scale: 0.1,
        digital_offset: 2,
        digital_polarity: 'bright',
        digital_min_digits: 3,
        digital_max_digits: 4,
        digital_value_min: 360,
        digital_value_max: 430,
        digital_require_decimal_point: false,
        digital_forbid_decimal_point: true,
        meter_max_delta: 20,
        meter_max_change_ratio: 0.1,
        meter_stability_window: 7,
        meter_hold_last_good_frames: 4,
        ocr_enabled: true,
        ocr_backend: 'opencv_digit',
        ocr_min_confidence: 0.72
      }
    ],
    'meter'
  )

  assert.equal(payload[0].meter_type, 'digital')
  assert.equal(payload[0].digital_decimal_places, 1)
  assert.equal(payload[0].digital_scale, 0.1)
  assert.equal(payload[0].digital_offset, 2)
  assert.equal(payload[0].digital_polarity, 'bright')
  assert.equal(payload[0].digital_min_digits, 3)
  assert.equal(payload[0].digital_max_digits, 4)
  assert.equal(payload[0].digital_value_min, 360)
  assert.equal(payload[0].digital_value_max, 430)
  assert.equal(payload[0].digital_require_decimal_point, false)
  assert.equal(payload[0].digital_forbid_decimal_point, true)
  assert.equal(payload[0].meter_max_delta, 20)
  assert.equal(payload[0].meter_max_change_ratio, 0.1)
  assert.equal(payload[0].meter_stability_window, 7)
  assert.equal(payload[0].meter_hold_last_good_frames, 4)
  assert.equal(payload[0].ocr_enabled, true)
  assert.equal(payload[0].ocr_backend, 'opencv_digit')
  assert.equal(payload[0].ocr_min_confidence, 0.72)
})

test('buildCameraDetailRoiPayload preserves analog pointer backend', () => {
  const payload = buildCameraDetailRoiPayload(
    [
      {
        id: 'analog-meter-1',
        name: 'Analog Current',
        x: 1,
        y: 2,
        width: 30,
        height: 40,
        meter_type: 'analog',
        pointer_backend: 'panel_pointer',
        panel_detection_profile: 'low_horizontal',
        scale_calibration_enabled: true,
        scale_major_divisions: 5,
        scale_minor_per_major: 5,
        scale_value_per_major: 0.5,
        angle_calibration_points: [
          { angle: 180, value: 0 },
          { angle: 90, value: 400 }
        ]
      }
    ],
    'meter'
  )

  assert.equal(payload[0].meter_type, 'analog')
  assert.equal(payload[0].pointer_backend, 'panel_pointer')
  assert.equal(payload[0].panel_detection_profile, 'low_horizontal')
  assert.equal(payload[0].scale_calibration_enabled, true)
  assert.equal(payload[0].scale_major_divisions, 5)
  assert.equal(payload[0].scale_minor_per_major, 5)
  assert.equal(payload[0].scale_value_per_major, 0.5)
  assert.deepEqual(payload[0].angle_calibration_points, [
    { angle: 180, value: 0 },
    { angle: 90, value: 400 }
  ])
})

test('meter pointer backend options guide field staff by meter shape', () => {
  const options = getMeterPointerBackendOptions()

  assert.equal(options.length >= 3, true)
  assert.equal(options.some(option => option.value === 'line_pointer' && option.recommendedPreset === 'round_pressure'), true)
  assert.equal(options.some(option => option.value === 'panel_pointer' && option.recommendedPreset === 'square_panel'), true)

  const panelGuide = getMeterPointerBackendGuide('panel_pointer')
  assert.equal(panelGuide.value, 'panel_pointer')
  assert.equal(panelGuide.recommendedHsvText, '[0,0,0] ~ [179,90,150]')
  assert.equal(panelGuide.recommendedPreset, 'square_panel')
  assert.match(panelGuide.constraintHint, /panel_detection_profile|面板表/)
})

test('meter pointer archetype options enumerate field templates', () => {
  const options = getMeterPointerArchetypeOptions()

  assert.equal(options.length, 5)
  assert.equal(options.some(option => option.value === 'round_pressure' && /2\.5MPa/.test(option.label)), true)
  assert.equal(options.some(option => option.value === 'round_pressure_4mpa' && /4MPa/.test(option.label)), true)
  assert.equal(options.some(option => option.value === 'round_vacuum'), true)
  assert.equal(options.some(option => option.value === 'square_panel_voltage'), true)
  assert.equal(options.some(option => option.value === 'square_panel_current'), true)
})

test('meter pointer archetype template export renders importable JSON', () => {
  const voltmeterJson = exportMeterPointerArchetypeTemplate('square_panel_voltage')
  const voltmeter = JSON.parse(voltmeterJson)[0]

  assert.equal(voltmeter.pointer_backend, 'panel_pointer')
  assert.equal(voltmeter.panel_detection_profile, 'upper_vertical')
  assert.equal(voltmeter.meter_max_delta, 18)
  assert.equal(voltmeter.meter_max_change_ratio, 0.04)
  assert.equal(voltmeter.meter_stability_window, 7)
  assert.equal(voltmeter.meter_hold_last_good_frames, 6)
  assert.equal(voltmeter.unit, 'V')
  assert.equal(voltmeter.scale_max, 450)
  assert.equal(voltmeter.angle_calibration_points.length, 5)

  const roundJson = exportMeterPointerArchetypeTemplate('round_pressure_4mpa')
  const roundMeter = JSON.parse(roundJson)[0]
  assert.equal(roundMeter.pointer_backend, 'line_pointer')
  assert.equal(roundMeter.scale_max, 4.0)
  assert.deepEqual(roundMeter.needle_hsv_upper, [179, 150, 170])
})

test('buildAnalogMeterScaleCalibrationPoints builds linear points for round and panel meters', () => {
  const roundPoints = buildAnalogMeterScaleCalibrationPoints({
    scale_min: 0,
    angle_min: 45,
    angle_max: 315,
    scale_major_divisions: 5,
    scale_value_per_major: 0.5
  })

  assert.deepEqual(roundPoints, [
    { angle: 45, value: 0 },
    { angle: 99, value: 0.5 },
    { angle: 153, value: 1 },
    { angle: 207, value: 1.5 },
    { angle: 261, value: 2 },
    { angle: 315, value: 2.5 }
  ])

  const panelPoints = buildAnalogMeterScaleCalibrationPoints({
    scale_min: 0,
    angle_min: 180,
    angle_max: 90,
    scale_major_divisions: 3,
    scale_value_per_major: 150
  })

  assert.deepEqual(panelPoints, [
    { angle: 180, value: 0 },
    { angle: 150, value: 150 },
    { angle: 120, value: 300 },
    { angle: 90, value: 450 }
  ])
})

test('buildAnalogMeterScaleCalibrationPoints supports major and minor generation modes', () => {
  const majorPoints = buildAnalogMeterScaleCalibrationPoints({
    scale_min: 0,
    angle_min: 45,
    angle_max: 315,
    scale_major_divisions: 5,
    scale_minor_per_major: 5,
    scale_value_per_major: 0.5,
    scale_calibration_mode: 'major'
  })
  assert.equal(majorPoints.length, 6)

  const minorPoints = buildAnalogMeterScaleCalibrationPoints({
    scale_min: 0,
    angle_min: 45,
    angle_max: 315,
    scale_major_divisions: 5,
    scale_minor_per_major: 5,
    scale_value_per_major: 0.5,
    scale_calibration_mode: 'minor'
  })
  assert.equal(minorPoints.length, 26)
  assert.deepEqual(minorPoints[0], { angle: 45, value: 0 })
  assert.deepEqual(minorPoints[minorPoints.length - 1], { angle: 315, value: 2.5 })
})

test('summarizeAnalogMeterScaleCalibration returns preview values for field staff', () => {
  const summary = summarizeAnalogMeterScaleCalibration({
    scale_min: 0,
    angle_min: 180,
    angle_max: 90,
    scale_major_divisions: 3,
    scale_minor_per_major: 5,
    scale_value_per_major: 150,
    scale_calibration_mode: 'minor'
  })

  assert.equal(summary.totalMinorDivisions, 15)
  assert.equal(summary.generatedPointCount, 16)
  assert.equal(summary.predictedScaleMax, 450)
})

test('buildAnalogMeterScaleCalibrationPreview maps generated points to dial coordinates', () => {
  const preview = buildAnalogMeterScaleCalibrationPreview({
    scale_min: 0,
    angle_min: 180,
    angle_max: 90,
    scale_major_divisions: 3,
    scale_minor_per_major: 5,
    scale_value_per_major: 150,
    scale_calibration_mode: 'major'
  })

  assert.equal(preview.points.length, 4)
  assert.equal(preview.points[0].isMajor, true)
  assert.equal(preview.points[0].angle, 180)
  assert.equal(preview.points[0].value, 0)
  assert.equal(preview.points[0].x, 8)
  assert.equal(preview.points[0].y, 50)
  assert.equal(preview.points[preview.points.length - 1].angle, 90)
  assert.equal(preview.points[preview.points.length - 1].x, 50)
  assert.equal(preview.points[preview.points.length - 1].y, 8)
})

test('meter digital OCR backend options guide field staff by display type', () => {
  const options = getMeterDigitalOcrBackendOptions()

  assert.equal(options.length >= 2, true)
  assert.equal(options.some(option => option.value === 'auto_profile' && option.recommendedPreset === 'auto_profile'), true)
  assert.equal(options.some(option => option.value === 'opencv_digit' && option.recommendedPreset === 'clean_segment'), true)
  assert.equal(options.some(option => option.value === 'external_command' && option.recommendedPreset === 'external_command'), true)
  assert.equal(options.some(option => option.value === 'seven_segment_field' && option.recommendedPreset === 'field_segment'), true)
  assert.equal(options.some(option => option.value === 'red_led_segment_field' && option.recommendedPreset === 'red_led_segment'), true)
  assert.equal(options.some(option => option.value === 'red_led_segment_field_v2' && option.recommendedPreset === 'red_led_segment_v2'), true)
  assert.equal(options.some(option => option.value === 'green_led_segment_field_v2' && option.recommendedPreset === 'green_led_segment_v2'), true)

  const fieldGuide = getMeterDigitalOcrBackendGuide('external_command')
  assert.equal(fieldGuide.value, 'external_command')
  assert.equal(fieldGuide.title, '复杂 LCD / LED 增强识别')
  assert.equal(fieldGuide.recommendedPreset, 'external_command')
  assert.match(fieldGuide.scene, /灰色 LCD|红黄 LED/)
  assert.match(fieldGuide.backendHint, /digital_meter_ocr\.py|DIGITAL_METER_OCR_COMMAND/)
  assert.match(fieldGuide.constraintHint, /位数|值域|360-430/)

  const segmentGuide = getMeterDigitalOcrBackendGuide('seven_segment_field')
  assert.equal(segmentGuide.value, 'seven_segment_field')
  assert.equal(segmentGuide.recommendedPreset, 'field_segment')
  assert.match(segmentGuide.constraintHint, /浅底深字 LCD|位数/)

  const redV2Guide = getMeterDigitalOcrBackendGuide('red_led_segment_field_v2')
  assert.equal(redV2Guide.value, 'red_led_segment_field_v2')
  assert.equal(redV2Guide.recommendedPreset, 'red_led_segment_v2')
  assert.match(redV2Guide.scene, /显示窗二次裁剪|红色 LED/)
  assert.match(redV2Guide.constraintHint, /显示窗二次裁剪|固定数字位数/)

  const greenV2Guide = getMeterDigitalOcrBackendGuide('green_led_segment_field_v2')
  assert.equal(greenV2Guide.value, 'green_led_segment_field_v2')
  assert.equal(greenV2Guide.recommendedPreset, 'green_led_segment_v2')
  const autoGuide = getMeterDigitalOcrBackendGuide('auto_profile')
  assert.equal(autoGuide.value, 'auto_profile')
  assert.equal(autoGuide.recommendedPreset, 'auto_profile')
  assert.match(autoGuide.scene, /LCD|LED/)
  assert.match(autoGuide.constraintHint, /位数|值域/)
  assert.match(greenV2Guide.scene, /绿色|显示窗二次裁剪/)
  assert.match(greenV2Guide.constraintHint, /绿色|显示窗二次裁剪/)
})

test('applyMeterDigitalOcrRecommendation fills practical digital meter defaults', () => {
  const autoDraft = applyMeterDigitalOcrRecommendation({}, 'auto_profile')
  assert.equal(autoDraft.ocr_enabled, true)
  assert.equal(autoDraft.ocr_backend, 'auto_profile')
  assert.equal(autoDraft.ocr_min_confidence, 0.5)
  assert.equal(autoDraft.digital_polarity, 'auto')
  assert.equal(autoDraft.digital_min_digits, 0)
  assert.equal(autoDraft.digital_max_digits, 0)

  const cleanDraft = applyMeterDigitalOcrRecommendation({
    ocr_enabled: true,
    ocr_backend: 'external_command',
    ocr_min_confidence: 0.9
  }, 'clean_segment')

  assert.equal(cleanDraft.ocr_enabled, false)
  assert.equal(cleanDraft.ocr_backend, 'opencv_digit')
  assert.equal(cleanDraft.ocr_min_confidence, 0.75)
  assert.equal(cleanDraft.digital_polarity, 'auto')

  const fieldDraft = applyMeterDigitalOcrRecommendation({
    ocr_enabled: false,
    ocr_backend: 'opencv_digit',
    ocr_min_confidence: 0.75
  }, 'field_ocr')

  assert.equal(fieldDraft.ocr_enabled, true)
  assert.equal(fieldDraft.ocr_backend, 'auto_profile')
  assert.equal(fieldDraft.ocr_min_confidence, 0.5)
  assert.equal(fieldDraft.ocr_digits_only, false)
  assert.equal(fieldDraft.digital_min_digits, 0)
  assert.equal(fieldDraft.digital_max_digits, 0)
  assert.equal(fieldDraft.digital_value_min, null)
  assert.equal(fieldDraft.digital_value_max, null)
  assert.equal(fieldDraft.digital_require_decimal_point, false)
  assert.equal(fieldDraft.digital_forbid_decimal_point, false)
  assert.equal(Object.hasOwn(fieldDraft, 'ocr_command'), false)
  assert.equal(Object.hasOwn(fieldDraft, 'ocr_timeout_seconds'), false)

  const externalDraft = applyMeterDigitalOcrRecommendation({}, 'external_command')
  assert.equal(externalDraft.ocr_enabled, true)
  assert.equal(externalDraft.ocr_backend, 'external_command')
  assert.equal(externalDraft.ocr_min_confidence, 0.85)
  assert.equal(externalDraft.ocr_digits_only, true)
  assert.equal(externalDraft.ocr_command, '')
  assert.equal(externalDraft.ocr_timeout_seconds, 8)

  const segmentDraft = applyMeterDigitalOcrRecommendation({}, 'field_segment')
  assert.equal(segmentDraft.ocr_enabled, true)
  assert.equal(segmentDraft.ocr_backend, 'seven_segment_field')
  assert.equal(segmentDraft.ocr_min_confidence, 0.7)
  assert.equal(segmentDraft.digital_polarity, 'dark')

  const redDraft = applyMeterDigitalOcrRecommendation({}, 'red_led_segment')
  assert.equal(redDraft.ocr_enabled, true)
  assert.equal(redDraft.ocr_backend, 'red_led_segment_field')
  assert.equal(redDraft.digital_polarity, 'bright')
  assert.equal(redDraft.digital_require_decimal_point, true)

  const redV2Draft = applyMeterDigitalOcrRecommendation({}, 'red_led_segment_v2')
  assert.equal(redV2Draft.ocr_enabled, true)
  assert.equal(redV2Draft.ocr_backend, 'red_led_segment_field_v2')
  assert.equal(redV2Draft.ocr_min_confidence, 0.55)
  assert.equal(redV2Draft.digital_polarity, 'bright')
  assert.equal(redV2Draft.digital_require_decimal_point, true)

  const greenV2Draft = applyMeterDigitalOcrRecommendation({}, 'green_led_segment_v2')
  assert.equal(greenV2Draft.ocr_enabled, true)
  assert.equal(greenV2Draft.ocr_backend, 'green_led_segment_field_v2')
  assert.equal(greenV2Draft.ocr_min_confidence, 0.55)
  assert.equal(greenV2Draft.digital_polarity, 'bright')
  assert.equal(greenV2Draft.digital_require_decimal_point, true)
})

test('applyMeterPointerBackendRecommendation fills practical analog meter defaults', () => {
  const roundDraft = applyMeterPointerBackendRecommendation({
    pointer_backend: 'legacy_farthest_point',
    needle_hsv_lower: [],
    needle_hsv_upper: []
  }, 'round_pressure')

  assert.equal(roundDraft.pointer_backend, 'line_pointer')
  assert.deepEqual(roundDraft.needle_hsv_lower, [0, 0, 0])
  assert.deepEqual(roundDraft.needle_hsv_upper, [179, 150, 170])
  assert.equal(roundDraft.panel_detection_profile, '')
  assert.deepEqual(roundDraft.angle_calibration_points, [])

  const vacuumDraft = applyMeterPointerBackendRecommendation({}, 'round_vacuum')
  assert.equal(vacuumDraft.pointer_backend, 'line_pointer')
  assert.deepEqual(vacuumDraft.needle_hsv_upper, [179, 150, 160])

  const round4Draft = applyMeterPointerBackendRecommendation({}, 'round_pressure_4mpa')
  assert.equal(round4Draft.pointer_backend, 'line_pointer')
  assert.deepEqual(round4Draft.needle_hsv_upper, [179, 150, 170])

  const panelVoltageDraft = applyMeterPointerBackendRecommendation({
    pointer_backend: 'line_pointer',
    needle_hsv_lower: [],
    needle_hsv_upper: []
  }, 'square_panel_voltage')

  assert.equal(panelVoltageDraft.pointer_backend, 'panel_pointer')
  assert.deepEqual(panelVoltageDraft.needle_hsv_lower, [0, 0, 0])
  assert.deepEqual(panelVoltageDraft.needle_hsv_upper, [179, 100, 150])
  assert.equal(panelVoltageDraft.panel_detection_profile, 'upper_vertical')
  assert.equal(panelVoltageDraft.meter_max_delta, 18)
  assert.equal(panelVoltageDraft.meter_max_change_ratio, 0.04)
  assert.equal(panelVoltageDraft.meter_stability_window, 7)
  assert.equal(panelVoltageDraft.meter_hold_last_good_frames, 6)
  assert.equal(panelVoltageDraft.angle_min, 180)
  assert.equal(panelVoltageDraft.angle_max, 90)
  assert.equal(panelVoltageDraft.angle_calibration_points.length, 5)

  const panelCurrentDraft = applyMeterPointerBackendRecommendation({}, 'square_panel_current')
  assert.equal(panelCurrentDraft.pointer_backend, 'panel_pointer')
  assert.deepEqual(panelCurrentDraft.needle_hsv_upper, [179, 120, 170])
  assert.equal(panelCurrentDraft.panel_detection_profile, 'low_horizontal')
  assert.equal(panelCurrentDraft.meter_max_delta, 16)
  assert.equal(panelCurrentDraft.meter_max_change_ratio, 0.05)
  assert.equal(panelCurrentDraft.meter_stability_window, 7)
  assert.equal(panelCurrentDraft.meter_hold_last_good_frames, 6)
  assert.equal(panelCurrentDraft.angle_calibration_points.length, 5)
})

test('pressure preset matches its 2.5 MPa field template and selects line pointer', () => {
  const pressure = applyCabinetMeterPreset({ id: 'meter-1', meter_type: 'analog' }, 'pressure')

  assert.equal(pressure.scale_max, 2.5)
  assert.equal(pressure.unit, 'MPa')
  assert.equal(pressure.pointer_backend, 'line_pointer')
  assert.deepEqual(pressure.angle_calibration_points, [])

  const digitalPressure = applyCabinetMeterPreset({ id: 'meter-2', meter_type: 'digital' }, 'pressure')
  assert.equal(digitalPressure.meter_type, 'digital')
  assert.equal(digitalPressure.pointer_backend, undefined)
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
  assert.match(result.message, /ROI 宽高必须大于 0/)
  assert.match(result.message, /H 值必须在 0 到 179 之间/)
  assert.match(result.message, /S\/V 值必须在 0 到 255 之间/)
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
  assert.match(result.message, /档位编码不能重复/)
  assert.match(result.message, /档位角度必须在 -360 到 360 之间/)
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

test('validateCameraDetailRoiPayloads rejects conflicting digital meter constraints', () => {
  const result = validateCameraDetailRoiPayloads({
    meters: buildCameraDetailRoiPayload([
      {
        id: 'meter-1',
        name: 'digital-meter',
        width: 30,
        height: 40,
        meter_type: 'digital',
        digital_min_digits: 4,
        digital_max_digits: 3,
        digital_require_decimal_point: true,
        digital_forbid_decimal_point: true
      }
    ], 'meter')
  })

  assert.equal(result.ok, false)
  assert.match(result.message, /digital-meter/)
  assert.match(result.message, /最小位数/)
  assert.match(result.message, /小数点/)
})

test('validateCameraDetailRoiPayloads rejects edge-centered analog meter configs', () => {
  const result = validateCameraDetailRoiPayloads({
    meters: buildCameraDetailRoiPayload([
      {
        id: 'meter-1',
        name: 'analog-meter',
        width: 30,
        height: 40,
        meter_type: 'analog',
        pointer_backend: 'line_pointer',
        center_x: 1,
        center_y: 2,
        angle_min: 0,
        angle_max: 180
      }
    ], 'meter')
  })

  assert.equal(result.ok, false)
  assert.match(result.message, /analog-meter/)
  assert.match(result.message, /中心点/)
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

test('getRoiRuntimeHint explains duration confirmation progress', () => {
  assert.equal(
    getRoiRuntimeHint({ required_duration_seconds: 10, abnormal_duration_seconds: 4.2 }),
    '持续确认 4.2/10.0 秒'
  )
  assert.equal(
    getRoiRuntimeHint({ required_duration_seconds: 10, abnormal_duration_seconds: 10, duration_confirmed: true }),
    '持续确认已完成 (10.0 秒)'
  )
})

test('getRoiRuntimeHint recommends recalibration after repeated quality failures', () => {
  assert.equal(
    getRoiRuntimeHint({
      calibration_recommended: true,
      quality_issue_count: 3,
      required_quality_issue_count: 3
    }),
    '图像质量连续异常 3/3 帧，建议重新标定 ROI 或检查镜头'
  )
})

test('getRoiRuntimeHint includes OCR candidate evidence', () => {
  assert.equal(
    getRoiRuntimeHint({
      ocr_text: '1179',
      ocr_confidence: 0.84
    }),
    'OCR 1179 (0.84)'
  )
})

test('getRoiRuntimeHint explains rejected OCR candidates', () => {
  assert.equal(
    getRoiRuntimeHint({
      ocr_text: '8',
      ocr_confidence: 0.68,
      ocr_accepted: false,
      ocr_min_confidence: 0.75,
      ocr_rejected_reason: 'below_min_confidence'
    }),
    'OCR 8 (0.68, 未采用: 低于阈值 0.75)'
  )
})

test('getRoiRuntimeHint includes pointer backend evidence', () => {
  assert.equal(
    getRoiRuntimeHint({
      pointer_backend: 'line_pointer',
      pointer_angle: 45.123,
      pointer_confidence: 0.84
    }),
    'Pointer line_pointer 45.1° (0.84)'
  )
})

test('getRoiRuntimeHint explains broad pointer HSV fallback', () => {
  assert.equal(
    getRoiRuntimeHint({
      pointer_backend: 'line_pointer',
      pointer_angle: 72.1,
      pointer_confidence: 0.76,
      needle_hsv_range_too_broad: true
    }),
    'Pointer line_pointer 72.1° (0.76) | 指针 HSV 范围过宽，已启用径向扫描兜底，请现场尽量只框住真实指针颜色'
  )
})

test('getRoiRuntimeHint explains pointer geometry and calibration warnings', () => {
  assert.equal(
    getRoiRuntimeHint({
      pointer_backend: 'line_pointer',
      pointer_geometry_source: 'configured_center',
      angle_calibration_warning: '未配置 angle_calibration_points，当前使用 angle_min/angle_max 线性映射'
    }),
    'Pointer line_pointer | 指针几何：配置圆心/半径 | 未配置 angle_calibration_points，当前使用 angle_min/angle_max 线性映射'
  )
})

test('getRoiRuntimeHint explains rejected pointer readings', () => {
  assert.equal(
    getRoiRuntimeHint({
      pointer_backend: 'line_pointer',
      pointer_rejected_reason: 'low_confidence'
    }),
    'Pointer line_pointer | 指针置信度不足，当前读数已拒识，不参与报警'
  )
})

test('getRoiRuntimeHint explains display-only digital decimal precision', () => {
  assert.equal(
    getRoiRuntimeHint({
      raw_text: '8',
      value: 0.9,
      decimal_precision_source: 'display_format_only'
    }),
    '数字表额外小数位仅为显示补零，原始画面未识别到更多小数位'
  )
})

test('getRoiRuntimeHint includes meter stability evidence', () => {
  assert.equal(
    getRoiRuntimeHint({
      meter_value_status: 'stable_median',
      meter_stability_window: 5
    }),
    '仪表值已多帧稳定 (5帧)'
  )
  assert.equal(
    getRoiRuntimeHint({
      meter_value_status: 'held_last_good',
      meter_hold_frames: 2
    }),
    '历史参考，当前不可判读，不参与数值报警 (2帧)'
  )
})

test('result freshness expires locally even when API and event updates stop', () => {
  const source = { value: 220, display_value: '220', state: 'normal', confirmed: true, roi_freshness: 'fresh',
    roi_result_age_seconds: 2, roi_result_max_age_seconds: 15 }
  assert.equal(projectRoiForDisplay(source, 12).value, 220)
  const stale = projectRoiForDisplay(source, 14)
  assert.equal(stale.value, null)
  assert.equal(stale.confirmation_count, 0)
  assert.equal(stale.duration_confirmed, false)
  assert.equal(formatRoiValue(stale), '结果已失效')
  assert.equal(buildRoiCalibrationSummary({ roi: { id: 'meter' }, runtime: stale }).state, 'stale')
  assert.equal(projectRoiForDisplay({ value: 220 }).roi_freshness, 'unverified')
  assert.equal(source.value, 220)
})

test('repeated old payload and out of order events cannot reset the result age', () => {
  const previous = { roi_observed_at: '2026-12-04T09:00:00Z', roi_result_age_seconds: 5, value: 220 }
  const repeated = mergeRoiResultReceipt({ ...previous, roi_result_age_seconds: 0 }, previous, 8, 0.2)
  assert.equal(repeated.roi_result_age_seconds, 13)
  const older = mergeRoiResultReceipt({ ...previous, roi_observed_at: '2026-12-04T08:59:00Z', value: 999 }, previous, 12)
  assert.equal(older.value, 220)
  assert.equal(older.roi_result_age_seconds, 17)
  const delayed = mergeRoiResultReceipt({ ...previous, roi_observed_at: '2026-12-04T09:01:00Z', roi_result_age_seconds: 0 }, previous, 1, 20)
  assert.equal(delayed.roi_result_age_seconds, 20)
  const fresh = mergeRoiResultReceipt({ ...previous, roi_observed_at: '2026-12-04T09:02:00Z', roi_result_age_seconds: 0 }, previous, 20, 0.1)
  assert.equal(fresh.roi_result_age_seconds, 0.1)
})

test('template checklist and wizard never pass unknown unavailable or expired runtime results', () => {
  for (const state of ['unknown', 'unavailable', 'stale', 'unstable', 'suppressed', 'baseline_pending']) {
    const runtime = { state, quality_ok: true, is_abnormal: false, value: null }
    const checklist = buildTemplateCalibrationChecklist({ rois: [{ id: 'one', roi_type: 'meter' }], runtimeById: { one: runtime } })
    assert.equal(checklist.counts.passed, 0)
    assert.equal(checklist.status, 'needs_attention')
    assert.notEqual(buildTemplateCalibrationSaveState(checklist).status, 'passed')
    assert.equal(buildRoiWizardSteps({ roi: { id: 'one' }, roiKind: 'meter', runtime }).find(step => step.key === 'calibration').status, 'error')
  }
})

test('historical meter references never render as a live reading or a normal preview', () => {
  for (const meter_value_status of ['held_last_good', 'rejected_spike', 'rejected_mad_outlier']) {
    const runtime = { meter_value_status, value: 220, display_value: '220 V', severity: 'normal', state: 'normal',
      meter_reference_value: 220, meter_hold_frames: 1 }
    assert.equal(formatRoiValue(runtime), '不可判读')
    assert.equal(buildRoiCalibrationSummary({ roi: { id: 'meter' }, runtime }).state, 'reference_only')
    assert.match(getRoiRuntimeHint(runtime), /历史参考 220.*当前不可判读/)
  }
  assert.match(getRoiRuntimeHint({ meter_value_status: 'rejected_spike', meter_reference_expired: true }), /历史参考已清除/)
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
