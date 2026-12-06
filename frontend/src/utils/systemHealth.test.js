import test from 'node:test'
import assert from 'node:assert/strict'

import {
  buildHealthRows,
  buildOpsHealthBlockingRows,
  buildOpsHealthComponentRows,
  buildProductionReleaseRows,
  formatOpsHealthRefreshJobStatus,
  getOpsHealthRefreshJobTagType,
  getReadinessPayloadFromError,
  hasHealthBlockingIssues,
  hasOpsHealthBlockingIssues,
  hasProductionReleaseBlockingIssues
} from './systemHealth.js'

test('buildHealthRows exposes delivery checks for health page', () => {
  const rows = buildHealthRows({
    checks: {
      model_exists: true,
      model_path: 'C:/monitor/assets/models/yolov8n.pt',
      frontend_built: true,
      frontend_build_current: true,
      websocket_runtime_supported: true,
      websocket_runtime_provider: 'websockets',
      fire_smoke_detection_requested: true,
      fire_smoke_runtime_ready: true,
      fire_smoke_model_path: 'C:/monitor/assets/models/fire-smoke.pt',
      auth_enabled: true,
      disk_free_gb: 120.5,
      disk_free_warning_gb: 5,
      backup_path_writable: true,
      backup_path: 'C:/monitor/backups',
      runtime_backup_available: true,
      runtime_backup_manifest_ok: true,
      runtime_backup_ready: true,
      runtime_backup_age_hours: 2.5,
      runtime_backup_fresh_7d: true,
      runtime_backup_config_included: true,
      runtime_backup_database_included: true,
      runtime_backup_model_included: true,
      runtime_backup_frontend_included: true
    }
  })

  assert.deepEqual(rows.map(row => row.key), [
    'model_exists',
    'fire_smoke_runtime_ready',
    'frontend_build_current',
    'websocket_runtime_supported',
    'auth_enabled',
    'disk_free',
    'backup_path_writable',
    'runtime_backup_available'
  ])
  assert.equal(rows.every(row => row.ok), true)
  assert.equal(rows.find(row => row.key === 'disk_free').value, '120.5 GB')
  assert.equal(rows.find(row => row.key === 'fire_smoke_runtime_ready').value, 'C:/monitor/assets/models/fire-smoke.pt')
  assert.equal(rows.find(row => row.key === 'runtime_backup_available').value, '可用 / 7 天内 / 2.5 小时前 / 配置/数据库/模型/前端')
})

test('buildHealthRows warns when fire smoke cameras lack a dedicated model', () => {
  const rows = buildHealthRows({
    checks: {
      model_exists: true,
      frontend_built: true,
      frontend_build_current: true,
      websocket_runtime_supported: true,
      auth_enabled: true,
      disk_free_gb: 20,
      disk_free_warning_gb: 5,
      backup_path_writable: true,
      fire_smoke_detection_requested: true,
      fire_smoke_runtime_ready: false,
      fire_smoke_camera_count: 2,
      fire_smoke_model_path: ''
    }
  })

  const row = rows.find(item => item.key === 'fire_smoke_runtime_ready')

  assert.equal(row.ok, false)
  assert.equal(row.value, '2 台摄像机需要火烟专项模型')
})

test('hasHealthBlockingIssues reports readiness issue state', () => {
  assert.equal(hasHealthBlockingIssues({ issues: [] }), false)
  assert.equal(hasHealthBlockingIssues({ issues: [{ check: 'model_exists' }] }), true)
})

test('buildProductionReleaseRows exposes formal release checks', () => {
  const rows = buildProductionReleaseRows({
    checks: {
      preflight_ready: true,
      active_stage: 'pilot',
      active_stage_is_production: false,
      production_activation_ready: true,
      production_activation_block_text: '',
      field_replay_report_exists: true,
      field_replay_report_path: 'C:/logs/replay.json',
      field_coverage_report_exists: true,
      field_coverage_report_path: 'C:/logs/coverage.json',
      external_roi_compare_report_exists: true,
      external_roi_compare_ok: true,
      external_roi_compare_total: 3,
      external_roi_compare_failed: 0,
      external_roi_compare_local_enabled: false,
      external_roi_compare_local_quality_gate_enabled: false,
      external_roi_compare_local_quality_gate_ready: false,
      database_backend: 'postgresql',
      postgresql_live_check_requested: true,
      postgresql_live_check_ok: true,
      postgresql_runtime_smoke_report_exists: true,
      postgresql_runtime_smoke_ok: true,
      postgresql_runtime_smoke_checked_count: 8,
      postgresql_runtime_smoke_missing_tables: [],
      postgresql_migration_manifest_exists: true,
      postgresql_migration_exported_table_count: 8,
      postgresql_migration_missing_tables: [],
      gateway_protocol_plugin_configured: true,
      gateway_protocol_plugin_ok: true,
      gateway_protocol_plugin_manifest_count: 2,
      gateway_protocol_plugin_descriptor_count: 2,
      alarm_closure_stats_available: true,
      alarm_reviewed_total: 5,
      alarm_false_positive_total: 1,
      alarm_evidence_total: 4,
      rollback_candidate_available: false
    }
  })

  assert.deepEqual(rows.map(row => row.key), [
    'preflight_ready',
    'active_stage_is_production',
    'production_activation_ready',
    'field_replay_report_exists',
    'field_coverage_report_exists',
    'external_roi_compare_report_exists',
    'external_roi_compare_local_quality_gate_ready',
    'external_roi_compare_local_coverage_rate',
    'external_roi_compare_local_agreement_rate',
    'postgresql_live_check_ok',
    'postgresql_runtime_smoke_ok',
    'postgresql_migration_manifest_exists',
    'gateway_protocol_plugin_ok',
    'alarm_closure_stats_available',
    'rollback_candidate_available'
  ])
  assert.equal(rows.find(row => row.key === 'active_stage_is_production').ok, false)
  assert.equal(rows.find(row => row.key === 'active_stage_is_production').value, 'pilot')
  assert.equal(rows.find(row => row.key === 'production_activation_ready').value, '达标')
  assert.equal(rows.find(row => row.key === 'external_roi_compare_report_exists').value, '通过 / 样本 3 / 失败 0 / 未含本地对比 / 门禁未启用')
  assert.equal(rows.find(row => row.key === 'external_roi_compare_local_quality_gate_ready').value, '未启用')
  assert.equal(rows.find(row => row.key === 'external_roi_compare_local_coverage_rate').value, '-')
  assert.equal(rows.find(row => row.key === 'external_roi_compare_local_agreement_rate').value, '-')
  assert.equal(rows.find(row => row.key === 'postgresql_live_check_ok').value, '通过')
  assert.equal(rows.find(row => row.key === 'postgresql_runtime_smoke_ok').value, '通过 / 8 张表')
  assert.equal(rows.find(row => row.key === 'postgresql_migration_manifest_exists').value, '已归档 / 8 张表')
  assert.equal(rows.find(row => row.key === 'gateway_protocol_plugin_ok').value, '通过 / manifest 2 / descriptor 2')
  assert.equal(rows.find(row => row.key === 'alarm_closure_stats_available').value, '复核 5 / 证据 4 / 误报 1')
  assert.equal(rows.find(row => row.key === 'rollback_candidate_available').value, '暂无回滚候选')
})

