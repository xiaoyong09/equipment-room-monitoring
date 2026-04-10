const DEFAULT_ALARM_SNAPSHOT_DIR = './data/alarm_snapshots'
const DEFAULT_RULE_DUE_MINUTES = 30
const DEFAULT_RULE_PRIORITY = 'warning'

function normalizeText(value) {
  return String(value || '').trim()
}

function normalizeEnabled(value, defaultValue = true) {
  if (value === undefined || value === null) {
    return defaultValue
  }
  if (typeof value === 'boolean') {
    return value
  }
  if (typeof value === 'number') {
    return value !== 0
  }
  return !['', '0', 'false', 'no', 'off'].includes(String(value).trim().toLowerCase())
}

function normalizeDueMinutes(value) {
  if (value === '' || value === undefined || value === null) {
    return DEFAULT_RULE_DUE_MINUTES
  }
  const parsed = Number(value)
  return Number.isFinite(parsed) ? Math.trunc(parsed) : DEFAULT_RULE_DUE_MINUTES
}

function normalizeContactIds(value) {
  const rawItems = Array.isArray(value) ? value : value ? [value] : []
  const normalized = []
  for (const item of rawItems) {
    const contactId = normalizeText(item)
    if (contactId && !normalized.includes(contactId)) {
      normalized.push(contactId)
    }
  }
  return normalized
}

function isBlankAlarmContact(contact = {}) {
  return !normalizeText(contact.id)
    && !normalizeText(contact.name)
    && !normalizeText(contact.role)
    && !normalizeText(contact.webhook_url)
    && !normalizeText(contact.wechat_openid)
}

function isBlankDispatchRule(rule = {}) {
  return !normalizeText(rule.id)
    && !normalizeText(rule.name)
    && !normalizeText(rule.alarm_type)
    && !normalizeText(rule.room)
    && !normalizeText(rule.source_type)
    && normalizeContactIds(rule.contact_ids).length === 0
}

export function createEmptyAlarmContact() {
  return {
    id: '',
    name: '',
    role: '',
    webhook_url: '',
    wechat_openid: '',
    enabled: true
  }
}

export function createEmptyDispatchRule() {
  return {
    id: '',
    name: '',
    alarm_type: '',
    room: '',
    source_type: '',
    contact_ids: [],
    priority: DEFAULT_RULE_PRIORITY,
    due_minutes: DEFAULT_RULE_DUE_MINUTES,
    enabled: true
  }
}

export function normalizeAlarmContacts(items = []) {
  return (Array.isArray(items) ? items : [])
    .map((item) => ({
      id: normalizeText(item?.id),
      name: normalizeText(item?.name),
      role: normalizeText(item?.role),
      webhook_url: normalizeText(item?.webhook_url),
      wechat_openid: normalizeText(item?.wechat_openid),
      enabled: normalizeEnabled(item?.enabled, true)
    }))
    .filter((item) => !isBlankAlarmContact(item))
}

export function normalizeAlarmDispatchRules(items = []) {
  return (Array.isArray(items) ? items : [])
    .map((item) => ({
      id: normalizeText(item?.id),
      name: normalizeText(item?.name),
      alarm_type: normalizeText(item?.alarm_type),
      room: normalizeText(item?.room),
      source_type: normalizeText(item?.source_type),
      contact_ids: normalizeContactIds(item?.contact_ids),
      priority: normalizeText(item?.priority) || DEFAULT_RULE_PRIORITY,
      due_minutes: normalizeDueMinutes(item?.due_minutes),
      enabled: normalizeEnabled(item?.enabled, true)
    }))
    .filter((item) => !isBlankDispatchRule(item))
}

export function buildAlarmDispatchConfigPatch(config = {}) {
  return {
    alarm_snapshot_dir: normalizeText(config.alarm_snapshot_dir) || DEFAULT_ALARM_SNAPSHOT_DIR,
    alarm_contacts: normalizeAlarmContacts(config.alarm_contacts),
    alarm_dispatch_rules: normalizeAlarmDispatchRules(config.alarm_dispatch_rules)
  }
}

export function validateAlarmDispatchConfig(config = {}) {
  const contacts = normalizeAlarmContacts(config.alarm_contacts)
  const rules = normalizeAlarmDispatchRules(config.alarm_dispatch_rules)
  const seenContactIds = new Set()
  const enabledContactIds = new Set()

  for (const contact of contacts) {
    if (!contact.id) {
      throw new Error('Alarm contact ID is required.')
    }
    if (seenContactIds.has(contact.id)) {
      throw new Error(`Duplicate alarm contact ID: ${contact.id}`)
    }
    seenContactIds.add(contact.id)
    if (contact.enabled) {
      if (!contact.webhook_url) {
        throw new Error(`Enabled contact "${contact.id}" requires a webhook URL.`)
      }
      enabledContactIds.add(contact.id)
    }
  }

  const seenRuleIds = new Set()
  for (const rule of rules) {
    if (!rule.id) {
      throw new Error('Alarm dispatch rule ID is required.')
    }
    if (seenRuleIds.has(rule.id)) {
      throw new Error(`Duplicate alarm dispatch rule ID: ${rule.id}`)
    }
    seenRuleIds.add(rule.id)

    if (!rule.enabled) {
      continue
    }
    if (rule.due_minutes < 1) {
      throw new Error(`Alarm dispatch rule "${rule.id}" requires due_minutes >= 1.`)
    }
    if (!rule.contact_ids.length) {
      throw new Error(`Alarm dispatch rule "${rule.id}" requires at least one contact.`)
    }
    const unavailableContacts = rule.contact_ids.filter((contactId) => !enabledContactIds.has(contactId))
    if (unavailableContacts.length) {
      throw new Error(`Alarm dispatch rule "${rule.id}" references unavailable contacts: ${unavailableContacts.join(', ')}`)
    }
  }
}
