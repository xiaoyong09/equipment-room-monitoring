import { meterPerspectiveIssue, scaleTemplateMeterGeometry } from './meterGeometry.js'
import { digitalMeterFieldsIssue, preserveMeterAdvancedConfig } from './digitalMeterFields.js'
import { roiRuntimeUnavailable } from './roiFreshness.js'

export const MONITOR_REALTIME_EVENT = 'monitor-realtime'

const severityRank = {
  critical: 4,
  error: 3,
  warning: 2,
  info: 1,
  normal: 0
}

const DEFAULT_ALARM_RULE_KIND = {
  indicator: {
    name: '指示灯报警',
    condition: 'state_is',
    state: 'on'
  },
  meter: {
    name: '仪表报警',
    condition: 'value_gt',
    threshold: null
  },
  switch: {
    name: '开关报警',
    condition: 'state_is',
    state: 'stop'
  }
}

const CABINET_RULE_CONFIRMATION_FRAMES = 2

export function buildDefaultAlarmRule(kind = 'indicator', index = 1) {
  const normalizedKind = DEFAULT_ALARM_RULE_KIND[kind] ? kind : 'indicator'
  return {
    id: `${normalizedKind}-rule-${index}`,
    enabled: false,
    severity: 'warning',
    confirmation_frames: 1,
    duration_seconds: 0,
    message: '',
    ...DEFAULT_ALARM_RULE_KIND[normalizedKind]
  }
}

function getRoiDisplayName(kind, roi = {}) {
  const fallback = {
    indicator: '指示灯',
    meter: '仪表',
    switch: '开关'
  }
  return String(roi?.name || fallback[kind] || 'ROI').trim()
}

function isAlarmIndicator(roi = {}) {
  const text = [
    roi.name,
    roi.on_meaning,
    roi.blink_meaning
  ].filter(Boolean).join(' ').toLowerCase()
  return ['fault', 'alarm', 'trip', 'error', '故障', '报警', '告警', '跳闸'].some(token => text.includes(token))
}

function cloneAlarmRules(rules = []) {
  return rules.map(rule => ({ ...rule }))
}

function getNumericRuleBound(...values) {
  for (const value of values) {
    if (isNumericInput(value)) {
      return Number(value)
    }
  }
  return null
}

export function buildRecommendedCabinetAlarmRule(kind = 'indicator', roi = {}, index = 1) {
  const normalizedKind = ['indicator', 'meter', 'switch'].includes(kind) ? kind : 'indicator'
  const roiName = getRoiDisplayName(normalizedKind, roi)
  const base = {
    id: `${normalizedKind}-recommended-${index}`,
    name: `${roiName}状态异常`,
    enabled: true,
    severity: 'warning',
    confirmation_frames: CABINET_RULE_CONFIRMATION_FRAMES,
    duration_seconds: 0,
    message: `${roiName}不在正常状态。`
  }

  if (normalizedKind === 'meter') {
    const min = getNumericRuleBound(roi.threshold_min, roi.warning_min)
    const max = getNumericRuleBound(roi.threshold_max, roi.warning_max, roi.normal_max, roi.scale_max)
    if (min !== null && max !== null) {
      return {
        ...base,
        name: `${roiName}数值越限`,
        condition: 'value_outside_range',
        min,
        max,
        message: `${roiName}超出报警范围。`
      }
    }
    if (max !== null) {
      return {
        ...base,
        name: `${roiName}数值偏高`,
        condition: 'value_gt',
        threshold: max,
        message: `${roiName}高于报警阈值。`
      }
    }
    if (min !== null) {
      return {
        ...base,
        name: `${roiName}数值偏低`,
        condition: 'value_lt',
        threshold: min,
        message: `${roiName}低于报警阈值。`
      }
    }
    return {
      ...base,
      name: `${roiName}不可读`,
      condition: 'unavailable',
      message: `${roiName}读数不可用。`
    }
  }

  if (normalizedKind === 'switch') {
    return {
      ...base,
      condition: 'state_not',
      state: roi.normal_state || 'auto'
    }
  }

  if (isAlarmIndicator(roi)) {
    return {
      ...base,
      name: `${roiName}已触发`,
      condition: 'state_is',
      state: 'on',
      severity: 'critical',
      message: `${roiName}已触发。`
    }
  }

  return {
    ...base,
    condition: 'state_not',
    state: roi.normal_state || 'on'
  }
}

export function buildUnreadableCabinetAlarmRule(kind = 'indicator', roi = {}, index = 1) {
  const normalizedKind = ['indicator', 'meter', 'switch'].includes(kind) ? kind : 'indicator'
  const roiName = getRoiDisplayName(normalizedKind, roi)
  return {
    id: `${normalizedKind}-unreadable-${index}`,
    name: `${roiName}不可读`,
    enabled: true,
    condition: 'unavailable',
    severity: 'warning',
    confirmation_frames: CABINET_RULE_CONFIRMATION_FRAMES,
    duration_seconds: 30,
    message: `${roiName}持续无法识别，请检查画面、机位或标定配置。`
  }
}

function getRoiAlarmRuleIssues(validationIssues = [], roi = {}, kind = '') {
  return (Array.isArray(validationIssues) ? validationIssues : []).filter(issue => {
    if (!String(issue?.field || '').startsWith('alarm_rules')) {
      return false
    }
    if (issue?.kind && kind && issue.kind !== kind) {
      return false
    }
    return issue?.roi_id === roi.id || issue?.roi_name === roi.name
  })
}

function translateKnownValidationMessage(message = '', issue = {}) {
  const text = String(message || '').trim()
  if (!text) {
    return ''
  }
  const name = issue?.roi_name || issue?.roi_id || 'ROI'
  if (/alarm rule state is required/i.test(text)) {
    return `${name} 的报警规则状态不能为空。`
  }
  if (/alarm rule threshold must be numeric/i.test(text)) {
    return `${name} 的报警阈值必须是数字。`
  }
  if (/alarm rule condition is unsupported/i.test(text)) {
    return `${name} 的报警规则条件不支持。`
  }
  if (/alarm rule range must include min or max/i.test(text)) {
    return `${name} 的报警范围至少需要最小值或最大值。`
  }
  if (/alarm rule min cannot be greater than max/i.test(text)) {
    return `${name} 的报警范围最小值不能大于最大值。`
  }
  return ''
}

function getValidationIssueDisplayMessage(issue = {}, fallback = '配置字段需要复核。') {
  const candidates = [issue?.message_zh, issue?.message, issue?.detail]
  for (const candidate of candidates) {
    const text = String(candidate || '').trim()
    if (/[\u4e00-\u9fff]/.test(text)) {
      return text
    }
  }
  const translated = translateKnownValidationMessage(issue?.message_en || issue?.message || issue?.detail, issue)
  return translated || fallback
}

function buildCabinetAlarmRuleCoverageRow(kind, roi, validationIssues) {
  const rules = Array.isArray(roi?.alarm_rules) ? roi.alarm_rules : []
  const enabledRules = rules.filter(rule => rule && rule.enabled !== false)
  const issues = getRoiAlarmRuleIssues(validationIssues, roi, kind)
  const base = {
    roi_id: roi?.id || '',
    roi_name: roi?.name || roi?.id || getRoiDisplayName(kind, roi),
    roi_type: kind,
    total_rule_count: rules.length,
    enabled_rule_count: enabledRules.length,
    issue_count: issues.length
  }

  if (issues.length > 0) {
    return {
      ...base,
      status: 'invalid',
      status_text: '需修正规则',
      detail: getValidationIssueDisplayMessage({
        ...issues[0],
        roi_name: issues[0]?.roi_name || base.roi_name
      }, '报警规则字段需要复核。')
    }
  }

  if (enabledRules.length === 0) {
    return {
      ...base,
      status: 'missing',
      status_text: '无启用规则',
      detail: rules.length > 0
        ? '仅存在未启用规则，请启用一条规则或应用推荐规则。'
        : '尚无启用报警规则，请保存前应用推荐规则。'
    }
  }

  return {
    ...base,
    status: 'covered',
    status_text: '已覆盖',
    detail: `已配置 ${enabledRules.length} 条启用报警规则。`
  }
}

export function buildCabinetAlarmRuleCoverage({
  indicators = [],
  meters = [],
  switches = [],
  validationIssues = []
} = {}) {
  const rows = [
    ...(Array.isArray(indicators) ? indicators : []).map(roi => buildCabinetAlarmRuleCoverageRow('indicator', roi, validationIssues)),
    ...(Array.isArray(meters) ? meters : []).map(roi => buildCabinetAlarmRuleCoverageRow('meter', roi, validationIssues)),
    ...(Array.isArray(switches) ? switches : []).map(roi => buildCabinetAlarmRuleCoverageRow('switch', roi, validationIssues))
  ]
  const counts = {
    total: rows.length,
    covered: rows.filter(row => row.status === 'covered').length,
    missing: rows.filter(row => row.status === 'missing').length,
    invalid: rows.filter(row => row.status === 'invalid').length,
    enabledRules: rows.reduce((sum, row) => sum + row.enabled_rule_count, 0),
    totalRules: rows.reduce((sum, row) => sum + row.total_rule_count, 0)
  }
  const status = counts.total === 0
    ? 'empty'
    : counts.invalid > 0
      ? 'needs_fix'
      : counts.missing > 0
        ? 'needs_rules'
        : 'ready'
  const messages = []
  if (counts.invalid > 0) {
    messages.push(`${counts.invalid} 个 ROI 的报警规则无效`)
  }
  if (counts.missing > 0) {
    messages.push(`${counts.missing} 个 ROI 需要推荐规则`)
  }
  if (messages.length === 0) {
    messages.push(counts.total > 0
      ? `全部 ${counts.total} 个 ROI 已配置启用报警规则`
      : '请先新增柜体 ROI，再配置报警规则')
  }

  return {
    status,
    counts,
    rows,
    actions: {
      canApplyRecommended: counts.missing > 0,
      canSave: counts.total > 0 && counts.invalid === 0
    },
    message: `${messages.join('；')}。`
  }
}

function normalizeMatchText(value) {
  return String(value || '').trim().toLowerCase().replace(/\s+/g, ' ')
}

function getTemplateAlarmRuleItems(template = {}, kind = '') {
  const key = {
    indicator: 'indicators',
    meter: 'meters',
    switch: 'switches'
  }[kind]
  return key ? (Array.isArray(template[key]) ? template[key] : []) : []
}

function hasActiveAlarmRules(roi = {}) {
  return (Array.isArray(roi?.alarm_rules) ? roi.alarm_rules : [])
    .some(rule => rule && rule.enabled !== false)
}

function hasTemplateAlarmRules(item = {}) {
  return (Array.isArray(item?.alarm_rules) ? item.alarm_rules : []).length > 0
}

function findTemplateAlarmRuleItem(templateItems = [], roi = {}, index = 0, usedIndexes = new Set()) {
  const roiId = normalizeMatchText(roi?.id)
  if (roiId) {
    const idIndex = templateItems.findIndex((item, itemIndex) => (
      !usedIndexes.has(itemIndex) && normalizeMatchText(item?.id) === roiId && hasTemplateAlarmRules(item)
    ))
    if (idIndex >= 0) {
      return { item: templateItems[idIndex], index: idIndex }
    }
  }

  const roiName = normalizeMatchText(roi?.name)
  if (roiName) {
    const nameIndex = templateItems.findIndex((item, itemIndex) => (
      !usedIndexes.has(itemIndex) && normalizeMatchText(item?.name) === roiName && hasTemplateAlarmRules(item)
    ))
    if (nameIndex >= 0) {
      return { item: templateItems[nameIndex], index: nameIndex }
    }
  }

  if (!usedIndexes.has(index) && hasTemplateAlarmRules(templateItems[index])) {
    return { item: templateItems[index], index }
  }

  return { item: null, index: -1 }
}

function applyTemplateAlarmRulesToCollection(items = [], kind = '', template = {}) {
  const templateItems = getTemplateAlarmRuleItems(template, kind)
  const usedIndexes = new Set()
  const rows = []
  let applied = 0
  let skipped = 0
  let missingTemplate = 0
  const updated = (Array.isArray(items) ? items : []).map((roi, index) => {
    const baseRow = {
      roi_id: roi?.id || '',
      roi_name: roi?.name || roi?.id || getRoiDisplayName(kind, roi),
      roi_type: kind
    }
    if (hasActiveAlarmRules(roi)) {
      skipped += 1
      rows.push({
        ...baseRow,
        status: 'skipped',
        detail: 'ROI 已有启用报警规则。'
      })
      return { ...roi, alarm_rules: cloneAlarmRules(roi?.alarm_rules || []) }
    }

    const match = findTemplateAlarmRuleItem(templateItems, roi, index, usedIndexes)
    if (!match.item) {
      missingTemplate += 1
      rows.push({
        ...baseRow,
        status: 'missing_template',
        detail: '未找到匹配的模板报警规则。'
      })
      return { ...roi, alarm_rules: cloneAlarmRules(roi?.alarm_rules || []) }
    }

    usedIndexes.add(match.index)
    applied += 1
    rows.push({
      ...baseRow,
      status: 'applied',
      template_roi_id: match.item.id || '',
      template_roi_name: match.item.name || '',
      detail: `已应用 ${match.item.name || match.item.id || '模板'} 的报警规则。`
    })
    return {
      ...roi,
      alarm_rules: normalizeAlarmRules(match.item.alarm_rules || [], kind)
    }
  })

  return {
    items: updated,
    rows,
    counts: {
      applied,
      skipped,
      missingTemplate,
      total: updated.length
    }
  }
}

export function applyCabinetTemplateAlarmRulesToRois({
  template = {},
  indicators = [],
  meters = [],
  switches = []
} = {}) {
  const indicatorResult = applyTemplateAlarmRulesToCollection(indicators, 'indicator', template)
  const meterResult = applyTemplateAlarmRulesToCollection(meters, 'meter', template)
  const switchResult = applyTemplateAlarmRulesToCollection(switches, 'switch', template)
  const counts = [indicatorResult, meterResult, switchResult].reduce((acc, result) => ({
    applied: acc.applied + result.counts.applied,
    skipped: acc.skipped + result.counts.skipped,
    missingTemplate: acc.missingTemplate + result.counts.missingTemplate,
    total: acc.total + result.counts.total
  }), {
    applied: 0,
    skipped: 0,
    missingTemplate: 0,
    total: 0
  })
  const messages = []
  if (counts.applied > 0) {
    messages.push(`已为 ${counts.applied} 个 ROI 应用模板报警规则`)
  }
  if (counts.skipped > 0) {
    messages.push(`${counts.skipped} 个 ROI 已有启用规则`)
  }
  if (counts.missingTemplate > 0) {
    messages.push(`${counts.missingTemplate} 个 ROI 没有匹配的模板规则`)
  }
  if (messages.length === 0) {
    messages.push('没有柜体 ROI 需要应用模板报警规则')
  }

  return {
    indicators: indicatorResult.items,
    meters: meterResult.items,
    switches: switchResult.items,
    rows: [
      ...indicatorResult.rows,
      ...meterResult.rows,
      ...switchResult.rows
    ],
    counts,
    message: `${messages.join('；')}。`
  }
}

function getCameraCabinetTemplateCategory(camera = {}) {
  return normalizeMatchText(camera?.config?.cabinet_template_category)
}

export function buildRoiAlarmRuleCopyTargetGroups({
  currentCamera = {},
  candidates = []
} = {}) {
  const sourceId = String(currentCamera?.id || '').trim()
  const sourceRoom = normalizeMatchText(currentCamera?.room)
  const sourceCabinetType = getCameraCabinetTemplateCategory(currentCamera)
  const items = (Array.isArray(candidates) ? candidates : [])
    .filter(item => String(item?.id || '').trim() && String(item?.id || '').trim() !== sourceId)
  const sameRoomItems = sourceRoom
    ? items.filter(item => normalizeMatchText(item?.room) === sourceRoom)
    : []
  const sameCabinetTypeItems = sourceCabinetType
    ? items.filter(item => getCameraCabinetTemplateCategory(item) === sourceCabinetType)
    : []
  const toGroup = (key, labelBase, groupItems) => {
    const ids = groupItems.map(item => item.id)
    return {
      key,
      label: `${labelBase} (${ids.length})`,
      ids,
      count: ids.length,
      disabled: ids.length === 0
    }
  }

  return {
    all: toGroup('all', '全部目标', items),
    sameRoom: toGroup('sameRoom', '同机房', sameRoomItems),
    sameCabinetType: toGroup('sameCabinetType', '同柜体类型', sameCabinetTypeItems)
  }
}

const ROI_ALARM_RULE_COPY_COLLECTIONS = [
  { type: 'indicator', key: 'indicators' },
  { type: 'meter', key: 'meters' },
  { type: 'switch', key: 'switches' }
]

