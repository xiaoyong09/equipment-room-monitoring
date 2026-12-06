const STAGE_TEXT = {
  pilot: '试点模型',
  production: '正式模型'
}

const REGISTRATION_GATE_STATUS_TEXT = {
  ready: '门槛达标',
  incomplete: '待补齐证据',
  blocked: '门槛未达标',
  unknown: '门槛未知'
}

const METRIC_DISPLAY_ORDER = ['mAP50', 'precision', 'recall', 'accuracy', 'f1', 'total']
const FIRE_SMOKE_LABELS = new Set(['fire', 'smoke'])
const VISUAL_LABEL_ALIASES = {
  fire: 'fire',
  smoke: 'smoke',
  water: 'water_leak',
  water_leak: 'water_leak',
  person: 'intrusion',
  intrusion: 'intrusion'
}

export function getVisualModelStageText(stage) {
  return STAGE_TEXT[String(stage || '').toLowerCase()] || '未分级'
}

function formatMetricValue(key, value) {
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    return String(value)
  }
  if (['total', 'sample_count', 'count'].includes(key) || Number.isInteger(value) && value > 1) {
    return String(value)
  }
  return value.toFixed(2)
}

export function formatModelMetricSummary(metrics = {}) {
  const keys = METRIC_DISPLAY_ORDER
    .filter((key) => Object.prototype.hasOwnProperty.call(metrics, key))
    .concat(
      Object.keys(metrics)
        .filter((key) => !METRIC_DISPLAY_ORDER.includes(key))
        .filter((key) => ['number', 'string'].includes(typeof metrics[key]))
    )
    .slice(0, 4)
  if (keys.length === 0) {
    return '暂无评估指标'
  }
  return keys.map((key) => `${key} ${formatMetricValue(key, metrics[key])}`).join(' / ')
}

export function hasRollbackCandidate(registry = {}) {
  return (registry.activation_history || []).some((item) => item?.model_name)
}

export function getVisualModelRegistrationGateStatusText(gate = {}) {
  return REGISTRATION_GATE_STATUS_TEXT[String(gate?.status || '').toLowerCase()] || '门槛未知'
}

export function getVisualModelRegistrationGateTagType(gate = {}) {
  const status = String(gate?.status || '').toLowerCase()
  if (gate?.ready || status === 'ready') {
    return 'success'
  }
  if (status === 'blocked') {
    return 'danger'
  }
  if (status === 'incomplete') {
    return 'warning'
  }
  return 'info'
}

function formatRegistrationGateRate(value) {
  const numeric = Number(value)
  if (!Number.isFinite(numeric)) {
    return '-'
  }
  return numeric.toFixed(2)
}

export function formatVisualModelRegistrationGateSummary(gate = {}) {
  if (!gate || typeof gate !== 'object' || !Array.isArray(gate.checks)) {
    return '门槛信息未生成'
  }
  const summary = gate.summary || {}
  const parts = []
  if (summary.evaluation_sample_count !== undefined) {
    parts.push(`评测样本 ${summary.evaluation_sample_count || 0}`)
  }
  if (Array.isArray(summary.missing_labels)) {
    parts.push(summary.missing_labels.length ? `缺标签 ${summary.missing_labels.join(', ')}` : '标签覆盖完整')
  }
  if (summary.field_replay_pass_rate !== undefined && summary.field_replay_pass_rate !== null) {
    parts.push(`现场回放 ${formatRegistrationGateRate(summary.field_replay_pass_rate)}`)
  }
  if (summary.field_coverage_total_samples !== undefined) {
    parts.push(`现场样本 ${summary.field_coverage_total_samples || 0}`)
  }
  if (summary.field_coverage_gap_count !== undefined || summary.field_sample_pool_issue_count !== undefined) {
    parts.push(`缺口 ${summary.field_coverage_gap_count || 0} / 问题 ${summary.field_sample_pool_issue_count || 0}`)
  }
  return `${getVisualModelRegistrationGateStatusText(gate)}：${parts.join(' / ') || '暂无证据'}`
}

