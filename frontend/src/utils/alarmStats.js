function buildSortedCountRows(counts = {}, limit = 5) {
  return Object.entries(counts || {})
    .map(([key, value]) => ({
      key,
      label: key || '-',
      count: Number(value || 0)
    }))
    .filter(item => item.count > 0)
    .sort((left, right) => {
      if (right.count !== left.count) {
        return right.count - left.count
      }
      return String(left.key).localeCompare(String(right.key))
    })
    .slice(0, Math.max(0, Number(limit || 5)))
}

export function buildAlarmNoteTemplateUsageRows(stats = {}, limit = 5) {
  return buildSortedCountRows(stats?.note_templates?.by_key || {}, limit)
}

export function buildAlarmEvidenceFrequencyRows(stats = {}, limit = 5) {
  return buildSortedCountRows(stats?.evidence?.by_type || {}, limit)
}
