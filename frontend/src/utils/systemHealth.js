export function buildHealthRows(readiness = {}) {
  const checks = readiness.checks || {}
  return [
    {
      key: 'model_exists',
      label: '模型文件',
      ok: Boolean(checks.model_exists),
      value: checks.model_path || '-'
    },
    {
      key: 'fire_smoke_runtime_ready',
      label: '火烟识别',
      ok: Boolean(checks.fire_smoke_runtime_ready ?? true),
      value: getFireSmokeRuntimeValue(checks)
    },
    {
      key: 'frontend_build_current',
      label: '前端构建',
      ok: Boolean(checks.frontend_built && checks.frontend_build_current),
      value: checks.frontend_build_current ? '最新' : '需要重新构建'
    },
    {
      key: 'websocket_runtime_supported',
      label: 'WebSocket',
      ok: Boolean(checks.websocket_runtime_supported),
      value: checks.websocket_runtime_provider || '-'
    },
    {
      key: 'auth_enabled',
      label: '认证',
      ok: Boolean(checks.auth_enabled),
      value: checks.auth_enabled ? '已开启' : '未开启'
    },
    {
      key: 'disk_free',
      label: '磁盘空间',
      ok: Number(checks.disk_free_gb || 0) > Number(checks.disk_free_warning_gb || 0),
      value: `${Number(checks.disk_free_gb || 0).toFixed(1)} GB`
    },
    {
      key: 'backup_path_writable',
      label: '备份目录',
      ok: Boolean(checks.backup_path_writable),
      value: checks.backup_path || '-'
    },
    {
      key: 'runtime_backup_available',
      label: '最近备份',
      ok: Boolean(checks.runtime_backup_available && checks.runtime_backup_manifest_ok && checks.runtime_backup_ready),
      value: formatRuntimeBackupValue(checks)
    }
  ]
}

function formatRuntimeBackupValue(checks = {}) {
  if (!checks.runtime_backup_available) {
    return '暂无运行态备份包'
  }
  if (!checks.runtime_backup_manifest_ok) {
    return checks.runtime_backup_error || '备份 manifest 缺失或不可读'
  }
  const age = checks.runtime_backup_age_hours === null || checks.runtime_backup_age_hours === undefined
    ? '-'
    : `${Number(checks.runtime_backup_age_hours || 0).toFixed(1)} 小时前`
  const freshness = checks.runtime_backup_fresh_7d ? '7 天内' : '超过 7 天'
  const scope = [
    checks.runtime_backup_config_included ? '配置' : '',
    checks.runtime_backup_database_included ? '数据库' : '',
    checks.runtime_backup_model_included ? '模型' : '',
    checks.runtime_backup_frontend_included ? '前端' : ''
  ].filter(Boolean).join('/')
  return `${checks.runtime_backup_ready ? '可用' : '未就绪'} / ${freshness} / ${age} / ${scope || '基础包'}`
}

function getFireSmokeRuntimeValue(checks = {}) {
  if (!checks.fire_smoke_detection_requested) {
    return '未启用 fire/smoke'
  }
  if (checks.fire_smoke_runtime_ready) {
    return checks.fire_smoke_model_path || '已配置'
  }
  const count = Number(checks.fire_smoke_camera_count || 0)
  return `${count} 台摄像机需要火烟专项模型`
}

export function hasHealthBlockingIssues(readiness = {}) {
  return (readiness.issues || []).length > 0
}

