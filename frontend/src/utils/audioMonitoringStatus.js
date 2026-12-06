const errors = {
  audio_no_signal: '未检测到有效声音', audio_low_energy: '音频能量不足', audio_signal_clipped: '音频削波，无法可靠评分',
  operating_condition_baseline_missing: '当前工况缺少正常声音基线', selected_audio_baseline_not_ready: '当前工况基线尚未就绪',
  invalid_audio_pcm_alignment: '音频采样数据不完整', audio_capture_result_stale: '音频采集超时，结果已失效',
  audio_monitoring_context_changed: '采集期间配置或工况已变化，等待重新采样'
}

export function audioMonitoringDisplay(source = {}, elapsedSeconds = 0) {
  const monitoring = source.monitoring || {}
  const age = monitoring.score_age_seconds
  const limit = Number(monitoring.score_max_age_seconds || 15)
  const expired = typeof age === 'number' && age + Math.max(0, elapsedSeconds) > limit
  if (source.is_enabled === false) return { text: '已停用', type: 'info', score: null, detail: '该声音点位已停用。' }
  if (!monitoring.running) return { text: '未监测', type: 'info', score: null,
    detail: source.baseline_status !== 'ready' ? '请先完成正常声音基线。' : '后台声音监测未运行，测试或历史分数不作为当前状态。' }
  const reason = monitoring.last_error || source.last_error
  if (reason) return { text: '监测不可用', type: 'warning', score: null, detail: errors[reason] || '采集或评分失败，请检查音频连接、基线和服务状态。' }
  if (expired || monitoring.result_status === 'stale') return { text: '结果已失效', type: 'warning', score: null, detail: '声音评分超过有效期未更新，请检查音频采集和分析进程。' }
  if (!monitoring.score_available || source.current_score == null) return { text: '等待评分', type: 'warning', score: null, detail: '线程正在运行，尚无可用的新评分。' }
  const score = Number(source.current_score)
  if (!Number.isFinite(score)) return { text: '评分不可用', type: 'warning', score: null, detail: '未获得有效分数。' }
  if (source.maintenance_suppressed_until && Date.parse(source.maintenance_suppressed_until) > Date.now()) return { text: '维护抑制', type: 'warning', score, detail: '正在采集评分，但维护时段抑制声音异常告警。' }
  const severity = monitoring.last_severity
  return { text: severity === 'critical' ? '声音异常严重' : severity === 'warning' ? '声音异常预警' : '当前样本未越限',
    type: ['critical', 'warning'].includes(severity) ? 'danger' : 'success', score,
    detail: '仅说明已采集样本的声音评分；间隔中的声音未被连续验证，不表示设备安全。' }
}
