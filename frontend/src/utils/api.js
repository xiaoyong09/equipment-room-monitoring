import axios from 'axios'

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
  getRoiPreview: (id, options = {}) => api.get(`/cameras/${id}/roi-preview`, options),
  startRoiPreview: (id, payload) => api.post(`/cameras/${id}/roi-preview`, payload),
  clearRoiPreview: (id) => api.delete(`/cameras/${id}/roi-preview`),
  copyRoiProfile: (id, targetIds) => api.post(`/cameras/${id}/roi-copy`, { target_ids: targetIds }),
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
  get: (id) => api.get(`/alarms/${id}`),
  getDetail: (id) => api.get(`/alarms/${id}/detail`),
  getNoteTemplates: () => api.get('/alarms/note-templates'),
  updateNoteTemplates: (items) => api.put('/alarms/note-templates', { items }),
  handle: (id, data) => api.post(`/alarms/${id}/handle`, data),
  assign: (id, data) => api.post(`/alarms/${id}/assign`, data),
  applyNoteTemplate: (id, data) => api.post(`/alarms/${id}/note-template`, data),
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
  getStartupWizard: () => api.get('/system/startup-wizard'),
  completeStartupWizard: (data) => api.post('/system/startup-wizard/complete', data),
  getVisualModels: () => api.get('/system/visual-models'),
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
  test: () => api.post('/voice/test')
}

export const authApi = {
  me: () => api.get('/auth/me'),
  login: (data) => api.post('/auth/login', data),
  logout: () => api.post('/auth/logout')
}

export default api
