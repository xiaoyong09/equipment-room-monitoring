import {
  getDisplayCameraName,
  getDisplayRoomName
} from './monitorDisplay.js'

function toNumber(value) {
  return Number(value || 0)
}

export function buildOperationsSummaryRows(overview = {}) {
  const cameras = Array.isArray(overview?.cameras) ? overview.cameras : []
  const sensors = Array.isArray(overview?.sensors) ? overview.sensors : []
  const gateways = Array.isArray(overview?.gateways) ? overview.gateways : []
  const risks = overview?.offline_risks || {}

  return [
    {
      key: 'cameras',
      label: '摄像头',
      total: cameras.length,
      risk: toNumber(risks.camera_count)
    },
    {
      key: 'sensors',
      label: '传感器',
      total: sensors.length,
      risk: toNumber(risks.sensor_count)
    },
    {
      key: 'gateways',
      label: '网关',
      total: gateways.length,
      risk: toNumber(risks.gateway_count)
    }
  ]
}

export function buildCameraStreamQualityRows(overview = {}, limit = 6) {
  const cameras = Array.isArray(overview?.cameras) ? overview.cameras : []
  return cameras
    .map((camera) => ({
      id: camera.id || camera.name || '',
      name: getDisplayCameraName(camera),
      room: getDisplayRoomName(camera.room),
      status: camera.status || '-',
      lastFrameAt: camera.last_frame_at || '',
      lastAnalyzeAt: camera.last_analyze_at || '',
      frameReadFailures: toNumber(camera.frame_read_failures),
      risk: Boolean(camera.is_offline_risk),
      reason: camera.offline_risk_reason || camera.offline_risk_code || ''
    }))
    .sort((left, right) => {
      if (left.risk !== right.risk) {
        return left.risk ? -1 : 1
      }
      if (right.frameReadFailures !== left.frameReadFailures) {
        return right.frameReadFailures - left.frameReadFailures
      }
      return String(left.name).localeCompare(String(right.name))
    })
    .slice(0, Math.max(0, Number(limit || 6)))
}