function buildRoiAlarmRuleCopyOption(roi = {}) {
  const value = String(roi?.id || '').trim()
  if (!value) {
    return null
  }
  const name = String(roi?.name || value).trim()
  return {
    value,
    label: `${name} / ${value}`
  }
}

export function buildRoiAlarmRuleCopyManualMappingRows(response = {}) {
  return (Array.isArray(response?.targets) ? response.targets : []).flatMap(target => {
    const cameraId = String(target?.camera_id || '').trim()
    const cameraName = String(target?.camera_name || cameraId || '目标摄像头').trim()
    return (Array.isArray(target?.rows) ? target.rows : [])
      .filter(row => row?.status === 'missing_match')
      .map(row => {
        const roiType = String(row?.roi_type || '').trim()
        const sourceRoiId = String(row?.source_roi_id || '').trim()
        return {
          key: `${cameraId}:${roiType}:${sourceRoiId}`,
          camera_id: cameraId,
          camera_name: cameraName,
          roi_type: roiType,
          source_roi_id: sourceRoiId,
          source_roi_name: String(row?.source_roi_name || sourceRoiId || '源 ROI').trim(),
          target_roi_id: ''
        }
      })
      .filter(row => row.camera_id && row.roi_type && row.source_roi_id)
  })
}

export function buildRoiAlarmRuleCopyTargetRoiOptions(candidates = []) {
  return (Array.isArray(candidates) ? candidates : []).reduce((acc, camera) => {
    const cameraId = String(camera?.id || '').trim()
    if (!cameraId) {
      return acc
    }
    acc[cameraId] = ROI_ALARM_RULE_COPY_COLLECTIONS.reduce((cameraOptions, collection) => {
      cameraOptions[collection.type] = (Array.isArray(camera?.[collection.key]) ? camera[collection.key] : [])
        .map(buildRoiAlarmRuleCopyOption)
        .filter(Boolean)
      return cameraOptions
    }, {})
    return acc
  }, {})
}

export function serializeRoiAlarmRuleCopyMappings(rows = []) {
  return (Array.isArray(rows) ? rows : []).reduce((acc, row) => {
    const cameraId = String(row?.camera_id || '').trim()
    const roiType = String(row?.roi_type || '').trim()
    const sourceRoiId = String(row?.source_roi_id || '').trim()
    const targetRoiId = String(row?.target_roi_id || '').trim()
    if (!cameraId || !roiType || !sourceRoiId || !targetRoiId) {
      return acc
    }
    if (!acc[cameraId]) {
      acc[cameraId] = {}
    }
    if (!acc[cameraId][roiType]) {
      acc[cameraId][roiType] = {}
    }
    acc[cameraId][roiType][sourceRoiId] = targetRoiId
    return acc
  }, {})
}

function normalizeCopyMetric(value) {
  const number = Number(value || 0)
  return Number.isFinite(number) && number > 0 ? Math.trunc(number) : 0
}

function buildRoiAlarmRuleCopyTargetDetail(target = {}) {
  const parts = []
  const applied = normalizeCopyMetric(target.applied)
  const skipped = normalizeCopyMetric(target.skipped_existing)
  const missing = normalizeCopyMetric(target.missing_match)
  const withoutRules = normalizeCopyMetric(target.missing_source_rules)
  if (applied > 0) {
    parts.push(`应用 ${applied} 条`)
  }
  if (skipped > 0) {
    parts.push(`跳过 ${skipped} 个已有`)
  }
  if (missing > 0) {
    parts.push(`${missing} 个未匹配`)
  }
  if (withoutRules > 0) {
    parts.push(`${withoutRules} 个源 ROI 无规则`)
  }
  return parts.length ? `${parts.join('；')}。` : '没有需要变更的匹配 ROI。'
}

function getRoiAlarmRuleCopyTargetStatusText(target = {}) {
  if (target.status === 'not_found') {
    return '未找到'
  }
  if (target.status === 'preview' || (target.dry_run && normalizeCopyMetric(target.applied) > 0)) {
    return '将更新'
  }
  if (normalizeCopyMetric(target.applied) > 0) {
    return '已更新'
  }
  return '无变化'
}

function formatChineseCountUnit(count, unit) {
  return `${count} ${unit}`
}

export function buildRoiAlarmRuleCopyResultSummary(response = {}) {
  const totals = response?.totals || {}
  const dryRun = Boolean(response?.dry_run)
  const copied = normalizeCopyMetric(response?.copied)
  const applied = normalizeCopyMetric(totals.applied)
  const skipped = normalizeCopyMetric(totals.skipped_existing)
  const missing = normalizeCopyMetric(totals.missing_match)
  const withoutRules = normalizeCopyMetric(totals.missing_source_rules)
  const hasGaps = skipped > 0 || missing > 0 || withoutRules > 0
  const status = !response?.source_found && response?.source_found !== undefined
    ? 'failed'
    : dryRun
      ? applied === 0
        ? 'preview_no_changes'
        : hasGaps
          ? 'preview_partial'
          : 'preview'
      : applied === 0
        ? 'no_changes'
        : hasGaps
          ? 'partial'
          : 'success'
  const messages = []
  messages.push(dryRun
    ? `预览：将复制报警规则到 ${formatChineseCountUnit(copied, '台摄像头')}`
    : `已复制报警规则到 ${formatChineseCountUnit(copied, '台摄像头')}`)
  if (applied > 0) {
    messages.push(`${dryRun ? '将应用' : '应用'} ${formatChineseCountUnit(applied, '条 ROI 规则')}`)
  }
  if (skipped > 0) {
    messages.push(`${dryRun ? '将跳过' : '跳过'} ${formatChineseCountUnit(skipped, '个已有 ROI')}`)
  }
  if (missing > 0) {
    messages.push(`${formatChineseCountUnit(missing, '个 ROI')} 未匹配`)
  }
  if (withoutRules > 0) {
    messages.push(`${formatChineseCountUnit(withoutRules, '个源 ROI')} 无规则`)
  }

  return {
    status,
    copied,
    totals: {
      applied,
      skipped_existing: skipped,
      missing_match: missing,
      missing_source_rules: withoutRules
    },
    message: `${messages.join('；')}。`,
    rows: (Array.isArray(response?.targets) ? response.targets : []).map(target => ({
      camera_id: target?.camera_id || '',
      camera_name: target?.camera_name || target?.camera_id || '目标摄像头',
      status: target?.status || '',
      status_text: getRoiAlarmRuleCopyTargetStatusText(target),
      applied: normalizeCopyMetric(target?.applied),
      skipped_existing: normalizeCopyMetric(target?.skipped_existing),
      missing_match: normalizeCopyMetric(target?.missing_match),
      missing_source_rules: normalizeCopyMetric(target?.missing_source_rules),
      detail: buildRoiAlarmRuleCopyTargetDetail(target)
    }))
  }
}

export function getCabinetIndicatorPreset(preset = 'running') {
  const presets = {
    running: {
      name: '运行指示灯',
      on_meaning: '运行',
      off_meaning: '停止',
      blink_meaning: '异常',
      normal_state: 'on',
      alarm_severity: 'warning'
    },
    fault: {
      name: '故障指示灯',
      on_meaning: '故障',
      off_meaning: '正常',
      blink_meaning: '故障闪烁',
      normal_state: 'off',
      alarm_severity: 'critical'
    },
    power: {
      name: '电源指示灯',
      on_meaning: '有电',
      off_meaning: '失电',
      blink_meaning: '电源异常',
      normal_state: 'on',
      alarm_severity: 'warning'
    },
    alarm: {
      name: '报警指示灯',
      on_meaning: '报警',
      off_meaning: '正常',
      blink_meaning: '报警闪烁',
      normal_state: 'off',
      alarm_severity: 'critical'
    }
  }
  const selected = presets[preset] || presets.running
  return {
    ...selected,
    alarm_rules: [
      buildRecommendedCabinetAlarmRule('indicator', selected)
    ]
  }
}

export function getCabinetMeterPreset(preset = 'current') {
  const presets = {
    current: {
      name: '电流表',
      unit: 'A',
      scale_min: 0,
      scale_max: 100,
      normal_min: 0,
      normal_max: 80,
      warning_min: null,
      warning_max: 85,
      threshold_min: null,
      threshold_max: 90,
      display_precision: 1
    },
    voltage: {
      name: '电压表',
      unit: 'V',
      scale_min: 0,
      scale_max: 300,
      normal_min: 198,
      normal_max: 242,
      warning_min: 190,
      warning_max: 250,
      threshold_min: 187,
      threshold_max: 253,
      display_precision: 0
    },
    pressure: {
      name: '压力表',
      unit: 'MPa',
      scale_min: 0,
      scale_max: 2.5,
      normal_min: 0.3,
      normal_max: 1.8,
      warning_min: 0.2,
      warning_max: 2.0,
      threshold_min: 0.1,
      threshold_max: 2.2,
      display_precision: 2
    },
    temperature: {
      name: '温度表',
      unit: 'C',
      scale_min: 0,
      scale_max: 100,
      normal_min: 0,
      normal_max: 40,
      warning_min: null,
      warning_max: 45,
      threshold_min: null,
      threshold_max: 50,
      display_precision: 1
    }
  }
  const selected = presets[preset] || presets.current
  return {
    ...selected,
    alarm_rules: [
      buildRecommendedCabinetAlarmRule('meter', selected)
    ]
  }
}

const METER_POINTER_BACKEND_OPTIONS = [
  {
    value: 'line_pointer',
    label: '推荐默认 / 圆形压力表细指针',
    title: '圆形压力表',
    scene: '适用于消防泵房压力表、真空表等圆形刻度盘，指针从中心向外伸出。新现场默认优先使用此后端。',
    recommendedHsvText: '[0,0,0] ~ [179,90,120]',
    recommendedPreset: 'round_pressure',
    angleHint: '按表盘零点到满量程填写角度范围；不要使用接近全范围的 HSV，否则刻度和文字会被当成指针。',
    centerHint: '中心点填表盘圆心；如果误填 ROI 左上角，后端会自动回退到 ROI 中心。',
    testHint: '预览中红线应压住真实指针，连续观察 30 秒，确认读数不再跳到满量程。',
    constraintHint: '适合圆形表盘；优先使用黑色细针 HSV，并用多点标定替代粗放线性角度映射。'
  },
  {
    value: 'panel_pointer',
    label: '方形 6L2 面板表 / 隐藏轴细指针',
    title: '方形 6L2 面板表',
    scene: '适用于方形电压表、电流表等 6L2 面板表，旋转轴常被右下白色挡板遮住。',
    recommendedHsvText: '[0,0,0] ~ [179,90,150]',
    recommendedPreset: 'square_panel',
    angleHint: '0 位电流表可先用 175~190；接近满量程竖针可先用 88~105，再按现场表盘微调。',
    centerHint: '中心点不要填 ROI 中心，应填右下挡板下方的隐藏旋转轴附近。',
    testHint: '预览中红线应贴住细长黑针；如果贴到外框或白色挡板边缘，请收紧角度范围。',
    constraintHint: '适合方形 6L2 面板表；必须结合 panel_detection_profile 和多点标定一起使用。'
  },
  {
    value: 'legacy_farthest_point',
    label: '旧版最远点 / 仅保留兼容',
    title: '旧版最远点',
    scene: '仅建议用于历史配置兼容；现场新表不要优先使用此方式。',
    recommendedHsvText: '不推荐现场新配置',
    recommendedPreset: '',
    angleHint: '容易被刻度、文字、边框干扰。',
    centerHint: '必须准确填写中心点。',
    testHint: '若读数跳动、经常到满量程或完全识别不到，请直接切换到 line_pointer 或 panel_pointer。',
    constraintHint: '仅用于兼容老配置，不建议新现场继续使用；圆表优先 line_pointer，方形 6L2 表优先 panel_pointer。'
  }
]

const METER_DIGITAL_OCR_BACKEND_OPTIONS = [
  {
    value: 'auto_profile',
    label: '自动识别 / LCD 与 LED 数字表优先',
    title: '自动选择数字表识别方案',
    scene: '适用于现场大多数 LCD / LED 数字表；系统会按显示类型、位数、小数点和值域自动选择内置后端。',
    recommendedPreset: 'auto_profile',
    decimalHint: '仍建议填写固定数字位数、小数点要求和合理值域，系统会用这些约束过滤错误候选。',
    backendHint: '本地自动尝试多个后端并保留实际命中的 ocr_backend 诊断，现场一般不需要手动选择具体后端。',
    polarityHint: '默认使用自动极性；明确知道亮字/暗字时可继续手动指定。',
    testHint: '保存前预览 raw_text、实际后端和值域校验；若自动候选不稳定，再切换到具体设备族模板。'
  },
  {
    value: 'opencv_digit',
    label: '内置 OpenCV 数字识别 / 清晰七段数码管',
    title: '普通清晰数码管',
    scene: '适用于黑底亮字、边界清楚、无明显反光或拖影的七段数码管；优点是本地轻量、无需额外插件。',
    recommendedPreset: 'clean_segment',
    decimalHint: '如果屏幕没有小数点但现场读数有小数位，按表计语义填写小数位，例如 5000 表示 5.000 时填 3。',
    backendHint: '保持 OCR 增强关闭或使用 opencv_digit；先预览 30 秒，确认 raw_text 与肉眼读数一致。',
    polarityHint: '优先用自动；黑底亮字可试亮字，灰底暗字可试暗字。',
    testHint: '若出现 8、7777、7366 等明显错码，不要继续反复调阈值，请切换到外部 OCR/大模型插件。'
  },
  {
    value: 'external_command',
    label: '外部 OCR / 大模型插件 / 灰色 LCD、蓝色 LCD、红黄 LED',
    title: '复杂 LCD / LED 增强识别',
    scene: '适用于灰色 LCD 电表、蓝色细笔画 LCD、多行电力表、红黄 LED 发光表等现场难样本。',
    recommendedPreset: 'external_command',
    decimalHint: '插件只读屏幕原始字符；最终值仍由小数位、倍率、偏移统一换算，现场不要把小数点同时重复配置两次。',
    backendHint: '默认调用 scripts/digital_meter_ocr.py；现场安装 paddleocr、easyocr 或 tesseract 后即可识别，也可配置 DIGITAL_METER_OCR_COMMAND 覆盖。命令输出 JSON，如 {"text":"205732","confidence":0.98}。',
    polarityHint: '插件模式下极性仍可保留自动；若外部脚本区分 LCD/LED，可在脚本里按图像颜色自行处理。',
    testHint: '先用现场样张单独复测，再开启实时预览；连续 30 秒 raw_text 稳定且数值换算正确后再保存。'
  },
  {
    value: 'seven_segment_field',
    label: '现场七段专用识别 / 浅底深字 LCD',
    title: '现场七段数码专用识别',
    scene: '适用于消防面板这类浅色背光、深色七段 LCD，能降低通用 OCR 把残影读错的风险。',
    recommendedPreset: 'field_segment',
    decimalHint: '仍需按仪表含义配置小数位和值域；小数点不清晰时宁可拒识。',
    backendHint: '本地 OpenCV 七段查表，不依赖 Tesseract；当前优先支持浅底深字 LCD。',
    polarityHint: '建议选择暗字或自动；红色/绿色复杂 LCD 暂不建议使用此后端。',
    testHint: '现场先对电压类清晰 LCD 预览验证，raw_text 稳定后再保存。'
  },
  {
    value: 'red_led_segment_field',
    label: '红色 LED 七段专用识别',
    title: '红色 LED 数码管识别',
    scene: '适用于温控器、红色 LED 数码管。当前版本偏保守，粘连/残影严重时会拒识。',
    recommendedPreset: 'red_led_segment',
    decimalHint: '温度、功率类通常需要开启“必须有小数点”，并配置合理值域。',
    backendHint: '本地 HSV 红色掩膜 + 七段查表，不依赖外部 OCR。',
    polarityHint: '建议选择亮字或自动。',
    testHint: '如果预览显示拒识，优先收紧 ROI 到纯数字区域并改善反光/对焦。'
  },
  {
    value: 'red_led_segment_field_v2',
    label: '红色 LED 七段识别 V2',
    title: '红色 LED 数码管识别 V2',
    scene: '适用于红色 LED 数码管、位数固定且可配置显示窗二次裁剪的现场温控器。相比旧版更能处理数字粘连和小数点恢复。',
    recommendedPreset: 'red_led_segment_v2',
    decimalHint: '温度类通常需要开启“必须有小数点”，并配置合理值域；先用显示窗裁剪去掉单位、标签和旁路亮斑。',
    backendHint: '本地红色掩膜 + 多候选分割 + 序列评分，不依赖外部 OCR。',
    polarityHint: '建议选择亮字；优先配合显示窗二次裁剪使用。',
    testHint: '先框到纯数字显示窗，再观察 raw_text 是否稳定在正确位数；若末位抖动，继续收紧裁剪。'
  },
  {
    value: 'green_led_segment_field_v2',
    label: '绿色 LED 七段识别 V2',
    title: '绿色 LED 数码管识别 V2',
    scene: '适用于绿色发光数码管、位数固定且可配置显示窗二次裁剪的现场仪表。',
    recommendedPreset: 'green_led_segment_v2',
    decimalHint: '湿度、频率等绿色发光表优先使用值域约束和显示窗裁剪；小数点不清晰时宁可拒识。',
    backendHint: '本地绿色增益掩膜 + 多候选分割 + 序列评分，不依赖外部 OCR。',
    polarityHint: '建议选择亮字；优先配合显示窗二次裁剪使用。',
    testHint: '先框到纯数字显示窗，再观察 raw_text 是否稳定在正确位数。'
  }
]

