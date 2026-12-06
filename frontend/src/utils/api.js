import axios from 'axios'

export const AUTH_EXPIRED_EVENT = 'monitor-auth-expired'

export function isAuthenticationExpiredError(error) {
  return error?.response?.status === 401
}

function createAuthExpiredEvent(detail) {
  if (typeof CustomEvent !== 'undefined') {
    return new CustomEvent(AUTH_EXPIRED_EVENT, { detail })
  }
  return { type: AUTH_EXPIRED_EVENT, detail }
}

export function emitAuthExpired(error, target = typeof window !== 'undefined' ? window : null) {
  if (!target || typeof target.dispatchEvent !== 'function') {
    return null
  }

  const event = createAuthExpiredEvent({
    status: error?.response?.status ?? null,
    url: error?.config?.url || ''
  })
  target.dispatchEvent(event)
  return event
}

export function buildRoiAlarmRuleCopyPayload(targetIds, options = {}) {
  return {
    target_ids: targetIds,
    replace_existing: Boolean(options.replaceExisting),
    roi_mappings: options.roiMappings || {}
  }
}

const api = axios.create({
  baseURL: '/api',
  timeout: 30000,
  withCredentials: true,
  headers: {
    'Content-Type': 'application/json'
  }
})

api.interceptors.response.use(
  response => response.data,
  error => {
    const message = error.response?.data?.detail || error.message || '请求失败'
    if (isAuthenticationExpiredError(error)) {
      emitAuthExpired(error)
    }
    if (!error.config?.skipErrorLog) {
      console.error('API Error:', message)
    }
    return Promise.reject(error)
  }
)

