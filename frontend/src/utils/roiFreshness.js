export function roiRuntimeUnavailable(runtime = {}) {
  return runtime.recognition_available === false || runtime.meter_reference_only
    || ['held_last_good', 'rejected_spike', 'rejected_mad_outlier'].includes(runtime.meter_value_status)
    || ['unknown', 'unavailable', 'unstable', 'stale', 'quality_bad', 'baseline_pending', 'suppressed', 'communication_lost'].includes(runtime.state)
    || (runtime.roi_freshness && runtime.roi_freshness !== 'fresh')
}

export function mergeRoiResultReceipt(item, previous, elapsedSeconds = 0, transportSeconds = 0) {
  const previousAge = typeof previous?.roi_result_age_seconds === 'number'
    ? previous.roi_result_age_seconds + Math.max(0, elapsedSeconds) : 0
  const nextTime = Date.parse(item.roi_observed_at)
  const previousTime = Date.parse(previous?.roi_observed_at)
  if (Number.isFinite(nextTime) && Number.isFinite(previousTime) && nextTime < previousTime) {
    return { ...previous, roi_result_age_seconds: previousAge }
  }
  if (typeof item.roi_result_age_seconds !== 'number') return { ...item }
  const sameObservation = item.roi_observed_at && item.roi_observed_at === previous?.roi_observed_at
  return { ...item, roi_result_age_seconds: Math.max(item.roi_result_age_seconds + Math.max(0, transportSeconds), sameObservation ? previousAge : 0) }
}

export function projectRoiForDisplay(item = {}, elapsedSeconds = 0) {
  const age = Number(item.roi_result_age_seconds)
  const limit = Number(item.roi_result_max_age_seconds)
  const ageKnown = typeof item.roi_result_age_seconds === 'number' && Number.isFinite(age) && age >= 0
  const fresh = item.roi_freshness === 'fresh' && ageKnown && Number.isFinite(limit) && limit > 0
    && age + Math.max(0, elapsedSeconds) <= limit
  if (fresh) return { ...item, roi_result_age_seconds: age + Math.max(0, elapsedSeconds) }
  const diagnostic = item.roi_freshness === 'fresh'
    ? '识别结果超过有效期未更新，请检查视频、分析进程及页面连接；旧结果不能代表当前状态。'
    : item.diagnostic_message || '结果已失效或无法确认更新时间，请等待新的分析结果。'
  return { ...item, value: null, display_value: '', raw_text: '', ocr_text: '', fields: {},
    state: 'stale', state_label: '结果已失效', is_abnormal: false, confirmed: false,
    confirmation_count: 0, duration_confirmed: false, abnormal_duration_seconds: 0,
    rule_id: '', rule_name: '', rule_message: '', alarm_category: '', severity: 'warning',
    quality_ok: false, quality_status: 'stale', recognition_available: false,
    quality_score: null, pointer_angle: null, pointer_confidence: null,
    meter_reference_value: null, meter_last_good_value: null,
    roi_freshness: item.roi_freshness === 'fresh' ? 'stale' : item.roi_freshness || 'unverified',
    roi_result_age_seconds: ageKnown ? age + Math.max(0, elapsedSeconds) : null,
    diagnostic_message: diagnostic }
}
