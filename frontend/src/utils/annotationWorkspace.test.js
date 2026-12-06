import test from 'node:test'
import assert from 'node:assert/strict'

import {
  DEFAULT_FIRE_SMOKE_LABELS,
  buildAnnotationProjectPayload,
  buildAnnotationReviewPayload,
  buildCaptureSamplePayload,
  buildDatasetExportSummary,
  buildDefaultFireSmokeProjectDraft,
  filterAnnotationItems,
  getAnnotationStatusText,
  getVisualLabelText,
  normalizeAnnotationItem
} from './annotationWorkspace.js'

test('normalizeAnnotationItem prepares image URL and stable box defaults', () => {
  const item = normalizeAnnotationItem({
    id: 'item-1',
    project_id: 'project-1',
    status: 'queued',
    filename: 'sample.jpg',
    boxes: [
      { id: 'box-1', label: 'smoke', x: 10, y: 20, width: 50, height: 40 }
    ]
  })

  assert.equal(item.id, 'item-1')
  assert.equal(item.projectId, 'project-1')
  assert.equal(item.imageUrl, '/api/annotations/items/item-1/image')
  assert.equal(item.boxes[0].label, 'smoke')
  assert.equal(item.boxes[0].height, 40)
})

test('buildAnnotationReviewPayload serializes boxes in canonical rectangle format', () => {
  const payload = buildAnnotationReviewPayload({
    reviewer: 'operator-a',
    status: 'reviewed',
    boxes: [
      { label: 'water_leak', x: 4.5, y: 5.2, width: 120.7, height: 80.1 }
    ]
  })

  assert.equal(payload.reviewer, 'operator-a')
  assert.equal(payload.status, 'reviewed')
  assert.deepEqual(payload.boxes, [
    { label: 'water_leak', x: 4.5, y: 5.2, width: 120.7, height: 80.1 }
  ])
})

test('filterAnnotationItems narrows the queue by project and status', () => {
  const items = [
    { id: '1', projectId: 'p-1', status: 'queued' },
    { id: '2', projectId: 'p-1', status: 'reviewed' },
    { id: '3', projectId: 'p-2', status: 'queued' }
  ]

  assert.deepEqual(
    filterAnnotationItems(items, { projectId: 'p-1', status: 'queued' }).map(item => item.id),
    ['1']
  )
  assert.deepEqual(
    filterAnnotationItems(items, { projectId: '', status: 'queued' }).map(item => item.id),
    ['1', '3']
  )
})

test('buildDefaultFireSmokeProjectDraft prepares a dated fire/smoke project', () => {
  const draft = buildDefaultFireSmokeProjectDraft(new Date(2026, 4, 5, 8, 9, 10))

  assert.equal(draft.name, '火灾/烟雾现场样本 20260505')
  assert.equal(draft.description, '现场采集的火灾与烟雾验证样本。')
  assert.deepEqual(draft.labels, DEFAULT_FIRE_SMOKE_LABELS)
})

test('buildAnnotationProjectPayload trims text and canonicalizes labels', () => {
  const payload = buildAnnotationProjectPayload({
    name: '  Fire smoke pilot  ',
    description: '  first site pass  ',
    labels: [' smoke ', 'fire', 'water', 'smoke', 'unknown', '']
  })

  assert.deepEqual(payload, {
    name: 'Fire smoke pilot',
    description: 'first site pass',
    labels: ['smoke', 'fire', 'water_leak']
  })
})

test('buildAnnotationProjectPayload requires name and labels', () => {
  assert.throws(
    () => buildAnnotationProjectPayload({ name: '', labels: ['fire'] }),
    /项目名称不能为空/
  )
  assert.throws(
    () => buildAnnotationProjectPayload({ name: 'Fire smoke pilot', labels: [] }),
    /至少选择一个标签/
  )
})

test('buildCaptureSamplePayload requires a project and creates a timestamped jpeg name', () => {
  const payload = buildCaptureSamplePayload({
    projectId: ' project-1 ',
    cameraId: 'Camera A/01',
    filenamePrefix: ' Room 1 fire smoke ',
    capturedAt: new Date(2026, 4, 5, 8, 9, 10)
  })

  assert.deepEqual(payload, {
    project_id: 'project-1',
    filename: 'Room-1-fire-smoke-20260505-080910.jpg'
  })
  assert.throws(
    () => buildCaptureSamplePayload({ projectId: '', cameraId: 'cam-1' }),
    /请先选择标注项目/
  )
})

test('buildDatasetExportSummary surfaces training paths for the operator', () => {
  const summary = buildDatasetExportSummary({
    exported_count: 7,
    labels: ['fire', 'smoke'],
    dataset_root: 'C:/datasets/fire-smoke',
    data_yaml: 'C:/datasets/fire-smoke/data.yaml'
  })

  assert.equal(summary.message, '已导出 7 个已复核样本。')
  assert.equal(summary.detail, 'data.yaml：C:/datasets/fire-smoke/data.yaml')
  assert.equal(summary.datasetRoot, 'C:/datasets/fire-smoke')
  assert.equal(summary.labelsText, '火灾, 烟雾')
})

test('annotation display helpers keep technical values but show Chinese text', () => {
  assert.equal(getVisualLabelText('fire'), '火灾')
  assert.equal(getVisualLabelText('water_leak'), '积水')
  assert.equal(getVisualLabelText('unknown'), 'unknown')
  assert.equal(getAnnotationStatusText('queued'), '待复核')
  assert.equal(getAnnotationStatusText('reviewed'), '已复核')
  assert.equal(getAnnotationStatusText('skipped'), '已跳过')
})