export const cameraApi = {
  getAll: (room) => api.get('/cameras', { params: { room } }),
  get: (id) => api.get(`/cameras/${id}`),
  create: (data) => api.post('/cameras', data),
  bulkUpsert: (items) => api.post('/cameras/bulk/upsert', { items }),
  update: (id, data) => api.put(`/cameras/${id}`, data),
  delete: (id) => api.delete(`/cameras/${id}`),
  bulkStartAnalysis: (cameraIds) => api.post('/cameras/bulk/start', { camera_ids: cameraIds }),
  bulkStopAnalysis: (cameraIds) => api.post('/cameras/bulk/stop', { camera_ids: cameraIds }),
  startAnalysis: (id) => api.post(`/cameras/${id}/start`),
  stopAnalysis: (id) => api.post(`/cameras/${id}/stop`),
  getStats: (id, options = {}) => api.get(`/cameras/${id}/stats`, options),
  getRoiResults: (id, options = {}) => api.get(`/cameras/${id}/roi-results`, options),
  getPointVerification: (id, kind, roiId) => api.get(`/cameras/${encodeURIComponent(id)}/point-verification/${kind}/${encodeURIComponent(roiId)}`, { skipErrorLog: true }),
  getPointVerificationSummary: (id) => api.get(`/cameras/${encodeURIComponent(id)}/point-verification-summary`),
  getPointVerificationReport: (id) => api.get(`/cameras/${encodeURIComponent(id)}/point-verification-report`, { responseType: 'blob' }),
  capturePointVerification: (id, kind, roiId, data) => api.post(`/cameras/${encodeURIComponent(id)}/point-verification/${kind}/${encodeURIComponent(roiId)}/capture`, data),
  createPointCalibrationDraft: (id, kind, roiId) => api.post(`/cameras/${encodeURIComponent(id)}/point-verification/${kind}/${encodeURIComponent(roiId)}/calibration-draft`, {}),
  reviewPointVerification: (id, kind, roiId, observationId, data) => api.post(`/cameras/${encodeURIComponent(id)}/point-verification/${kind}/${encodeURIComponent(roiId)}/review/${observationId}`, data),
  getPointVerificationEvidence: (id, kind, roiId, observationId) => api.get(`/cameras/${encodeURIComponent(id)}/point-verification/${kind}/${encodeURIComponent(roiId)}/evidence/${observationId}`),
  previewExternalRoiRecognition: (id, payload) => api.post(`/cameras/${id}/roi-recognition-service/preview`, payload),
  previewExternalRoiRecognitionBatch: (id, payload) => api.post(`/cameras/${id}/roi-recognition-service/preview-batch`, payload),
  getRoiPreview: (id, options = {}) => api.get(`/cameras/${id}/roi-preview`, options),
  startRoiPreview: (id, payload) => api.post(`/cameras/${id}/roi-preview`, payload),
  clearRoiPreview: (id) => api.delete(`/cameras/${id}/roi-preview`),
  copyRoiProfile: (id, targetIds) => api.post(`/cameras/${id}/roi-copy`, { target_ids: targetIds }),
  copyRoiAlarmRules: (id, targetIds, options = {}) => api.post(
    `/cameras/${id}/roi-alarm-rule-copy`,
    buildRoiAlarmRuleCopyPayload(targetIds, options)
  ),
  previewRoiAlarmRuleCopy: (id, targetIds, options = {}) => api.post(
    `/cameras/${id}/roi-alarm-rule-copy-preview`,
    buildRoiAlarmRuleCopyPayload(targetIds, options)
  ),
  getSnapshot: (id, options = {}) => api.get(`/cameras/${id}/snapshot`, options),
  captureAnnotationSample: (id, data) => api.post(`/cameras/${id}/annotation-sample`, data),
  updateIndicators: (id, indicators) => api.post(`/cameras/${id}/indicators`, indicators),
  updateMeters: (id, meters) => api.post(`/cameras/${id}/meters`, meters),
  updateSwitches: (id, switches) => api.post(`/cameras/${id}/switches`, switches),
  updateWaterLeakRois: (id, items) => api.post(`/cameras/${id}/water-leak-rois`, items),
  captureWaterLeakBaseline: (id, roiId) => api.post(`/cameras/${id}/water-leak-rois/${roiId}/baseline`),
  clearWaterLeakBaseline: (id, roiId) => api.delete(`/cameras/${id}/water-leak-rois/${roiId}/baseline`),
  bulkCaptureWaterLeakBaselines: (cameraIds, operator = '') => api.post('/cameras/bulk/water-leak-baselines/capture', {
    camera_ids: cameraIds,
    operator
  }),
  bulkClearWaterLeakBaselines: (cameraIds, operator = '') => api.post('/cameras/bulk/water-leak-baselines/clear', {
    camera_ids: cameraIds,
    operator
  }),
  getWaterLeakCommissioningSummary: (cameraIds) => api.post('/cameras/bulk/water-leak-commissioning-summary', {
    camera_ids: cameraIds
  }),
  saveWaterLeakAcceptanceReport: (report) => api.post('/cameras/bulk/water-leak-acceptance-reports', { report }),
  listWaterLeakAcceptanceReports: () => api.get('/cameras/bulk/water-leak-acceptance-reports'),
  cleanupWaterLeakAcceptanceReports: (payload = {}) => api.post('/cameras/bulk/water-leak-acceptance-reports/cleanup', payload),
  getWaterLeakAcceptanceReport: (reportId) => api.get(`/cameras/bulk/water-leak-acceptance-reports/${encodeURIComponent(reportId)}`),
  deleteWaterLeakAcceptanceReport: (reportId) => api.delete(`/cameras/bulk/water-leak-acceptance-reports/${encodeURIComponent(reportId)}`),
  getWaterLeakAcceptanceReportDownloadUrl: (reportId, kind) => `/api/cameras/bulk/water-leak-acceptance-reports/${encodeURIComponent(reportId)}/download/${encodeURIComponent(kind)}`
}

export const cabinetRoiTemplateApi = {
  list: (templateCategory = '', filters = {}) => api.get('/cabinet-roi-templates', {
    params: { template_category: templateCategory || undefined, ...filters }
  }),
  save: (template) => api.post('/cabinet-roi-templates', template),
  update: (templateId, patch) => api.put(`/cabinet-roi-templates/${encodeURIComponent(templateId)}`, patch),
  delete: (templateId) => api.delete(`/cabinet-roi-templates/${encodeURIComponent(templateId)}`)
}