const METER_DIGITAL_OCR_RECOMMENDATIONS = {
  auto_profile: {
    ocr_enabled: true,
    ocr_backend: 'auto_profile',
    ocr_min_confidence: 0.5,
    ocr_digits_only: false,
    digital_polarity: 'auto',
    digital_min_digits: 0,
    digital_max_digits: 0,
    digital_value_min: null,
    digital_value_max: null,
    digital_require_decimal_point: false,
    digital_forbid_decimal_point: false
  },
  clean_segment: {
    ocr_enabled: false,
    ocr_backend: 'opencv_digit',
    ocr_min_confidence: 0.75,
    ocr_digits_only: true,
    digital_polarity: 'auto'
  },
  field_ocr: {
    ocr_enabled: true,
    ocr_backend: 'auto_profile',
    ocr_min_confidence: 0.5,
    ocr_digits_only: false,
    digital_polarity: 'auto',
    digital_min_digits: 0,
    digital_max_digits: 0,
    digital_value_min: null,
    digital_value_max: null,
    digital_require_decimal_point: false,
    digital_forbid_decimal_point: false
  },
  external_command: {
    ocr_enabled: true,
    ocr_backend: 'external_command',
    ocr_min_confidence: 0.85,
    ocr_digits_only: true,
    digital_polarity: 'auto',
    digital_min_digits: 0,
    digital_max_digits: 0,
    digital_value_min: null,
    digital_value_max: null,
    digital_require_decimal_point: false,
    digital_forbid_decimal_point: false,
    ocr_command: '',
    ocr_timeout_seconds: 8
  },
  field_segment: {
    ocr_enabled: true,
    ocr_backend: 'seven_segment_field',
    ocr_min_confidence: 0.7,
    ocr_digits_only: true,
    digital_polarity: 'dark',
    digital_min_digits: 0,
    digital_max_digits: 0,
    digital_value_min: null,
    digital_value_max: null,
    digital_require_decimal_point: false,
    digital_forbid_decimal_point: false
  },
  red_led_segment: {
    ocr_enabled: true,
    ocr_backend: 'red_led_segment_field',
    ocr_min_confidence: 0.7,
    ocr_digits_only: true,
    digital_polarity: 'bright',
    digital_min_digits: 0,
    digital_max_digits: 0,
    digital_value_min: null,
    digital_value_max: null,
    digital_require_decimal_point: true,
    digital_forbid_decimal_point: false
  },
  red_led_segment_v2: {
    ocr_enabled: true,
    ocr_backend: 'red_led_segment_field_v2',
    ocr_min_confidence: 0.55,
    ocr_digits_only: true,
    digital_polarity: 'bright',
    digital_min_digits: 0,
    digital_max_digits: 0,
    digital_value_min: null,
    digital_value_max: null,
    digital_require_decimal_point: true,
    digital_forbid_decimal_point: false
  },
  green_led_segment_v2: {
    ocr_enabled: true,
    ocr_backend: 'green_led_segment_field_v2',
    ocr_min_confidence: 0.55,
    ocr_digits_only: true,
    digital_polarity: 'bright',
    digital_min_digits: 0,
    digital_max_digits: 0,
    digital_value_min: null,
    digital_value_max: null,
    digital_require_decimal_point: true,
    digital_forbid_decimal_point: false
  }
}

export function getMeterDigitalOcrBackendOptions() {
  const constraintHints = {
    auto_profile: '建议填写位数、小数点和值域约束；系统会自动尝试 LCD/LED 后端并选择最可信结果。',
    opencv_digit: '为每个数字表填写最少/最多位数和合理值范围；不确定时先填范围，宁可拒识也不要上报错数。',
    external_command: '现场 OCR 必须配合位数和值域校验，例如电压 360-430、温度 0-60、湿度 0-100、绿色表 0-5。',
    seven_segment_field: '建议配合固定数字位数和值域使用；当前适合电压等浅底深字 LCD，复杂红/绿表先保持拒识。',
    red_led_segment_field: '建议配合必须有小数点和值域使用；红色残影或粘连严重时会拒识，避免误报。',
    red_led_segment_field_v2: '优先配合显示窗二次裁剪、固定数字位数和值域使用；当前适合红色温控器一类现场数码管。',
    green_led_segment_field_v2: '优先配合显示窗二次裁剪、固定数字位数和值域使用；当前适合绿色发光温湿度表等现场数码管。'
  }
  return METER_DIGITAL_OCR_BACKEND_OPTIONS.map(option => ({
    ...option,
    constraintHint: option.constraintHint || constraintHints[option.value] || constraintHints.opencv_digit
  }))
}

export function getMeterDigitalOcrBackendGuide(ocrBackend = 'opencv_digit') {
  return getMeterDigitalOcrBackendOptions()
    .find(option => option.value === ocrBackend) || getMeterDigitalOcrBackendOptions()[0]
}

export function applyMeterDigitalOcrRecommendation(roi = {}, recommendation = 'field_ocr') {
  const preset = METER_DIGITAL_OCR_RECOMMENDATIONS[recommendation] || METER_DIGITAL_OCR_RECOMMENDATIONS.field_ocr
  return {
    ...roi,
    ...preset
  }
}

const METER_POINTER_RECOMMENDATIONS = {
  round_pressure: {
    pointer_backend: 'line_pointer',
    needle_hsv_lower: [0, 0, 0],
    needle_hsv_upper: [179, 150, 170],
    panel_detection_profile: '',
    angle_calibration_points: []
  },
  round_vacuum: {
    pointer_backend: 'line_pointer',
    needle_hsv_lower: [0, 0, 0],
    needle_hsv_upper: [179, 150, 160],
    panel_detection_profile: '',
    angle_calibration_points: []
  },
  square_panel_voltage: {
    pointer_backend: 'panel_pointer',
    needle_hsv_lower: [0, 0, 0],
    needle_hsv_upper: [179, 100, 150],
    panel_detection_profile: 'upper_vertical',
    meter_max_delta: 18,
    meter_max_change_ratio: 0.04,
    meter_stability_window: 7,
    meter_hold_last_good_frames: 6,
    angle_min: 180,
    angle_max: 90,
    angle_calibration_points: [
      { angle: 180, value: 0 },
      { angle: 150, value: 150 },
      { angle: 120, value: 300 },
      { angle: 100, value: 420 },
      { angle: 90, value: 450 }
    ]
  },
  square_panel_current: {
    pointer_backend: 'panel_pointer',
    needle_hsv_lower: [0, 0, 0],
    needle_hsv_upper: [179, 120, 170],
    panel_detection_profile: 'low_horizontal',
    meter_max_delta: 16,
    meter_max_change_ratio: 0.05,
    meter_stability_window: 7,
    meter_hold_last_good_frames: 6,
    angle_min: 180,
    angle_max: 90,
    angle_calibration_points: [
      { angle: 180, value: 0 },
      { angle: 170, value: 40 },
      { angle: 150, value: 120 },
      { angle: 120, value: 260 },
      { angle: 90, value: 400 }
    ]
  }
}

const METER_POINTER_ARCHETYPE_OPTIONS = [
  {
    value: 'round_pressure',
    label: '圆形压力表 2.5MPa',
    title: '圆形压力表 2.5MPa',
    templateFile: 'pilot-a01-meters-round-pressure-2_5mpa.example.json'
  },
  {
    value: 'round_pressure_4mpa',
    label: '圆形压力表 4MPa',
    title: '圆形压力表 4MPa',
    templateFile: 'pilot-a01-meters-round-pressure-4mpa.example.json'
  },
  {
    value: 'round_vacuum',
    label: '圆形真空表',
    title: '圆形真空表',
    templateFile: 'pilot-a01-meters-round-vacuum.example.json'
  },
  {
    value: 'square_panel_voltage',
    label: '方形电压表',
    title: '方形电压表',
    templateFile: 'pilot-a01-meters-panel-voltmeter.example.json'
  },
  {
    value: 'square_panel_current',
    label: '方形电流表',
    title: '方形电流表',
    templateFile: 'pilot-a01-meters-panel-ammeter.example.json'
  }
]

METER_POINTER_RECOMMENDATIONS.round_pressure_4mpa = {
  pointer_backend: 'line_pointer',
  needle_hsv_lower: [0, 0, 0],
  needle_hsv_upper: [179, 150, 170],
  panel_detection_profile: '',
  angle_calibration_points: []
}

export function getMeterPointerArchetypeOptions() {
  return METER_POINTER_ARCHETYPE_OPTIONS.map(option => ({ ...option }))
}

export function exportMeterPointerArchetypeTemplate(recommendation = 'round_pressure') {
  const preset = applyMeterPointerBackendRecommendation({}, recommendation)
  const archetype = getMeterPointerArchetypeOptions().find(option => option.value === recommendation)
  const defaultName = archetype?.title || recommendation
  const analogTemplateMap = {
    round_pressure: {
      id: 'meter-round-pressure-2_5mpa',
      name: '圆形压力表-2.5MPa',
      unit: 'MPa',
      scale_min: 0.0,
      scale_max: 2.5,
      angle_min: 45.0,
      angle_max: 315.0,
      display_precision: 2
    },
    round_pressure_4mpa: {
      id: 'meter-round-pressure-4mpa',
      name: '圆形压力表-4MPa',
      unit: 'MPa',
      scale_min: 0.0,
      scale_max: 4.0,
      angle_min: 45.0,
      angle_max: 315.0,
      display_precision: 2
    },
    round_vacuum: {
      id: 'meter-round-vacuum',
      name: '圆形真空表',
      unit: 'MPa',
      scale_min: -0.1,
      scale_max: 0.0,
      angle_min: 45.0,
      angle_max: 315.0,
      display_precision: 3
    },
    square_panel_voltage: {
      id: 'meter-panel-voltmeter',
      name: '方形电压表',
      unit: 'V',
      scale_min: 0.0,
      scale_max: 450.0,
      angle_min: 180.0,
      angle_max: 90.0,
      display_precision: 1
    },
    square_panel_current: {
      id: 'meter-panel-ammeter',
      name: '方形电流表',
      unit: 'A',
      scale_min: 0.0,
      scale_max: 400.0,
      angle_min: 180.0,
      angle_max: 90.0,
      display_precision: 1
    }
  }
  const base = analogTemplateMap[recommendation] || analogTemplateMap.round_pressure
  const payload = [
    {
      id: base.id,
      name: base.name || defaultName,
      x: 100,
      y: 100,
      width: 220,
      height: 220,
      enabled: true,
      meter_type: 'analog',
      scale_min: base.scale_min,
      scale_max: base.scale_max,
      threshold_min: null,
      threshold_max: null,
      unit: base.unit,
      center_x: 210,
      center_y: 210,
      angle_min: base.angle_min,
      angle_max: base.angle_max,
      needle_hsv_lower: [...(preset.needle_hsv_lower || [])],
      needle_hsv_upper: [...(preset.needle_hsv_upper || [])],
      pointer_backend: preset.pointer_backend || 'line_pointer',
      panel_detection_profile: preset.panel_detection_profile || '',
      meter_max_delta: preset.meter_max_delta ?? null,
      meter_max_change_ratio: preset.meter_max_change_ratio ?? null,
      meter_stability_window: preset.meter_stability_window ?? 5,
      meter_hold_last_good_frames: preset.meter_hold_last_good_frames ?? 3,
      angle_calibration_points: Array.isArray(preset.angle_calibration_points)
        ? preset.angle_calibration_points.map(point => ({ ...point }))
        : [],
      normal_min: null,
      normal_max: null,
      warning_min: null,
      warning_max: null,
      display_precision: base.display_precision
    }
  ]
  return JSON.stringify(payload, null, 2)
}

export function buildAnalogMeterScaleCalibrationPoints(config = {}) {
  const scaleMin = Number(config.scale_min ?? 0)
  const angleMin = Number(config.angle_min ?? 0)
  const angleMax = Number(config.angle_max ?? 0)
  const majorDivisions = Number(config.scale_major_divisions ?? 0)
  const minorPerMajor = Number(config.scale_minor_per_major ?? 0)
  const valuePerMajor = Number(config.scale_value_per_major ?? 0)
  const mode = String(config.scale_calibration_mode || 'major').trim().toLowerCase() || 'major'
  if (!Number.isFinite(angleMin) || !Number.isFinite(angleMax) || !Number.isFinite(scaleMin)) {
    return []
  }
  if (!Number.isFinite(majorDivisions) || majorDivisions <= 0 || !Number.isFinite(valuePerMajor) || valuePerMajor <= 0) {
    return []
  }
  const totalDivisions = mode === 'minor' && Number.isFinite(minorPerMajor) && minorPerMajor > 0
    ? majorDivisions * minorPerMajor
    : majorDivisions
  if (!Number.isFinite(totalDivisions) || totalDivisions <= 0) {
    return []
  }
  const angleStep = (angleMax - angleMin) / totalDivisions
  const valueStep = mode === 'minor' && Number.isFinite(minorPerMajor) && minorPerMajor > 0
    ? valuePerMajor / minorPerMajor
    : valuePerMajor
  const points = []
  for (let i = 0; i <= totalDivisions; i += 1) {
    points.push({
      angle: Number((angleMin + angleStep * i).toFixed(6)),
      value: Number((scaleMin + valueStep * i).toFixed(6))
    })
  }
  return points
}

export function summarizeAnalogMeterScaleCalibration(config = {}) {
  const majorDivisions = Number(config.scale_major_divisions ?? 0)
  const minorPerMajor = Number(config.scale_minor_per_major ?? 0)
  const valuePerMajor = Number(config.scale_value_per_major ?? 0)
  const scaleMin = Number(config.scale_min ?? 0)
  const totalMinorDivisions = Number.isFinite(majorDivisions) && Number.isFinite(minorPerMajor) && majorDivisions > 0 && minorPerMajor > 0
    ? majorDivisions * minorPerMajor
    : 0
  const generatedPointCount = buildAnalogMeterScaleCalibrationPoints(config).length
  const predictedScaleMax = Number.isFinite(majorDivisions) && Number.isFinite(valuePerMajor) && majorDivisions > 0
    ? Number((scaleMin + majorDivisions * valuePerMajor).toFixed(6))
    : scaleMin
  return {
    totalMinorDivisions,
    generatedPointCount,
    predictedScaleMax
  }
}

export function buildAnalogMeterScaleCalibrationPreview(config = {}) {
  const points = buildAnalogMeterScaleCalibrationPoints(config)
  const majorDivisions = Number(config.scale_major_divisions ?? 0)
  const minorPerMajor = Number(config.scale_minor_per_major ?? 0)
  const mode = String(config.scale_calibration_mode || 'major').trim().toLowerCase() || 'major'
  const radius = 42
  const center = 50
  const previewPoints = points.map((point, index) => {
    const radians = Number(point.angle) * Math.PI / 180
    const isMajor = mode === 'minor' && Number.isFinite(minorPerMajor) && minorPerMajor > 0
      ? index % minorPerMajor === 0
      : Number.isFinite(majorDivisions) && majorDivisions > 0
    return {
      ...point,
      x: Number((center + radius * Math.cos(radians)).toFixed(3)),
      y: Number((center - radius * Math.sin(radians)).toFixed(3)),
      isMajor
    }
  })
  return {
    center: { x: center, y: center },
    radius,
    points: previewPoints
  }
}

export function getMeterPointerBackendOptions() {
  return METER_POINTER_BACKEND_OPTIONS.map(option => ({ ...option }))
}

export function getMeterPointerBackendGuide(pointerBackend = 'line_pointer') {
  return getMeterPointerBackendOptions()
    .find(option => option.value === pointerBackend) || getMeterPointerBackendOptions()[0]
}