test('hasProductionReleaseBlockingIssues reports formal release blockers', () => {
  assert.equal(hasProductionReleaseBlockingIssues({ issues: [] }), false)
  assert.equal(hasProductionReleaseBlockingIssues({ issues: [{ check: 'active_stage_is_production' }] }), true)
})

test('buildOpsHealthComponentRows exposes summarized operations gates', () => {
  const rows = buildOpsHealthComponentRows({
    ready: false,
    components: [
      {
        id: 'release_regression',
        label: 'Release regression',
        status: 'pass',
        detail: 'pass=5, fail=0',
        metrics: { checked_at: '2026-07-13T00:00:00+00:00' }
      },
      {
        id: 'postgresql_cutover_drill',
        label: 'PostgreSQL cutover drill',
        status: 'missing',
        path: ''
      }
    ],
    blocking: [{ id: 'postgresql_cutover_drill' }]
  })

  assert.deepEqual(rows.map(row => row.key), ['release_regression', 'postgresql_cutover_drill'])
  assert.equal(rows[0].ok, true)
  assert.equal(rows[0].tagType, 'success')
  assert.equal(rows[1].ok, false)
  assert.equal(rows[1].tagType, 'danger')
  assert.equal(hasOpsHealthBlockingIssues({ ready: true, blocking: [] }), false)
  assert.equal(hasOpsHealthBlockingIssues({ ready: false, blocking: [{ id: 'x' }] }), true)
})

test('buildOpsHealthBlockingRows attaches component details to blocking items', () => {
  const rows = buildOpsHealthBlockingRows({
    components: [
      {
        id: 'postgresql_cutover_drill',
        label: 'PostgreSQL cutover drill',
        status: 'missing',
        detail: 'report missing',
        path: 'C:/logs/postgresql-cutover-drill.json'
      }
    ],
    blocking: [{ id: 'postgresql_cutover_drill', message: 'missing evidence' }]
  })

  assert.equal(rows.length, 1)
  assert.equal(rows[0].label, 'PostgreSQL cutover drill')
  assert.equal(rows[0].status, 'missing')
  assert.equal(rows[0].message, 'missing evidence')
  assert.equal(rows[0].path, 'C:/logs/postgresql-cutover-drill.json')
})

test('ops health refresh job helpers expose display state', () => {
  assert.equal(formatOpsHealthRefreshJobStatus({ status: 'queued' }), '排队中')
  assert.equal(formatOpsHealthRefreshJobStatus({ status: 'running' }), '执行中')
  assert.equal(formatOpsHealthRefreshJobStatus({ status: 'cancelling' }), '取消中')
  assert.equal(formatOpsHealthRefreshJobStatus({ status: 'cancelled' }), '已取消')
  assert.equal(formatOpsHealthRefreshJobStatus({ status: 'succeeded' }), '已完成')
  assert.equal(formatOpsHealthRefreshJobStatus({ status: 'failed' }), '失败')
  assert.equal(getOpsHealthRefreshJobTagType({ status: 'succeeded' }), 'success')
  assert.equal(getOpsHealthRefreshJobTagType({ status: 'failed' }), 'danger')
  assert.equal(getOpsHealthRefreshJobTagType({ status: 'running' }), 'warning')
  assert.equal(getOpsHealthRefreshJobTagType({ status: 'cancelling' }), 'warning')
  assert.equal(getOpsHealthRefreshJobTagType({ status: 'cancelled' }), 'info')
})

test('getReadinessPayloadFromError keeps readiness details from a 503 response', () => {
  const payload = {
    ready: false,
    checks: {
      model_exists: false
    },
    issues: [
      {
        check: 'model_exists',
        message: 'Model file is missing.'
      }
    ],
    checked_at: '2026-05-06T10:00:00'
  }

  assert.deepEqual(
    getReadinessPayloadFromError({
      response: {
        status: 503,
        data: payload
      }
    }),
    payload
  )
})

test('getReadinessPayloadFromError ignores non-readiness API errors', () => {
  assert.equal(
    getReadinessPayloadFromError({
      response: {
        status: 500,
        data: {
          detail: 'boom'
        }
      }
    }),
    null
  )
})
