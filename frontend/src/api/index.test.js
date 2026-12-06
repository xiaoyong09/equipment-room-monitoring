import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import test from 'node:test'

import { alarmApi, audioSourceApi, cabinetRoiTemplateApi, cameraApi, copilotApi, gatewayApi, operationsApi, roiRecognitionServiceApi, systemApi } from './index.js'
import {
  AUTH_EXPIRED_EVENT,
  buildRoiAlarmRuleCopyPayload,
  emitAuthExpired,
  isAuthenticationExpiredError
} from '../utils/api.js'

test('domain api entrypoint re-exports shared api clients', () => {
  assert.equal(typeof cameraApi.getAll, 'function')
  assert.equal(typeof cameraApi.copyRoiAlarmRules, 'function')
  assert.equal(typeof cameraApi.previewRoiAlarmRuleCopy, 'function')
  assert.equal(typeof cameraApi.previewExternalRoiRecognition, 'function')
  assert.equal(typeof cameraApi.previewExternalRoiRecognitionBatch, 'function')
  assert.equal(typeof cabinetRoiTemplateApi.list, 'function')
  assert.equal(typeof cabinetRoiTemplateApi.save, 'function')
  assert.equal(typeof cabinetRoiTemplateApi.update, 'function')
  assert.equal(typeof cabinetRoiTemplateApi.delete, 'function')
  assert.equal(typeof copilotApi.templates, 'function')
  assert.equal(typeof copilotApi.parse, 'function')
  assert.equal(typeof copilotApi.execute, 'function')
  assert.equal(typeof copilotApi.snapshots, 'function')
  assert.equal(typeof copilotApi.rollbackSnapshot, 'function')
  assert.equal(typeof copilotApi.createWorkflow, 'function')
  assert.equal(typeof copilotApi.workflows, 'function')
  assert.equal(typeof copilotApi.workflow, 'function')
  assert.equal(typeof copilotApi.recordWorkflowAction, 'function')
  assert.equal(typeof roiRecognitionServiceApi.status, 'function')
  assert.equal(typeof roiRecognitionServiceApi.preview, 'function')
  assert.equal(typeof audioSourceApi.getAll, 'function')
  assert.equal(typeof audioSourceApi.testStream, 'function')
  assert.equal(typeof audioSourceApi.captureBaseProfile, 'function')
  assert.equal(typeof audioSourceApi.trainAutoencoderModel, 'function')
  assert.equal(typeof audioSourceApi.trainAutoencoderModelFromFiles, 'function')
  assert.equal(typeof audioSourceApi.scoreAutoencoderFile, 'function')
  assert.equal(typeof audioSourceApi.generateOfflineSamples, 'function')
  assert.equal(typeof audioSourceApi.startMonitoring, 'function')
  assert.equal(typeof audioSourceApi.stopMonitoring, 'function')
  assert.equal(typeof audioSourceApi.updateBaselineProfile, 'function')
  assert.equal(typeof gatewayApi.getProtocols, 'function')
  assert.equal(typeof gatewayApi.getAll, 'function')
  assert.equal(typeof operationsApi.getOverview, 'function')
  assert.equal(typeof alarmApi.getPending, 'function')
  assert.equal(typeof alarmApi.getSlaSummary, 'function')
  assert.equal(typeof alarmApi.getReviewQueue, 'function')
  assert.equal(typeof alarmApi.getAudioUrl, 'function')
  assert.equal(typeof alarmApi.addEvidence, 'function')
  assert.equal(typeof systemApi.getConfig, 'function')
  assert.equal(typeof systemApi.getAssets, 'function')
  assert.equal(typeof systemApi.getAssetSites, 'function')
  assert.equal(typeof systemApi.createAssetSite, 'function')
  assert.equal(typeof systemApi.updateAssetSite, 'function')
  assert.equal(typeof systemApi.deleteAssetSite, 'function')
  assert.equal(typeof systemApi.getAssetRooms, 'function')
  assert.equal(typeof systemApi.createAssetRoom, 'function')
  assert.equal(typeof systemApi.updateAssetRoom, 'function')
  assert.equal(typeof systemApi.deleteAssetRoom, 'function')
  assert.equal(typeof systemApi.getAssetRecords, 'function')
  assert.equal(typeof systemApi.createAssetRecord, 'function')
  assert.equal(typeof systemApi.updateAssetRecord, 'function')
  assert.equal(typeof systemApi.deleteAssetRecord, 'function')
  assert.equal(typeof systemApi.getDatabaseMigrationPlan, 'function')
  assert.equal(typeof systemApi.reloadGatewayProtocols, 'function')
  assert.equal(typeof systemApi.validateGatewayProtocols, 'function')
  assert.equal(typeof systemApi.getGatewayProtocolValidationDownloadUrl, 'function')
  assert.equal(typeof systemApi.createExternalRoiReplayReport, 'function')
  assert.equal(typeof systemApi.getExternalRoiReplayReportDownloadUrl, 'function')
  assert.equal(typeof systemApi.getProductionReleaseEvidencePackDownloadUrl, 'function')
  assert.equal(typeof systemApi.getFieldClosurePack, 'function')
  assert.equal(typeof systemApi.generateFieldClosurePack, 'function')
  assert.equal(typeof systemApi.uploadFieldClosureEvidence, 'function')
  assert.equal(typeof systemApi.validateFieldClosureSubmission, 'function')
  assert.equal(typeof systemApi.getOpsHealthSummary, 'function')
  assert.equal(typeof systemApi.refreshOpsHealthSummary, 'function')
  assert.equal(typeof systemApi.startOpsHealthRefreshJob, 'function')
  assert.equal(typeof systemApi.getOpsHealthRefreshJob, 'function')
  assert.equal(typeof systemApi.listOpsHealthRefreshJobs, 'function')
  assert.equal(typeof systemApi.cancelOpsHealthRefreshJob, 'function')
  assert.equal(typeof systemApi.getOpsHealthRefreshJobArchiveDownloadUrl, 'function')
  assert.equal(typeof systemApi.getBackgroundTaskStorageHealth, 'function')
  assert.equal(typeof systemApi.repairBackgroundTaskStorage, 'function')
  assert.equal(typeof systemApi.listBackgroundTaskWorkers, 'function')
  assert.equal(typeof systemApi.getAuditEvents, 'function')
  assert.equal(typeof systemApi.getAuditEventsExportUrl, 'function')
  assert.equal(typeof systemApi.getVisualModelReleaseRecords, 'function')
})

