import assert from 'node:assert/strict'
import test from 'node:test'

import {
  buildAlarmDispatchConfigPatch,
  createEmptyAlarmContact,
  createEmptyDispatchRule,
  validateAlarmDispatchConfig
} from './alarmDispatchConfig.js'

test('buildAlarmDispatchConfigPatch trims, dedupes, defaults, and drops blank draft rows', () => {
  const patch = buildAlarmDispatchConfigPatch({
    alarm_snapshot_dir: '  ./custom/snapshots  ',
    alarm_contacts: [
      {
        id: ' ops-lead ',
        name: ' Ops Lead ',
        role: ' oncall ',
        webhook_url: ' https://callbacks.example.com/ops-lead ',
        wechat_openid: ' openid-ops-lead ',
        enabled: true
      },
      createEmptyAlarmContact()
    ],
    alarm_dispatch_rules: [
      {
        id: ' temp-high-a01 ',
        name: ' Temp High A01 ',
        alarm_type: ' temp_high ',
        room: ' A01 ',
        source_type: ' sensor ',
        contact_ids: [' ops-lead ', '', 'ops-lead'],
        priority: ' critical ',
        due_minutes: '15',
        enabled: true
      },
      createEmptyDispatchRule()
    ]
  })

  assert.equal(patch.alarm_snapshot_dir, './custom/snapshots')
  assert.deepEqual(patch.alarm_contacts, [
    {
      id: 'ops-lead',
      name: 'Ops Lead',
      role: 'oncall',
      webhook_url: 'https://callbacks.example.com/ops-lead',
      wechat_openid: 'openid-ops-lead',
      enabled: true
    }
  ])
  assert.deepEqual(patch.alarm_dispatch_rules, [
    {
      id: 'temp-high-a01',
      name: 'Temp High A01',
      alarm_type: 'temp_high',
      room: 'A01',
      source_type: 'sensor',
      contact_ids: ['ops-lead'],
      priority: 'critical',
      due_minutes: 15,
      enabled: true
    }
  ])
})

test('validateAlarmDispatchConfig rejects duplicate contacts and enabled contacts without webhooks', () => {
  assert.throws(
    () => validateAlarmDispatchConfig({
      alarm_contacts: [
        {
          id: 'ops-lead',
          name: 'Ops Lead',
          webhook_url: 'https://callbacks.example.com/ops-lead',
          enabled: true
        },
        {
          id: 'ops-lead',
          name: 'Ops Backup',
          webhook_url: '',
          enabled: true
        }
      ],
      alarm_dispatch_rules: []
    }),
    /duplicate alarm contact id/i
  )

  assert.throws(
    () => validateAlarmDispatchConfig({
      alarm_contacts: [
        {
          id: 'ops-lead',
          name: 'Ops Lead',
          webhook_url: '',
          enabled: true
        }
      ],
      alarm_dispatch_rules: []
    }),
    /webhook/i
  )
})

test('validateAlarmDispatchConfig rejects enabled rules without valid contact targets', () => {
  assert.throws(
    () => validateAlarmDispatchConfig({
      alarm_contacts: [
        {
          id: 'ops-lead',
          name: 'Ops Lead',
          webhook_url: 'https://callbacks.example.com/ops-lead',
          enabled: true
        },
        {
          id: 'standby',
          name: 'Standby',
          webhook_url: 'https://callbacks.example.com/standby',
          enabled: false
        }
      ],
      alarm_dispatch_rules: [
        {
          id: 'temp-high-a01',
          name: 'Temp High A01',
          contact_ids: [],
          due_minutes: 30,
          enabled: true
        }
      ]
    }),
    /at least one contact/i
  )

  assert.throws(
    () => validateAlarmDispatchConfig({
      alarm_contacts: [
        {
          id: 'standby',
          name: 'Standby',
          webhook_url: 'https://callbacks.example.com/standby',
          enabled: false
        }
      ],
      alarm_dispatch_rules: [
        {
          id: 'temp-high-a01',
          name: 'Temp High A01',
          contact_ids: ['standby'],
          due_minutes: 30,
          enabled: true
        }
      ]
    }),
    /unavailable contacts/i
  )

  assert.throws(
    () => validateAlarmDispatchConfig({
      alarm_contacts: [
        {
          id: 'ops-lead',
          name: 'Ops Lead',
          webhook_url: 'https://callbacks.example.com/ops-lead',
          enabled: true
        }
      ],
      alarm_dispatch_rules: [
        {
          id: 'temp-high-a01',
          name: 'Temp High A01',
          contact_ids: ['ops-lead'],
          due_minutes: 0,
          enabled: true
        }
      ]
    }),
    /due_minutes/i
  )
})
