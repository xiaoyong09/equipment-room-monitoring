import assert from 'node:assert/strict'
import test from 'node:test'

import {
  buildExternalRoiPreviewCameraState,
  buildExternalRoiPreviewBatchPayload,
  buildExternalRoiPreviewItems,
  extractImageBase64,
  summarizeExternalRoiPreviewResult,
  summarizeRoiRecognitionServiceStatus
} from './roiRecognitionServicePreview.js'

test('buildExternalRoiPreviewItems selects enabled rois by type and optional id', () => {
  const items = buildExternalRoiPreviewItems({
    roiType: 'meter',
    roiId: 'm2',
    meterRois: [
      { id: 'm1', enabled: true },
      { id: 'm2', enabled: true },
      { id: 'm3', enabled: false }
    ]
  })

  assert.deepEqual(items, [{ roi_type: 'meter', roi_id: 'm2' }])
})

test('buildExternalRoiPreviewBatchPayload validates image and items', () => {
  assert.equal(buildExternalRoiPreviewBatchPayload('', [{ roi_type: 'meter', roi_id: 'm1' }]).ok, false)
  assert.equal(buildExternalRoiPreviewBatchPayload('abc', []).ok, false)

  const result = buildExternalRoiPreviewBatchPayload('abc', [
    { roi_type: 'meter', roi_id: 'm1', overrides: { display_precision: 1 } }
  ])

  assert.equal(result.ok, true)
  assert.deepEqual(result.payload, {
    image_base64: 'abc',
    items: [
      { roi_type: 'meter', roi_id: 'm1', overrides: { display_precision: 1 } }
    ]
  })
})

test('extractImageBase64 accepts raw base64 and image data urls', () => {
  assert.equal(extractImageBase64('abc123'), 'abc123')
  assert.equal(extractImageBase64('data:image/jpeg;base64,abc123'), 'abc123')
  assert.equal(extractImageBase64(''), '')
})

test('buildExternalRoiPreviewCameraState keeps camera roi collections read only', () => {
  const state = buildExternalRoiPreviewCameraState({
    id: 'cam-1',
    name: '水泵房',
    indicators: [{ id: 'i1' }],
    meters: [{ id: 'm1' }, { id: 'm2' }],
    switches: [{ id: 's1' }]
  }, {
    image: 'data:image/jpeg;base64,snapshot'
  })

  assert.equal(state.camera_id, 'cam-1')
  assert.equal(state.image_base64, 'snapshot')
  assert.deepEqual(state.counts, {
    indicators: 1,
    meters: 2,
    switches: 1
  })
  assert.equal(state.meter_rois.length, 2)
})

test('summarizeRoiRecognitionServiceStatus reports configured and unconfigured states', () => {
  assert.equal(summarizeRoiRecognitionServiceStatus({ configured: false }).type, 'info')

  const summary = summarizeRoiRecognitionServiceStatus({
    configured: true,
    ok: true,
    health: { capabilities: { meter: ['heuristic_brightness'] } }
  })

  assert.equal(summary.type, 'success')
  assert.match(summary.text, /heuristic_brightness/)
})

test('summarizeExternalRoiPreviewResult normalizes batch result rows', () => {
  const summary = summarizeExternalRoiPreviewResult({
    ok: true,
    result: {
      ok: true,
      items: [
        { roi_id: 'm1', roi_type: 'meter', value: 23.4, confidence: 0.9, is_abnormal: false }
      ]
    }
  })

  assert.equal(summary.type, 'success')
  assert.equal(summary.items.length, 1)
  assert.equal(summary.items[0].value, 23.4)
})
