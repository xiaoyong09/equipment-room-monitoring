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
  update: (id, data) => api.put(`/cameras/${id}`, data),
  delete: (id) => api.delete(`/cameras/${id}`),
  startAnalysis: (id) => api.post(`/cameras/${id}/start`),
  stopAnalysis: (id) => api.post(`/cameras/${id}/stop`),
  getStats: (id, options = {}) => api.get(`/cameras/${id}/stats`, options),
  getRoiResults: (id, options = {}) => api.get(`/cameras/${id}/roi-results`, options),
  getSnapshot: (id, options = {}) => api.get(`/cameras/${id}/snapshot`, options),
  updateIndicators: (id, indicators) => api.post(`/cameras/${id}/indicators`, indicators),
  updateMeters: (id, meters) => api.post(`/cameras/${id}/meters`, meters)
}

export const sensorApi = {
  getAll: (room, gatewayId) => api.get('/sensors', { params: { room, gateway_id: gatewayId } }),
  get: (id) => api.get(`/sensors/${id}`),
  create: (data) => api.post('/sensors', data),
  update: (id, data) => api.put(`/sensors/${id}`, data),
  delete: (id) => api.delete(`/sensors/${id}`),
  reportValue: (id, value) => api.post(`/sensors/${id}/report`, { value }),
  getHistory: (id, hours, limit) => api.get(`/sensors/${id}/history`, { params: { hours, limit } }),
  getStats: (id, hours) => api.get(`/sensors/${id}/stats`, { params: { hours } })
}

export const alarmApi = {
  getAll: (params) => api.get('/alarms', { params }),
  getActive: () => api.get('/alarms/active'),
  getPending: () => api.get('/alarms/pending'),
  get: (id) => api.get(`/alarms/${id}`),
  handle: (id, data) => api.post(`/alarms/${id}/handle`, data),
  resolve: (id, data) => api.post(`/alarms/${id}/resolve`, data),
  close: (id) => api.post(`/alarms/${id}/close`),
  ignore: (id) => api.post(`/alarms/${id}/ignore`),
  getStats: (days) => api.get('/alarms/stats/summary', { params: { days } })
}

export const systemApi = {
  getHealth: () => api.get('/health'),
  getConfig: () => api.get('/config'),
  updateConfig: (data) => api.put('/config', data)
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
