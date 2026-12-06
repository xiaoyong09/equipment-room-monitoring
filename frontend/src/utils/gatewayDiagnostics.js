function normalizeText(value) {
  return typeof value === 'string' ? value.trim() : ''
}

function isPollingSupported(descriptor = {}) {
  return Boolean(descriptor?.polling_supported)
}

function normalizeGatewayId(gateway = {}) {
  return normalizeText(gateway?.id) || 'gateway-id'
}

function buildDiagnostic(status, dataReady, severity, summary, detail) {
  return {
    status,
    dataReady,
    severity,
    summary,
    detail
  }
}

function buildHttpJsonSamplePayload(gateway = {}) {
  const gatewayId = normalizeGatewayId(gateway)
  const room = normalizeText(gateway?.room) || 'A01'

  return {
    reported_at: '2026-05-08T10:00:00+08:00',
    sensors: [
      {
        device_serial: `${gatewayId}-TEMP-01`,
        name: 'Gateway Sample Temperature',
        sensor_type: 'temperature',
        value: 26.5,
        unit: 'C',
        room,
        location: 'Gateway sample point'
      }
    ]
  }
}

function buildModbusRegisterSamplePayload(gateway = {}) {
  const registerMap = Array.isArray(gateway?.protocol_config?.register_map)
    ? gateway.protocol_config.register_map
    : []
  const registers = {}

  for (const item of registerMap) {
    const register = normalizeText(item?.register)
    if (register) {
      registers[register] = 265
    }
  }

  if (Object.keys(registers).length === 0) {
    registers['40001'] = 265
  }

  return {
    reported_at: '2026-05-08T10:00:00+08:00',
    registers
  }
}

function joinBaseUrlAndEndpoint(baseUrl, endpoint) {
  const normalizedBaseUrl = normalizeText(baseUrl).replace(/\/+$/, '')
  const normalizedEndpoint = normalizeText(endpoint) || '/'

  if (!normalizedBaseUrl) {
    return normalizedEndpoint
  }

  const endpointPath = normalizedEndpoint.startsWith('/') ? normalizedEndpoint : `/${normalizedEndpoint}`
  return `${normalizedBaseUrl}${endpointPath}`
}

export function buildGatewayIngestSample(gateway = {}, descriptor = {}) {
  const gatewayId = normalizeGatewayId(gateway)
  const protocolType = normalizeText(gateway?.protocol_type || descriptor?.key).toLowerCase()
  const isModbus = protocolType === 'modbus-tcp'

  return {
    method: 'POST',
    endpoint: `/api/gateways/${gatewayId}/ingest`,
    payload: isModbus ? buildModbusRegisterSamplePayload(gateway) : buildHttpJsonSamplePayload(gateway),
    guidance: isModbus
      ? 'Use this payload to simulate decoded Modbus register data. In the field, run an active poll test once register_map is confirmed.'
      : 'Use this payload to simulate a passive HTTP JSON gateway pushing sensor data into the system.'
  }
}

export function formatGatewayIngestSampleCurl(sample = {}, options = {}) {
  const method = normalizeText(sample?.method).toUpperCase() || 'POST'
  const url = joinBaseUrlAndEndpoint(options?.baseUrl, sample?.endpoint)
  const payloadText = JSON.stringify(sample?.payload ?? {})
  const powershellPayload = payloadText.replace(/'/g, "''")

  return `curl.exe -X ${method} "${url}" -H "Content-Type: application/json" --data-raw '${powershellPayload}'`
}

export function buildGatewayCollectionDiagnostic(gateway = {}, descriptor = {}) {
  const pollingSupported = isPollingSupported(descriptor)
  const hasHeartbeat = Boolean(gateway?.last_seen)
  const hasPoll = Boolean(gateway?.last_poll_at)
  const pollStatus = normalizeText(gateway?.last_poll_status).toLowerCase()
  const pollMessage = normalizeText(gateway?.last_poll_message)
  const consecutiveFailures = Math.max(0, Number(gateway?.consecutive_poll_failures || 0))

  if (!pollingSupported) {
    if (hasHeartbeat) {
      return buildDiagnostic(
        'heartbeat_only',
        false,
        'warning',
        'Gateway heartbeat is online, but sensor data is not confirmed yet.',
        'Heartbeat alone does not prove live sensor values. Confirm active reporting from the device, or switch to a polling protocol with a validated register map.'
      )
    }
    return buildDiagnostic(
      'no_report',
      false,
      'info',
      'No gateway heartbeat or sensor report has been received yet.',
      'Passive gateways wait for device-side reporting and cannot be verified by a local poll action alone.'
    )
  }

  if ((pollStatus === 'warning' || pollStatus === 'success') && hasPoll && /processed\s+0\s+sensor\s+reports/i.test(pollMessage)) {
    return buildDiagnostic(
      'data_missing',
      false,
      'warning',
      'Gateway is online but the latest poll returned zero sensor reports.',
      'Check register_map, active reporting mode, and field sensor addressing before treating this gateway as offline.'
    )
  }

  if (pollStatus === 'success' && hasPoll) {
    return buildDiagnostic(
      'ready',
      true,
      'success',
      'The latest sensor polling cycle succeeded.',
      pollMessage || 'Sensor values were refreshed successfully.'
    )
  }

  if (pollStatus === 'error' && hasPoll) {
    const detailParts = []
    if (pollMessage) {
      detailParts.push(`Latest error: ${pollMessage}.`)
    }
    if (consecutiveFailures > 0) {
      detailParts.push(`Consecutive failures: ${consecutiveFailures}.`)
    }
    return buildDiagnostic(
      'poll_failed',
      false,
      'danger',
      hasHeartbeat
        ? 'Gateway heartbeat is online, but the latest sensor poll failed.'
        : 'The latest sensor poll failed.',
      detailParts.join(' ').trim() || 'Check gateway power and network connectivity, then rerun the poll test.'
    )
  }

  if (hasHeartbeat) {
    return buildDiagnostic(
      'poll_pending',
      false,
      'warning',
      'Gateway heartbeat is online, but sensor data is not confirmed yet.',
      'Run a poll test and verify the gateway can read live sensor values before marking the site as data ready.'
    )
  }

  return buildDiagnostic(
    'not_checked',
    false,
    'info',
    'No gateway heartbeat or sensor poll result has been recorded yet.',
    'Check power and network status first, then run the poll test to verify live data collection.'
  )
}

export function getGatewayHeartbeatSuccessMessage() {
  return 'Gateway heartbeat was refreshed. This action does not fetch live sensor values; run a poll test or verify device-side reporting next.'
}

export function getGatewayPollSuccessMessage() {
  return 'Gateway poll completed and sensor values were refreshed.'
}