export function buildProductionReleaseRows(readiness = {}) {
  const checks = readiness.checks || {}
  return [
    {
      key: 'preflight_ready',
      label: '交付预检',
      ok: Boolean(checks.preflight_ready),
      value: checks.preflight_ready ? '通过' : '未通过'
    },
    {
      key: 'active_stage_is_production',
      label: '正式模型阶段',
      ok: Boolean(checks.active_stage_is_production),
      value: checks.active_stage || '-'
    },
    {
      key: 'production_activation_ready',
      label: '模型注册门槛',
      ok: Boolean(checks.production_activation_ready),
      value: checks.production_activation_ready ? '达标' : (checks.production_activation_block_text || '未达标')
    },
    {
      key: 'field_replay_report_exists',
      label: '现场回放证据',
      ok: Boolean(checks.field_replay_report_exists),
      value: checks.field_replay_report_path || '-'
    },
    {
      key: 'field_coverage_report_exists',
      label: '样本覆盖证据',
      ok: Boolean(checks.field_coverage_report_exists),
      value: checks.field_coverage_report_path || '-'
    },
    {
      key: 'external_roi_compare_report_exists',
      label: '外部 ROI 对比',
      ok: Boolean(checks.external_roi_compare_report_exists && checks.external_roi_compare_ok),
      value: formatExternalRoiCompareValue(checks)
    },
    {
      key: 'external_roi_compare_local_quality_gate_ready',
      label: '本地对比门禁',
      ok: Boolean(!checks.external_roi_compare_local_quality_gate_enabled || checks.external_roi_compare_local_quality_gate_ready),
      value: formatLocalCompareGateValue(checks)
    },
    {
      key: 'external_roi_compare_local_coverage_rate',
      label: '本地对比覆盖',
      ok: Boolean(!checks.external_roi_compare_local_quality_gate_enabled || Number(checks.external_roi_compare_local_coverage_rate || 0) >= 1),
      value: formatLocalCompareRateValue(
        checks.external_roi_compare_local_total,
        checks.external_roi_compare_total,
        checks.external_roi_compare_local_quality_gate_enabled
      )
    },
    {
      key: 'external_roi_compare_local_agreement_rate',
      label: '本地对比一致',
      ok: Boolean(!checks.external_roi_compare_local_quality_gate_enabled || Number(checks.external_roi_compare_local_agreement_rate || 0) >= 1),
      value: formatLocalCompareRateValue(
        checks.external_roi_compare_local_agreement,
        checks.external_roi_compare_local_total,
        checks.external_roi_compare_local_quality_gate_enabled
      )
    },
    {
      key: 'postgresql_live_check_ok',
      label: 'PostgreSQL 实测',
      ok: Boolean(checks.database_backend !== 'postgresql' || (checks.postgresql_live_check_requested && checks.postgresql_live_check_ok)),
      value: formatPostgresqlLiveCheckValue(checks)
    },
    {
      key: 'postgresql_runtime_smoke_ok',
      label: 'PostgreSQL CRUD',
      ok: Boolean(checks.database_backend !== 'postgresql' || (checks.postgresql_runtime_smoke_report_exists && checks.postgresql_runtime_smoke_ok && !checks.postgresql_runtime_smoke_missing_tables?.length)),
      value: formatPostgresqlSmokeValue(checks)
    },
    {
      key: 'postgresql_migration_manifest_exists',
      label: 'PostgreSQL 迁移',
      ok: Boolean(checks.database_backend !== 'postgresql' || (checks.postgresql_migration_manifest_exists && !checks.postgresql_migration_missing_tables?.length)),
      value: formatPostgresqlMigrationValue(checks)
    },
    {
      key: 'gateway_protocol_plugin_ok',
      label: '协议插件包',
      ok: Boolean(!checks.gateway_protocol_plugin_configured || checks.gateway_protocol_plugin_ok),
      value: formatGatewayPluginValue(checks)
    },
    {
      key: 'alarm_closure_stats_available',
      label: '告警闭环统计',
      ok: Boolean(checks.alarm_closure_stats_available),
      value: formatAlarmClosureStatsValue(checks)
    },
    {
      key: 'rollback_candidate_available',
      label: '回滚候选',
      ok: Boolean(checks.rollback_candidate_available),
      value: checks.rollback_candidate_available ? '可回滚' : '暂无回滚候选'
    }
  ]
}

function formatExternalRoiCompareValue(checks = {}) {
  if (!checks.external_roi_compare_report_exists) {
    return '暂无对比报告'
  }
  const status = checks.external_roi_compare_ok ? '通过' : '未通过'
  const total = Number(checks.external_roi_compare_total || 0)
  const failed = Number(checks.external_roi_compare_failed || 0)
  const local = checks.external_roi_compare_local_enabled
    ? `含本地对比 ${formatLocalCompareRateValue(
        checks.external_roi_compare_local_total,
        checks.external_roi_compare_total,
        checks.external_roi_compare_local_quality_gate_enabled
      )}`
    : '未含本地对比'
  const gate = checks.external_roi_compare_local_quality_gate_enabled
    ? (checks.external_roi_compare_local_quality_gate_ready ? '门禁通过' : '门禁未通过')
    : '门禁未启用'
  return `${status} / 样本 ${total} / 失败 ${failed} / ${local} / ${gate}`
}

function formatLocalCompareGateValue(checks = {}) {
  if (!checks.external_roi_compare_local_quality_gate_enabled) {
    return '未启用'
  }
  return checks.external_roi_compare_local_quality_gate_ready ? '通过' : '未通过'
}

function formatLocalCompareRateValue(count, total, enabled) {
  if (!enabled) {
    return '-'
  }
  const denominator = Number(total || 0)
  if (denominator <= 0) {
    return '-'
  }
  const numerator = Number(count || 0)
  const percent = ((numerator / denominator) * 100).toFixed(1)
  return `${numerator}/${denominator} (${percent}%)`
}

function formatPostgresqlLiveCheckValue(checks = {}) {
  if (checks.database_backend !== 'postgresql') {
    return `当前 ${checks.database_backend || 'sqlite'}`
  }
  if (!checks.postgresql_live_check_requested) {
    return '未请求 live smoke'
  }
  return checks.postgresql_live_check_ok ? '通过' : '未通过'
}

