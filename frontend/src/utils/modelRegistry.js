export function formatVisualModelRegistryEntries(registry = {}) {
  const activeModel = registry.active_model || ''
  const models = Object.values(registry.models || {})
    .map((item) => ({
      modelName: item.model_name || '',
      modelPath: item.model_path || '',
      labels: [...(item.labels || [])],
      metricsPath: item.metrics_path || '',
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
