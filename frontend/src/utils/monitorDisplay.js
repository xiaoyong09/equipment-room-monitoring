function normalizeText(value) {
  return String(value || '').trim()
}

export function getDisplayLabel(value, fallback = '-') {
  const normalized = normalizeText(value)
  if (isUnknownDisplayName(normalized)) {
    return fallback
  }
  const stripped = normalized.replace(/^[?\uff1f\uFFFD\s._-]+|[?\uff1f\uFFFD\s._-]+$/g, '').trim()
  if (stripped && stripped !== normalized && !isUnknownDisplayName(stripped)) {
    return stripped
  }
  return normalized
}

export function getDisplayCountText(value, maxCompact = 99) {
  const normalized = Number(value || 0)
  if (!Number.isFinite(normalized) || normalized <= 0) {
    return '0'
  }
  if (normalized > maxCompact) {
    return `${maxCompact}+`
  }
  return String(normalized)
}

export function isUnknownDisplayName(name = '') {
  const normalized = normalizeText(name)
  if (!normalized) {
    return true
  }
  return /^[?\uff1f\uFFFD\s._-]+$/.test(normalized)
}

export function isSuppressedCameraForOverview(camera = {}) {
  const name = normalizeText(camera?.name)
  if (!name) {
    return false
  }
  if (/^site-e2e-camera-/i.test(name)) {
    return true
  }
  if (/^cam$/i.test(name) && !normalizeText(camera?.room) && !normalizeText(camera?.location)) {
    return true
  }
  return false
}

export function filterDisplayCameras(cameras = []) {
  return (Array.isArray(cameras) ? cameras : []).filter(camera => !isSuppressedCameraForOverview(camera))
}

export function getDisplayCameraName(camera = {}) {
  const name = getDisplayLabel(camera?.name, '未命名摄像头')
  if (/^cam$/i.test(name)) {
    return '未命名摄像头'
  }
  return name
}

export function getDisplaySensorName(sensor = {}) {
  return getDisplayLabel(sensor?.name, '未命名传感器')
}

export function getDisplayAudioSourceName(source = {}) {
  return getDisplayLabel(source?.name, '未命名声纹点位')
}

export function getDisplayRoomName(room = '') {
  return getDisplayLabel(room, '未分组')
}

export function getDisplayLocationName(location = '') {
  return getDisplayLabel(location, '位置未配置')
}

export function sortDisplayCameras(cameras = []) {
  const items = Array.isArray(cameras) ? [...cameras] : []
  return items.sort((left, right) => {
    const leftRisk = Number(Boolean(left?.is_offline_risk))
    const rightRisk = Number(Boolean(right?.is_offline_risk))
    if (leftRisk !== rightRisk) {
      return rightRisk - leftRisk
    }

    const leftAnalyzing = Number(String(left?.status || '') === 'analyzing')
    const rightAnalyzing = Number(String(right?.status || '') === 'analyzing')
    if (leftAnalyzing !== rightAnalyzing) {
      return rightAnalyzing - leftAnalyzing
    }

    const leftRoomReady = Number(Boolean(normalizeText(left?.room)))
    const rightRoomReady = Number(Boolean(normalizeText(right?.room)))
    if (leftRoomReady !== rightRoomReady) {
      return rightRoomReady - leftRoomReady
    }

    const leftLocationReady = Number(Boolean(normalizeText(left?.location)))
    const rightLocationReady = Number(Boolean(normalizeText(right?.location)))
    if (leftLocationReady !== rightLocationReady) {
      return rightLocationReady - leftLocationReady
    }

    const leftName = getDisplayCameraName(left)
    const rightName = getDisplayCameraName(right)
    return leftName.localeCompare(rightName, 'zh-CN')
  })
}

export function sortDisplaySensors(sensors = []) {
  const items = Array.isArray(sensors) ? [...sensors] : []
  return items.sort((left, right) => {
    const leftRisk = Number(Boolean(left?.is_offline_risk))
    const rightRisk = Number(Boolean(right?.is_offline_risk))
    if (leftRisk !== rightRisk) {
      return rightRisk - leftRisk
    }

    const leftRoomReady = Number(Boolean(normalizeText(left?.room)))
    const rightRoomReady = Number(Boolean(normalizeText(right?.room)))
    if (leftRoomReady !== rightRoomReady) {
      return rightRoomReady - leftRoomReady
    }

    const leftLocationReady = Number(Boolean(normalizeText(left?.location)))
    const rightLocationReady = Number(Boolean(normalizeText(right?.location)))
    if (leftLocationReady !== rightLocationReady) {
      return rightLocationReady - leftLocationReady
    }

    return getDisplaySensorName(left).localeCompare(getDisplaySensorName(right), 'zh-CN')
  })
}
