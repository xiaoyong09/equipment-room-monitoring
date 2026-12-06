export function summarizeVoiceStatus(payload = {}) {
  const status = payload.status || {}
  const target = payload.target || 'host_tts'
  const isHostTts = target === 'host_tts'
  const enabled = Boolean(status.enabled)
  const engineAvailable = Boolean(status.engine_available)
  const lastError = status.last_error || ''

  let type = 'info'
  let text = '语音播报默认关闭，仅作为辅助提醒。'
  if (enabled && engineAvailable && !lastError) {
    type = 'success'
    text = '本机 TTS 可用，语音仅作为辅助提醒。'
  } else if (enabled && (!engineAvailable || lastError)) {
    type = 'warning'
    text = lastError || '本机 TTS 引擎不可用，需要现场人工确认。'
  }

  return {
    type,
    text,
    target,
    targetText: isHostTts ? '服务器本机 TTS' : target,
    cameraDeliverySupported: Boolean(payload.camera_delivery_supported),
    enabled,
    engineAvailable,
    queueSize: Number(status.queue_size || 0),
    playing: Boolean(status.playing),
    volume: status.volume,
    lastRequestedAt: status.last_requested_at || '',
    lastCompletedAt: status.last_completed_at || '',
    lastError,
  }
}
