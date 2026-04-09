import test from 'node:test'
import assert from 'node:assert/strict'

import {
  buildDatasetExportRequest,
  buildVisualModelActivationConfigPatch,
  formatVisualModelRegistryEntries
} from './modelRegistry.js'

test('formatVisualModelRegistryEntries produces sorted display rows', () => {
  const entries = formatVisualModelRegistryEntries({
    active_model: 'fire-smoke-v2',
    models: {
      'fire-smoke-v1': {
        model_name: 'fire-smoke-v1',
        model_path: 'C:/models/fire-smoke-v1.pt',
        labels: ['fire', 'smoke'],
        metrics_path: ''
      },
      'fire-smoke-v2': {
        model_name: 'fire-smoke-v2',
        model_path: 'C:/models/fire-smoke-v2.pt',
        labels: ['fire', 'smoke'],
        metrics_path: 'C:/metrics/fire-smoke-v2.json'
      }
    }
  })

  assert.equal(entries.length, 2)
  assert.equal(entries[0].modelName, 'fire-smoke-v2')
  assert.equal(entries[0].isActive, true)
  assert.equal(entries[1].isActive, false)
})

test('buildVisualModelActivationConfigPatch updates active visual model fields', () => {
  const patch = buildVisualModelActivationConfigPatch(
    {
      modelName: 'fire-smoke-v2',
      modelPath: 'C:/models/fire-smoke-v2.pt',
      labels: ['fire', 'smoke'],
      metricsPath: 'C:/metrics/fire-smoke-v2.json'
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
  assert.equal(patch.model_path, 'C:/models/fire-smoke-v2.pt')
  assert.equal(patch.use_gpu, false)
})

test('buildDatasetExportRequest validates project selection', () => {
  assert.deepEqual(buildDatasetExportRequest('project-1'), { project_id: 'project-1' })
  assert.throws(() => buildDatasetExportRequest(''), /project/i)
})
