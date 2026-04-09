import test from 'node:test'
import assert from 'node:assert/strict'

import {
  buildAnnotationReviewPayload,
  filterAnnotationItems,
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