export function applyMeterPointerBackendRecommendation(roi = {}, recommendation = 'round_pressure') {
  const preset = METER_POINTER_RECOMMENDATIONS[recommendation] || METER_POINTER_RECOMMENDATIONS.round_pressure
  return {
    ...roi,
    ...preset,
    needle_hsv_lower: [...preset.needle_hsv_lower],
    needle_hsv_upper: [...preset.needle_hsv_upper],
    angle_calibration_points: Array.isArray(preset.angle_calibration_points)
      ? preset.angle_calibration_points.map(point => ({ ...point }))
      : [],
    angle_calibration_origin: null,
    angle_calibration_outside_policy: 'clamp'
  }
}

export function applyCabinetMeterPreset(roi = {}, preset = 'current') {
  const meterType = roi.meter_type || 'analog'
  const recommended = getCabinetMeterPreset(preset)
  const next = {
    ...roi,
    ...recommended,
    meter_type: meterType,
    alarm_rules: recommended.alarm_rules.map(rule => ({ ...rule }))
  }
  if (preset === 'pressure' && meterType !== 'digital') {
    return applyMeterPointerBackendRecommendation(next, 'round_pressure')
  }
  if (roi.angle_calibration_outside_policy === 'unavailable') {
    next.angle_calibration_points = []
    next.angle_calibration_origin = null
    next.angle_calibration_outside_policy = 'clamp'
  }
  return next
}

const CABINET_ROI_TEMPLATE_DEFINITIONS = {
  generic_control: {
    name: '通用控制柜',
    room_type: 'control_room',
    risk_profile: 'fire_smoke_intrusion',
    indicators: ['power', 'fault'],
    meters: ['current'],
    switches: [
      { name: '模式开关', preset: 'auto_manual_stop', normal_state: 'auto' }
    ]
  },
  power_distribution: {
    name: '配电柜',
    room_type: 'power_distribution',
    risk_profile: 'fire_smoke_intrusion',
    indicators: ['power', 'alarm'],
    meters: ['voltage', 'current'],
    switches: [
      { name: '总开关', preset: 'on_off', normal_state: 'on' }
    ]
  },
  pump_control: {
    name: '水泵控制柜',
    room_type: 'water_pump',
    risk_profile: 'water_intrusion',
    indicators: ['power', 'running', 'fault'],
    meters: ['pressure', 'current'],
    switches: [
      { name: '模式开关', preset: 'auto_manual_stop', normal_state: 'auto' }
    ],
    water_leak_rois: [
      { name: '地面积水', diff_threshold: 30, change_ratio_threshold: 0.3, alarm_severity: 'critical' }
    ]
  },
  fan_control: {
    name: '风机/空调控制柜',
    room_type: 'air_conditioning',
    risk_profile: 'mixed_risk',
    indicators: ['power', 'running', 'fault'],
    meters: ['temperature', 'current'],
    switches: [
      { name: '模式开关', preset: 'auto_manual_stop', normal_state: 'auto' }
    ],
    water_leak_rois: [
      { name: '冷凝水积水', diff_threshold: 30, change_ratio_threshold: 0.3, alarm_severity: 'warning' }
    ]
  },
  fire_pump_room: {
    name: '消防泵房',
    room_type: 'fire_pump',
    risk_profile: 'water_intrusion',
    indicators: ['power', 'running', 'fault'],
    meters: ['pressure', 'current'],
    switches: [
      { name: '消防泵模式开关', preset: 'auto_manual_stop', normal_state: 'auto' }
    ],
    water_leak_rois: [
      { name: '消防泵房地面积水', diff_threshold: 25, change_ratio_threshold: 0.25, alarm_severity: 'critical' }
    ]
  },
  elevator_machine_room: {
    name: '电梯机房',
    room_type: 'elevator',
    risk_profile: 'fire_smoke_intrusion',
    indicators: ['power', 'running', 'fault'],
    meters: ['temperature'],
    switches: [
      { name: '检修/自动开关', preset: 'auto_manual_stop', normal_state: 'auto' }
    ]
  }
}

export const CABINET_TEMPLATE_CATEGORY_OPTIONS = [
  { label: '通用控制柜', value: 'generic_control' },
  { label: '配电柜', value: 'power_distribution' },
  { label: '水泵控制柜', value: 'pump_control' },
  { label: '消防泵房', value: 'fire_pump_room' },
  { label: '风机/空调控制柜', value: 'fan_control' },
  { label: '电梯机房', value: 'elevator_machine_room' }
]

export const CUSTOM_CABINET_TEMPLATE_STORAGE_KEY = 'monitor.customCabinetRoiTemplates.v1'
export const CUSTOM_CABINET_TEMPLATE_EXPORT_TYPE = 'custom_cabinet_roi_templates'

function getTemplateImageSize(value, fallback) {
  const numeric = Number(value)
  return Number.isFinite(numeric) && numeric > 0 ? numeric : fallback
}

function getTemplateBox(kind, index, count, imageWidth, imageHeight) {
  const margin = Math.max(12, Math.round(imageWidth * 0.03))
  const rowConfig = {
    indicator: {
      y: Math.round(imageHeight * 0.08),
      width: Math.round(Math.min(96, Math.max(56, imageWidth * 0.12))),
      height: Math.round(Math.min(72, Math.max(44, imageHeight * 0.1)))
    },
    meter: {
      y: Math.round(imageHeight * 0.32),
      width: Math.round(Math.min(150, Math.max(92, imageWidth * 0.2))),
      height: Math.round(Math.min(130, Math.max(72, imageHeight * 0.2)))
    },
    switch: {
      y: Math.round(imageHeight * 0.62),
      width: Math.round(Math.min(130, Math.max(82, imageWidth * 0.18))),
      height: Math.round(Math.min(100, Math.max(64, imageHeight * 0.16)))
    },
    water_leak: {
      y: Math.round(imageHeight * 0.8),
      width: Math.round(Math.min(220, Math.max(120, imageWidth * 0.28))),
      height: Math.round(Math.min(96, Math.max(56, imageHeight * 0.13)))
    }
  }
  const config = rowConfig[kind] || rowConfig.indicator
  const total = Math.max(1, Number(count || 1))
  const availableWidth = Math.max(80, imageWidth - margin * 2)
  const maxBoxWidth = Math.max(32, Math.floor((availableWidth - Math.max(0, total - 1) * 8) / total))
  const boxWidth = Math.min(config.width, maxBoxWidth)
  const gap = total > 1
    ? Math.max(8, Math.floor((availableWidth - boxWidth * total) / (total - 1)))
    : 0
  const x = Math.min(imageWidth - boxWidth, margin + index * (boxWidth + gap))
  const y = Math.min(imageHeight - config.height, config.y)

  return {
    x: Math.max(0, x),
    y: Math.max(0, y),
    width: boxWidth,
    height: config.height
  }
}

function withTemplateBase(kind, item, index, count, options) {
  const {
    imageWidth,
    imageHeight,
    idPrefix,
    startIndex
  } = options
  const sequence = startIndex + index
  return {
    ...getTemplateBox(kind, index, count, imageWidth, imageHeight),
    id: `${idPrefix}-${kind}-${sequence}`,
    enabled: true,
    ...item
  }
}

export function buildCabinetRoiTemplateDraft(templateKey = 'generic_control', options = {}) {
  const normalizedKey = CABINET_ROI_TEMPLATE_DEFINITIONS[templateKey] ? templateKey : 'generic_control'
  const definition = CABINET_ROI_TEMPLATE_DEFINITIONS[normalizedKey]
  const imageWidth = getTemplateImageSize(options.imageWidth, 1280)
  const imageHeight = getTemplateImageSize(options.imageHeight, 720)
  const idPrefix = String(options.idPrefix || normalizedKey).trim() || normalizedKey
  const startIndex = Math.max(1, Number(options.startIndex || 1))

  const indicators = definition.indicators.map((preset, index) => {
    const draft = getCabinetIndicatorPreset(preset)
    return withTemplateBase('indicator', draft, index, definition.indicators.length, {
      imageWidth,
      imageHeight,
      idPrefix,
      startIndex
    })
  })

  const meters = definition.meters.map((preset, index) => {
    const draft = getCabinetMeterPreset(preset)
    const box = getTemplateBox('meter', index, definition.meters.length, imageWidth, imageHeight)
    return withTemplateBase('meter', {
      ...draft,
      center_x: box.x + box.width / 2,
      center_y: box.y + box.height / 2,
      meter_type: 'analog',
      needle_hsv_lower: [],
      needle_hsv_upper: []
    }, index, definition.meters.length, {
      imageWidth,
      imageHeight,
      idPrefix,
      startIndex
    })
  })

  const switches = definition.switches.map((switchDraft, index) => {
    const states = getSwitchStatePreset(switchDraft.preset)
    const box = getTemplateBox('switch', index, definition.switches.length, imageWidth, imageHeight)
    const draft = {
      name: switchDraft.name,
      switch_type: 'selector',
      detect_mode: 'angle',
      center_x: box.x + box.width / 2,
      center_y: box.y + box.height / 2,
      angle_min: null,
      angle_max: null,
      states,
      states_text: JSON.stringify(states, null, 2),
      normal_state: switchDraft.normal_state || states[0]?.code || '',
      alarm_severity: 'warning',
      label_hint: states.map(state => state.label || state.code).join(' / ')
    }
    return withTemplateBase('switch', {
      ...draft,
      alarm_rules: [
        buildRecommendedCabinetAlarmRule('switch', draft)
      ]
    }, index, definition.switches.length, {
      imageWidth,
      imageHeight,
      idPrefix,
      startIndex
    })
  })

  const waterLeakRois = (definition.water_leak_rois || []).map((preset, index) => (
    withTemplateBase('water_leak', preset, index, definition.water_leak_rois.length, {
      imageWidth,
      imageHeight,
      idPrefix,
      startIndex
    })
  ))

  return {
    template_key: normalizedKey,
    name: definition.name,
    scene_config: {
      room_type: definition.room_type || '',
      risk_profile: definition.risk_profile || ''
    },
    indicators,
    meters,
    switches,
    water_leak_rois: waterLeakRois
  }
}

function slugifyTemplateName(value) {
  const slug = String(value || 'custom-template')
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
  return slug || 'custom-template'
}

function normalizeTemplateDimension(value, fallback = 1) {
  const numeric = Number(value)
  return Number.isFinite(numeric) && numeric > 0 ? numeric : fallback
}

function buildBoxRatio(item, imageWidth, imageHeight) {
  const width = normalizeTemplateDimension(imageWidth)
  const height = normalizeTemplateDimension(imageHeight)
  return {
    x: Number(item.x || 0) / width,
    y: Number(item.y || 0) / height,
    width: Number(item.width || 0) / width,
    height: Number(item.height || 0) / height
  }
}

function buildCenterRatio(item, imageWidth, imageHeight) {
  if (!isNumericInput(item.center_x) || !isNumericInput(item.center_y)) {
    return null
  }
  return {
    x: Number(item.center_x) / normalizeTemplateDimension(imageWidth),
    y: Number(item.center_y) / normalizeTemplateDimension(imageHeight)
  }
}

function addCustomTemplateGeometry(item, imageWidth, imageHeight) {
  const centerRatio = buildCenterRatio(item, imageWidth, imageHeight)
  return {
    ...item,
    alarm_rules: cloneAlarmRules(item.alarm_rules || []),
    box_ratio: buildBoxRatio(item, imageWidth, imageHeight),
    ...(centerRatio ? { center_ratio: centerRatio } : {})
  }
}

function normalizeCustomTemplateItems(items, kind, imageWidth, imageHeight) {
  return buildCameraDetailRoiPayload(Array.isArray(items) ? items : [], kind)
    .map(item => addCustomTemplateGeometry(item, imageWidth, imageHeight))
}

export function buildCustomCabinetRoiTemplate({
  id = '',
  name = '',
  sourceCameraName = '',
  imageWidth = 1280,
  imageHeight = 720,
  indicators = [],
  meters = [],
  switches = [],
  waterLeakRois = [],
  cabinetIdentity = {},
  createdAt = ''
} = {}) {
  const templateName = String(name || sourceCameraName || '自定义控制柜模板').trim()
  const created = createdAt || new Date().toISOString()
  const templateId = String(id || `${slugifyTemplateName(templateName)}-${created.replace(/[^0-9a-z]/gi, '').slice(0, 14)}`).trim()
  const sourceWidth = normalizeTemplateDimension(imageWidth, 1280)
  const sourceHeight = normalizeTemplateDimension(imageHeight, 720)

  return {
    id: templateId,
    template_key: templateId,
    type: 'custom_cabinet_roi_template',
    name: templateName,
    cabinet_identity: { ...cabinetIdentity },
    source_camera_name: String(sourceCameraName || '').trim(),
    source_image: {
      width: sourceWidth,
      height: sourceHeight
    },
    created_at: created,
    indicators: normalizeCustomTemplateItems(indicators, 'indicator', sourceWidth, sourceHeight),
    meters: normalizeCustomTemplateItems(meters, 'meter', sourceWidth, sourceHeight),
    switches: normalizeCustomTemplateItems(switches, 'switch', sourceWidth, sourceHeight),
    water_leak_rois: normalizeCustomTemplateItems(waterLeakRois, 'water_leak', sourceWidth, sourceHeight)
  }
}

function scaleCustomTemplateBox(item, imageWidth, imageHeight) {
  const ratio = item?.box_ratio || {}
  return {
    x: Math.round(Number(ratio.x ?? 0) * imageWidth),
    y: Math.round(Number(ratio.y ?? 0) * imageHeight),
    width: Math.max(1, Math.round(Number(ratio.width ?? 0) * imageWidth)),
    height: Math.max(1, Math.round(Number(ratio.height ?? 0) * imageHeight))
  }
}

function scaleCustomTemplateCenter(item, box, imageWidth, imageHeight) {
  const ratio = item?.center_ratio || null
  if (!ratio) {
    return {
      center_x: box.x + box.width / 2,
      center_y: box.y + box.height / 2
    }
  }
  return {
    center_x: Number(ratio.x) * imageWidth,
    center_y: Number(ratio.y) * imageHeight
  }
}

function scaleCustomTemplateItems(items, kind, options) {
  const imageWidth = getTemplateImageSize(options.imageWidth, 1280)
  const imageHeight = getTemplateImageSize(options.imageHeight, 720)
  const idPrefix = String(options.idPrefix || 'custom').trim() || 'custom'
  const startIndex = Math.max(1, Number(options.startIndex || 1))

  return (Array.isArray(items) ? items : []).map((item, index) => {
    const box = scaleCustomTemplateBox(item, imageWidth, imageHeight)
    const sourceGeometry = { ...item,
      width: Number(item.width) > 0 ? item.width : Number(item.box_ratio?.width) * Number(options.sourceWidth),
      height: Number(item.height) > 0 ? item.height : Number(item.box_ratio?.height) * Number(options.sourceHeight) }
    const rest = { ...(item || {}) }
    delete rest.box_ratio
    delete rest.center_ratio
    delete rest.source_image
    delete rest.template_key
    // A reusable layout is not evidence that the target camera was calibrated.
    // Site-specific paths and device IDs must not point back to the source site.
    if (kind === 'indicator') {
      rest.hsv_calibrated = false
      rest.calibration_version = ''
      rest.calibrated_at = ''
      rest.calibrated_by = ''
      rest.calibration_proposal_id = ''
      rest.calibration_replay_report_path = ''
      rest.brightness_on_threshold = null
      rest.brightness_off_threshold = null
      rest.dedicated_closeup_camera_id = ''
    } else if (kind === 'meter') {
      rest.dedicated_closeup_camera_id = ''
      if (rest.angle_calibration_outside_policy === 'unavailable') {
        rest.angle_calibration_points = []
        rest.angle_calibration_origin = null
        rest.angle_calibration_outside_policy = 'clamp'
      }
    } else if (kind === 'switch') {
      rest.electrical_sensor_id = ''
      rest.electrical_state_map = {}
    } else if (kind === 'water_leak') {
      rest.baseline_image_path = ''
      rest.baseline_captured_at = ''
      rest.wet_baseline_image_path = ''
      rest.wet_baseline_captured_at = ''
    }
    const center = kind === 'meter' || kind === 'switch'
      ? scaleCustomTemplateCenter(item, box, imageWidth, imageHeight)
      : {}
    return {
      ...rest,
      ...box,
      ...center,
      ...(kind === 'meter' ? scaleTemplateMeterGeometry(sourceGeometry, box) : {}),
      id: `${idPrefix}-${kind}-${startIndex + index}`,
      enabled: rest.enabled !== false,
      alarm_rules: cloneAlarmRules(rest.alarm_rules || [])
    }
  })
}