test('roi recognition service api exposes only status and preview helpers', () => {
  assert.deepEqual(Object.keys(roiRecognitionServiceApi).sort(), ['preview', 'status'])
})

test('camera detail copilot persist controls are hidden unless runtime enables them', () => {
  const viewPath = fileURLToPath(new URL('../views/CameraDetail.vue', import.meta.url))
  const source = readFileSync(viewPath, 'utf8')

  assert.match(source, /persist_enabled:\s*false/)
  assert.match(source, /const canUseCopilotPersist/)
  assert.match(source, /v-if="canUseCopilotPersist"/)
  assert.match(source, /copilotEnablePersist/)
  assert.match(source, /enable_persist:\s*copilotEnablePersist\.value/)
  assert.match(source, /已落库|已完成受控落库/)
  assert.match(source, /confirm_apply:\s*true/)
  assert.match(source, /mode:\s*'append_only'/)
})

test('camera detail copilot draft import stays local until manual roi save', () => {
  const viewPath = fileURLToPath(new URL('../views/CameraDetail.vue', import.meta.url))
  const source = readFileSync(viewPath, 'utf8')
  const importMatch = source.match(/function importCopilotPreparedDraft\(\) \{[\s\S]*?\n\}/)
  const appendMatch = source.match(/function appendCopilotDraftItem\(collection, change\) \{[\s\S]*?\n\}/)

  assert.ok(importMatch, 'expected Copilot draft import function')
  assert.ok(appendMatch, 'expected Copilot local append helper')
  const combinedSource = `${importMatch[0]}\n${appendMatch[0]}`
  assert.equal(combinedSource.includes('cameraApi.'), false)
  assert.equal(combinedSource.includes('copilotApi.'), false)
  assert.match(combinedSource, /indicatorRois\.value|meterRois\.value|switchRois\.value|waterLeakRois\.value/)
  assert.match(combinedSource, /diff_preview\?\.append/)
})

test('camera detail copilot import asks for roi preview before saving', () => {
  const viewPath = fileURLToPath(new URL('../views/CameraDetail.vue', import.meta.url))
  const source = readFileSync(viewPath, 'utf8')

  assert.match(source, /copilotImportedDraftIds/)
  assert.match(source, /copilotImportedDraftHasRuntimeResult/)
  assert.match(source, /Copilot 草稿需要先跑 ROI 预览/)
  assert.match(source, /Copilot 草稿已有 ROI 预览结果/)
})

