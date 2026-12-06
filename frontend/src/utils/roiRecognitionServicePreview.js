export function buildExternalRoiPreviewItems({ roiType = '', roiId = '', indicatorRois = [], meterRois = [], switchRois = [] } = {}) {
  const collections = {
    indicator: indicatorRois,
    meter: meterRois,
    switch: switchRois
  }
  const normalizedType = String(roiType || '').trim()
  const source = Array.isArray(collections[normalizedType]) ? collections[normalizedType] : []
  const filtered = roiId
    ? source.filter(item => String(item.id || item.roi_id || '') === String(roiId))
    : source
  return filtered
    .filter(item => item && (item.enabled ?? true))
    .map(item => ({
      roi_type: normalizedType,
      roi_id: String(item.id || item.roi_id || '')
    }))
    .filter(item => item.roi_id)
}

export function extractImageBase64(value = '') {
  const text = String(value || '').trim()
  if (!text) {
    return ''
  }
  const dataUrlMatch = text.match(/^data:image\/[a-zA-Z0-9.+-]+;base64,(.+)$/)
  return dataUrlMatch ? dataUrlMatch[1].trim() : text
}

export function buildExternalRoiPreviewCameraState(camera = {}, snapshot = {}) {
  return {
    camera_id: String(camera?.id || ''),
    camera_name: String(camera?.name || camera?.id || ''),
    image_base64: extractImageBase64(snapshot?.image || snapshot?.image_base64 || ''),
    indicator_rois: Array.isArray(camera?.indicators) ? camera.indicators : [],
    meter_rois: Array.isArray(camera?.meters) ? camera.meters : [],
    switch_rois: Array.isArray(camera?.switches) ? camera.switches : [],
    counts: {
      indicators: Array.isArray(camera?.indicators) ? camera.indicators.length : 0,
      meters: Array.isArray(camera?.meters) ? camera.meters.length : 0,
      switches: Array.isArray(camera?.switches) ? camera.switches.length : 0
    }
  }
}

export function buildExternalRoiPreviewBatchPayload(imageBase64, items = []) {
  const image = extractImageBase64(imageBase64)
  if (!image) {
    return { ok: false, error: 'missing_image', message: '需要先加载摄像机快照' }
  }
  const normalizedItems = Array.isArray(items)
    ? items
      .filter(item => item && item.roi_type && item.roi_id)
      .map(item => ({
        roi_type: String(item.roi_type),
        roi_id: String(item.roi_id),
        ...(item.overrides ? { overrides: { ...item.overrides } } : {})
      }))
    : []
  if (!normalizedItems.length) {
    return { ok: false, error: 'missing_items', message: '至少需要一个启用的仪表、指示灯或开关 ROI' }
  }
  return {
    ok: true,
    payload: {
      image_base64: image,
      items: normalizedItems
    }
  }
}

export function summarizeRoiRecognitionServiceStatus(status = {}) {
  if (!status.configured) {
    return {
      type: 'info',
      text: '未配置外部 ROI 识别服务'
    }
  }
  if (!status.ok) {
    return {
      type: 'warning',
      text: status.message || '外部 ROI 识别服务不可用'
    }
  }
  const capabilities = status.health?.capabilities || {}
  const meter = Array.isArray(capabilities.meter) ? capabilities.meter.join(', ') : 'meter'
  return {
    type: 'success',
    text: `外部 ROI 识别服务可用：${meter}`
  }
}

export function summarizeExternalRoiPreviewResult(response = {}) {
  if (!response.ok) {
    return {
      type: 'warning',
      text: response.message || '外部 ROI 预览失败',
      items: []
    }
  }
  const result = response.result || {}
  const items = Array.isArray(result.items) ? result.items : [result].filter(item => item && item.roi_id)
  return {
    type: result.ok === false ? 'warning' : 'success',
    text: `外部 ROI 预览返回 ${items.length} 条结果`,
    items: items.map(item => ({
      roi_id: item.roi_id,
      roi_type: item.roi_type,
      state: item.state ?? '',
      value: item.value ?? '',
      confidence: Number(item.confidence || 0),
      is_abnormal: Boolean(item.is_abnormal)
    }))
  }
}