function formatPostgresqlSmokeValue(checks = {}) {
  if (checks.database_backend !== 'postgresql') {
    return `当前 ${checks.database_backend || 'sqlite'}`
  }
  if (!checks.postgresql_runtime_smoke_report_exists) {
    return '未生成 smoke 报告'
  }
  if (!checks.postgresql_runtime_smoke_ok) {
    return '未通过'
  }
  const count = Number(checks.postgresql_runtime_smoke_checked_count || 0)
  const missing = Array.isArray(checks.postgresql_runtime_smoke_missing_tables) ? checks.postgresql_runtime_smoke_missing_tables : []
  if (missing.length > 0) {
    return `缺表 ${missing.join(', ')}`
  }
  return `通过 / ${count} 张表`
}

function formatPostgresqlMigrationValue(checks = {}) {
  if (checks.database_backend !== 'postgresql') {
    return `当前 ${checks.database_backend || 'sqlite'}`
  }
  if (!checks.postgresql_migration_manifest_exists) {
    return '未生成迁移 manifest'
  }
  const missing = Array.isArray(checks.postgresql_migration_missing_tables) ? checks.postgresql_migration_missing_tables : []
  if (missing.length > 0) {
    return `缺表 ${missing.join(', ')}`
  }
  const count = Number(checks.postgresql_migration_exported_table_count || 0)
  return `已归档 / ${count} 张表`
}

function formatGatewayPluginValue(checks = {}) {
  if (!checks.gateway_protocol_plugin_configured) {
    return '未配置插件目录'
  }
  const status = checks.gateway_protocol_plugin_ok ? '通过' : '未通过'
  const manifests = Number(checks.gateway_protocol_plugin_manifest_count || 0)
  const descriptors = Number(checks.gateway_protocol_plugin_descriptor_count || 0)
  return `${status} / manifest ${manifests} / descriptor ${descriptors}`
}

function formatAlarmClosureStatsValue(checks = {}) {
  if (!checks.alarm_closure_stats_available) {
    return checks.alarm_closure_stats_reason || '暂无闭环统计'
  }
  const reviewed = Number(checks.alarm_reviewed_total || 0)
  const evidence = Number(checks.alarm_evidence_total || 0)
  const falsePositive = Number(checks.alarm_false_positive_total || 0)
  return `复核 ${reviewed} / 证据 ${evidence} / 误报 ${falsePositive}`
}

export function hasProductionReleaseBlockingIssues(readiness = {}) {
  return (readiness.issues || []).length > 0
}

export function hasOpsHealthBlockingIssues(summary = {}) {
  return !summary.ready || (summary.blocking || []).length > 0
}

export function buildOpsHealthComponentRows(summary = {}) {
  return (Array.isArray(summary.components) ? summary.components : []).map((component) => ({
    key: component.id || component.label || '',
    label: component.label || component.id || '-',
    status: component.status || 'missing',
    ok: component.status === 'pass',
    tagType: getOpsHealthTagType(component.status),
    value: component.detail || component.path || '-',
    path: component.path || '',
    checkedAt: component.metrics?.checked_at || ''
  }))
}

export function buildOpsHealthBlockingRows(summary = {}) {
  const components = new Map(
    (Array.isArray(summary.components) ? summary.components : [])
      .map((component) => [component.id || component.label || '', component])
  )
  return (Array.isArray(summary.blocking) ? summary.blocking : []).map((item, index) => {
    const key = item.id || item.check || item.component || `blocking-${index}`
    const component = components.get(key) || {}
    return {
      key,
      label: item.label || component.label || key || '-',
      status: item.status || component.status || 'blocking',
      message: item.message || item.detail || component.detail || component.path || '-',
      path: item.path || component.path || ''
    }
  })
}

export function formatOpsHealthRefreshJobStatus(job = {}) {
  const status = job.status || ''
  if (status === 'queued') {
    return '排队中'
  }
  if (status === 'running') {
    return '执行中'
  }
  if (status === 'cancelling') {
    return '取消中'
  }
  if (status === 'cancelled') {
    return '已取消'
  }
  if (status === 'succeeded') {
    return '已完成'
  }
  if (status === 'failed') {
    return '失败'
  }
  return status || '-'
}

export function getOpsHealthRefreshJobTagType(job = {}) {
  if (job.status === 'succeeded') {
    return 'success'
  }
  if (job.status === 'failed') {
    return 'danger'
  }
  if (job.status === 'running' || job.status === 'queued' || job.status === 'cancelling') {
    return 'warning'
  }
  return 'info'
}

function getOpsHealthTagType(status) {
  if (status === 'pass') {
    return 'success'
  }
  if (status === 'warn') {
    return 'warning'
  }
  return 'danger'
}

export function getReadinessPayloadFromError(error) {
  const payload = error?.response?.data
  if (!payload || typeof payload !== 'object') {
    return null
  }

  if (typeof payload.ready !== 'boolean') {
    return null
  }

  if (typeof payload.checks !== 'object' || payload.checks === null) {
    return null
  }

  if (!Array.isArray(payload.issues)) {
    return null
  }

  return payload
}