export function buildCustomCabinetRoiTemplateDraft(template = {}, options = {}) {
  const templateId = String(template?.id || template?.template_key || 'custom').trim() || 'custom'
  const idPrefix = String(options.idPrefix || templateId).trim() || templateId
  const startIndex = Math.max(1, Number(options.startIndex || 1))
  const imageWidth = getTemplateImageSize(options.imageWidth, template?.source_image?.width || 1280)
  const imageHeight = getTemplateImageSize(options.imageHeight, template?.source_image?.height || 720)
  const draftOptions = {
    sourceWidth: template?.source_image?.width,
    sourceHeight: template?.source_image?.height,
    imageWidth,
    imageHeight,
    idPrefix,
    startIndex
  }

  return {
    template_key: templateId,
    name: template?.name || '自定义控制柜模板',
    indicators: scaleCustomTemplateItems(template?.indicators, 'indicator', draftOptions),
    meters: scaleCustomTemplateItems(template?.meters, 'meter', draftOptions),
    switches: scaleCustomTemplateItems(template?.switches, 'switch', draftOptions),
    water_leak_rois: scaleCustomTemplateItems(template?.water_leak_rois, 'water_leak', draftOptions)
  }
}

function countCustomTemplateItems(template = {}) {
  const indicators = Array.isArray(template?.indicators) ? template.indicators.length : 0
  const meters = Array.isArray(template?.meters) ? template.meters.length : 0
  const switches = Array.isArray(template?.switches) ? template.switches.length : 0
  const waterLeakRois = Array.isArray(template?.water_leak_rois) ? template.water_leak_rois.length : 0
  return {
    indicators,
    meters,
    switches,
    water_leak_rois: waterLeakRois,
    total: indicators + meters + switches + waterLeakRois
  }
}

function roundScale(value) {
  const numeric = Number(value)
  if (!Number.isFinite(numeric) || numeric <= 0) {
    return 1
  }
  return Number(numeric.toFixed(3))
}

function buildTemplatePreviewItems(template, targetImage) {
  const groups = [
    ['indicator', template?.indicators],
    ['meter', template?.meters],
    ['switch', template?.switches],
    ['water_leak', template?.water_leak_rois]
  ]

  return groups.flatMap(([kind, items]) => (
    (Array.isArray(items) ? items : []).map((item, index) => ({
      kind,
      index: index + 1,
      id: item?.id || `${kind}-${index + 1}`,
      name: item?.name || `${getRoiTypeLabel(kind)} ${index + 1}`,
      box: scaleCustomTemplateBox(item, targetImage.width, targetImage.height),
      status: kind === 'indicator' ? 'check_state' : (kind === 'water_leak' ? 'capture_baseline' : 'calibrate')
    }))
  ))
}

export function buildCustomCabinetTemplateApplyPreview(template = {}, options = {}) {
  const templateId = String(template?.id || template?.template_key || 'custom').trim() || 'custom'
  const sourceWidth = getTemplateImageSize(template?.source_image?.width, 0)
  const sourceHeight = getTemplateImageSize(template?.source_image?.height, 0)
  const targetWidth = getTemplateImageSize(options.imageWidth, sourceWidth || 1280)
  const targetHeight = getTemplateImageSize(options.imageHeight, sourceHeight || 720)
  const sourceImage = { width: sourceWidth, height: sourceHeight }
  const targetImage = { width: targetWidth, height: targetHeight }
  const counts = countCustomTemplateItems(template)
  const messages = []

  if (counts.total > 0) {
    messages.push({
      type: 'warning',
      key: 'target_site_calibration_required',
      text: '模板只复用布局和识别参数。即使图像尺寸相同，也须重新核对型号、量程、单位、亮灭含义和现场基线；不会继承源现场的标定结论。'
    })
  }

  if (counts.total === 0) {
    messages.push({
      type: 'error',
      key: 'empty_template',
      text: '模板中没有指示灯、仪表或开关 ROI。'
    })
  }
  if (!sourceWidth || !sourceHeight) {
    messages.push({
      type: 'warning',
      key: 'source_image_missing',
      text: '源图尺寸缺失，ROI 框将以当前图像作为兜底。'
    })
  } else if (sourceWidth !== targetWidth || sourceHeight !== targetHeight) {
    messages.push({
      type: 'warning',
      key: 'image_scale_changed',
      text: '源图与目标图尺寸不同，保存前请复核 ROI 框位置。'
    })
  }

  if (sourceWidth && sourceHeight && Math.abs(targetWidth / sourceWidth - targetHeight / sourceHeight) > 1e-6
    && (counts.meters || counts.switches)) {
    messages.push({ type: 'warning', key: 'nonuniform_geometry_scale',
      text: '横纵缩放比例不同，指针角度和档位角度可能改变；表盘半径按较小比例换算，请重新核对表心、半径、透视角点和角度标定。' })
  }
  for (const [kind, items] of [['indicator', template.indicators], ['meter', template.meters],
    ['switch', template.switches], ['water_leak', template.water_leak_rois]]) {
    for (const item of Array.isArray(items) ? items : []) {
      const box = item?.box_ratio || {}
      const validBox = ['x', 'y', 'width', 'height'].every(key => isNumericInput(box[key]))
        && Number(box.x) >= 0 && Number(box.y) >= 0 && Number(box.width) > 0 && Number(box.height) > 0
        && Number(box.x) + Number(box.width) <= 1 + 1e-8 && Number(box.y) + Number(box.height) <= 1 + 1e-8
      const geometry = { ...item,
        width: Number(item.width) > 0 ? item.width : Number(box.width) * sourceWidth,
        height: Number(item.height) > 0 ? item.height : Number(box.height) * sourceHeight }
      const issue = kind === 'meter' ? meterPerspectiveIssue(geometry) || digitalMeterFieldsIssue(item) : ''
      if (!validBox || issue) messages.push({ type: 'error', key: 'invalid_template_geometry',
        text: `${item?.name || item?.id || '点位'}：${issue || '模板框位比例无效或超出源画面，请修正模板后再应用。'}` })
      if (kind === 'meter' && Number(item.dial_radius) > 0 && !(geometry.width > 0 && geometry.height > 0)) {
        messages.push({ type: 'warning', key: 'missing_meter_source_size',
          text: `${item.name || item.id || '仪表'}：缺少源 ROI 尺寸，应用时清除表盘半径，请在目标画面重新填写。` })
      }
    }
  }

  const calibrationSteps = [
    {
      key: 'boxes',
      title: 'ROI 框',
      detail: '确认缩放后的每个 ROI 框仍对准目标指示灯、仪表或开关。',
      status: counts.total > 0 ? 'process' : 'error'
    },
    {
      key: 'indicator',
      title: '指示灯状态',
      detail: '结合实时预览检查亮、灭、闪烁含义。',
      status: counts.indicators > 0 ? 'process' : 'wait'
    },
    {
      key: 'meter',
      title: '仪表校准',
      detail: '应用后核对指针角度、数字表读数范围和阈值。',
      status: counts.meters > 0 ? 'process' : 'wait'
    },
    {
      key: 'switch',
      title: '开关档位',
      detail: '核对手动、自动、停止、开、关等档位锚点。',
      status: counts.switches > 0 ? 'process' : 'wait'
    },
    {
      key: 'water_leak',
      title: '积水基线',
      detail: '保存后采集无积水基线，并验证变化阈值和持续时间。',
      status: counts.water_leak_rois > 0 ? 'process' : 'wait'
    }
  ]
  const hasBlockingIssues = messages.some(item => item.type === 'error')

  return {
    template_key: templateId,
    name: template?.name || '自定义控制柜模板',
    source_image: sourceImage,
    target_image: targetImage,
    counts,
    scale: {
      x: sourceWidth ? roundScale(targetWidth / sourceWidth) : 1,
      y: sourceHeight ? roundScale(targetHeight / sourceHeight) : 1
    },
    status: hasBlockingIssues
      ? 'blocked'
      : messages.some(item => item.type === 'warning')
        ? 'needs_calibration'
        : 'ready',
    has_blocking_issues: hasBlockingIssues,
    messages,
    calibration_steps: calibrationSteps,
    items: buildTemplatePreviewItems(template, targetImage)
  }
}

function getCustomTemplateStorage(storage) {
  if (storage) {
    return storage
  }
  if (typeof window !== 'undefined' && window.localStorage) {
    return window.localStorage
  }
  return null
}

export function loadCustomCabinetRoiTemplates(storage = null) {
  const targetStorage = getCustomTemplateStorage(storage)
  if (!targetStorage) {
    return []
  }
  try {
    const raw = targetStorage.getItem(CUSTOM_CABINET_TEMPLATE_STORAGE_KEY)
    if (!raw) {
      return []
    }
    const parsed = JSON.parse(raw)
    return Array.isArray(parsed)
      ? parsed.filter(item => item && typeof item === 'object' && !Array.isArray(item)).map(item => ({ ...item }))
      : []
  } catch {
    return []
  }
}

function persistCustomCabinetRoiTemplates(templates, storage = null) {
  const targetStorage = getCustomTemplateStorage(storage)
  if (!targetStorage) {
    return templates
  }
  targetStorage.setItem(CUSTOM_CABINET_TEMPLATE_STORAGE_KEY, JSON.stringify(templates))
  return templates
}

export function saveCustomCabinetRoiTemplate(template = {}, storage = null) {
  if (!template?.id) {
    return loadCustomCabinetRoiTemplates(storage)
  }
  const templates = loadCustomCabinetRoiTemplates(storage)
    .filter(item => item.id !== template.id)
  templates.unshift({ ...template })
  return persistCustomCabinetRoiTemplates(templates, storage)
}

export function deleteCustomCabinetRoiTemplate(templateId = '', storage = null) {
  const normalizedId = String(templateId || '').trim()
  const templates = loadCustomCabinetRoiTemplates(storage)
    .filter(item => item.id !== normalizedId)
  return persistCustomCabinetRoiTemplates(templates, storage)
}

function cloneSerializable(value, fallback) {
  try {
    return JSON.parse(JSON.stringify(value ?? fallback))
  } catch {
    return fallback
  }
}

function normalizeImportedCustomCabinetRoiTemplate(template = {}) {
  if (!template || typeof template !== 'object' || Array.isArray(template)) {
    return null
  }
  const id = String(template.id || template.template_key || '').trim()
  if (!id) {
    return null
  }

  const cloned = cloneSerializable(template, {})
  const templateKey = String(cloned.template_key || id).trim() || id
  const name = String(cloned.name || id).trim() || id

  return {
    ...cloned,
    id,
    template_key: templateKey,
    type: cloned.type || 'custom_cabinet_roi_template',
    name,
    indicators: Array.isArray(cloned.indicators) ? cloned.indicators : [],
    meters: Array.isArray(cloned.meters) ? cloned.meters : [],
    switches: Array.isArray(cloned.switches) ? cloned.switches : []
  }
}

function normalizeImportedCustomCabinetRoiTemplates(candidates = []) {
  const seenIds = new Set()
  return (Array.isArray(candidates) ? candidates : [])
    .map(item => normalizeImportedCustomCabinetRoiTemplate(item))
    .filter(item => {
      if (!item || seenIds.has(item.id)) {
        return false
      }
      seenIds.add(item.id)
      return true
    })
}

export function exportCustomCabinetRoiTemplates(templates = [], options = {}) {
  const sourceTemplates = Array.isArray(templates) ? templates : [templates]
  const selectedIds = Array.isArray(options.ids) && options.ids.length > 0
    ? new Set(options.ids.map(id => String(id || '').trim()).filter(Boolean))
    : null
  const exportedTemplates = normalizeImportedCustomCabinetRoiTemplates(
    selectedIds
      ? sourceTemplates.filter(item => selectedIds.has(String(item?.id || item?.template_key || '').trim()))
      : sourceTemplates
  )
  const envelope = {
    type: CUSTOM_CABINET_TEMPLATE_EXPORT_TYPE,
    version: 1,
    exported_at: options.exportedAt || new Date().toISOString(),
    templates: exportedTemplates
  }

  return JSON.stringify(envelope, null, options.pretty === false ? 0 : 2)
}

function getCustomCabinetTemplateImportCandidates(parsed) {
  if (Array.isArray(parsed)) {
    return parsed
  }
  if (!parsed || typeof parsed !== 'object') {
    return []
  }
  if (Array.isArray(parsed.templates)) {
    return parsed.templates
  }
  return [parsed]
}

export function parseCustomCabinetRoiTemplateImport(raw = '') {
  let parsed = raw
  if (typeof raw === 'string') {
    try {
      parsed = JSON.parse(raw)
    } catch {
      return {
        ok: false,
        imported: 0,
        templates: [],
        imported_ids: [],
        message: '自定义控制柜模板 JSON 无法识别。'
      }
    }
  }

  const templates = normalizeImportedCustomCabinetRoiTemplates(
    getCustomCabinetTemplateImportCandidates(parsed)
  )
  if (templates.length === 0) {
    return {
      ok: false,
      imported: 0,
      templates: [],
      imported_ids: [],
      message: '未找到有效的自定义控制柜模板。'
    }
  }

  return {
    ok: true,
    imported: templates.length,
    templates,
    imported_ids: templates.map(item => item.id),
    message: `${templates.length} 个自定义控制柜 ROI 模板可导入。`
  }
}

export function importCustomCabinetRoiTemplates(raw = '', storage = null) {
  const parsed = parseCustomCabinetRoiTemplateImport(raw)
  if (!parsed.ok) {
    return {
      ...parsed,
      templates: loadCustomCabinetRoiTemplates(storage)
    }
  }

  const incomingIds = new Set(parsed.templates.map(item => item.id))
  const templates = [
    ...parsed.templates,
    ...loadCustomCabinetRoiTemplates(storage).filter(item => !incomingIds.has(item.id))
  ]
  persistCustomCabinetRoiTemplates(templates, storage)

  return {
    ok: true,
    imported: parsed.imported,
    imported_ids: parsed.imported_ids,
    templates,
    message: `${parsed.imported} 个自定义控制柜 ROI 模板已导入。`
  }
}

export function normalizeAlarmRules(rules = [], kind = 'indicator') {
  const normalized = Array.isArray(rules)
    ? cloneAlarmRules(rules.filter(rule => rule && typeof rule === 'object' && !Array.isArray(rule)))
    : []

  return normalized.length > 0 ? normalized : [buildDefaultAlarmRule(kind)]
}

export function sortRoiResults(items = []) {
  return [...items].sort((left, right) => {
    const abnormalDelta = Number(Boolean(right?.is_abnormal)) - Number(Boolean(left?.is_abnormal))
    if (abnormalDelta !== 0) {
      return abnormalDelta
    }

    const severityDelta = (severityRank[right?.severity] ?? -1) - (severityRank[left?.severity] ?? -1)
    if (severityDelta !== 0) {
      return severityDelta
    }

    return String(left?.roi_name || left?.roi_id || '').localeCompare(String(right?.roi_name || right?.roi_id || ''))
  })
}

export function formatThresholdRange(item = {}) {
  const min = item.threshold_min ?? item.threshold?.min ?? null
  const max = item.threshold_max ?? item.threshold?.max ?? null

  if (min == null && max == null) {
    return '-'
  }
  if (min == null) {
    return `<= ${max}`
  }
  if (max == null) {
    return `>= ${min}`
  }
  return `${min} - ${max}`
}

export function formatRoiValue(value) {
  if (value && typeof value === 'object') {
    if (value.state === 'stale' || (value.roi_freshness && value.roi_freshness !== 'fresh')) return '结果已失效'
    if (value.meter_reference_only || ['held_last_good', 'rejected_spike', 'rejected_mad_outlier'].includes(value.meter_value_status)) return '不可判读'
    if (value.display_value != null && value.display_value !== '') {
      return String(value.display_value)
    }
    const precision = Number(value.display_precision)
    if (Number.isFinite(precision) && value.value != null && value.value !== '') {
      return Number(value.value).toFixed(Math.max(0, Math.min(6, precision)))
    }
    value = value.value
  }
  if (value == null || value === '') {
    return '-'
  }
  return typeof value === 'number' ? value.toFixed(2) : String(value)
}

export function getSeverityText(severity) {
  const mapping = {
    normal: '正常',
    info: '提示',
    warning: '警告',
    error: '错误',
    critical: '严重'
  }
  return mapping[severity] || severity || '-'
}

export function getSeverityTagType(severity) {
  const mapping = {
    normal: 'success',
    info: 'info',
    warning: 'warning',
    error: 'danger',
    critical: 'danger'
  }
  return mapping[severity] || 'info'
}

export function getSeverityBorderColor(severity) {
  const mapping = {
    normal: '#38bdf8',
    info: '#94a3b8',
    warning: '#facc15',
    error: '#fb923c',
    critical: '#ef4444'
  }
  return mapping[severity] || mapping.normal
}

export function getSeverityFillColor(severity) {
  const mapping = {
    normal: 'rgba(56, 189, 248, 0.12)',
    info: 'rgba(148, 163, 184, 0.12)',
    warning: 'rgba(250, 204, 21, 0.16)',
    error: 'rgba(251, 146, 60, 0.18)',
    critical: 'rgba(239, 68, 68, 0.18)'
  }
  return mapping[severity] || mapping.normal
}

