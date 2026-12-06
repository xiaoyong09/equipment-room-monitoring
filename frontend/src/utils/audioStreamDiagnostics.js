function normalizeText(value) {
  return typeof value === 'string' ? value.trim() : ''
}

export function getAudioStreamSourceText(candidate = {}) {
  const source = normalizeText(candidate?.source)
  const cameraName = normalizeText(candidate?.linked_camera_name) || normalizeText(candidate?.linked_camera_id)

  if (source === 'audio_source') {
    return '音频点位自身音频源'
  }
  if (source === 'linked_camera_main') {
    return cameraName ? `联动摄像机${cameraName}主码流` : '联动摄像机主码流'
  }
  if (source === 'linked_camera_sub') {
    return cameraName ? `联动摄像机${cameraName}子码流` : '联动摄像机子码流'
  }
  if (source === 'linked_camera_rtsp_url') {
    return cameraName ? `联动摄像机${cameraName}默认RTSP地址` : '联动摄像机默认RTSP地址'
  }
  return '未找到可用音频流'
}

export function getAudioStreamResolutionText(result = {}) {
  const resolution = result?.stream_resolution || {}
  const sourceKind = normalizeText(result?.source_kind).toLowerCase()

  if (resolution.source === 'audio_source') {
    return sourceKind === 'file'
      ? '使用音频点位自身配置的本地音频文件。'
      : '使用音频点位自身配置的音频流。'
  }
  if (resolution.source === 'linked_camera_main') {
    const cameraName = resolution.linked_camera_name || resolution.linked_camera_id || '联动摄像机'
    return `未单独配置音频流，系统已自动复用 ${cameraName} 的主码流。`
  }
  if (resolution.source === 'linked_camera_sub') {
    const cameraName = resolution.linked_camera_name || resolution.linked_camera_id || '联动摄像机'
    return `未单独配置音频流，系统已自动切换到 ${cameraName} 的子码流。`
  }
  if (resolution.source === 'linked_camera_rtsp_url') {
    const cameraName = resolution.linked_camera_name || resolution.linked_camera_id || '联动摄像机'
    return `未单独配置音频流，系统正在使用 ${cameraName} 的默认 RTSP 地址。`
  }
  return '未找到可用音频流。'
}

export function getAudioProbeStatusText(status) {
  const map = {
    ok: '检测通过',
    silent: '有音轨但接近静音',
    configured: '已生成检测命令',
    missing_stream_url: '缺少音频流地址',
    timeout: '检测超时',
    error: '检测失败'
  }
  return map[status] || status || '-'
}

export function getAudioSignalSummary(result = {}) {
  if (result.signal_detected) {
    const rms = result.audio_level_rms == null ? '' : `，RMS=${Number(result.audio_level_rms).toFixed(4)}`
    return `已采到有效声音${rms}`
  }
  if (result.audio_stream_present) {
    return '已拉到音频采样，但当前样本接近静音'
  }
  return '当前检测未识别到音轨或有效音频采样'
}

export function buildAttemptedStreamReviewNote(result = {}) {
  const attemptedStreams = Array.isArray(result?.attempted_streams) ? result.attempted_streams : []
  if (attemptedStreams.length <= 1) {
    return ''
  }

  const attemptedNames = attemptedStreams
    .map(item => getAudioStreamSourceText(item))
    .filter(Boolean)
    .join('、')
  const finalSource = getAudioStreamSourceText(result?.stream_resolution || result)

  return `系统本次已依次尝试：${attemptedNames}。请现场核对手机/网页预览正在播放的是否就是系统最终命中的 ${finalSource}，并保留 attempted_streams 诊断截图。`
}
