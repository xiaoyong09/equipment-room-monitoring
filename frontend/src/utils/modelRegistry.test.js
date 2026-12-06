import test from 'node:test'
import assert from 'node:assert/strict'

import {
  buildDatasetExportRequest,
  buildVisualModelActivationConfigPatch,
  formatModelMetricSummary,
  formatVisualModelRegistryEntries,
  formatVisualModelRegistrationGateBlockText,
  formatVisualModelRegistrationGateSummary,
  getVisualModelStageText,
  hasRollbackCandidate
} from './modelRegistry.js'

test('formatVisualModelRegistryEntries produces sorted display rows', () => {
  const entries = formatVisualModelRegistryEntries({
    active_model: 'fire-smoke-v2',
    models: {
      'fire-smoke-v1': {
        model_name: 'fire-smoke-v1',
        model_path: 'C:/models/fire-smoke-v1.pt',
        labels: ['fire', 'smoke'],
        metrics_path: '',
        stage: 'production'
      },
      'fire-smoke-v2': {
        model_name: 'fire-smoke-v2',
        model_path: 'C:/models/fire-smoke-v2.pt',
        labels: ['fire', 'smoke'],
        metrics_path: 'C:/metrics/fire-smoke-v2.json',
        metrics: {
          mAP50: 0.81,
          precision: 0.9,
          recall: 0.75
        },
        registration_gate: {
          status: 'ready',
          ready: true,
          summary: {
            evaluation_sample_count: 5,
            missing_labels: [],
            field_replay_pass_rate: 1,
            field_coverage_total_samples: 27,
            field_coverage_gap_count: 0,
            field_sample_pool_issue_count: 0
          },
          checks: []
        },
        stage: 'pilot'
      }
    }
  })

  assert.equal(entries.length, 2)
  assert.equal(entries[0].modelName, 'fire-smoke-v2')
  assert.equal(entries[0].isActive, true)
  assert.equal(entries[0].stage, 'pilot')
  assert.equal(entries[0].stageText, '试点模型')
  assert.equal(entries[0].metricSummary, 'mAP50 0.81 / precision 0.90 / recall 0.75')
  assert.equal(entries[0].registrationGateTagType, 'success')
  assert.equal(entries[0].registrationGateReady, true)
  assert.equal(entries[0].canActivateProduction, true)
  assert.equal(entries[0].registrationGateStatusText, '门槛达标')
  assert.equal(entries[0].registrationGateSummary, '门槛达标：评测样本 5 / 标签覆盖完整 / 现场回放 1.00 / 现场样本 27 / 缺口 0 / 问题 0')
  assert.equal(entries[0].registrationGateBlockText, '')
  assert.equal(entries[1].isActive, false)
  assert.equal(entries[1].canActivateProduction, false)
  assert.equal(entries[1].registrationGateBlockText, '正式激活受限：门槛证据不可用')
})

test('formatVisualModelRegistrationGateSummary handles incomplete evidence', () => {
  const gate = {
    status: 'incomplete',
    ready: false,
    summary_text: '注册门槛待补齐',
    summary: {
      evaluation_sample_count: 2,
      missing_labels: ['water_leak'],
      field_replay_pass_rate: null,
      field_coverage_total_samples: 18,
      field_coverage_gap_count: 1,
      field_sample_pool_issue_count: 2
    },
    checks: [
      { key: 'evaluation_sample_count', status: 'fail' },
      { key: 'field_replay', status: 'unknown' }
    ]
  }

  assert.equal(
    formatVisualModelRegistrationGateSummary(gate),
    '待补齐证据：评测样本 2 / 缺标签 water_leak / 现场样本 18 / 缺口 1 / 问题 2'
  )
  assert.equal(
    formatVisualModelRegistrationGateBlockText(gate),
    '正式激活受限：注册门槛待补齐；未通过 evaluation_sample_count, field_replay'
  )
})

test('buildVisualModelActivationConfigPatch updates active visual model fields', () => {
  const patch = buildVisualModelActivationConfigPatch(
    {
      modelName: 'fire-smoke-v2',
      modelPath: 'C:/models/fire-smoke-v2.pt',
      labels: ['fire', 'smoke'],
      metricsPath: 'C:/metrics/fire-smoke-v2.json',
      stage: 'pilot'
    },
    {
      model_path: './assets/models/yolov8n.pt',
      use_gpu: false
    }
  )

  assert.equal(patch.visual_model_name, 'fire-smoke-v2')
  assert.equal(patch.visual_model_path, 'C:/models/fire-smoke-v2.pt')
  assert.deepEqual(patch.visual_model_labels, ['fire', 'smoke'])
  assert.equal(patch.visual_model_metrics_path, 'C:/metrics/fire-smoke-v2.json')
  assert.equal(patch.visual_model_stage, 'pilot')
  assert.equal(patch.model_path, 'C:/models/fire-smoke-v2.pt')
  assert.equal(patch.fire_smoke_model_path, 'C:/models/fire-smoke-v2.pt')
  assert.equal(patch.use_gpu, false)
})

test('model registry helpers expose stage and rollback visibility', () => {
  assert.equal(getVisualModelStageText('pilot'), '试点模型')
  assert.equal(getVisualModelStageText('production'), '正式模型')
  assert.equal(formatModelMetricSummary({ accuracy: 0.92, total: 12 }), 'accuracy 0.92 / total 12')
  assert.equal(hasRollbackCandidate({ activation_history: [{ model_name: 'fire-smoke-v1' }] }), true)
  assert.equal(hasRollbackCandidate({ activation_history: [] }), false)
})

test('buildDatasetExportRequest validates project selection', () => {
  assert.deepEqual(buildDatasetExportRequest('project-1'), { project_id: 'project-1' })
  assert.throws(() => buildDatasetExportRequest(''), /project/i)
})