export function maskStreamCredential(raw) {
  const text = String(raw || '').trim()
  if (!text) {
    return '-'
  }
  return text.replace(/^(rtsp:\/\/[^/:@\s]+:)([^@\s]+)(@)/i, '$1******$3')
}

export function getWaterLeakBaselineText(roi = {}) {
  return roi?.baseline_captured_at ? '已采集' : '未采集'
}

export function getWaterLeakBaselineActionText(roi = {}) {
  return roi?.baseline_captured_at ? '重采干燥基线' : '采集干燥基线'
}

export function getRoiRuntimeHint(item = {}) {
  if (item.state === 'stale' || (item.roi_freshness && item.roi_freshness !== 'fresh')) {
    return item.diagnostic_message || '结果已失效，请检查视频连接和分析进程。'
  }
  const ocrConfidence = item?.ocr_confidence != null ? Number(item.ocr_confidence).toFixed(2) : ''
  const ocrRejectedText = item?.ocr_accepted === false
    ? `未采用${item?.ocr_rejected_reason === 'below_min_confidence' && item?.ocr_min_confidence != null ? `: 低于阈值 ${Number(item.ocr_min_confidence).toFixed(2)}` : ''}`
    : ''
  const ocrEvidence = [ocrConfidence, ocrRejectedText].filter(Boolean).join(', ')
  const ocrHint = item?.ocr_text
    ? `OCR ${item.ocr_text}${ocrEvidence ? ` (${ocrEvidence})` : ''}`
    : ''
  const pointerHint = item?.pointer_backend
    ? `Pointer ${item.pointer_backend}${item.pointer_angle != null ? ` ${Number(item.pointer_angle).toFixed(1)}°` : ''}${item.pointer_confidence != null ? ` (${Number(item.pointer_confidence).toFixed(2)})` : ''}`
    : ''
  const pointerGeometryHint = item?.pointer_geometry_source
    ? `指针几何：${item.pointer_geometry_source === 'hough_circle' ? '自动圆检测' : '配置圆心/半径'}`
    : ''
  const pointerRejectedHint = item?.pointer_rejected_reason === 'low_confidence'
    ? '指针置信度不足，当前读数已拒识，不参与报警'
    : ''
  const pointerHsvHint = item?.needle_hsv_range_too_broad
    ? '指针 HSV 范围过宽，已启用径向扫描兜底，请现场尽量只框住真实指针颜色'
    : ''
  const pointerCalibrationHint = item?.angle_calibration_warning || ''
  const digitalPrecisionHint = item?.decimal_precision_source === 'display_format_only'
    ? '数字表额外小数位仅为显示补零，原始画面未识别到更多小数位'
    : ''
  const meterStabilityHint = item?.meter_value_status === 'stable_median'
    ? `仪表值已多帧稳定 (${Number(item?.meter_stability_window || 0)}帧)`
    : ['held_last_good', 'rejected_spike', 'rejected_mad_outlier'].includes(item?.meter_value_status)
      ? `${item.meter_reference_expired ? '历史参考已清除' : `历史参考${item.meter_reference_value != null ? ` ${item.meter_reference_value}` : ''}`}，当前不可判读，不参与数值报警 (${Number(item?.meter_hold_frames || 0)}帧)`
      : ''
  const requiredDuration = Number(item?.required_duration_seconds)
  const abnormalDuration = Math.max(0, Number(item?.abnormal_duration_seconds || 0))
  const durationHint = Number.isFinite(requiredDuration) && requiredDuration > 0
    ? item?.duration_confirmed
      ? `持续确认已完成 (${requiredDuration.toFixed(1)} 秒)`
      : `持续确认 ${Math.min(abnormalDuration, requiredDuration).toFixed(1)}/${requiredDuration.toFixed(1)} 秒`
    : ''
  const calibrationHint = item?.calibration_recommended
    ? `图像质量连续异常 ${Number(item?.quality_issue_count || 0)}/${Number(item?.required_quality_issue_count || 0)} 帧，建议重新标定 ROI 或检查镜头`
    : ''
  return [item?.baseline_message, item?.diagnostic_message, ocrHint, pointerHint, pointerGeometryHint, pointerRejectedHint, pointerHsvHint, pointerCalibrationHint, digitalPrecisionHint, meterStabilityHint, durationHint, calibrationHint]
    .filter(value => typeof value === 'string' && value.trim())
    .join(' | ')
}

export function buildRoiCalibrationSummary({
  roi = null,
  runtime = null,
  cameraStatus = '',
  previewActive = false
} = {}) {
  if (!roi) {
    return {
      state: 'empty',
      tagType: 'info',
      title: '未选择 ROI',
      detail: '请选择一个 ROI 查看校准反馈。'
    }
  }

  if (!runtime) {
    return {
      state: 'idle',
      tagType: 'info',
      title: previewActive || cameraStatus === 'analyzing' ? '等待实时结果' : '等待预览',
      detail: '请开始分析或 ROI 预览后查看校准反馈。'
    }
  }

  if (runtime.state === 'stale' || (runtime.roi_freshness && runtime.roi_freshness !== 'fresh')) {
    return { state: 'stale', tagType: 'warning', title: '识别结果已失效',
      detail: runtime.diagnostic_message || '请检查视频连接和分析进程，等待新的识别结果。' }
  }
  if (runtime.alarm_category === 'recognition_unavailable') {
    return { state: 'recognition_unavailable', tagType: 'warning', title: '识别不可用提示',
      detail: runtime.rule_message || runtime.diagnostic_message || '当前无法判断设备状态，请安排人工检查。' }
  }
  if (runtime.quality_ok === false) {
    return {
      state: 'quality_issue',
      tagType: 'warning',
      title: 'ROI 质量问题',
      detail: runtime.diagnostic_message || '请先调整 ROI 框或摄像头画面，再使用报警规则。'
    }
  }

  if (runtime.meter_reference_only || ['held_last_good', 'rejected_spike', 'rejected_mad_outlier'].includes(runtime.meter_value_status)) {
    return { state: 'reference_only', tagType: 'warning', title: '当前不可判读，历史值仅供参考',
      detail: runtime.diagnostic_message || '当前读数未获确认，请检查现场画面、设备工况及稳定性参数。' }
  }

  if (roiRuntimeUnavailable(runtime)) {
    return { state: 'recognition_unavailable', tagType: 'warning', title: '当前不可判读',
      detail: runtime.diagnostic_message || '当前无法判断设备状态，请检查画面和标定。' }
  }
  if (runtime.rule_name || runtime.rule_message) {
    return {
      state: 'rule_matched',
      tagType: getSeverityTagType(runtime.severity),
      title: `规则命中：${runtime.rule_name || runtime.rule_id || '报警规则'}`,
      detail: runtime.rule_message || '当前 ROI 结果命中了一条启用的报警规则。'
    }
  }

  if (runtime.is_abnormal) {
    return {
      state: 'abnormal',
      tagType: getSeverityTagType(runtime.severity),
      title: 'ROI 结果异常',
      detail: '当前 ROI 结果超出配置阈值或正常状态。'
    }
  }

  if (['unknown', 'unavailable', 'unstable', 'stale', 'quality_bad'].includes(runtime.state)) {
    return { state: 'recognition_unavailable', tagType: 'warning', title: '当前不可判读',
      detail: runtime.diagnostic_message || '当前无法判断设备状态，请检查画面和标定，并配置持续不可读提示。' }
  }

  return {
    state: 'normal',
    tagType: 'success',
    title: '预览正常',
    detail: '当前 ROI 结果在配置规则和阈值范围内。'
  }
}

function getRuntimeById(runtimeById, roiId) {
  if (!runtimeById || !roiId) {
    return null
  }
  if (runtimeById instanceof Map) {
    return runtimeById.get(roiId) || null
  }
  return runtimeById[roiId] || null
}

function findRoiValidationIssue(issues = [], roi = {}) {
  return (Array.isArray(issues) ? issues : []).find(issue => (
    issue?.roi_id === roi.id ||
    issue?.roi_name === roi.name ||
    issue?.id === roi.id
  )) || null
}

function getChecklistRoiType(roi = {}) {
  return roi.roi_type || roi.type || 'indicator'
}

function buildChecklistRow(roi = {}, runtime = null, issue = null, previewActive = false) {
  const roiType = getChecklistRoiType(roi)
  const base = {
    roi_id: roi.id || runtime?.roi_id || '',
    roi_name: roi.name || runtime?.roi_name || roi.id || '',
    roi_type: roiType,
    severity: runtime?.severity || 'info',
    value: runtime?.value ?? null,
    state: runtime?.state ?? null,
    status: 'waiting',
    status_text: previewActive ? '等待中' : '需要预览',
    detail: previewActive
      ? '正在等待 ROI 预览结果。'
      : '请启动 ROI 预览确认该 ROI。',
    runtime
  }

  if (issue) {
    return {
      ...base,
      severity: 'warning',
      status: 'config_issue',
      status_text: '配置问题',
      detail: getValidationIssueDisplayMessage(issue, '保存前请复核 ROI 配置。')
    }
  }
  if (!runtime) {
    return base
  }
  if (roiRuntimeUnavailable(runtime)) {
    return { ...base, status: 'unavailable', status_text: '不可判读/已失效', severity: 'warning',
      detail: runtime.diagnostic_message || '当前没有可用的识别结果，请检查画面并等待新的结果。' }
  }
  if (runtime.quality_ok === false) {
    return {
      ...base,
      status: 'quality_issue',
      status_text: '质量问题',
      detail: runtime.diagnostic_message || getRoiRuntimeHint(runtime) || '请调整 ROI 框或摄像头画面。'
    }
  }
  if (runtime.rule_id || runtime.rule_name || runtime.rule_message || runtime.is_abnormal) {
    return {
      ...base,
      status: 'rule_hit',
      status_text: '规则命中',
      detail: runtime.rule_message || runtime.rule_name || '当前结果命中报警规则或异常状态。'
    }
  }
  return {
    ...base,
    severity: runtime.severity || 'normal',
    status: 'passed',
    status_text: '通过',
    detail: '实时结果正常，画面质量可用。'
  }
}

export function buildTemplateCalibrationChecklist({
  templateName = '',
  rois = [],
  runtimeById = {},
  validationIssues = [],
  previewActive = false
} = {}) {
  const rows = (Array.isArray(rois) ? rois : []).map(roi => {
    const runtime = getRuntimeById(runtimeById, roi?.id)
    const issue = findRoiValidationIssue(validationIssues, roi)
    return buildChecklistRow(roi, runtime, issue, previewActive)
  })
  const counts = {
    total: rows.length,
    passed: rows.filter(item => item.status === 'passed').length,
    waiting: rows.filter(item => item.status === 'waiting').length,
    ruleHits: rows.filter(item => item.status === 'rule_hit').length,
    qualityIssues: rows.filter(item => ['quality_issue', 'unavailable'].includes(item.status)).length,
    configIssues: rows.filter(item => item.status === 'config_issue').length,
    needsAttention: rows.filter(item => !['passed', 'waiting'].includes(item.status)).length
  }
  const status = counts.configIssues > 0
    ? 'blocked'
    : counts.qualityIssues > 0 || counts.ruleHits > 0
      ? 'needs_attention'
      : counts.waiting > 0
        ? 'checking'
        : 'passed'

  return {
    template_name: templateName || 'ROI 模板',
    status,
    counts,
    rows
  }
}

export function buildTemplateCalibrationSaveState(checklist = null) {
  if (!checklist) {
    return {
      canSave: false,
      status: 'idle',
      tagType: 'info',
      buttonText: '保存 ROI 参数',
      message: '请先应用柜体模板，再保存 ROI 参数。'
    }
  }

  const counts = checklist.counts || {}
  const total = Number(counts.total || 0)
  const configIssues = Number(counts.configIssues || 0)
  const waiting = Number(counts.waiting || 0)
  const ruleHits = Number(counts.ruleHits || 0)
  const qualityIssues = Number(counts.qualityIssues || 0)

  if (total <= 0) {
    return {
      canSave: false,
      status: 'empty',
      tagType: 'info',
      buttonText: '保存 ROI 参数',
      message: '尚未添加模板 ROI。'
    }
  }

  if (configIssues > 0) {
    return {
      canSave: false,
      status: 'blocked',
      tagType: 'danger',
      buttonText: '先修正配置',
      message: `保存前请修正 ${configIssues} 个 ROI 配置问题。`
    }
  }

  if (waiting > 0) {
    return {
      canSave: false,
      status: 'checking',
      tagType: 'warning',
      buttonText: '等待预览',
      message: `保存前请等待 ${waiting} 个 ROI 预览结果。`
    }
  }

  if (ruleHits > 0 || qualityIssues > 0) {
    const reviewItems = []
    if (ruleHits > 0) {
      reviewItems.push(`${ruleHits} 个规则命中`)
    }
    if (qualityIssues > 0) {
      reviewItems.push(`${qualityIssues} 个质量问题`)
    }
    return {
      canSave: true,
      status: 'needs_attention',
      tagType: 'warning',
      buttonText: '保存待核对参数',
      message: `请检查 ${joinReadableList(reviewItems)}；保存参数后仍需逐点样本核对。`
    }
  }

  return {
    canSave: true,
    status: 'passed',
    tagType: 'success',
    buttonText: '保存 ROI 参数',
    message: `全部 ${total} 个 ROI 预览结果正常，可保存参数并继续逐点核对。`
  }
}

const ROI_WIZARD_STEP_TITLES = {
  draw: '绘制 ROI',
  type: '选择类型',
  calibration: '校准',
  rules: '报警规则',
  preview: '预览',
  save: '保存'
}

function createRoiWizardStep(key, status = 'wait', detail = '') {
  return {
    key,
    title: ROI_WIZARD_STEP_TITLES[key] || key,
    status,
    detail
  }
}

function getRoiWizardIssueGroups(validationIssues = []) {
  const issues = Array.isArray(validationIssues) ? validationIssues : []
  return {
    hasAny: issues.length > 0,
    hasBox: issues.some(issue => String(issue?.field || '').includes('width_height')),
    hasRules: issues.some(issue => String(issue?.field || '').startsWith('alarm_rules')),
    hasCalibration: issues.some(issue => {
      const field = String(issue?.field || '')
      return [
        'hsv',
        'needle_hsv',
        'states',
        'angle',
        'center',
        'scale',
        'diff_threshold',
        'change_ratio_threshold'
      ].some(token => field.includes(token))
    })
  }
}

export function buildRoiWizardSteps({
  roi = null,
  roiKind = '',
  runtime = null,
  validationIssues = [],
  previewActive = false
} = {}) {
  const issueGroups = getRoiWizardIssueGroups(validationIssues)
  const hasRoi = Boolean(roi)
  const supportedKind = ['indicator', 'meter', 'switch', 'water_leak'].includes(roiKind)
  const runtimeAvailable = Boolean(runtime)
  const qualityIssue = runtime?.quality_ok === false || (runtime && roiRuntimeUnavailable(runtime))

  if (!hasRoi) {
    return [
      createRoiWizardStep('draw', 'process', '请在最新截图上绘制固定机位 ROI。'),
      createRoiWizardStep('type'),
      createRoiWizardStep('calibration'),
      createRoiWizardStep('rules'),
      createRoiWizardStep('preview'),
      createRoiWizardStep('save')
    ]
  }

  const drawStatus = issueGroups.hasBox ? 'error' : 'finish'
  const typeStatus = supportedKind ? 'finish' : 'error'
  const calibrationStatus = qualityIssue || issueGroups.hasCalibration
    ? 'error'
    : runtimeAvailable
      ? 'finish'
      : previewActive
        ? 'process'
        : 'wait'
  const rulesStatus = issueGroups.hasRules ? 'error' : 'finish'
  const previewStatus = runtimeAvailable || previewActive ? 'finish' : 'process'
  const saveStatus = issueGroups.hasAny || drawStatus === 'error' || typeStatus === 'error' || calibrationStatus === 'error'
    ? 'error'
    : previewStatus === 'finish'
      ? 'finish'
      : 'wait'

  return [
    createRoiWizardStep(
      'draw',
      drawStatus,
      drawStatus === 'error' ? '保存前请修正 ROI 框尺寸。' : 'ROI 框已就绪。'
    ),
    createRoiWizardStep(
      'type',
      typeStatus,
      typeStatus === 'error' ? '请选择支持的 ROI 类型。' : `已选择类型：${getRoiTypeLabel(roiKind)}。`
    ),
    createRoiWizardStep(
      'calibration',
      calibrationStatus,
      qualityIssue
        ? runtime.diagnostic_message || '请先调整 ROI 画面质量，再使用识别结果。'
        : issueGroups.hasCalibration
          ? '预览或保存前请修正校准字段。'
          : runtimeAvailable
            ? '已获得实时校准反馈。'
            : '请启动预览检查识别质量。'
    ),
    createRoiWizardStep(
      'rules',
      rulesStatus,
      rulesStatus === 'error' ? '保存前请修正规则字段。' : '报警规则已就绪。'
    ),
    createRoiWizardStep(
      'preview',
      previewStatus,
      previewStatus === 'finish' ? '已有预览反馈。' : '校准后请启动 ROI 预览。'
    ),
    createRoiWizardStep(
      'save',
      saveStatus,
      saveStatus === 'error'
        ? '保存前请处理高亮问题。'
        : saveStatus === 'finish'
          ? 'ROI 设置已可保存。'
          : '保存前请预览该 ROI。'
    )
  ]
}

