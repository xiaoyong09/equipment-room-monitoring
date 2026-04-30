const WATER_LEAK_STATUS_TEXT = {
  captured: 'Captured',
  missing: 'Baseline Missing',
  file_missing: 'Missing Baseline File',
  disabled: 'Disabled',
  no_roi: 'No Water ROI',
}

const CSV_HEADERS = [
  'camera_name',
  'room',
  'location',
  'roi_id',
  'roi_name',
  'enabled',
  'baseline_status',
  'baseline_status_text',
  'baseline_captured_at',
  'diff_threshold',
  'change_ratio_threshold',
  'alarm_severity',
  'last_audit_action',
  'last_audit_operator',
  'last_audit_at',
]

export function getWaterLeakCommissioningStatusText(status) {
  const normalized = String(status || '').trim()
  return WATER_LEAK_STATUS_TEXT[normalized] || normalized
}

export function buildWaterLeakCommissioningRows(summary) {
  const rows = []
  for (const item of summary?.items || []) {
    const baseRow = {
      camera_id: item.camera_id || '',
      camera_name: item.camera_name || '',
      room: item.room || '',
      location: item.location || '',
    }

    const rois = Array.isArray(item.rois) ? item.rois : []
    if (rois.length === 0) {
      rows.push({
        ...baseRow,
        roi_id: '',
        roi_name: '',
        enabled: false,
        baseline_status: 'no_roi',
        baseline_status_text: getWaterLeakCommissioningStatusText('no_roi'),
        baseline_captured_at: '',
        diff_threshold: '',
        change_ratio_threshold: '',
        alarm_severity: '',
        last_audit_action: '',
        last_audit_operator: '',
        last_audit_at: '',
      })
      continue
    }

    for (const roi of rois) {
      rows.push({
        ...baseRow,
        roi_id: roi.roi_id || '',
        roi_name: roi.roi_name || '',
        enabled: Boolean(roi.enabled),
        baseline_status: roi.baseline_status || '',
        baseline_status_text: getWaterLeakCommissioningStatusText(roi.baseline_status),
        baseline_captured_at: roi.baseline_captured_at || '',
        diff_threshold: roi.diff_threshold ?? '',
        change_ratio_threshold: roi.change_ratio_threshold ?? '',
        alarm_severity: roi.alarm_severity || '',
        last_audit_action: roi.last_audit?.action || '',
        last_audit_operator: roi.last_audit?.operator || '',
        last_audit_at: roi.last_audit?.at || '',
      })
    }
  }
  return rows
}

function escapeCsvCell(value) {
  const normalized = value == null ? '' : String(value)
  if (/[",\n]/.test(normalized)) {
    return `"${normalized.replace(/"/g, '""')}"`
  }
  return normalized
}

export function buildWaterLeakCommissioningCsv(summary) {
  const rows = buildWaterLeakCommissioningRows(summary)
  const dataLines = rows.map(row =>
    CSV_HEADERS.map(key => escapeCsvCell(row[key])).join(',')
  )
  return [CSV_HEADERS.join(','), ...dataLines].join('\n')
}