export const copilotApi = {
  templates: () => api.get('/copilot/templates'),
  parse: (payload) => api.post('/copilot/parse', payload),
  execute: (payload) => api.post('/copilot/execute', payload),
  snapshots: (cameraId = '') => api.get('/copilot/snapshots', { params: { camera_id: cameraId || undefined } }),
  rollbackSnapshot: (snapshotId) => api.post(`/copilot/snapshots/${encodeURIComponent(snapshotId)}/rollback`),
  createWorkflow: (payload) => api.post('/copilot/workflows', payload),
  workflows: (options = '') => {
    const params = typeof options === 'string'
      ? { camera_id: options || undefined }
      : {
          camera_id: options.cameraId || options.camera_id || undefined,
          status: options.status || undefined,
          roi_type: options.roiType || options.roi_type || undefined
        }
    return api.get('/copilot/workflows', { params })
  },
  workflow: (workflowId) => api.get(`/copilot/workflows/${encodeURIComponent(workflowId)}`),
  recordWorkflowAction: (workflowId, actionKey, payload = {}) => api.post(
    `/copilot/workflows/${encodeURIComponent(workflowId)}/actions/${encodeURIComponent(actionKey)}`,
    payload
  )
}

export const roiRecognitionServiceApi = {
  status: () => api.get('/roi-recognition-service/status'),
  preview: (payload) => api.post('/roi-recognition-service/preview', payload)
}

export const sensorApi = {
  getAll: (room, gatewayId) => api.get('/sensors', { params: { room, gateway_id: gatewayId } }),
  get: (id) => api.get(`/sensors/${id}`),
  create: (data) => api.post('/sensors', data),
  bulkUpsert: (items) => api.post('/sensors/bulk/upsert', { items }),
  update: (id, data) => api.put(`/sensors/${id}`, data),
  delete: (id) => api.delete(`/sensors/${id}`),
  reportValue: (id, value) => api.post(`/sensors/${id}/report`, { value }),
  getHistory: (id, hours, limit) => api.get(`/sensors/${id}/history`, { params: { hours, limit } }),
  getStats: (id, hours) => api.get(`/sensors/${id}/stats`, { params: { hours } }),
  bulkUpdateThresholds: (sensorIds, patch) => api.post('/sensors/bulk/thresholds', { sensor_ids: sensorIds, patch })
}

export const audioSourceApi = {
  getAll: (room) => api.get('/audio-sources', { params: { room } }),
  get: (id) => api.get(`/audio-sources/${id}`),
  create: (data) => api.post('/audio-sources', data),
  update: (id, data) => api.put(`/audio-sources/${id}`, data),
  delete: (id) => api.delete(`/audio-sources/${id}`),
  testStream: (id, options = {}) => api.post(`/audio-sources/${id}/test-stream`, options),
  startMonitoring: (id, options = {}) => api.post(`/audio-sources/${id}/monitoring/start`, {
    interval_seconds: options.intervalSeconds,
    sample_seconds: options.sampleSeconds,
    operating_condition: options.operatingCondition
  }),
  stopMonitoring: (id) => api.post(`/audio-sources/${id}/monitoring/stop`, {}),
  getNormalRecordings: (id) => api.get(`/audio-sources/${id}/normal-recordings`),
  captureBaseProfile: (id, options = {}) => api.post(`/audio-sources/${id}/baseline-capture`, {
    duration_seconds: options.durationSeconds,
    window_seconds: options.windowSeconds,
    threshold_sigma: options.thresholdSigma,
    min_samples: options.minSamples,
    timeout_seconds: options.timeoutSeconds,
    operating_condition: options.operatingCondition,
    coverage_tags: options.coverageTags,
    confirmed_normal: options.confirmedNormal,
    enforce_field_coverage: options.enforceFieldCoverage,
    required_operating_conditions: options.requiredOperatingConditions
  }, { timeout: (Number(options.timeoutSeconds) || 1820) * 1000 + 5000 }),
  captureBaselineProfile: (id, options = {}) => api.post(`/audio-sources/${id}/baseline-capture`, {
    duration_seconds: options.durationSeconds,
    window_seconds: options.windowSeconds,
    threshold_sigma: options.thresholdSigma,
    min_samples: options.minSamples,
    timeout_seconds: options.timeoutSeconds,
    operating_condition: options.operatingCondition,
    coverage_tags: options.coverageTags,
    confirmed_normal: options.confirmedNormal,
    enforce_field_coverage: options.enforceFieldCoverage,
    required_operating_conditions: options.requiredOperatingConditions
  }, { timeout: (Number(options.timeoutSeconds) || 1820) * 1000 + 5000 }),
  trainAutoencoderModel: (id, options = {}) => api.post(`/audio-sources/${id}/autoencoder/train`, {
    duration_seconds: options.durationSeconds,
    timeout_seconds: options.timeoutSeconds,
    threshold_sigma: options.thresholdSigma,
    latent_dim: options.latentDim
  }),
  trainAutoencoderModelFromFiles: (id, files, options = {}) => api.post(`/audio-sources/${id}/autoencoder/train-files`, {
    files,
    threshold_sigma: options.thresholdSigma,
    latent_dim: options.latentDim
  }),
  scoreAutoencoderFile: (id, filePath, options = {}) => api.post(`/audio-sources/${id}/autoencoder/score-file`, {
    file_path: filePath,
    allow_alarm: Boolean(options.allowAlarm)
  }),
  generateOfflineSamples: (options = {}) => api.post('/audio-sources/offline-samples/generate', {
    output_dir: options.outputDir,
    seconds: options.seconds
  }),
  updateBaseProfile: (id, features, options = {}) => api.post(`/audio-sources/${id}/baseline-profile`, {
    features,
    threshold_sigma: options.thresholdSigma,
    operating_condition: options.operatingCondition,
    coverage_tags: options.coverageTags,
    confirmed_normal: options.confirmedNormal,
    enforce_field_coverage: options.enforceFieldCoverage,
    capture_duration_seconds: options.captureDurationSeconds,
    required_operating_conditions: options.requiredOperatingConditions
  }),
  updateBaselineProfile: (id, features, options = {}) => api.post(`/audio-sources/${id}/baseline-profile`, {
    features,
    threshold_sigma: options.thresholdSigma,
    operating_condition: options.operatingCondition,
    coverage_tags: options.coverageTags,
    confirmed_normal: options.confirmedNormal,
    enforce_field_coverage: options.enforceFieldCoverage,
    capture_duration_seconds: options.captureDurationSeconds,
    required_operating_conditions: options.requiredOperatingConditions
  }),
  reportScore: (id, payload) => api.post(`/audio-sources/${id}/score`, payload)
}