export function formatVisualModelRegistrationGateBlockText(gate = {}) {
  if (!gate || typeof gate !== 'object') {
    return '正式激活受限：门槛证据不可用'
  }
  if (gate.ready === true || String(gate.status || '').toLowerCase() === 'ready') {
    return ''
  }
  const blocked = Array.isArray(gate.checks)
    ? gate.checks
      .filter((check) => String(check?.status || 'unknown').toLowerCase() !== 'pass')
      .map((check) => check?.key || 'unknown')
    : []
  const summary = gate.summary_text || getVisualModelRegistrationGateStatusText(gate)
  return `正式激活受限：${summary}${blocked.length ? `；未通过 ${blocked.join(', ')}` : ''}`
}

export function formatVisualModelRegistryEntries(registry = {}) {
  const activeModel = registry.active_model || ''
  const models = Object.values(registry.models || {})
    .map((item) => {
      const registrationGate = item.registration_gate && typeof item.registration_gate === 'object'
        ? { ...item.registration_gate }
        : null
      const registrationGateReady = registrationGate?.ready === true
      return {
        modelName: item.model_name || '',
        modelPath: item.model_path || '',
        stage: item.stage || '',
        stageText: getVisualModelStageText(item.stage),
        labels: [...(item.labels || [])],
        labelsPath: item.labels_path || '',
        metricsPath: item.metrics_path || '',
        metrics: { ...(item.metrics || {}) },
        metricSummary: formatModelMetricSummary(item.metrics || {}),
        evaluationReportPath: item.evaluation_report_path || item.metrics_path || '',
        trainingOutputDir: item.training_output_dir || '',
        sourceDatasetPath: item.source_dataset_path || '',
        fieldReplayReportPath: item.field_replay_report_path || registrationGate?.evidence?.field_replay_report_path || '',
        fieldCoverageReportPath: item.field_coverage_report_path || registrationGate?.evidence?.field_coverage_report_path || '',
        registrationGate,
        registrationGateReady,
        canActivateProduction: registrationGateReady,
        registrationGateStatusText: getVisualModelRegistrationGateStatusText(registrationGate),
        registrationGateTagType: getVisualModelRegistrationGateTagType(registrationGate),
        registrationGateSummary: formatVisualModelRegistrationGateSummary(registrationGate),
        registrationGateBlockText: formatVisualModelRegistrationGateBlockText(registrationGate),
        isActive: (item.model_name || '') === activeModel
      }
    })
    .sort((left, right) => {
      const activeDelta = Number(right.isActive) - Number(left.isActive)
      if (activeDelta !== 0) {
        return activeDelta
      }
      return String(left.modelName).localeCompare(String(right.modelName))
    })

  return models
}

function normalizeVisualModelLabels(labels = []) {
  const normalized = []
  for (const value of labels || []) {
    const canonical = VISUAL_LABEL_ALIASES[String(value || '').trim().toLowerCase()]
    if (canonical && !normalized.includes(canonical)) {
      normalized.push(canonical)
    }
  }
  return normalized
}

function visualModelSupportsFireSmoke(labels = []) {
  return normalizeVisualModelLabels(labels).some((label) => FIRE_SMOKE_LABELS.has(label))
}

export function buildVisualModelActivationConfigPatch(entry = {}, currentConfig = {}) {
  const labels = [...(entry.labels || [])]
  const modelPath = entry.modelPath || ''
  const fireSmokeModelPath = visualModelSupportsFireSmoke(labels)
    ? modelPath
    : currentConfig.fire_smoke_model_path || ''

  return {
    ...currentConfig,
    visual_model_name: entry.modelName || '',
    visual_model_path: modelPath,
    visual_model_stage: entry.stage || '',
    visual_model_labels: labels,
    visual_model_metrics_path: entry.metricsPath || '',
    model_path: modelPath || currentConfig.model_path || '',
    fire_smoke_model_path: fireSmokeModelPath
  }
}

export function buildDatasetExportRequest(projectId) {
  const value = String(projectId || '').trim()
  if (!value) {
    throw new Error('project id is required for dataset export')
  }
  return { project_id: value }
}
