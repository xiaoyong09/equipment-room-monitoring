import {
  buildWaterLeakCommissioningRows,
  getWaterLeakCommissioningStatusText,
} from './waterLeakCommissioning.js'

const DEFAULT_CHECKLIST_LABELS = {
  dry_baseline: '干态基线已采集',
  wet_alarm: '湿态样本报警已核验',
  dry_recovery: '干态恢复已核验',
  baseline_warning: '基线告警已清除',
}

const DEFAULT_CHECKLIST_ITEMS = [
  { id: 'dry_baseline', label: DEFAULT_CHECKLIST_LABELS.dry_baseline, status: 'pending' },
  { id: 'wet_alarm', label: DEFAULT_CHECKLIST_LABELS.wet_alarm, status: 'pending' },
  { id: 'dry_recovery', label: DEFAULT_CHECKLIST_LABELS.dry_recovery, status: 'pending' },
  { id: 'baseline_warning', label: DEFAULT_CHECKLIST_LABELS.baseline_warning, status: 'pending' },
]

const WATER_ACCEPTANCE_STATUS_TEXT = {
  pass: '通过',
  fail: '不通过',
  manual_pending: '待人工确认',
  report_missing: '缺少报告',
  baseline_pending: '待采基线',
}

const CHECKLIST_STATUS_TEXT = {
  pass: '通过',
  fail: '不通过',
  pending: '待确认',
}

const SUMMARY_LABELS = [
  ['selected_camera_count', '已选摄像头数'],
  ['total_roi_count', 'ROI 总数'],
  ['captured_roi_count', '已采集 ROI 数'],
  ['pending_roi_count', '待处理 ROI 数'],
  ['file_missing_count', '基线文件缺失数'],
  ['disabled_roi_count', '已停用 ROI 数'],
  ['no_roi_camera_count', '未配置 ROI 的摄像头数'],
]

export function createDefaultWaterLeakAcceptanceChecklist() {
  return DEFAULT_CHECKLIST_ITEMS.map(item => ({ ...item }))
}

function getDefaultChecklistLabel(id) {
  return DEFAULT_CHECKLIST_LABELS[id] || ''
}

function getWaterAcceptanceStatusText(status) {
  const normalized = String(status || '').trim()
  return WATER_ACCEPTANCE_STATUS_TEXT[normalized] || normalized
}

function getChecklistStatusText(status) {
  const normalized = String(status || '').trim()
  return CHECKLIST_STATUS_TEXT[normalized] || normalized
}

function normalizeChecklist(items) {
  return (items || []).map(item => ({
    id: item.id || '',
    label: getDefaultChecklistLabel(item.id) || item.label || item.id || '',
    status: item.status || 'pending',
    note: item.note || '',
  }))
}

function normalizeMetadata(metadata = {}) {
  return {
    report_name: metadata.report_name || '积水验收报告',
    room_name: metadata.room_name || '',
    operator: metadata.operator || '',
    reviewer: metadata.reviewer || '',
    notes: metadata.notes || '',
  }
}

function summarizeWaterLeakRows(rows) {
  const summary = {
    selected_camera_count: 0,
    total_roi_count: 0,
    captured_roi_count: 0,
    pending_roi_count: 0,
    file_missing_count: 0,
    disabled_roi_count: 0,
    no_roi_camera_count: 0,
  }

  const cameraIds = new Set()
  for (const row of rows) {
    if (row.camera_id) {
      cameraIds.add(row.camera_id)
    }
    if (row.baseline_status === 'no_roi') {
      summary.no_roi_camera_count += 1
      continue
    }

    summary.total_roi_count += 1
    if (row.baseline_status === 'captured') {
      summary.captured_roi_count += 1
    } else if (row.baseline_status === 'file_missing') {
      summary.file_missing_count += 1
      summary.pending_roi_count += 1
    } else if (row.baseline_status === 'disabled') {
      summary.disabled_roi_count += 1
    } else {
      summary.pending_roi_count += 1
    }
  }

  summary.selected_camera_count = cameraIds.size
  return summary
}