export const gatewayApi = {
  getProtocols: () => api.get('/gateway-protocols'),
  getAll: () => api.get('/gateways'),
  get: (id) => api.get(`/gateways/${id}`),
  create: (data) => api.post('/gateways', data),
  update: (id, data) => api.put(`/gateways/${id}`, data),
  delete: (id) => api.delete(`/gateways/${id}`),
  testConnection: (id) => api.post(`/gateways/${id}/test-connection`, {}),
  heartbeat: (id) => api.post(`/gateways/${id}/heartbeat`, {}),
  poll: (id) => api.post(`/gateways/${id}/poll`, {}),
  getPollEvents: (id, params = {}) => api.get(`/gateways/${id}/poll-events`, { params }),
  ingest: (id, payload) => api.post(`/gateways/${id}/ingest`, payload)
}

export const alarmApi = {
  getAll: (params) => api.get('/alarms', { params }),
  getActive: () => api.get('/alarms/active'),
  getPending: () => api.get('/alarms/pending'),
  getSlaSummary: (params = {}) => api.get('/alarms/sla/summary', { params }),
  getReviewQueue: (params = {}) => api.get('/alarms/review-queue', { params }),
  get: (id) => api.get(`/alarms/${id}`),
  getDetail: (id) => api.get(`/alarms/${id}/detail`),
  getAudioUrl: (id) => `/api/alarms/${id}/audio`,
  addEvidence: (id, data) => api.post(`/alarms/${id}/evidence`, data),
  retryNotification: (alarmId, eventId) => api.post(`/alarms/${alarmId}/notifications/${eventId}/retry`, {}),
  getNoteTemplates: () => api.get('/alarms/note-templates'),
  updateNoteTemplates: (items) => api.put('/alarms/note-templates', { items }),
  handle: (id, data) => api.post(`/alarms/${id}/handle`, data),
  assign: (id, data) => api.post(`/alarms/${id}/assign`, data),
  escalate: (id, data) => api.post(`/alarms/${id}/escalate`, data),
  applyNoteTemplate: (id, data) => api.post(`/alarms/${id}/note-template`, data),
  review: (id, data) => api.post(`/alarms/${id}/review`, data),
  resolve: (id, data) => api.post(`/alarms/${id}/resolve`, data),
  close: (id) => api.post(`/alarms/${id}/close`),
  ignore: (id) => api.post(`/alarms/${id}/ignore`),
  getStats: (days) => api.get('/alarms/stats/summary', { params: { days } })
}

