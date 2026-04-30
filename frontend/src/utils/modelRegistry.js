const STAGE_TEXT = {
  pilot: '试点模型',
  production: '正式模型'
}

const METRIC_DISPLAY_ORDER = ['mAP50', 'precision', 'recall', 'accuracy', 'f1', 'total']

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

export function formatVisualModelRegistryEntries(registry = {}) {
  const activeModel = registry.active_model || ''
  const models = Object.values(registry.models || {})
    .map((item) => ({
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
      isActive: (item.model_name || '') === activeModel
    }))
    .sort((left, right) => {
      const activeDelta = Number(right.isActive) - Number(left.isActive)
      if (activeDelta !== 0) {
        return activeDelta
      }
      return String(left.modelName).localeCompare(String(right.modelName))
    })

  return models
}

export function buildVisualModelActivationConfigPatch(entry = {}, currentConfig = {}) {
  return {
    ...currentConfig,
    visual_model_name: entry.modelName || '',
    visual_model_path: entry.modelPath || '',
    visual_model_stage: entry.stage || '',
    visual_model_labels: [...(entry.labels || [])],
    visual_model_metrics_path: entry.metricsPath || '',
    model_path: entry.modelPath || currentConfig.model_path || ''
  }
}

export function buildDatasetExportRequest(projectId) {
  const value = String(projectId || '').trim()
  if (!value) {
    throw new Error('project id is required for dataset export')
  }
  return { project_id: value }
}
