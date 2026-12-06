export function buildAlarmNotificationSummary(notifications = []) {
  const items = Array.isArray(notifications) ? notifications.filter(item => item && typeof item === 'object') : []
  const total = items.length
  let sentTotal = 0
  let failedTotal = 0
  let skippedTotal = 0
  let retryTotal = 0
  let attemptTotal = 0

  for (const item of items) {
    const status = String(item.status || '').toLowerCase()
    if (status === 'sent') {
      sentTotal += 1
    } else if (status === 'failed') {
      failedTotal += 1
    } else if (status === 'skipped') {
      skippedTotal += 1
    }

    const attemptCount = Math.max(1, Number(item.attempt_count || 1))
    attemptTotal += attemptCount
    retryTotal += Math.max(0, attemptCount - 1)
  }

  return {
    total,
    sent_total: sentTotal,
    failed_total: failedTotal,
    skipped_total: skippedTotal,
    retry_total: retryTotal,
    attempt_total: attemptTotal,
    average_attempt_count: total ? attemptTotal / total : 0
  }
}
