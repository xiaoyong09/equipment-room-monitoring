import {
  buildWaterLeakCommissioningRows,
  getWaterLeakCommissioningStatusText,
} from './waterLeakCommissioning.js'

const DEFAULT_CHECKLIST_ITEMS = [
  { id: 'dry_baseline', label: 'Dry baseline captured', status: 'pending' },
  { id: 'wet_alarm', label: 'Wet sample alarm verified', status: 'pending' },
  { id: 'dry_recovery', label: 'Dry recovery verified', status: 'pending' },
  { id: 'baseline_warning', label: 'Baseline warnings cleared', status: 'pending' },
]

export function createDefaultWaterLeakAcceptanceChecklist() {
  return DEFAULT_CHECKLIST_ITEMS.map(item => ({ ...item }))
}

function normalizeChecklist(items) {
  return (items || []).map(item => ({
    id: item.id || '',
    label: item.label || item.id || '',
    status: item.status || 'pending',
    note: item.note || '',
  }))
}

function normalizeMetadata(metadata = {}) {
  return {
    report_name: metadata.report_name || 'Water Leak Acceptance Report',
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
    '# Water Leak Acceptance Report',
    '',
    `- Report Name: \`${report.metadata?.report_name || ''}\``,
    `- Room Name: \`${report.metadata?.room_name || ''}\``,
    `- Operator: \`${report.metadata?.operator || ''}\``,
    `- Reviewer: \`${report.metadata?.reviewer || ''}\``,
    `- Checked At: \`${report.checked_at || ''}\``,
    `- Overall Status: \`${report.overall_status || ''}\``,
    '',
    '## Summary',
    '',
    `- selected_camera_count: \`${report.summary?.selected_camera_count ?? 0}\``,
    `- total_roi_count: \`${report.summary?.total_roi_count ?? 0}\``,
    `- captured_roi_count: \`${report.summary?.captured_roi_count ?? 0}\``,
    `- pending_roi_count: \`${report.summary?.pending_roi_count ?? 0}\``,
    `- file_missing_count: \`${report.summary?.file_missing_count ?? 0}\``,
    `- disabled_roi_count: \`${report.summary?.disabled_roi_count ?? 0}\``,
    `- no_roi_camera_count: \`${report.summary?.no_roi_camera_count ?? 0}\``,
    '',
    '## Checklist',
    '',
  ]

  for (const item of report.checklist || []) {
    lines.push(`- \`${item.id}\` [${item.status}] ${item.label}`)
    if (item.note) {
      lines.push(`  note: ${item.note}`)
    }
  }

  lines.push('', '## ROI Summary', '')
  for (const row of report.rows || []) {
    lines.push(
      `- ${row.camera_name || row.camera_id} / ${row.roi_name || '-'} / ${getWaterLeakCommissioningStatusText(row.baseline_status)}`
    )
    lines.push(`  room: ${row.room || '-'} | location: ${row.location || '-'} | captured_at: ${row.baseline_captured_at || '-'}`)
  }

  if (report.metadata?.notes) {
    lines.push('', '## Notes', '', report.metadata.notes)
  }

  return `${lines.join('\n')}\n`
}