test('camera detail exposes copilot workflow planning entry', () => {
  const viewPath = fileURLToPath(new URL('../views/CameraDetail.vue', import.meta.url))
  const source = readFileSync(viewPath, 'utf8')

  assert.match(source, /生成工作流/)
  assert.match(source, /submitCopilotWorkflow/)
  assert.match(source, /copilotApi\.createWorkflow/)
  assert.match(source, /工作流计划/)
  assert.match(source, /导入工作流 ROI 草稿/)
  assert.match(source, /startCopilotWorkflowPreview/)
  assert.match(source, /canImportCopilotWorkflowDraft/)
  assert.match(source, /getCopilotWorkflowStageText/)
  assert.match(source, /write_acceptance_report/)
  assert.match(source, /generateCopilotWorkflowAcceptanceReport/)
  assert.match(source, /copilotWorkflowHistoryItems/)
  assert.match(source, /loadCopilotWorkflowHistory/)
  assert.match(source, /loadCopilotWorkflowDetail/)
  assert.match(source, /copilotApi\.workflows/)
  assert.match(source, /copilotApi\.workflow/)
})

test('copilot workflow list page is routed and available from the ai tools menu', () => {
  const routerPath = fileURLToPath(new URL('../router/index.js', import.meta.url))
  const routerSource = readFileSync(routerPath, 'utf8')
  const viewPath = fileURLToPath(new URL('../views/CopilotWorkflows.vue', import.meta.url))
  const viewSource = readFileSync(viewPath, 'utf8')
  const appPath = fileURLToPath(new URL('../App.vue', import.meta.url))
  const appSource = readFileSync(appPath, 'utf8')

  assert.match(routerSource, /copilot-workflows/)
  assert.match(routerSource, /CopilotWorkflows/)
  assert.match(appSource, /ai-tools\/copilot-workflows/)
  assert.match(appSource, /AI Copilot 工作流/)
  assert.match(viewSource, /filters\.cameraId/)
  assert.match(viewSource, /filters\.status/)
  assert.match(viewSource, /report_id/)
  assert.match(viewSource, /openWorkflowDetail/)
  assert.match(viewSource, /selectedWorkflow\.action_log/)
  assert.match(viewSource, /getWaterLeakAcceptanceReportDownloadUrl/)
  assert.match(viewSource, /createForm\.message/)
  assert.match(viewSource, /copilotApi\.parse/)
  assert.match(viewSource, /createPreview/)
  assert.match(viewSource, /解析结果/)
  assert.match(viewSource, /系统匹配/)
  assert.match(viewSource, /下一步动作/)
  assert.match(viewSource, /recordWorkflowAction/)
  assert.match(viewSource, /submitWorkflowAction/)
  assert.match(viewSource, /create-panel__hint/)
  assert.match(viewSource, /formatCameraLabel/)
  assert.match(viewSource, /submitCreateWorkflow/)
  assert.match(viewSource, /cameraApi\.getAll/)
  assert.match(viewSource, /copilotApi\.createWorkflow/)
})

test('asset ledger page is routed and exposes master data operations', () => {
  const routerPath = fileURLToPath(new URL('../router/index.js', import.meta.url))
  const routerSource = readFileSync(routerPath, 'utf8')
  const viewPath = fileURLToPath(new URL('../views/AssetLedger.vue', import.meta.url))
  const viewSource = readFileSync(viewPath, 'utf8')
  const appPath = fileURLToPath(new URL('../App.vue', import.meta.url))
  const appSource = readFileSync(appPath, 'utf8')

  assert.match(routerSource, /path:\s*'\/assets'/)
  assert.match(routerSource, /AssetLedger/)
  assert.match(appSource, /index="\/assets"/)
  assert.match(viewSource, /systemApi\.getAssets/)
  assert.match(viewSource, /systemApi\.getAssetSites/)
  assert.match(viewSource, /systemApi\.createAssetSite/)
  assert.match(viewSource, /systemApi\.updateAssetSite/)
  assert.match(viewSource, /systemApi\.deleteAssetSite/)
  assert.match(viewSource, /systemApi\.getAssetRooms/)
  assert.match(viewSource, /systemApi\.createAssetRoom/)
  assert.match(viewSource, /systemApi\.updateAssetRoom/)
  assert.match(viewSource, /systemApi\.deleteAssetRoom/)
  assert.match(viewSource, /systemApi\.getAssetRecords/)
  assert.match(viewSource, /systemApi\.createAssetRecord/)
  assert.match(viewSource, /systemApi\.updateAssetRecord/)
  assert.match(viewSource, /systemApi\.deleteAssetRecord/)
  assert.match(viewSource, /assetTree/)
  assert.match(viewSource, /device_ref_type/)
})