export function getAlarmRoiSummary(alarm = {}) {
  const roi = alarm?.data?.roi || {}
  return {
    name: roi.roi_name || roi.roi_id || '-',
    value: roi.display_value || roi.state_label || formatRoiValue(roi.current_value),
    threshold: formatThresholdRange(roi),
    severity: roi.severity || '',
    expected: roi.normal_state_label || roi.normal_state || '',
    qualityStatus: roi.quality_status || ''
  }
}

export function isCameraDetailNotFoundError(error) {
  return error?.response?.status === 404
}

export function createSingleFlightRunner(task) {
  let inFlight = null
  return (...args) => {
    if (inFlight) {
      return inFlight
    }
    try {
      inFlight = Promise.resolve(task(...args))
    } catch (error) {
      inFlight = Promise.reject(error)
    }
    inFlight = inFlight.finally(() => {
      inFlight = null
    })
    return inFlight
  }
}

export function buildCameraDetailPollingPlan({
  status,
  visible,
  snapshotUnavailable,
  statsUnavailable,
  drawMode = false,
  editingRoi = false,
  previewActive = false
} = {}) {
  const shouldPoll = shouldFetchCameraRuntime(status) && Boolean(visible)
  const pauseSnapshot = Boolean(drawMode || editingRoi || previewActive)
  const snapshotIntervalMs = 2000
  const runtimeIntervalMs = previewActive ? 1500 : 3000
  return {
    shouldPoll,
    pollSnapshot: shouldPoll && !snapshotUnavailable && !pauseSnapshot,
    pollStats: shouldPoll && !statsUnavailable,
    pauseSnapshot,
    snapshotIntervalMs,
    runtimeIntervalMs
  }
}

export function shouldFetchCameraRuntime(status) {
  return status === 'analyzing'
}

export function buildSceneConfigPatch(scene = {}) {
  return {
    scene_name: String(scene.scene_name || ''),
    cabinet_name: String(scene.cabinet_name || ''),
    primary_task: String(scene.primary_task || ''),
    cabinet_template_category: String(scene.cabinet_template_category || ''),
    room_type: String(scene.room_type || ''),
    risk_profile: String(scene.risk_profile || ''),
    scene_notes: String(scene.scene_notes || '')
  }
}

function getRoiTypeLabel(kind) {
  const labels = {
    indicator: '指示灯',
    meter: '仪表',
    switch: '开关',
    water_leak: '积水'
  }
  return labels[kind] || kind || 'ROI'
}

function getCameraDetailRoiCollections({
  indicators = [],
  meters = [],
  switches = [],
  waterLeakRois = []
} = {}) {
  return [
    ['indicator', indicators],
    ['meter', meters],
    ['switch', switches],
    ['water_leak', waterLeakRois]
  ]
}

export function buildCameraDetailRoiList({
  kind = 'indicator',
  showAll = false,
  indicators = [],
  meters = [],
  switches = [],
  waterLeakRois = []
} = {}) {
  const collections = getCameraDetailRoiCollections({
    indicators,
    meters,
    switches,
    waterLeakRois
  })
  const decorate = (items = [], roiType) => items.map((roi, index) => ({
    ...roi,
    roi_type: roiType,
    list_key: roi.id || `${roiType}-${index + 1}`
  }))

  if (showAll) {
    return collections.flatMap(([roiType, items]) => decorate(items, roiType))
  }

  const scoped = collections.find(([roiType]) => roiType === kind)?.[1] || []
  return decorate(scoped, kind)
}

export function findCameraDetailRoiById({
  roiId = '',
  indicators = [],
  meters = [],
  switches = [],
  waterLeakRois = []
} = {}) {
  const normalizedId = String(roiId || '').trim()
  if (!normalizedId) {
    return null
  }

  for (const [roiType, items] of getCameraDetailRoiCollections({
    indicators,
    meters,
    switches,
    waterLeakRois
  })) {
    const roi = (items || []).find(item => item?.id === normalizedId)
    if (roi) {
      return {
        roi,
        roi_type: roiType
      }
    }
  }

  return null
}

export function getCameraDetailRoiListEmptyText({
  kind = 'indicator',
  showAll = false,
  totalCount = 0,
  scopedCount = 0
} = {}) {
  if (showAll) {
    return '暂无 ROI，请在最新截图上画框添加。'
  }

  if (scopedCount > 0) {
    return ''
  }

  const label = getRoiTypeLabel(kind)
  if (Number(totalCount || 0) > 0) {
    return `当前视图没有${label} ROI，可打开“显示全部”查看其他 ROI 类型。`
  }

  return `暂无${label} ROI，请在最新截图上画框添加。`
}

export function getCameraDetailRoiRuntimeEmptyText({
  status = '',
  roiCount = 0
} = {}) {
  if (Number(roiCount || 0) <= 0) {
    return '请先新增 ROI，再启动预览或分析查看实时数据。'
  }

  if (status !== 'analyzing') {
    return '请启动分析后查看 ROI 实时数据。'
  }

  return 'ROI 实时结果暂不可用，请等待下一轮分析或启动 ROI 预览。'
}

function getRoiSaveLabel(key) {
  const labels = {
    indicators: '指示灯 ROI',
    meters: '仪表 ROI',
    switches: '开关 ROI',
    water_leak_rois: '积水 ROI'
  }
  return labels[key] || 'ROI 设置'
}

function joinReadableList(items = []) {
  const filtered = items.filter(Boolean)
  if (filtered.length <= 1) {
    return filtered[0] || ''
  }
  if (filtered.length === 2) {
    return `${filtered[0]} 和 ${filtered[1]}`
  }
  return filtered.join('、')
}

function getRoiSaveFailureDetail(reason) {
  const detail = reason?.response?.data?.detail || reason?.message || reason
  if (typeof detail !== 'string') {
    return ''
  }
  const text = detail.trim()
  if (/state anchor json is invalid/i.test(text) || /invalid state anchor json/i.test(text)) {
    return '状态锚点配置无法识别'
  }
  return text
}

export function summarizeRoiSaveResults(results = []) {
  const savedKeys = []
  const failedKeys = []
  const failureDetails = []

  for (const item of results) {
    if (item?.status === 'fulfilled') {
      savedKeys.push(item.key)
      continue
    }
    failedKeys.push(item?.key || '')
    const detail = getRoiSaveFailureDetail(item?.reason)
    if (detail) {
      failureDetails.push(detail)
    }
  }

  if (failedKeys.length === 0) {
    return {
      ok: true,
      message: 'ROI 配置已保存。',
      savedKeys,
      failedKeys
    }
  }

  const savedSummary = joinReadableList(savedKeys.map(getRoiSaveLabel))
  const failedSummary = joinReadableList(failedKeys.map(getRoiSaveLabel))
  const detailText = failureDetails[0] ? failureDetails[0].replace(/[.]+$/, '') : ''
  const detail = detailText ? `：${detailText}` : ''
  const message = savedSummary
    ? `${savedSummary} 已保存。${failedSummary} 保存失败${detail}。`
    : `${failedSummary} 保存失败${detail}。`

  return {
    ok: false,
    message,
    savedKeys,
    failedKeys
  }
}

const DEFAULT_WATER_LEAK_DIFF_THRESHOLD = 30
const DEFAULT_WATER_LEAK_CHANGE_RATIO_THRESHOLD = 0.3

const SWITCH_STATE_PRESETS = {
  auto: { code: 'auto', label: '\u81ea\u52a8', angle: 90 },
  manual: { code: 'manual', label: '\u624b\u52a8', angle: 270 },
  stop: { code: 'stop', label: '\u505c\u6b62', angle: 180 },
  on: { code: 'on', label: '\u5f00', angle: 90 },
  off: { code: 'off', label: '\u5173', angle: 270 }
}

const SWITCH_STATE_PRESET_GROUPS = {
  auto_manual: ['auto', 'manual'],
  auto_manual_stop: ['auto', 'manual', 'stop'],
  on_off: ['on', 'off']
}

export function getSwitchStatePreset(preset = 'auto_manual') {
  const codes = SWITCH_STATE_PRESET_GROUPS[preset] || SWITCH_STATE_PRESET_GROUPS.auto_manual
  return codes.map(code => ({ ...SWITCH_STATE_PRESETS[code] })).filter(Boolean)
}

const SWITCH_STATE_ALIASES = {
  auto: 'auto',
  automatic: 'auto',
  '\u81ea\u52a8': 'auto',
  manual: 'manual',
  man: 'manual',
  '\u624b\u52a8': 'manual',
  stop: 'stop',
  stopped: 'stop',
  '\u505c': 'stop',
  '\u505c\u6b62': 'stop',
  on: 'on',
  open: 'on',
  '\u5f00': 'on',
  off: 'off',
  close: 'off',
  closed: 'off',
  '\u5173': 'off'
}