export const systemApi = {
  getHealth: () => api.get('/health'),
  getReadiness: () => api.get('/health/ready'),
  getConfig: () => api.get('/config'),
  updateConfig: (data) => api.put('/config', data),
  getAiLlmConfig: () => api.get('/system/ai/llm-config'),
  updateAiLlmConfig: (data) => api.put('/system/ai/llm-config', data),
  getAiComputeStatus: () => api.get('/system/ai/compute-status'),
  getAiInferencePolicy: () => api.get('/system/ai/inference-policy'),
  updateAiInferencePolicy: (policy) => api.put('/system/ai/inference-policy', { policy }),
  generateAiCopywriting: (payload) => api.post('/system/ai/copywriting', payload),
  getAssets: () => api.get('/system/assets'),
  getAssetSites: () => api.get('/system/asset-sites'),
  createAssetSite: (data) => api.post('/system/asset-sites', data),
  updateAssetSite: (id, data) => api.put(`/system/asset-sites/${encodeURIComponent(id)}`, data),
  deleteAssetSite: (id) => api.delete(`/system/asset-sites/${encodeURIComponent(id)}`),
  getAssetRooms: (siteId = '') => api.get('/system/asset-rooms', { params: { site_id: siteId || undefined } }),
  createAssetRoom: (data) => api.post('/system/asset-rooms', data),
  updateAssetRoom: (id, data) => api.put(`/system/asset-rooms/${encodeURIComponent(id)}`, data),
  deleteAssetRoom: (id) => api.delete(`/system/asset-rooms/${encodeURIComponent(id)}`),
  getAssetRecords: (params = {}) => api.get('/system/asset-records', { params }),
  createAssetRecord: (data) => api.post('/system/asset-records', data),
  updateAssetRecord: (id, data) => api.put(`/system/asset-records/${encodeURIComponent(id)}`, data),
  deleteAssetRecord: (id) => api.delete(`/system/asset-records/${encodeURIComponent(id)}`),
  getDatabaseMigrationPlan: (backend = 'postgresql') => api.get('/system/database/migration-plan', { params: { backend } }),
  reloadGatewayProtocols: () => api.post('/system/gateway-protocols/reload', {}),
  validateGatewayProtocols: () => api.get('/system/gateway-protocols/validation'),
  getGatewayProtocolValidationDownloadUrl: () => '/api/system/gateway-protocols/validation/download',
  createExternalRoiReplayReport: (data = {}) => api.post('/system/external-roi/replay-report', data),
  getExternalRoiReplayReportDownloadUrl: () => '/api/system/external-roi/replay-report/download',
  getStartupWizard: () => api.get('/system/startup-wizard'),
  completeStartupWizard: (data) => api.post('/system/startup-wizard/complete', data),
  getProductionReleaseReadiness: (params = {}) => api.get('/system/production-release/readiness', { params }),
  getFieldClosurePack: () => api.get('/system/field-closure-pack/latest'),
  generateFieldClosurePack: (data = {}) => api.post('/system/field-closure-pack', data),
  uploadFieldClosureEvidence: (data = {}) => api.post('/system/field-closure-pack/evidence', data),
  validateFieldClosureSubmission: (data = {}) => api.post('/system/field-closure-pack/validate', data),
  getOpsHealthSummary: () => api.get('/system/ops-health/summary'),
  refreshOpsHealthSummary: (data = { profile: 'light' }) => api.post('/system/ops-health/summary/refresh', data),
  startOpsHealthRefreshJob: (data = { profile: 'full-regression' }) => api.post('/system/ops-health/summary/refresh-jobs', data),
  getOpsHealthRefreshJob: (id) => api.get(`/system/ops-health/summary/refresh-jobs/${encodeURIComponent(id)}`),
  listOpsHealthRefreshJobs: () => api.get('/system/ops-health/summary/refresh-jobs'),
  cancelOpsHealthRefreshJob: (id, data = {}) => api.post(`/system/ops-health/summary/refresh-jobs/${encodeURIComponent(id)}/cancel`, data),
  getOpsHealthRefreshJobArchiveDownloadUrl: (id) => `/api/system/ops-health/summary/refresh-jobs/${encodeURIComponent(id)}/archive/download`,
  listBackgroundTasks: (params = {}) => api.get('/system/tasks', { params }),
  startBackgroundTask: (data = {}) => api.post('/system/tasks', data),
  getBackgroundTaskSummary: (params = {}) => api.get('/system/tasks/summary', { params }),
  getBackgroundTaskTypes: (params = {}) => api.get('/system/tasks/types', { params }),
  getBackgroundTaskStorageHealth: (params = {}) => api.get('/system/tasks/storage-health', { params }),
  repairBackgroundTaskStorage: (data = {}) => api.post('/system/tasks/storage-health/repair', data),
  listBackgroundTaskWorkers: (params = {}) => api.get('/system/tasks/workers', { params }),
  getBackgroundTask: (id) => api.get(`/system/tasks/${encodeURIComponent(id)}`),
  getBackgroundTaskLogs: (id) => api.get(`/system/tasks/${encodeURIComponent(id)}/logs`),
  getBackgroundTaskArchiveDownloadUrl: (id) => `/api/system/tasks/${encodeURIComponent(id)}/archive/download`,
  cancelBackgroundTask: (id, data = {}) => api.post(`/system/tasks/${encodeURIComponent(id)}/cancel`, data),
  getProductionReleaseEvidencePackDownloadUrl: () => '/api/system/production-release/evidence-pack/download',
  getAuditEvents: (params = {}) => api.get('/system/audit-events', { params }),
  getAuditEventsExportUrl: (params = {}) => {
    const query = new URLSearchParams()
    Object.entries(params || {}).forEach(([key, value]) => {
      if (value !== undefined && value !== null && value !== '') {
        query.set(key, value)
      }
    })
    const suffix = query.toString()
    return `/api/system/audit-events/export${suffix ? `?${suffix}` : ''}`
  },
  getVisualModels: () => api.get('/system/visual-models'),
  getVisualModelReleaseRecords: (params = {}) => api.get('/system/visual-models/releases', { params }),
  activateVisualModel: (modelName, stage) => api.post('/system/visual-models/activate', { model_name: modelName, stage }),
  rollbackVisualModel: () => api.post('/system/visual-models/rollback'),
  exportDiagnostics: () => api.post('/system/diagnostics/export'),
  exportFieldDiagnostics: () => api.post('/system/diagnostics/field-package'),
  getFieldDiagnosticsDownloadUrl: () => '/api/system/diagnostics/field-package/download',
  getDiagnosticsDownloadUrl: () => '/api/system/diagnostics/download',
  getDiagnosticsHistory: (params = {}) => api.get('/system/diagnostics/history', { params }),
  getDiagnosticsHistoryDownloadUrl: (name) => `/api/system/diagnostics/history/${encodeURIComponent(name)}`,
  deleteDiagnosticsHistory: (name) => api.delete(`/system/diagnostics/history/${encodeURIComponent(name)}`),
  cleanupDiagnostics: () => api.post('/system/diagnostics/cleanup'),
  getDiagnosticsCleanupStatus: () => api.get('/system/diagnostics/cleanup-status')
}

export const operationsApi = {
  getOverview: () => api.get('/operations/overview')
}

export const annotationApi = {
  getProjects: () => api.get('/annotations/projects'),
  createProject: (data) => api.post('/annotations/projects', data),
  getItems: (params = {}) => api.get('/annotations/items', { params }),
  getItem: (id) => api.get(`/annotations/items/${id}`),
  getItemImageUrl: (id) => `/api/annotations/items/${id}/image`,
  reviewItem: (id, data) => api.post(`/annotations/items/${id}/review`, data),
  exportProject: (projectId) => api.post(`/annotations/projects/${projectId}/export`)
}

export const voiceApi = {
  speak: (text) => api.post('/voice/speak', { text }),
  test: () => api.post('/voice/test'),
  status: () => api.get('/voice/status')
}

export const authApi = {
  me: () => api.get('/auth/me'),
  login: (data) => api.post('/auth/login', data),
  logout: () => api.post('/auth/logout')
}

export default api