test('settings page exposes visual model release records in the registry section', () => {
  const viewPath = fileURLToPath(new URL('../views/Settings.vue', import.meta.url))
  const source = readFileSync(viewPath, 'utf8')

  assert.match(source, /visualModelReleaseRecords/)
  assert.match(source, /systemApi\.getVisualModelReleaseRecords/)
  assert.match(source, /发布记录/)
  assert.match(source, /quality_gate_summary/)
})

test('settings page exposes postgresql migration plan preview', () => {
  const viewPath = fileURLToPath(new URL('../views/Settings.vue', import.meta.url))
  const source = readFileSync(viewPath, 'utf8')

  assert.match(source, /迁移计划/)
  assert.match(source, /loadDatabaseMigrationPlan/)
  assert.match(source, /databaseMigrationPlan/)
  assert.match(source, /systemApi\.getDatabaseMigrationPlan/)
})

test('settings page exposes gateway protocol plugin validation report', () => {
  const viewPath = fileURLToPath(new URL('../views/Settings.vue', import.meta.url))
  const source = readFileSync(viewPath, 'utf8')

  assert.match(source, /协议插件包/)
  assert.match(source, /loadGatewayProtocolValidation/)
  assert.match(source, /gatewayProtocolValidation/)
  assert.match(source, /systemApi\.validateGatewayProtocols/)
  assert.match(source, /systemApi\.getGatewayProtocolValidationDownloadUrl/)
})

test('system health page exposes recent operation audit events', () => {
  const viewPath = fileURLToPath(new URL('../views/SystemHealth.vue', import.meta.url))
  const source = readFileSync(viewPath, 'utf8')

  assert.match(source, /操作审计/)
  assert.match(source, /systemApi\.getAuditEvents/)
  assert.match(source, /systemApi\.getAuditEventsExportUrl/)
  assert.match(source, /systemApi\.getProductionReleaseEvidencePackDownloadUrl/)
  assert.match(source, /auditFilters/)
  assert.match(source, /导出 CSV/)
  assert.match(source, /auditEventsAccessDenied/)
})

test('system health page exposes field evidence upload and closure submission validation', () => {
  const viewPath = fileURLToPath(new URL('../views/SystemHealth.vue', import.meta.url))
  const source = readFileSync(viewPath, 'utf8')

  assert.match(source, /uploadFieldClosureEvidence/)
  assert.match(source, /validateFieldClosureSubmission/)
  assert.match(source, /loadFieldClosureSubmissionTemplate/)
  assert.match(source, /fieldClosureUploadedItems/)
})

test('system health page exposes runtime metrics and camera stream quality', () => {
  const viewPath = fileURLToPath(new URL('../views/SystemHealth.vue', import.meta.url))
  const source = readFileSync(viewPath, 'utf8')

  assert.match(source, /运行指标/)
  assert.match(source, /摄像头流质量/)
  assert.match(source, /operationsApi\.getOverview/)
  assert.match(source, /systemApi\.getOpsHealthSummary/)
  assert.match(source, /systemApi\.refreshOpsHealthSummary/)
  assert.match(source, /systemApi\.startOpsHealthRefreshJob/)
  assert.match(source, /systemApi\.cancelOpsHealthRefreshJob/)
  assert.match(source, /systemApi\.getOpsHealthRefreshJobArchiveDownloadUrl/)
  assert.match(source, /systemApi\.listBackgroundTasks/)
  assert.match(source, /systemApi\.startBackgroundTask/)
  assert.match(source, /systemApi\.getBackgroundTaskSummary/)
  assert.match(source, /systemApi\.getBackgroundTaskStorageHealth/)
  assert.match(source, /systemApi\.repairBackgroundTaskStorage/)
  assert.match(source, /systemApi\.getBackgroundTaskLogs/)
  assert.match(source, /systemApi\.getBackgroundTaskArchiveDownloadUrl/)
  assert.match(source, /refreshOpsHealthEvidence/)
  assert.match(source, /cancelOpsRefreshJob/)
  assert.match(source, /startReleaseRegressionTask/)
  assert.match(source, /startPostgresqlCutoverDrillTask/)
  assert.match(source, /startExternalRoiReplayTask/)
  assert.match(source, /startDiagnosticsExportTask/)
  assert.match(source, /downloadOpsRefreshJobArchive/)
  assert.match(source, /buildCameraStreamQualityRows/)
})