function normalizeSwitchStateToken(token) {
  const text = String(token || '').trim().replace(/^[\s"'[\](){}\uFF08\uFF09]+|[\s"'[\](){}\uFF08\uFF09]+$/g, '')
  if (!text) {
    return ''
  }
  return SWITCH_STATE_ALIASES[text.toLowerCase()] || SWITCH_STATE_ALIASES[text] || ''
}

function buildSwitchStateAnchorsDraft(tokens) {
  const codes = []
  tokens.forEach(token => {
    const code = normalizeSwitchStateToken(token)
    if (code && !codes.includes(code)) {
      codes.push(code)
    }
  })
  if (codes.length === 1) {
    if (codes[0] === 'auto') {
      codes.push('manual')
    } else if (codes[0] === 'manual') {
      codes.push('auto')
    } else if (codes[0] === 'on') {
      codes.push('off')
    } else if (codes[0] === 'off') {
      codes.push('on')
    }
  }
  return codes.map(code => ({ ...SWITCH_STATE_PRESETS[code] })).filter(Boolean)
}

function parseSwitchStates(source) {
  if (Array.isArray(source)) {
    return source.map(item => ({ ...item }))
  }
  if (typeof source !== 'string' || !source.trim()) {
    return []
  }
  try {
    const parsed = JSON.parse(source)
    return Array.isArray(parsed) ? parsed.map(item => ({ ...item })) : []
  } catch {
    const normalizedSource = source.replace(/[/\uFF0F|]/g, ' ')
    const tokens = normalizedSource
      .split(/[\s,，、/;；|[\]()（）{}]+/u)
      .map(item => item.trim())
      .filter(Boolean)
    return buildSwitchStateAnchorsDraft(tokens)
  }
}

function buildRoiIssue(kind, roi, field, messageZh, messageEn) {
  const name = roi?.name || roi?.id || field
  return {
    kind,
    roi_id: roi?.id || '',
    roi_name: name,
    field,
    message_zh: messageZh,
    message_en: messageEn,
    message: messageZh
  }
}

function isNumeric(value) {
  return typeof value === 'number' && Number.isFinite(value)
}

function isNumericInput(value) {
  return value !== '' && value !== null && value !== undefined && isNumeric(Number(value))
}

function validateRoiDimensions(kind, roi, issues) {
  if (!isNumeric(Number(roi?.width)) || Number(roi?.width) <= 0 || !isNumeric(Number(roi?.height)) || Number(roi?.height) <= 0) {
    issues.push(buildRoiIssue(
      kind,
      roi,
      'width_height',
      `${roi?.name || roi?.id || kind} 的 ROI 宽高必须大于 0。`,
      `${roi?.name || roi?.id || kind} ROI width/height must be greater than 0.`
    ))
  }
}

function validateHsvArray(kind, roi, field, issues, { allowEmpty = false } = {}) {
  const value = roi?.[field]
  const name = roi?.name || roi?.id || kind
  if (allowEmpty && Array.isArray(value) && value.length === 0) {
    return
  }
  if (!Array.isArray(value) || value.length !== 3 || value.some(item => !isNumeric(Number(item)))) {
    issues.push(buildRoiIssue(
      kind,
      roi,
      field,
      `${name} 的 ${field} 必须是 3 个数字组成的 HSV 数组。`,
      `${name} ${field} must be an HSV array with exactly 3 numeric values.`
    ))
    return
  }
  const [h, s, v] = value.map(Number)
  if (h < 0 || h > 179) {
    issues.push(buildRoiIssue(
      kind,
      roi,
      `${field}.h`,
      `${name} 的 ${field} H 值必须在 0 到 179 之间。`,
      `${name} ${field} HSV H must be between 0 and 179.`
    ))
  }
  if (s < 0 || s > 255 || v < 0 || v > 255) {
    issues.push(buildRoiIssue(
      kind,
      roi,
      `${field}.sv`,
      `${name} 的 ${field} S/V 值必须在 0 到 255 之间。`,
      `${name} ${field} HSV S/V must be between 0 and 255.`
    ))
  }
}

function validateMeterHsvPair(roi, issues) {
  const lower = roi?.needle_hsv_lower
  const upper = roi?.needle_hsv_upper
  if (Array.isArray(lower) && lower.length === 0 && Array.isArray(upper) && upper.length === 0) {
    return
  }
  if ((Array.isArray(lower) && lower.length === 0) || (Array.isArray(upper) && upper.length === 0)) {
    const name = roi?.name || roi?.id || 'meter'
    issues.push(buildRoiIssue(
      'meter',
      roi,
      'needle_hsv_pair',
      `${name} 的指针 HSV 下限/上限必须同时为空或同时填写。`,
      `${name} needle HSV lower/upper must both be empty or both be filled.`
    ))
    return
  }
  validateHsvArray('meter', roi, 'needle_hsv_lower', issues)
  validateHsvArray('meter', roi, 'needle_hsv_upper', issues)
}

function validateMeterCenterPoint(roi, issues) {
  if (String(roi?.meter_type || 'analog') !== 'analog') {
    return
  }
  if (!isNumericInput(roi?.center_x) || !isNumericInput(roi?.center_y)) {
    return
  }
  const width = Number(roi?.width || 0)
  const height = Number(roi?.height || 0)
  const centerX = Number(roi.center_x)
  const centerY = Number(roi.center_y)
  if (centerX < 0 || centerY < 0 || centerX > width || centerY > height) {
    return
  }
  const edgeMarginX = Math.max(4, width * 0.08)
  const edgeMarginY = Math.max(4, height * 0.08)
  const name = roi?.name || roi?.id || 'meter'
  if (
    centerX <= edgeMarginX ||
    centerY <= edgeMarginY ||
    centerX >= width - edgeMarginX ||
    centerY >= height - edgeMarginY
  ) {
    issues.push(buildRoiIssue(
      'meter',
      roi,
      'center_point',
      `${name} 的中心点过于靠近 ROI 边缘，请优先填写表盘中心点，避免把整图坐标或左上角坐标直接填入 ROI。`,
      `${name} center point is too close to the ROI edge; use the dial center instead of global or top-left coordinates.`
    ))
  }
}

function validateDigitalMeterConstraints(roi, issues) {
  if (String(roi?.meter_type || 'analog') !== 'digital') {
    return
  }
  const name = roi?.name || roi?.id || 'meter'
  const minDigits = isNumericInput(roi?.digital_min_digits) ? Number(roi.digital_min_digits) : 0
  const maxDigits = isNumericInput(roi?.digital_max_digits) ? Number(roi.digital_max_digits) : 0
  if (minDigits > 0 && maxDigits > 0 && minDigits > maxDigits) {
    issues.push(buildRoiIssue(
      'meter',
      roi,
      'digital_digit_range',
      `${name} 的数字位数配置冲突：最小位数不能大于最大位数。`,
      `${name} digital digit constraints conflict: minimum digits cannot be greater than maximum digits.`
    ))
  }
  if (roi?.digital_require_decimal_point && roi?.digital_forbid_decimal_point) {
    issues.push(buildRoiIssue(
      'meter',
      roi,
      'digital_decimal_conflict',
      `${name} 的小数点规则冲突：不能同时要求和禁止小数点。`,
      `${name} decimal point constraints conflict: cannot both require and forbid a decimal point.`
    ))
  }
}

const ALARM_RULE_CONDITIONS = {
  indicator: new Set(['state_is', 'state_not', 'unavailable']),
  meter: new Set(['value_gt', 'value_lt', 'value_outside_range', 'unavailable']),
  switch: new Set(['state_is', 'state_not', 'unavailable'])
}

function validateAlarmRules(kind, roi, issues) {
  const rules = Array.isArray(roi?.alarm_rules) ? roi.alarm_rules : []
  const supported = ALARM_RULE_CONDITIONS[kind]
  if (!supported) {
    return
  }

  rules.forEach((rule, index) => {
    if (!rule || typeof rule !== 'object' || rule.enabled === false) {
      return
    }

    const condition = String(rule.condition || rule.type || '').trim()
    if (!supported.has(condition)) {
      issues.push(buildRoiIssue(
        kind,
        roi,
        `alarm_rules[${index}].condition`,
        `${roi?.name || roi?.id || kind} 的报警规则条件不支持。`,
        `${roi?.name || roi?.id || kind} alarm rule condition is unsupported.`
      ))
      return
    }

    if (['state_is', 'state_not'].includes(condition) && !String(rule.state || rule.expected_state || '').trim()) {
      issues.push(buildRoiIssue(
        kind,
        roi,
        `alarm_rules[${index}].state`,
        `${roi?.name || roi?.id || kind} 的报警规则状态不能为空。`,
        `${roi?.name || roi?.id || kind} alarm rule state is required.`
      ))
    }

    if (['value_gt', 'value_lt'].includes(condition) && !isNumericInput(rule.threshold)) {
      issues.push(buildRoiIssue(
        kind,
        roi,
        `alarm_rules[${index}].threshold`,
        `${roi?.name || roi?.id || kind} 的报警阈值必须是数字。`,
        `${roi?.name || roi?.id || kind} alarm rule threshold must be numeric.`
      ))
    }

    if (condition === 'value_outside_range') {
      const hasMin = isNumericInput(rule.min)
      const hasMax = isNumericInput(rule.max)
      if (!hasMin && !hasMax) {
        issues.push(buildRoiIssue(
          kind,
          roi,
          `alarm_rules[${index}].range`,
          `${roi?.name || roi?.id || kind} 的报警范围至少需要最小值或最大值。`,
          `${roi?.name || roi?.id || kind} alarm rule range must include min or max.`
        ))
      } else if (hasMin && hasMax && Number(rule.min) > Number(rule.max)) {
        issues.push(buildRoiIssue(
          kind,
          roi,
          `alarm_rules[${index}].range`,
          `${roi?.name || roi?.id || kind} 的报警范围最小值不能大于最大值。`,
          `${roi?.name || roi?.id || kind} alarm rule min cannot be greater than max.`
        ))
      }
    }
  })
}

function validateSwitchStates(roi, issues) {
  const states = Array.isArray(roi?.states) ? roi.states : []
  const name = roi?.name || roi?.id || 'switch'
  if (states.length < 2) {
    issues.push(buildRoiIssue(
      'switch',
      roi,
      'states',
      `${name} 至少需要 2 个档位。`,
      `${name} must define at least 2 states.`
    ))
    return
  }
  const seenCodes = new Set()
  states.forEach((state, index) => {
    const code = String(state?.code || '').trim()
    if (!code) {
      issues.push(buildRoiIssue(
        'switch',
        roi,
        `states[${index}].code`,
        `${name} 的每个档位都必须填写编码。`,
        `${name} every state must define code.`
      ))
    } else if (seenCodes.has(code)) {
      issues.push(buildRoiIssue(
        'switch',
        roi,
        `states[${index}].code`,
        `${name} 的档位编码不能重复：${code}。`,
        `${name} switch states code must be unique: ${code}.`
      ))
    }
    seenCodes.add(code)

    const angle = Number(state?.angle)
    if (!Number.isFinite(angle) || angle < -360 || angle > 360) {
      issues.push(buildRoiIssue(
        'switch',
        roi,
        `states[${index}].angle`,
        `${name} 的档位角度必须在 -360 到 360 之间。`,
        `${name} switch state angle must be between -360 and 360.`
      ))
    }
  })
}

function validateSwitchMinConfidence(roi, issues) {
  const rawValue = roi?.min_confidence
  if (rawValue === null || rawValue === undefined || rawValue === '') {
    return
  }
  const value = Number(rawValue)
  if (!Number.isFinite(value) || value < 0 || value > 1) {
    const name = roi?.name || roi?.id || 'switch'
    issues.push(buildRoiIssue(
      'switch',
      roi,
      'min_confidence',
      `${name} 的最小置信度必须在 0 到 1 之间。`,
      `${name} switch min_confidence must be between 0 and 1.`
    ))
  }
}

export function validateCameraDetailRoiPayloads({
  indicators = [],
  meters = [],
  switches = [],
  waterLeakRois = [],
  water_leak_rois = []
} = {}) {
  const issues = []
  indicators.forEach(roi => {
    validateRoiDimensions('indicator', roi, issues)
    validateHsvArray('indicator', roi, 'hsv_lower', issues)
    validateHsvArray('indicator', roi, 'hsv_upper', issues)
    validateAlarmRules('indicator', roi, issues)
  })
  meters.forEach(roi => {
    validateRoiDimensions('meter', roi, issues)
    validateMeterHsvPair(roi, issues)
    validateMeterCenterPoint(roi, issues)
    const fieldsIssue = digitalMeterFieldsIssue(roi)
    if (fieldsIssue) issues.push(buildRoiIssue('meter', roi, 'sub_displays', fieldsIssue, fieldsIssue))
    const perspectiveIssue = meterPerspectiveIssue(roi)
    if (perspectiveIssue) issues.push(buildRoiIssue('meter', roi, 'perspective_points', perspectiveIssue, perspectiveIssue))
    const policy = roi.angle_calibration_outside_policy || 'clamp'
    const origin = roi.angle_calibration_origin
    if (!['clamp', 'unavailable'].includes(policy) || (origin != null && (!Number.isFinite(Number(origin)) || Number(origin) < 0 || Number(origin) >= 360))) {
      issues.push(buildRoiIssue('meter', roi, 'angle_calibration', '角度标定原点或区间保护策略无效。', 'Invalid angle calibration origin or outside policy.'))
    }
    if (policy === 'unavailable' && (roi.meter_type === 'digital' || !Array.isArray(roi.angle_calibration_points) || roi.angle_calibration_points.length < 2)) {
      issues.push(buildRoiIssue('meter', roi, 'angle_calibration_points', '实测区间保护需要指针表及至少两个角度标定点。', 'Bounded calibration requires an analog meter and two points.'))
    }
    validateDigitalMeterConstraints(roi, issues)
    validateAlarmRules('meter', roi, issues)
  })
  switches.forEach(roi => {
    validateRoiDimensions('switch', roi, issues)
    validateSwitchStates(roi, issues)
    validateSwitchMinConfidence(roi, issues)
    validateAlarmRules('switch', roi, issues)
  })
  ;[...waterLeakRois, ...water_leak_rois].forEach(roi => {
    validateRoiDimensions('water_leak', roi, issues)
  })

  return {
    ok: issues.length === 0,
    issues,
    message: issues.map(issue => issue.message).join('\n')
  }
}

export function buildCameraDetailRoiPayload(items = [], kind = 'indicator') {
  return items.map((roi, index) => {
    const base = {
      id: roi.id || `${kind}-${index + 1}`,
      name: roi.name || `ROI ${index + 1}`,
      x: Math.round(Number(roi.x || 0)),
      y: Math.round(Number(roi.y || 0)),
      width: Math.round(Number(roi.width || 0)),
      height: Math.round(Number(roi.height || 0)),
      enabled: roi.enabled !== false
    }

    if (kind === 'meter') {
      return {
        ...base,
        meter_type: roi.meter_type || 'analog',
        ...preserveMeterAdvancedConfig(roi),
        scale_min: Number(roi.scale_min ?? 0),
        scale_max: Number(roi.scale_max ?? 100),
        threshold_min: roi.threshold_min ?? null,
        threshold_max: roi.threshold_max ?? null,
        unit: roi.unit || '',
        center_x: roi.center_x ?? null,
        center_y: roi.center_y ?? null,
        dial_radius: roi.dial_radius ?? null,
        angle_min: roi.angle_min ?? null,
        angle_max: roi.angle_max ?? null,
        normal_min: roi.normal_min ?? null,
        normal_max: roi.normal_max ?? null,
        warning_min: roi.warning_min ?? null,
        warning_max: roi.warning_max ?? null,
        needle_hsv_lower: Array.isArray(roi.needle_hsv_lower) ? [...roi.needle_hsv_lower] : [],
        needle_hsv_upper: Array.isArray(roi.needle_hsv_upper) ? [...roi.needle_hsv_upper] : [],
        pointer_backend: roi.pointer_backend || 'legacy_farthest_point',
        pointer_min_confidence: roi.pointer_min_confidence ?? null,
        panel_detection_profile: roi.panel_detection_profile || '',
        scale_calibration_enabled: Boolean(roi.scale_calibration_enabled),
        scale_calibration_mode: roi.scale_calibration_mode || 'major',
        scale_major_divisions: Number(roi.scale_major_divisions ?? 0),
        scale_minor_per_major: Number(roi.scale_minor_per_major ?? 0),
        scale_value_per_major: Number(roi.scale_value_per_major ?? 0),
        angle_calibration_points: Array.isArray(roi.angle_calibration_points)
          ? roi.angle_calibration_points.map(point => ({ ...point }))
          : [],
        angle_calibration_origin: roi.angle_calibration_origin ?? null,
        angle_calibration_outside_policy: roi.angle_calibration_outside_policy || 'clamp',
        display_precision: Number(roi.display_precision ?? 0),
        digital_decimal_places: Number(roi.digital_decimal_places ?? 0),
        digital_scale: Number(roi.digital_scale ?? 1),
        digital_offset: Number(roi.digital_offset ?? 0),
        digital_polarity: roi.digital_polarity || 'auto',
        digital_min_digits: Number(roi.digital_min_digits ?? 0),
        digital_max_digits: Number(roi.digital_max_digits ?? 0),
        digital_value_min: roi.digital_value_min ?? null,
        digital_value_max: roi.digital_value_max ?? null,
        digital_require_decimal_point: Boolean(roi.digital_require_decimal_point),
        digital_forbid_decimal_point: Boolean(roi.digital_forbid_decimal_point),
        digital_forbidden_patterns: Array.isArray(roi.digital_forbidden_patterns)
          ? [...roi.digital_forbidden_patterns]
          : [],
        digital_display_crop_required: roi.digital_display_crop_required !== false,
        digital_display_crop_x: Number(roi.digital_display_crop_x ?? 0),
        digital_display_crop_y: Number(roi.digital_display_crop_y ?? 0),
        digital_display_crop_width: Number(roi.digital_display_crop_width ?? 1),
        digital_display_crop_height: Number(roi.digital_display_crop_height ?? 1),
        meter_max_delta: roi.meter_max_delta ?? null,
        meter_max_change_ratio: roi.meter_max_change_ratio ?? null,
        meter_mad_multiplier: roi.meter_mad_multiplier ?? null,
        meter_mad_min_delta: roi.meter_mad_min_delta ?? null,
        meter_stability_window: Number(roi.meter_stability_window ?? 5),
        meter_hold_last_good_frames: Number(roi.meter_hold_last_good_frames ?? 3),
        perspective_points: Array.isArray(roi.perspective_points)
          ? roi.perspective_points.map(point => ({ ...point }))
          : [],
        min_roi_width_px: Number(roi.min_roi_width_px ?? 0),
        min_roi_height_px: Number(roi.min_roi_height_px ?? 0),
        closeup_required: Boolean(roi.closeup_required),
        dedicated_closeup_camera_id: roi.dedicated_closeup_camera_id || '',
        ocr_enabled: Boolean(roi.ocr_enabled),
        ocr_backend: roi.ocr_backend || 'opencv_digit',
        ocr_min_confidence: Number(roi.ocr_min_confidence ?? 0.75),
        ocr_digits_only: roi.ocr_digits_only !== false,
        ocr_command: roi.ocr_command || '',
        ocr_timeout_seconds: Number(roi.ocr_timeout_seconds ?? 8),
        alarm_rules: normalizeAlarmRules(roi.alarm_rules, kind)
      }
    }

    if (kind === 'switch') {
      return {
        ...base,
        switch_type: roi.switch_type || 'selector',
        detect_mode: roi.detect_mode || 'angle',
        center_x: roi.center_x ?? null,
        center_y: roi.center_y ?? null,
        angle_min: roi.angle_min ?? null,
        angle_max: roi.angle_max ?? null,
        states: parseSwitchStates(Array.isArray(roi.states) && roi.states.length > 0 ? roi.states : roi.states_text),
        normal_state: roi.normal_state || '',
        min_confidence: roi.min_confidence ?? null,
        min_confidence_margin: roi.min_confidence_margin ?? null,
        state_hold_seconds: Number(roi.state_hold_seconds ?? 0),
        state_confirmation_window: Number(roi.state_confirmation_window ?? 5),
        state_confirmation_required: Number(roi.state_confirmation_required ?? 3),
        electrical_sensor_id: roi.electrical_sensor_id || '',
        electrical_state_map: { ...(roi.electrical_state_map || {}) },
        electrical_preferred: roi.electrical_preferred !== false,
        motion_suppression_threshold: roi.motion_suppression_threshold ?? null,
        occlusion_edge_density_threshold: roi.occlusion_edge_density_threshold ?? null,
        alarm_severity: roi.alarm_severity || 'warning',
        label_hint: roi.label_hint || '',
        alarm_rules: normalizeAlarmRules(roi.alarm_rules, kind)
      }
    }

    if (kind === 'water_leak') {
      return {
        ...base,
        diff_threshold: Number(roi.diff_threshold ?? DEFAULT_WATER_LEAK_DIFF_THRESHOLD),
        change_ratio_threshold: Number(roi.change_ratio_threshold ?? DEFAULT_WATER_LEAK_CHANGE_RATIO_THRESHOLD),
        alarm_severity: roi.alarm_severity || 'warning',
        baseline_image_path: roi.baseline_image_path || '',
        baseline_captured_at: roi.baseline_captured_at || ''
      }
    }

    return {
      ...base,
      hsv_lower: Array.isArray(roi.hsv_lower) ? [...roi.hsv_lower] : [0, 0, 0],
      hsv_upper: Array.isArray(roi.hsv_upper) ? [...roi.hsv_upper] : [179, 255, 255],
      brightness_min: Number(roi.brightness_min ?? 0),
      brightness_on_threshold: roi.brightness_on_threshold ?? null,
      brightness_off_threshold: roi.brightness_off_threshold ?? null,
      hsv_calibrated: Boolean(roi.hsv_calibrated),
      calibration_version: roi.calibration_version || '',
      calibrated_at: roi.calibrated_at || '',
      calibrated_by: roi.calibrated_by || '',
      calibration_proposal_id: roi.calibration_proposal_id || '',
      calibration_replay_report_path: roi.calibration_replay_report_path || '',
      active_region_shape: roi.active_region_shape || 'ellipse',
      active_region_ratio: Number(roi.active_region_ratio ?? 0.8),
      blink_window_frames: Number(roi.blink_window_frames ?? 15),
      abnormal_confirmation_frames: Number(roi.abnormal_confirmation_frames ?? 3),
      quality_min_brightness: Number(roi.quality_min_brightness ?? 10),
      quality_max_bright_ratio: Number(roi.quality_max_bright_ratio ?? 0.6),
      quality_blur_threshold: Number(roi.quality_blur_threshold ?? 20),
      motion_suppression_threshold: roi.motion_suppression_threshold ?? null,
      occlusion_edge_density_threshold: roi.occlusion_edge_density_threshold ?? null,
      blink_enabled: Boolean(roi.blink_enabled),
      blink_min_hz: Number(roi.blink_min_hz ?? 0),
      blink_max_hz: Number(roi.blink_max_hz ?? 0),
      threshold_min: roi.threshold_min ?? null,
      threshold_max: roi.threshold_max ?? null,
      on_meaning: roi.on_meaning || '',
      off_meaning: roi.off_meaning || '',
      blink_meaning: roi.blink_meaning || '',
      normal_state: roi.normal_state || '',
      alarm_severity: roi.alarm_severity || 'warning',
      min_roi_width_px: Number(roi.min_roi_width_px ?? 0),
      min_roi_height_px: Number(roi.min_roi_height_px ?? 0),
      closeup_required: Boolean(roi.closeup_required),
      dedicated_closeup_camera_id: roi.dedicated_closeup_camera_id || '',
      alarm_rules: normalizeAlarmRules(roi.alarm_rules, kind)
    }
  })
}
