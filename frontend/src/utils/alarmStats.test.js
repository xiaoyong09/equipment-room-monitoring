import test from 'node:test'
import assert from 'node:assert/strict'

import {
  buildAlarmEvidenceFrequencyRows,
  buildAlarmNoteTemplateUsageRows
} from './alarmStats.js'

test('buildAlarmNoteTemplateUsageRows sorts template usage by count', () => {
  const rows = buildAlarmNoteTemplateUsageRows({
    note_templates: {
      by_key: {
        power_reset: 2,
        inspect_site: 5,
        ignored_zero: 0
      }
    }
  })

  assert.deepEqual(rows, [
    { key: 'inspect_site', label: 'inspect_site', count: 5 },
    { key: 'power_reset', label: 'power_reset', count: 2 }
  ])
})

test('buildAlarmEvidenceFrequencyRows handles missing stats and applies a limit', () => {
  assert.deepEqual(buildAlarmEvidenceFrequencyRows(null), [])
  assert.deepEqual(
    buildAlarmEvidenceFrequencyRows({
      evidence: {
        by_type: {
          snapshot: 4,
          note: 1,
          photo: 3
        }
      }
    }, 2),
    [
      { key: 'snapshot', label: 'snapshot', count: 4 },
      { key: 'photo', label: 'photo', count: 3 }
    ]
  )
})
