import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import test from 'node:test'

test('external roi recognition preview route is isolated before camera detail route', () => {
  const routerPath = fileURLToPath(new URL('../router/index.js', import.meta.url))
  const source = readFileSync(routerPath, 'utf8')

  const previewIndex = source.indexOf("path: '/cameras/:id/roi-recognition-preview'")
  const detailIndex = source.indexOf("path: '/cameras/:id'")

  assert.ok(previewIndex > 0, 'expected external ROI preview route')
  assert.ok(detailIndex > 0, 'expected camera detail route')
  assert.ok(previewIndex < detailIndex, 'preview route should be declared before dynamic detail route')
  assert.match(source, /ExternalRoiRecognitionPreview\.vue/)
})

test('external roi recognition preview view does not call persistence apis', () => {
  const viewPath = fileURLToPath(new URL('./ExternalRoiRecognitionPreview.vue', import.meta.url))
  const source = readFileSync(viewPath, 'utf8')
  const blockedCalls = [
    'cameraApi.update(',
    'cameraApi.updateIndicators',
    'cameraApi.updateMeters',
    'cameraApi.updateSwitches',
    'cameraApi.updateWaterLeakRois',
    'cameraApi.startRoiPreview',
    'cameraApi.clearRoiPreview',
    'copilotApi.execute'
  ]

  for (const call of blockedCalls) {
    assert.equal(source.includes(call), false, `preview view should not call ${call}`)
  }

  assert.match(source, /cameraApi\.get\(/)
  assert.match(source, /cameraApi\.getSnapshot/)
  assert.match(source, /ExternalRoiServicePreviewPanel/)
  assert.match(source, /el-upload/)
  assert.match(source, /handleImageUpload/)
})

test('external roi preview panel exposes single and batch preview actions', () => {
  const componentPath = fileURLToPath(new URL('../components/ExternalRoiServicePreviewPanel.vue', import.meta.url))
  const source = readFileSync(componentPath, 'utf8')

  assert.match(source, /单 ROI 预览/)
  assert.match(source, /批量预览/)
  assert.match(source, /runSinglePreview/)
  assert.match(source, /runBatchPreview/)
  assert.match(source, /previewExternalRoiRecognitionBatch/)
})