function resolveOverallStatus(rows, checklist) {
  if (rows.some(row => row.baseline_status === 'missing' || row.baseline_status === 'file_missing')) {
    return 'fail'
  }
  if (checklist.some(item => item.status === 'fail')) {
    return 'fail'
  }
  if (checklist.some(item => item.status !== 'pass')) {
    return 'manual_pending'
  }
  return 'pass'
}

export function buildWaterLeakAcceptanceReport({
  metadata = {},
  commissioningSummary = {},
  checklist = [],
} = {}) {
  const rows = buildWaterLeakCommissioningRows(commissioningSummary)
  const normalizedChecklist = normalizeChecklist(checklist)
  const summary = summarizeWaterLeakRows(rows)

  return {
    report_type: 'water_leak_acceptance',
    checked_at: metadata.checked_at || new Date().toISOString(),
    overall_status: resolveOverallStatus(rows, normalizedChecklist),
    metadata: normalizeMetadata(metadata),
    summary,
    commissioning_summary: commissioningSummary,
    checklist: normalizedChecklist,
    rows,
  }
}

export function restoreWaterLeakAcceptanceDraft(saved = {}) {
  const report = saved.report || saved
  return {
    reportId: saved.record?.report_id || saved.report_id || '',
    checkedAt: report.checked_at || '',
    metadata: normalizeMetadata(report.metadata || {}),
    checklist: normalizeChecklist(report.checklist || createDefaultWaterLeakAcceptanceChecklist()),
    commissioningSummary: report.commissioning_summary || {
      requested: 0,
      processed: 0,
      failed: 0,
      items: [],
    },
  }
}

export function buildWaterLeakAcceptanceRefreshDraft({
  saved = {},
  commissioningSummary = {},
  checkedAt = '',
} = {}) {
  const restored = restoreWaterLeakAcceptanceDraft(saved)
  return {
    reportId: '',
    sourceReportId: restored.reportId || '',
    checkedAt: checkedAt || new Date().toISOString(),
    metadata: normalizeMetadata(restored.metadata || {}),
    checklist: normalizeChecklist(restored.checklist || createDefaultWaterLeakAcceptanceChecklist()),
    commissioningSummary: commissioningSummary || {
      requested: 0,
      processed: 0,
      failed: 0,
      items: [],
    },
  }
}

export function renderWaterLeakAcceptanceReportMarkdown(report) {
  const lines = [
    '# 积水验收报告',
    '',
    `- 报告名称：\`${report.metadata?.report_name || ''}\``,
    `- 机房名称：\`${report.metadata?.room_name || ''}\``,
    `- 操作人：\`${report.metadata?.operator || ''}\``,
    `- 复核人：\`${report.metadata?.reviewer || ''}\``,
    `- 检查时间：\`${report.checked_at || ''}\``,
    `- 总体状态：\`${getWaterAcceptanceStatusText(report.overall_status)}\``,
    '',
    '## 汇总',
    '',
    ...SUMMARY_LABELS.map(([key, label]) => `- ${label}：\`${report.summary?.[key] ?? 0}\``),
    '',
    '## 核查清单',
    '',
  ]

  for (const item of report.checklist || []) {
    lines.push(`- ${item.label} [${getChecklistStatusText(item.status)}]`)
    if (item.note) {
      lines.push(`  备注：${item.note}`)
    }
  }

  lines.push('', '## ROI 汇总', '')
  for (const row of report.rows || []) {
    lines.push(
      `- ${row.camera_name || row.camera_id} / ${row.roi_name || '-'} / ${getWaterLeakCommissioningStatusText(row.baseline_status)}`
    )
    lines.push(`  机房：${row.room || '-'} | 位置：${row.location || '-'} | 基线时间：${row.baseline_captured_at || '-'}`)
  }

  if (report.metadata?.notes) {
    lines.push('', '## 备注', '', report.metadata.notes)
  }

  return `${lines.join('\n')}\n`
}