test('alarms page exposes alarm evidence capture workflow', () => {
  const viewPath = fileURLToPath(new URL('../views/Alarms.vue', import.meta.url))
  const source = readFileSync(viewPath, 'utf8')

  assert.match(source, /slaSummary/)
  assert.match(source, /refreshSlaSummary/)
  assert.match(source, /reviewQueue/)
  assert.match(source, /refreshReviewQueue/)
  assert.match(source, /detailEvidence/)
  assert.match(source, /filteredDetailEvidence/)
  assert.match(source, /resetEvidenceFilters/)
  assert.match(source, /evidenceForm/)
  assert.match(source, /alarmApi\.addEvidence/)
})

test('alarms page exposes notification delivery analytics', () => {
  const viewPath = fileURLToPath(new URL('../views/Alarms.vue', import.meta.url))
  const source = readFileSync(viewPath, 'utf8')

  assert.match(source, /alarmNotificationSummary/)
  assert.match(source, /buildAlarmNotificationSummary/)
  assert.match(source, /通知总数/)
  assert.match(source, /重试次数/)
})

test('alarms page exposes one-click escalation for overdue alarms', () => {
  const viewPath = fileURLToPath(new URL('../views/Alarms.vue', import.meta.url))
  const source = readFileSync(viewPath, 'utf8')

  assert.match(source, /一键升级/)
  assert.match(source, /quickEscalate/)
  assert.match(source, /escalatingAlarmId/)
  assert.match(source, /alarmStore\.escalateAlarm/)
})

test('alarms page exposes sla overview summary cards', () => {
  const viewPath = fileURLToPath(new URL('../views/Alarms.vue', import.meta.url))
  const source = readFileSync(viewPath, 'utf8')

  assert.match(source, /sla-overview/)
  assert.match(source, /已超时/)
  assert.match(source, /即将到期/)
  assert.match(source, /未分配/)
})

test('camera detail copilot preview renders impact summary and safety explanations', () => {
  const viewPath = fileURLToPath(new URL('../views/CameraDetail.vue', import.meta.url))
  const source = readFileSync(viewPath, 'utf8')

  assert.match(source, /影响摘要/)
  assert.match(source, /getCopilotImpactSummaryRows/)
  assert.match(source, /impact_summary/)
  assert.match(source, /blocking_count/)
  assert.match(source, /requires_confirmation_count/)
  assert.match(source, /existing_active_rule_count/)
  assert.match(source, /阻断/)
  assert.match(source, /需确认/)
})

test('api auth helpers classify 401 responses as expired sessions', () => {
  assert.equal(isAuthenticationExpiredError({ response: { status: 401 } }), true)
  assert.equal(isAuthenticationExpiredError({ response: { status: 403 } }), false)
  assert.equal(isAuthenticationExpiredError({ message: 'Network Error' }), false)
})

test('buildRoiAlarmRuleCopyPayload includes manual roi mappings when present', () => {
  const payload = buildRoiAlarmRuleCopyPayload(['cam-a'], {
    replaceExisting: true,
    roiMappings: {
      'cam-a': {
        indicator: {
          'run-source': 'run-target'
        }
      }
    }
  })

  assert.deepEqual(payload, {
    target_ids: ['cam-a'],
    replace_existing: true,
    roi_mappings: {
      'cam-a': {
        indicator: {
          'run-source': 'run-target'
        }
      }
    }
  })
})

test('emitAuthExpired dispatches a stable browser event', () => {
  const events = []
  const target = {
    dispatchEvent(event) {
      events.push(event)
    }
  }

  emitAuthExpired({ response: { status: 401 }, config: { url: '/cameras/cam-1' } }, target)

  assert.equal(events.length, 1)
  assert.equal(events[0].type, AUTH_EXPIRED_EVENT)
  assert.deepEqual(events[0].detail, {
    status: 401,
    url: '/cameras/cam-1'
  })
})

test('settings page exposes external roi replay report controls', () => {
  const viewPath = fileURLToPath(new URL('../views/Settings.vue', import.meta.url))
  const source = readFileSync(viewPath, 'utf8')

  assert.match(source, /外部 ROI 批量对比/)
  assert.match(source, /generateExternalRoiReplayReport/)
  assert.match(source, /downloadExternalRoiReplayReport/)
  assert.match(source, /systemApi\.createExternalRoiReplayReport/)
  assert.match(source, /systemApi\.getExternalRoiReplayReportDownloadUrl/)
})
