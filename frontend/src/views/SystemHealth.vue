<template>
  <div class="page-container">
    <div class="page-header">
      <h2 class="page-title">系统健康</h2>
      <div class="health-actions">
        <el-button @click="loadHealth">刷新</el-button>
        <el-button :loading="opsRefreshLoading" @click="refreshOpsHealthEvidence">刷新巡检证据</el-button>
        <el-button type="warning" :loading="opsRefreshJobRunning" @click="startOpsHealthFullRegression">完整回归巡检</el-button>
        <el-button :loading="releaseRegressionLoading" @click="startReleaseRegressionTask">发布回归</el-button>
        <el-button :loading="postgresqlDrillLoading" @click="startPostgresqlCutoverDrillTask">PostgreSQL 演练</el-button>
        <el-button :loading="externalRoiReplayLoading" @click="startExternalRoiReplayTask">外部 ROI 回放</el-button>
        <el-button :loading="diagnosticsExportLoading" @click="startDiagnosticsExportTask">后台诊断包</el-button>
        <el-button type="primary" :loading="exporting" @click="downloadFieldDiagnostics">一键现场诊断包</el-button>
        <el-button :loading="releasePackExporting" @click="downloadProductionReleaseEvidencePack">正式发布证据包</el-button>
      </div>
    </div>

    <div class="health-summary">
      <div class="health-summary__status" :class="{ 'health-summary__status--blocked': hasBlockingIssues }">
        {{ hasBlockingIssues ? '需要处理' : '运行就绪' }}
      </div>
      <div class="health-summary__meta">检查时间 {{ formatTime(readiness.checked_at) }}</div>
    </div>

    <div class="health-grid" v-loading="loading">
      <div v-for="row in healthRows" :key="row.key" class="health-card">
        <div class="health-card__head">
          <span class="health-card__label">{{ row.label }}</span>
          <el-tag :type="row.ok ? 'success' : 'danger'" size="small">{{ row.ok ? '正常' : '异常' }}</el-tag>
        </div>
        <div class="health-card__value">{{ row.value }}</div>
      </div>
    </div>

    <div class="chart-container">
      <div class="chart-title">运维总览</div>
      <div class="release-summary">
        <el-tag :type="hasOpsBlockingIssues ? 'danger' : 'success'">
          {{ hasOpsBlockingIssues ? '需要处理' : '全部通过' }}
        </el-tag>
        <span>检查时间 {{ formatTime(opsHealthSummary.checked_at) }}</span>
        <span>通过 {{ opsHealthSummary.summary?.pass || 0 }}</span>
        <span>失败 {{ opsHealthSummary.summary?.fail || 0 }}</span>
        <span>缺失 {{ opsHealthSummary.summary?.missing || 0 }}</span>
      </div>
      <div class="chart-title chart-title--sub">后台任务中心</div>
      <div class="task-center-toolbar">
        <el-select v-model="taskStatusFilter" clearable size="small" placeholder="全部状态" @change="loadHealth">
          <el-option label="排队中" value="queued" />
          <el-option label="运行中" value="running" />
          <el-option label="取消中" value="cancelling" />
          <el-option label="已成功" value="succeeded" />
          <el-option label="已失败" value="failed" />
          <el-option label="已取消" value="cancelled" />
        </el-select>
      </div>
      <div class="task-summary-grid">
        <div class="task-summary-card"><span>任务总数</span><strong>{{ taskSummary.total || 0 }}</strong></div>
        <div class="task-summary-card"><span>活动任务</span><strong>{{ taskSummary.active || 0 }}</strong></div>
        <div class="task-summary-card"><span>失败任务</span><strong class="task-summary-card__risk">{{ taskSummary.counts?.failed || 0 }}</strong></div>
        <div class="task-summary-card"><span>队列深度</span><strong>{{ taskSummary.queue_depth || 0 }}</strong></div>
        <div class="task-summary-card"><span>成功率</span><strong>{{ formatTaskSuccessRate(taskSummary.success_rate) }}</strong></div>
        <div class="task-summary-card"><span>平均耗时</span><strong>{{ formatTaskDuration(taskSummary.average_duration_seconds) }}</strong></div>
        <div class="task-summary-card"><span>租约风险</span><strong class="task-summary-card__risk">{{ taskSummary.lease_expired || 0 }}</strong></div>
      </div>
      <div class="task-storage-health">
        <div>
          <div class="task-storage-health__title">任务存储一致性</div>
          <div class="task-storage-health__meta">
            旧表 {{ taskStorageHealth.legacy_total || 0 }} / 新表 {{ taskStorageHealth.generic_total || 0 }} / 差异 {{ taskStorageHealth.difference_count || 0 }}
          </div>
        </div>
        <div class="task-storage-health__actions">
          <el-tag :type="taskStorageHealth.ready ? 'success' : 'warning'" size="small">
            {{ taskStorageHealth.ready ? '一致' : '需要同步' }}
          </el-tag>
          <el-button
            v-if="taskStorageHealth.can_repair && !taskStorageHealth.ready"
            size="small"
            :loading="taskStorageRepairLoading"
            @click="repairTaskStorage"
          >
            修复镜像
          </el-button>
        </div>
      </div>
      <div class="worker-health">
        <div class="worker-health__heading">
          <span>Worker 节点</span>
          <span>在线 {{ workerHealth.counts?.online || 0 }} / 失联 {{ workerHealth.counts?.stale || 0 }} / 离线 {{ workerHealth.counts?.offline || 0 }}</span>
        </div>
        <div v-if="workerHealth.items?.length" class="worker-health__list">
          <div v-for="worker in workerHealth.items" :key="worker.node_id" class="worker-health__item">
            <span>{{ worker.node_id }}</span>
            <span>{{ worker.host || '-' }} / 心跳 {{ formatTime(worker.last_heartbeat_at) }}</span>
            <el-tag :type="worker.status === 'online' ? 'success' : worker.status === 'stale' ? 'warning' : 'info'" size="small">
              {{ worker.status === 'online' ? '在线' : worker.status === 'stale' ? '失联' : '离线' }}
            </el-tag>
          </div>
        </div>
        <div v-else class="diagnostics-empty">暂无 Worker 节点记录</div>
      </div>
      <div v-if="opsRefreshJob" class="ops-refresh-job">
        <div>
          <div class="ops-refresh-job__title">巡检任务 {{ opsRefreshJob.id }}</div>
          <div class="ops-refresh-job__meta">
            {{ opsRefreshJob.profile || '-' }} / {{ formatTime(opsRefreshJob.started_at || opsRefreshJob.created_at) }}
          </div>
          <div v-if="opsRefreshJob.error?.message" class="ops-refresh-job__error">{{ opsRefreshJob.error.message }}</div>
        </div>
        <div class="ops-refresh-job__actions">
          <el-button size="small" @click="viewBackgroundTaskLogs(opsRefreshJob)">查看日志</el-button>
          <el-button size="small" @click="downloadOpsRefreshJobArchive(opsRefreshJob)">归档</el-button>
          <el-button v-if="canCancelOpsRefreshJob" size="small" :loading="opsCancelLoading" @click="cancelOpsRefreshJob">取消</el-button>
          <el-tag :type="getOpsHealthRefreshJobTagType(opsRefreshJob)" size="small">
            {{ formatOpsHealthRefreshJobStatus(opsRefreshJob) }}
          </el-tag>
        </div>
      </div>
      <div v-if="opsRefreshJobs.length" class="ops-job-history">
        <div v-for="job in opsRefreshJobs" :key="job.id" class="ops-job-history__item">
          <div>
            <div class="ops-job-history__title">{{ job.profile || '-' }} / {{ job.id }}</div>
            <div class="ops-job-history__meta">
              {{ formatTime(job.started_at || job.created_at) }} - {{ formatTime(job.finished_at) }}
            </div>
          </div>
          <div class="ops-job-history__actions">
            <el-button size="small" @click="viewBackgroundTaskLogs(job)">查看日志</el-button>
            <el-button size="small" @click="downloadOpsRefreshJobArchive(job)">归档</el-button>
            <el-tag :type="getOpsHealthRefreshJobTagType(job)" size="small">
              {{ formatOpsHealthRefreshJobStatus(job) }}
            </el-tag>
          </div>
        </div>
      </div>
      <div class="ops-health-grid" v-loading="loading">
        <div v-for="row in opsHealthRows" :key="row.key" class="ops-health-row">
          <div>
            <div class="ops-health-row__label">{{ row.label }}</div>
            <div class="ops-health-row__value">{{ row.value }}</div>
          </div>
          <el-tag :type="row.tagType" size="small">{{ row.status }}</el-tag>
        </div>
      </div>
      <div v-if="!opsHealthRows.length" class="diagnostics-empty">暂无运维总览数据</div>
      <div v-if="opsHealthBlockingRows.length" class="ops-blocking-list">
        <div v-for="row in opsHealthBlockingRows" :key="row.key" class="ops-blocking-list__item">
          <div>
            <div class="ops-blocking-list__title">{{ row.label }}</div>
            <div class="ops-blocking-list__message">{{ row.message }}</div>
            <div v-if="row.path" class="ops-blocking-list__path">{{ row.path }}</div>
          </div>
          <el-tag type="danger" size="small">{{ row.status }}</el-tag>
        </div>
      </div>
    </div>

    <el-dialog v-model="taskLogDialogVisible" title="后台任务日志" width="760px">
      <div class="task-log-dialog__meta">
        {{ taskLogTask?.display_name || '后台任务' }} / {{ taskLogTask?.profile || '-' }} / {{ taskLogTask?.id || '-' }}
      </div>
      <div v-if="taskLogLoading" class="diagnostics-empty">正在加载日志...</div>
      <template v-else>
        <div class="task-log-dialog__label">标准输出</div>
        <pre class="task-log-dialog__content">{{ taskLogs.stdout_tail || '暂无标准输出' }}</pre>
        <div class="task-log-dialog__label">标准错误</div>
        <pre class="task-log-dialog__content">{{ taskLogs.stderr_tail || taskLogs.error_message || '暂无标准错误' }}</pre>
      </template>
    </el-dialog>

    <div class="chart-container">
      <div class="chart-title">运行指标</div>
      <div class="runtime-grid" v-loading="loading">
        <div v-for="row in operationsSummaryRows" :key="row.key" class="runtime-card">
          <span>{{ row.label }}</span>
          <strong>{{ row.total }}</strong>
          <el-tag :type="row.risk > 0 ? 'danger' : 'success'" size="small">风险 {{ row.risk }}</el-tag>
        </div>
      </div>
      <div class="chart-title chart-title--sub">摄像头流质量</div>
      <div v-if="cameraStreamQualityRows.length" class="stream-quality-list">
        <div v-for="camera in cameraStreamQualityRows" :key="camera.id" class="stream-quality-list__item">
          <div>
            <div class="stream-quality-list__name">{{ camera.name }}</div>
            <div class="stream-quality-list__meta">
              {{ camera.room }} / 状态 {{ camera.status }} / 最近画面 {{ formatTime(camera.lastFrameAt) }} / 最近分析 {{ formatTime(camera.lastAnalyzeAt) }}
            </div>
            <div v-if="camera.reason" class="stream-quality-list__meta">原因：{{ camera.reason }}</div>
          </div>
          <div class="stream-quality-list__aside">
            <el-tag :type="camera.risk ? 'danger' : 'success'" size="small">{{ camera.risk ? '风险' : '正常' }}</el-tag>
            <span>失败 {{ camera.frameReadFailures }}</span>
          </div>
        </div>
      </div>
      <div v-else class="diagnostics-empty">暂无摄像头运行数据</div>
    </div>

    <div class="chart-container">
      <div class="chart-title">现场闭环</div>
      <div class="release-summary">
        <el-tag :type="fieldClosurePack.summary?.ready ? 'success' : 'warning'">
          {{ fieldClosurePack.summary?.ready ? '现场闭环完成' : '待补现场证据' }}
        </el-tag>
        <span>配置缺口 {{ fieldClosurePack.summary?.configuration_gap_actions || 0 }}</span>
        <span>传感器校准 {{ fieldClosurePack.summary?.sensor_calibration_actions || 0 }}</span>
        <span>运营验收 {{ fieldClosurePack.summary?.operations_actions || 0 }}</span>
        <span>待办总数 {{ fieldClosurePack.summary?.total_open_actions || 0 }}</span>
        <el-button :loading="fieldClosureLoading" @click="refreshFieldClosurePack">生成闭环包</el-button>
      </div>
      <div v-if="fieldClosureActions.length" class="field-closure-list" v-loading="fieldClosureLoading">
        <div v-for="action in fieldClosureActions" :key="action.action_id" class="field-closure-list__item">
          <div>
            <div class="field-closure-list__title">{{ formatFieldClosureArea(action.area) }} / {{ action.label || action.asset_id || '-' }}</div>
            <div class="field-closure-list__objective">{{ action.objective || '-' }}</div>
            <div class="field-closure-list__meta">证据：{{ (action.required_evidence || []).join('、') || '-' }}</div>
            <div class="field-closure-list__meta">验收：{{ action.acceptance || '-' }}</div>
          </div>
          <el-tag type="warning" size="small">现场待办</el-tag>
        </div>
      </div>
      <div v-else class="diagnostics-empty">暂无现场闭环待办</div>
    </div>

    <div class="field-closure-submission">
      <div class="field-closure-submission__toolbar">
        <el-input v-model="fieldClosureCapturedBy" placeholder="现场采集人" class="field-closure-submission__operator" />
        <el-select v-model="fieldClosureEvidenceSource" class="field-closure-submission__source">
          <el-option label="现场采集" value="field_capture" />
          <el-option label="现场文件" value="field" />
        </el-select>
        <input ref="fieldClosureEvidenceInput" class="field-closure-submission__file" type="file" multiple @change="uploadFieldClosureEvidence" />
        <el-button :loading="fieldClosureUploadLoading" @click="chooseFieldClosureEvidence">上传现场证据</el-button>
        <el-button @click="loadFieldClosureSubmissionTemplate">载入提交模板</el-button>
        <el-button type="primary" :loading="fieldClosureValidationLoading" @click="validateFieldClosureSubmission">校验提交</el-button>
      </div>
      <el-input v-model="fieldClosureSubmissionText" type="textarea" :rows="7" placeholder="粘贴或载入现场闭环提交 JSON；将上传后返回的路径填入对应 evidence.path。" />
      <div v-if="fieldClosureUploadedItems.length" class="field-closure-submission__uploads">
        <div v-for="item in fieldClosureUploadedItems" :key="item.evidence_id" class="field-closure-submission__upload-item">
          <span>{{ item.original_name }}</span>
          <code>{{ item.stored_path }}</code>
          <el-tag type="warning" size="small">未接受</el-tag>
        </div>
      </div>
      <div v-if="fieldClosureValidation" class="field-closure-submission__result">
        <el-tag :type="fieldClosureValidation.ready ? 'success' : 'warning'">
          {{ fieldClosureValidation.ready ? '提交校验通过' : `提交校验阻断 ${fieldClosureValidation.summary?.blocked_actions || 0} 项` }}
        </el-tag>
        <div v-for="item in fieldClosureValidationBlockedItems" :key="item.action_id" class="field-closure-submission__error">
          {{ item.area }} / {{ item.asset_id }}：{{ (item.errors || []).join('、') }}
        </div>
      </div>
    </div>

    <div class="chart-container">
      <div class="chart-title">正式发布检查</div>
      <div class="release-summary">
        <el-tag :type="hasProductionBlockingIssues ? 'danger' : 'success'">
          {{ hasProductionBlockingIssues ? '阻断正式发布' : '可正式发布' }}
        </el-tag>
        <span>检查时间 {{ formatTime(productionReleaseReadiness.checked_at) }}</span>
        <span>当前模型 {{ productionReleaseReadiness.summary?.active_model || '-' }}</span>
        <span>阶段 {{ productionReleaseReadiness.summary?.active_stage || '-' }}</span>
      </div>
      <div class="health-grid health-grid--compact" v-loading="loading">
        <div v-for="row in productionReleaseRows" :key="row.key" class="health-card">
          <div class="health-card__head">
            <span class="health-card__label">{{ row.label }}</span>
            <el-tag :type="row.ok ? 'success' : 'danger'" size="small">{{ row.ok ? '通过' : '阻断' }}</el-tag>
          </div>
          <div class="health-card__value">{{ row.value }}</div>
        </div>
      </div>
      <div v-for="issue in productionReleaseReadiness.issues" :key="issue.check" class="health-issue">
        <div class="health-issue__check">{{ issue.check }}</div>
        <div class="health-issue__message">{{ issue.message }}</div>
      </div>
      <div v-for="warning in productionReleaseReadiness.warnings" :key="`warning-${warning.check}`" class="health-issue health-issue--warning">
        <div class="health-issue__check">{{ warning.check }}</div>
        <div class="health-issue__message">{{ warning.message }}</div>
      </div>
      <div v-if="!hasProductionBlockingIssues && (productionReleaseReadiness.warnings || []).length === 0" class="diagnostics-empty">暂无正式发布阻断项</div>
    </div>

    <div class="chart-container">
      <div class="chart-title">操作审计</div>
      <div v-if="auditEventsAccessDenied" class="diagnostics-empty">当前账号无权查看操作审计。</div>
      <template v-else>
        <div class="audit-toolbar">
          <el-input v-model="auditFilters.actor" clearable placeholder="操作者" />
          <el-input v-model="auditFilters.action" clearable placeholder="动作" />
          <el-select v-model="auditFilters.outcome" clearable placeholder="结果">
            <el-option label="成功" value="success" />
            <el-option label="失败" value="failed" />
          </el-select>
          <el-input v-model="auditFilters.resource_type" clearable placeholder="资源类型" />
          <el-input v-model="auditFilters.resource_id" clearable placeholder="资源 ID" />
          <el-input v-model="auditFilters.date_from" clearable placeholder="开始时间 ISO" />
          <el-input v-model="auditFilters.date_to" clearable placeholder="结束时间 ISO" />
          <el-button :loading="auditLoading" @click="loadAuditEvents">筛选</el-button>
          <el-button @click="resetAuditFilters">重置</el-button>
          <el-button type="primary" @click="downloadAuditEvents">导出 CSV</el-button>
        </div>
        <div v-if="auditEvents.length" class="audit-list" v-loading="auditLoading">
          <div v-for="event in auditEvents" :key="event.id" class="audit-list__item">
            <div>
              <div class="audit-list__action">{{ event.action || '-' }}</div>
              <div class="audit-list__meta">
                {{ event.actor || 'system' }} / {{ event.outcome || '-' }} / {{ event.resource_type || '-' }} / {{ event.resource_id || '-' }}
              </div>
            </div>
            <div class="audit-list__time">{{ formatTime(event.created_at) }}</div>
          </div>
          <div class="audit-list__total">共 {{ auditEventsTotal }} 条，展示最近 {{ auditEvents.length }} 条。</div>
        </div>
        <div v-else class="diagnostics-empty">暂无操作审计记录</div>
      </template>
    </div>

    <div class="chart-container">
      <div class="chart-title">阻塞项</div>
      <div v-for="issue in readiness.issues" :key="issue.check" class="health-issue">
        <div class="health-issue__check">{{ issue.check }}</div>
        <div class="health-issue__message">{{ issue.message }}</div>
      </div>
      <div v-if="!hasBlockingIssues" class="diagnostics-empty">暂无阻塞项</div>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { ElButton, ElDialog, ElInput, ElMessage, ElOption, ElSelect, ElTag } from 'element-plus'
import { operationsApi, systemApi } from '@/api'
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
} from '@/utils/systemHealth'
import {
  buildCameraStreamQualityRows,
  buildOperationsSummaryRows
} from '@/utils/operationsHealth'

const loading = ref(false)
const exporting = ref(false)
const releasePackExporting = ref(false)
const opsRefreshLoading = ref(false)
const opsRefreshJob = ref(null)
const opsRefreshJobTimer = ref(null)
const opsRefreshJobs = ref([])
const opsCancelLoading = ref(false)
const releaseRegressionLoading = ref(false)
const postgresqlDrillLoading = ref(false)
const externalRoiReplayLoading = ref(false)
const diagnosticsExportLoading = ref(false)
const taskLogDialogVisible = ref(false)
const taskLogLoading = ref(false)
const taskLogTask = ref(null)
const taskLogs = ref({ stdout_tail: '', stderr_tail: '', error_message: '' })
const taskStatusFilter = ref('')
const taskSummary = ref({ total: 0, active: 0, counts: {}, success_rate: null, average_duration_seconds: null, queue_depth: 0, lease_expired: 0 })
const taskStorageHealth = ref({ ready: true, legacy_total: 0, generic_total: 0, difference_count: 0, can_repair: false })
const taskStorageRepairLoading = ref(false)
const workerHealth = ref({ items: [], counts: { online: 0, stale: 0, offline: 0 } })
const readiness = ref({ checks: {}, issues: [], checked_at: null })
const productionReleaseReadiness = ref({ summary: {}, checks: {}, issues: [], warnings: [], checked_at: null })
const fieldClosurePack = ref({ summary: {}, actions: [] })
const fieldClosureLoading = ref(false)
const fieldClosureEvidenceInput = ref(null)
const fieldClosureCapturedBy = ref('')
const fieldClosureEvidenceSource = ref('field_capture')
const fieldClosureUploadLoading = ref(false)
const fieldClosureUploadedItems = ref([])
const fieldClosureSubmissionText = ref('')
const fieldClosureValidationLoading = ref(false)
const fieldClosureValidation = ref(null)
const opsHealthSummary = ref({ summary: {}, components: [], blocking: [], checked_at: null, ready: false })
const operationsOverview = ref({ cameras: [], sensors: [], gateways: [], offline_risks: {} })
const auditEvents = ref([])
const auditEventsTotal = ref(0)
const auditLoading = ref(false)
const auditEventsAccessDenied = ref(false)
const auditFilters = ref({
  actor: '',
  action: '',
  outcome: '',
  resource_type: '',
  resource_id: '',
  date_from: '',
  date_to: ''
})
const healthRows = computed(() => buildHealthRows(readiness.value))
const productionReleaseRows = computed(() => buildProductionReleaseRows(productionReleaseReadiness.value))
const fieldClosureActions = computed(() => Array.isArray(fieldClosurePack.value.actions) ? fieldClosurePack.value.actions : [])
const fieldClosureValidationBlockedItems = computed(() =>
  Array.isArray(fieldClosureValidation.value?.items)
    ? fieldClosureValidation.value.items.filter(item => !item.ready)
    : []
)
const opsHealthRows = computed(() => buildOpsHealthComponentRows(opsHealthSummary.value))
const opsHealthBlockingRows = computed(() => buildOpsHealthBlockingRows(opsHealthSummary.value))
const operationsSummaryRows = computed(() => buildOperationsSummaryRows(operationsOverview.value))
const cameraStreamQualityRows = computed(() => buildCameraStreamQualityRows(operationsOverview.value, 6))
const hasBlockingIssues = computed(() => hasHealthBlockingIssues(readiness.value))
const hasProductionBlockingIssues = computed(() => hasProductionReleaseBlockingIssues(productionReleaseReadiness.value))
const hasOpsBlockingIssues = computed(() => hasOpsHealthBlockingIssues(opsHealthSummary.value))
const opsRefreshJobRunning = computed(() => ['queued', 'running', 'cancelling'].includes(opsRefreshJob.value?.status))
const canCancelOpsRefreshJob = computed(() => ['queued', 'running'].includes(opsRefreshJob.value?.status))

async function loadHealth() {
  loading.value = true
  try {
    const [readinessResult, releaseResult, fieldClosureResult, opsHealthResult, overviewResult, opsJobsResult, taskSummaryResult, taskStorageResult, workerResult] = await Promise.allSettled([
      systemApi.getReadiness(),
      systemApi.getProductionReleaseReadiness(),
      systemApi.getFieldClosurePack(),
      systemApi.getOpsHealthSummary(),
      operationsApi.getOverview(),
      systemApi.listBackgroundTasks({ status: taskStatusFilter.value, limit: 50 }),
      systemApi.getBackgroundTaskSummary({ limit: 200 }),
      systemApi.getBackgroundTaskStorageHealth({ limit: 200 }),
      systemApi.listBackgroundTaskWorkers({ stale_after_seconds: 30 })
    ])
    if (readinessResult.status === 'fulfilled') {
      readiness.value = readinessResult.value
    } else {
      const fallbackReadiness = getReadinessPayloadFromError(readinessResult.reason)
      if (fallbackReadiness) {
        readiness.value = fallbackReadiness
        ElMessage.warning('就绪检查未通过，已展示详细结果')
      } else {
        ElMessage.error(readinessResult.reason?.response?.data?.detail || '加载系统健康失败')
      }
    }
    if (releaseResult.status === 'fulfilled') {
      productionReleaseReadiness.value = releaseResult.value
    } else {
      ElMessage.error(releaseResult.reason?.response?.data?.detail || '加载正式发布检查失败')
    }
    if (fieldClosureResult.status === 'fulfilled') {
      fieldClosurePack.value = fieldClosureResult.value || fieldClosurePack.value
    } else {
      fieldClosurePack.value = { summary: {}, actions: [] }
    }
    if (opsHealthResult.status === 'fulfilled') {
      opsHealthSummary.value = opsHealthResult.value || opsHealthSummary.value
    } else {
      opsHealthSummary.value = { summary: {}, components: [], blocking: [], checked_at: null, ready: false }
      ElMessage.error(opsHealthResult.reason?.response?.data?.detail || '加载运维总览失败')
    }
    if (overviewResult.status === 'fulfilled') {
      operationsOverview.value = overviewResult.value || operationsOverview.value
    } else {
      operationsOverview.value = { cameras: [], sensors: [], gateways: [], offline_risks: {} }
      ElMessage.error(overviewResult.reason?.response?.data?.detail || '加载运行指标失败')
    }
    if (opsJobsResult.status === 'fulfilled') {
      opsRefreshJobs.value = Array.isArray(opsJobsResult.value?.items) ? opsJobsResult.value.items.slice(0, 5) : []
      if (!opsRefreshJob.value) {
        opsRefreshJob.value = opsRefreshJobs.value.find(job => ['queued', 'running', 'cancelling'].includes(job.status)) || null
        if (opsRefreshJobRunning.value) {
          scheduleOpsRefreshJobPoll(1000)
        }
      }
    } else {
      opsRefreshJobs.value = []
    }
    if (taskSummaryResult.status === 'fulfilled') {
      taskSummary.value = taskSummaryResult.value || taskSummary.value
    }
    if (taskStorageResult.status === 'fulfilled') {
      taskStorageHealth.value = taskStorageResult.value || taskStorageHealth.value
    }
    if (workerResult.status === 'fulfilled') {
      workerHealth.value = workerResult.value || workerHealth.value
    }
    await loadAuditEvents({ silent: true })
  } finally {
    loading.value = false
  }
}

async function refreshFieldClosurePack() {
  fieldClosureLoading.value = true
  try {
    const result = await systemApi.generateFieldClosurePack()
    fieldClosurePack.value = result || fieldClosurePack.value
    ElMessage.success(result?.summary?.ready ? '现场闭环包已通过' : '闭环包已更新，仍有待办项')
    await loadHealth()
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '生成现场闭环包失败')
  } finally {
    fieldClosureLoading.value = false
  }
}

function chooseFieldClosureEvidence() {
  if (!fieldClosureCapturedBy.value.trim()) {
    ElMessage.warning('请先填写现场采集人')
    return
  }
  fieldClosureEvidenceInput.value?.click()
}

function readFieldClosureEvidenceFile(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onerror = () => reject(reader.error || new Error('Failed to read evidence file'))
    reader.onload = () => {
      const result = String(reader.result || '')
      const separator = result.indexOf(',')
      resolve(separator >= 0 ? result.slice(separator + 1) : result)
    }
    reader.readAsDataURL(file)
  })
}

async function uploadFieldClosureEvidence(event) {
  const files = Array.from(event.target?.files || [])
  event.target.value = ''
  if (!files.length || !fieldClosureCapturedBy.value.trim()) {
    return
  }
  fieldClosureUploadLoading.value = true
  try {
    const payloadFiles = await Promise.all(files.map(async file => ({
      name: file.name,
      content_type: file.type,
      content_base64: await readFieldClosureEvidenceFile(file)
    })))
    const result = await systemApi.uploadFieldClosureEvidence({
      captured_by: fieldClosureCapturedBy.value.trim(),
      captured_at: new Date().toISOString(),
      source: fieldClosureEvidenceSource.value,
      files: payloadFiles
    })
    fieldClosureUploadedItems.value = [...(result?.items || []), ...fieldClosureUploadedItems.value]
    ElMessage.success('现场证据已上传，仍需填入提交模板并通过校验')
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '上传现场证据失败')
  } finally {
    fieldClosureUploadLoading.value = false
  }
}

function loadFieldClosureSubmissionTemplate() {
  const template = fieldClosurePack.value?.templates?.['field-closure-submission-template.json']
  if (!template) {
    ElMessage.warning('请先生成现场闭环包')
    return
  }
  fieldClosureSubmissionText.value = JSON.stringify(template, null, 2)
  fieldClosureValidation.value = null
}

async function validateFieldClosureSubmission() {
  let submission
  try {
    submission = JSON.parse(fieldClosureSubmissionText.value)
  } catch (_error) {
    ElMessage.error('现场闭环提交 JSON 格式无效')
    return
  }
  fieldClosureValidationLoading.value = true
  try {
    fieldClosureValidation.value = await systemApi.validateFieldClosureSubmission({ submission })
    ElMessage[fieldClosureValidation.value?.ready ? 'success' : 'warning'](
      fieldClosureValidation.value?.ready ? '现场闭环提交校验通过' : '提交仍有未满足的证据或验收条件'
    )
    await loadHealth()
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '校验现场闭环提交失败')
  } finally {
    fieldClosureValidationLoading.value = false
  }
}

async function repairTaskStorage() {
  taskStorageRepairLoading.value = true
  try {
    const result = await systemApi.repairBackgroundTaskStorage({ limit: 200 })
    taskStorageHealth.value = result?.after || taskStorageHealth.value
    ElMessage.success(result?.ready ? '任务存储已完成同步' : '任务存储已执行修复，请继续检查差异')
    await loadHealth()
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '修复任务存储失败')
  } finally {
    taskStorageRepairLoading.value = false
  }
}

async function refreshOpsHealthEvidence() {
  opsRefreshLoading.value = true
  try {
    const result = await systemApi.refreshOpsHealthSummary({ profile: 'light' })
    opsHealthSummary.value = result || opsHealthSummary.value
    ElMessage.success(result?.ready ? '巡检证据已刷新' : '巡检证据已刷新，仍有阻断项')
    await loadHealth()
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '刷新巡检证据失败')
  } finally {
    opsRefreshLoading.value = false
  }
}

function normalizeOpsRefreshJobResponse(result) {
  return result?.job || result || null
}

function clearOpsRefreshJobTimer() {
  if (opsRefreshJobTimer.value) {
    clearTimeout(opsRefreshJobTimer.value)
    opsRefreshJobTimer.value = null
  }
}

function scheduleOpsRefreshJobPoll(delay = 3000) {
  clearOpsRefreshJobTimer()
  if (!opsRefreshJob.value?.id || !opsRefreshJobRunning.value) {
    return
  }
  opsRefreshJobTimer.value = setTimeout(() => {
    pollOpsRefreshJob()
  }, delay)
}

async function startOpsHealthFullRegression() {
  try {
    const result = await systemApi.startOpsHealthRefreshJob({ profile: 'full-regression' })
    opsRefreshJob.value = normalizeOpsRefreshJobResponse(result)
    ElMessage.success('完整回归巡检已启动')
    scheduleOpsRefreshJobPoll(1000)
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '启动完整回归巡检失败')
  }
}

async function startReleaseRegressionTask() {
  releaseRegressionLoading.value = true
  try {
    const result = await systemApi.startBackgroundTask({ task_type: 'release_regression' })
    opsRefreshJob.value = result?.task || null
    ElMessage.success('发布回归任务已启动')
    scheduleOpsRefreshJobPoll(1000)
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '启动发布回归失败')
  } finally {
    releaseRegressionLoading.value = false
  }
}

async function startPostgresqlCutoverDrillTask() {
  postgresqlDrillLoading.value = true
  try {
    const result = await systemApi.startBackgroundTask({ task_type: 'postgresql_cutover_drill' })
    opsRefreshJob.value = result?.task || null
    ElMessage.success('PostgreSQL 切换演练已启动')
    scheduleOpsRefreshJobPoll(1000)
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '启动 PostgreSQL 切换演练失败')
  } finally {
    postgresqlDrillLoading.value = false
  }
}

async function startExternalRoiReplayTask() {
  externalRoiReplayLoading.value = true
  try {
    const result = await systemApi.startBackgroundTask({ task_type: 'external_roi_replay' })
    opsRefreshJob.value = result?.task || null
    ElMessage.success('外部 ROI 回放已启动')
    scheduleOpsRefreshJobPoll(1000)
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '启动外部 ROI 回放失败')
  } finally {
    externalRoiReplayLoading.value = false
  }
}

async function startDiagnosticsExportTask() {
  diagnosticsExportLoading.value = true
  try {
    const result = await systemApi.startBackgroundTask({ task_type: 'diagnostics_export' })
    opsRefreshJob.value = result?.task || null
    ElMessage.success('后台诊断包任务已启动')
    scheduleOpsRefreshJobPoll(1000)
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '启动后台诊断包失败')
  } finally {
    diagnosticsExportLoading.value = false
  }
}

async function pollOpsRefreshJob() {
  const jobId = opsRefreshJob.value?.id
  if (!jobId) {
    return
  }
  try {
    const isReleaseRegression = opsRefreshJob.value?.task_type === 'release_regression'
      || opsRefreshJob.value?.profile === 'release-regression'
    const isPostgresqlDrill = opsRefreshJob.value?.task_type === 'postgresql_cutover_drill'
      || opsRefreshJob.value?.profile === 'postgresql-cutover-drill'
    const isExternalRoiReplay = opsRefreshJob.value?.task_type === 'external_roi_replay'
      || opsRefreshJob.value?.profile === 'external-roi-replay'
    const isDiagnosticsExport = opsRefreshJob.value?.task_type === 'diagnostics_export'
      || opsRefreshJob.value?.profile === 'diagnostics-export'
    const isStandaloneTask = isReleaseRegression || isPostgresqlDrill || isExternalRoiReplay || isDiagnosticsExport
    const result = isStandaloneTask
      ? await systemApi.getBackgroundTask(jobId)
      : await systemApi.getOpsHealthRefreshJob(jobId)
    opsRefreshJob.value = normalizeOpsRefreshJobResponse(result)
    if (opsRefreshJob.value?.status === 'succeeded') {
      if (!isReleaseRegression && !isPostgresqlDrill && opsRefreshJob.value.result) {
        opsHealthSummary.value = opsRefreshJob.value.result
      }
      ElMessage.success(isReleaseRegression
        ? '发布回归已完成'
        : isPostgresqlDrill
          ? (opsRefreshJob.value.result?.postgresql_cutover_drill?.ready ? 'PostgreSQL 切换演练已完成' : 'PostgreSQL 切换演练完成，但未达到就绪条件')
          : isExternalRoiReplay
            ? (opsRefreshJob.value.result?.external_roi_replay?.ok ? '外部 ROI 回放已完成' : '外部 ROI 回放完成，但质量门禁未通过')
            : isDiagnosticsExport
              ? '后台诊断包已生成'
              : (opsRefreshJob.value.result?.ready ? '完整回归巡检已完成' : '完整回归巡检完成，仍有阻断项'))
      await loadHealth()
      return
    }
    if (opsRefreshJob.value?.status === 'failed') {
      ElMessage.error(opsRefreshJob.value.error?.message || '完整回归巡检失败')
      await loadHealth()
      return
    }
    if (opsRefreshJob.value?.status === 'cancelled') {
      ElMessage.warning(opsRefreshJob.value.error?.message || '完整回归巡检已取消')
      await loadHealth()
      return
    }
    scheduleOpsRefreshJobPoll()
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '查询巡检任务失败')
  }
}

async function cancelOpsRefreshJob() {
  const jobId = opsRefreshJob.value?.id
  if (!jobId) {
    return
  }
  opsCancelLoading.value = true
  try {
    const isReleaseRegression = opsRefreshJob.value?.task_type === 'release_regression'
      || opsRefreshJob.value?.profile === 'release-regression'
    const isPostgresqlDrill = opsRefreshJob.value?.task_type === 'postgresql_cutover_drill'
      || opsRefreshJob.value?.profile === 'postgresql-cutover-drill'
    const isExternalRoiReplay = opsRefreshJob.value?.task_type === 'external_roi_replay'
      || opsRefreshJob.value?.profile === 'external-roi-replay'
    const isDiagnosticsExport = opsRefreshJob.value?.task_type === 'diagnostics_export'
      || opsRefreshJob.value?.profile === 'diagnostics-export'
    const result = isReleaseRegression || isPostgresqlDrill || isExternalRoiReplay || isDiagnosticsExport
      ? await systemApi.cancelBackgroundTask(jobId, { reason: 'operator requested cancellation' })
      : await systemApi.cancelOpsHealthRefreshJob(jobId, { reason: 'operator requested cancellation' })
    opsRefreshJob.value = normalizeOpsRefreshJobResponse(result)
    ElMessage.warning(opsRefreshJob.value?.status === 'cancelled' ? '巡检任务已取消' : '已请求取消巡检任务')
    if (opsRefreshJobRunning.value) {
      scheduleOpsRefreshJobPoll(1000)
    } else {
      await loadHealth()
    }
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '取消巡检任务失败')
  } finally {
    opsCancelLoading.value = false
  }
}

function downloadOpsRefreshJobArchive(job) {
  if (!job?.id) {
    return
  }
  const archiveUrl = systemApi.getBackgroundTaskArchiveDownloadUrl
    ? systemApi.getBackgroundTaskArchiveDownloadUrl(job.id)
    : systemApi.getOpsHealthRefreshJobArchiveDownloadUrl(job.id)
  window.open(archiveUrl, '_blank')
}

function formatTaskSuccessRate(value) {
  return value === null || value === undefined ? '-' : `${(Number(value) * 100).toFixed(1)}%`
}

function formatTaskDuration(value) {
  if (value === null || value === undefined) {
    return '-'
  }
  const seconds = Number(value)
  if (seconds < 60) {
    return `${seconds.toFixed(1)} 秒`
  }
  return `${(seconds / 60).toFixed(1)} 分钟`
}

async function viewBackgroundTaskLogs(task) {
  if (!task?.id) {
    return
  }
  taskLogTask.value = task
  taskLogs.value = { stdout_tail: '', stderr_tail: '', error_message: '' }
  taskLogDialogVisible.value = true
  taskLogLoading.value = true
  try {
    const result = await systemApi.getBackgroundTaskLogs(task.id)
    taskLogTask.value = result?.task || task
    taskLogs.value = result?.logs || taskLogs.value
  } catch (error) {
    taskLogDialogVisible.value = false
    ElMessage.error(error.response?.data?.detail || '加载后台任务日志失败')
  } finally {
    taskLogLoading.value = false
  }
}

function getAuditQueryParams() {
  return {
    ...auditFilters.value,
    limit: 20,
    offset: 0
  }
}

async function loadAuditEvents(options = {}) {
  auditLoading.value = true
  try {
    const result = await systemApi.getAuditEvents(getAuditQueryParams())
    auditEvents.value = Array.isArray(result?.items) ? result.items : []
    auditEventsTotal.value = Number(result?.total || auditEvents.value.length)
    auditEventsAccessDenied.value = false
  } catch (error) {
    auditEvents.value = []
    auditEventsTotal.value = 0
    auditEventsAccessDenied.value = error?.response?.status === 403
    if (!auditEventsAccessDenied.value && !options.silent) {
      ElMessage.error(error.response?.data?.detail || '加载操作审计失败')
    }
  } finally {
    auditLoading.value = false
  }
}

function resetAuditFilters() {
  auditFilters.value = {
    actor: '',
    action: '',
    outcome: '',
    resource_type: '',
    resource_id: '',
    date_from: '',
    date_to: ''
  }
  loadAuditEvents()
}

function downloadAuditEvents() {
  window.open(systemApi.getAuditEventsExportUrl({ ...auditFilters.value, limit: 10000 }), '_blank')
}

async function downloadFieldDiagnostics() {
  exporting.value = true
  try {
    window.open(systemApi.getFieldDiagnosticsDownloadUrl(), '_blank')
    ElMessage.success('已生成自动脱敏现场诊断包')
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '生成诊断包失败')
  } finally {
    exporting.value = false
  }
}

async function downloadProductionReleaseEvidencePack() {
  releasePackExporting.value = true
  try {
    window.open(systemApi.getProductionReleaseEvidencePackDownloadUrl(), '_blank')
    ElMessage.success('已生成正式发布证据包')
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '生成正式发布证据包失败')
  } finally {
    releasePackExporting.value = false
  }
}

function formatTime(value) {
  if (!value) {
    return '-'
  }
  return new Date(value).toLocaleString('zh-CN')
}

function formatFieldClosureArea(area) {
  const labels = {
    camera: '摄像机',
    indicator: '指示灯',
    meter: '仪表',
    switch: '开关',
    audio: '音频',
    sensor: '传感器',
    shadow: '模型 shadow',
    operations: '现场运行',
    workflow: '告警流程'
  }
  return labels[area] || area || '现场任务'
}

onMounted(() => {
  loadHealth()
})

onUnmounted(() => {
  clearOpsRefreshJobTimer()
})
</script>

<style scoped lang="scss">
.health-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
}

.health-summary {
  margin-bottom: 16px;
  padding: 12px 0;
  border-bottom: 1px solid #e5e7eb;
}

.health-summary__status {
  font-size: 22px;
  font-weight: 700;
  color: #16a34a;
}

.health-summary__status--blocked {
  color: #dc2626;
}

.health-summary__meta,
.health-card__value,
.health-issue__message {
  margin-top: 4px;
  color: #64748b;
  font-size: 13px;
  word-break: break-all;
}

.health-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
  gap: 12px;
  margin-bottom: 16px;
}

.health-grid--compact {
  grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
}

.release-summary {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  margin-bottom: 12px;
  color: #475569;
  font-size: 13px;
}

.chart-title--sub {
  margin-top: 12px;
  font-size: 14px;
}

.audit-toolbar {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 8px;
  margin-bottom: 12px;
}

.health-card {
  min-height: 96px;
  padding: 14px;
  border-radius: 8px;
  border: 1px solid #e5e7eb;
  background: #fff;
}

.health-card__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.health-card__label,
.health-issue__check {
  font-weight: 600;
  color: #0f172a;
}

.health-issue {
  padding: 10px 0;
  border-bottom: 1px solid #e5e7eb;
}

.health-issue--warning .health-issue__check,
.health-issue--warning .health-issue__message {
  color: #b45309;
}

.field-closure-list {
  display: flex;
  flex-direction: column;
}

.field-closure-list__item {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 0;
  border-bottom: 1px solid #e5e7eb;
}

.field-closure-list__title {
  font-weight: 600;
  color: #0f172a;
}

.field-closure-list__objective,
.field-closure-list__meta {
  margin-top: 4px;
  color: #64748b;
  font-size: 13px;
  line-height: 1.55;
  word-break: break-word;
}

.field-closure-submission {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 12px 0 20px;
}

.field-closure-submission__toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.field-closure-submission__operator {
  width: 180px;
}

.field-closure-submission__source {
  width: 130px;
}

.field-closure-submission__file {
  display: none;
}

.field-closure-submission__uploads,
.field-closure-submission__result {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.field-closure-submission__upload-item {
  display: grid;
  grid-template-columns: minmax(120px, 220px) minmax(0, 1fr) auto;
  align-items: center;
  gap: 10px;
  padding: 8px 10px;
  border: 1px solid #e5e7eb;
  border-radius: 6px;
  font-size: 13px;
}

.field-closure-submission__upload-item code,
.field-closure-submission__error {
  overflow-wrap: anywhere;
  color: #64748b;
}

.field-closure-submission__error {
  font-size: 13px;
}

@media (max-width: 720px) {
  .field-closure-submission__operator,
  .field-closure-submission__source {
    width: 100%;
  }

  .field-closure-submission__upload-item {
    grid-template-columns: 1fr;
    gap: 4px;
  }
}

.runtime-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 12px;
}

.ops-health-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
  gap: 10px;
}

.ops-health-row {
  min-height: 78px;
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  padding: 12px;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  background: #fff;
}

.ops-health-row__label {
  font-weight: 600;
  color: #0f172a;
}

.ops-health-row__value {
  margin-top: 4px;
  color: #64748b;
  font-size: 13px;
  word-break: break-word;
}

.ops-refresh-job {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
  padding: 10px 0;
  border-top: 1px solid #e5e7eb;
  border-bottom: 1px solid #e5e7eb;
}

.ops-refresh-job__actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}

.ops-refresh-job__title,
.ops-blocking-list__title {
  font-weight: 600;
  color: #0f172a;
}

.ops-refresh-job__meta,
.ops-refresh-job__error,
.ops-blocking-list__message,
.ops-blocking-list__path {
  margin-top: 4px;
  color: #64748b;
  font-size: 13px;
  word-break: break-word;
}

.ops-refresh-job__error,
.ops-blocking-list__message {
  color: #dc2626;
}

.ops-blocking-list {
  margin-top: 12px;
}

.ops-blocking-list__item {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 0;
  border-top: 1px solid #fee2e2;
}

.ops-job-history {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-bottom: 12px;
}

.task-center-toolbar {
  display: flex;
  justify-content: flex-end;
  margin-bottom: 10px;
}

.task-summary-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
  gap: 8px;
  margin-bottom: 12px;
}

.task-summary-card {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 10px 12px;
  border: 1px solid #e5e7eb;
  border-radius: 6px;
  background: #f8fafc;
  color: #64748b;
  font-size: 13px;
}

.task-summary-card strong {
  color: #0f172a;
  font-size: 17px;
}

.task-summary-card__risk {
  color: #dc2626 !important;
}

.task-storage-health {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
  padding: 10px 12px;
  border: 1px solid #e5e7eb;
  border-radius: 6px;
  background: #fff;
}

.task-storage-health__title {
  color: #0f172a;
  font-weight: 600;
}

.task-storage-health__meta {
  margin-top: 3px;
  color: #64748b;
  font-size: 13px;
}

.task-storage-health__actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}

.worker-health {
  margin-bottom: 12px;
  padding: 10px 12px;
  border: 1px solid #e5e7eb;
  border-radius: 6px;
  background: #fff;
}

.worker-health__heading,
.worker-health__item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.worker-health__heading {
  color: #475569;
  font-size: 13px;
  font-weight: 600;
}

.worker-health__list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-top: 8px;
}

.worker-health__item {
  padding-top: 6px;
  border-top: 1px solid #f1f5f9;
  color: #64748b;
  font-size: 12px;
}

.ops-job-history__item {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  padding: 8px 0;
  border-bottom: 1px solid #e5e7eb;
}

.ops-job-history__actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}

.task-log-dialog__meta,
.task-log-dialog__label {
  color: #64748b;
  font-size: 13px;
}

.task-log-dialog__label {
  margin-top: 12px;
  margin-bottom: 6px;
  font-weight: 600;
}

.task-log-dialog__content {
  max-height: 220px;
  margin: 0;
  padding: 10px;
  overflow: auto;
  border: 1px solid #e5e7eb;
  border-radius: 6px;
  background: #0f172a;
  color: #e2e8f0;
  font: 12px/1.5 Consolas, monospace;
  white-space: pre-wrap;
  word-break: break-word;
}

.ops-job-history__title {
  font-weight: 600;
  color: #0f172a;
  word-break: break-word;
}

.ops-job-history__meta {
  margin-top: 3px;
  color: #64748b;
  font-size: 13px;
}

.runtime-card {
  display: grid;
  grid-template-columns: 1fr auto;
  gap: 6px 10px;
  align-items: center;
  padding: 12px;
  border-radius: 8px;
  background: #f8fafc;
}

.runtime-card span {
  color: #64748b;
  font-size: 12px;
}

.runtime-card strong {
  font-size: 22px;
  color: #0f172a;
}

.stream-quality-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.stream-quality-list__item {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 0;
  border-bottom: 1px solid #e5e7eb;
}

.stream-quality-list__name {
  font-weight: 600;
  color: #0f172a;
}

.stream-quality-list__meta,
.stream-quality-list__aside {
  color: #64748b;
  font-size: 13px;
}

.stream-quality-list__aside {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}

.audit-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.audit-list__item {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 0;
  border-bottom: 1px solid #e5e7eb;
}

.audit-list__action {
  font-weight: 600;
  color: #0f172a;
}

.audit-list__meta,
.audit-list__time,
.audit-list__total {
  color: #64748b;
  font-size: 13px;
  word-break: break-all;
}

.audit-list__total {
  padding-top: 4px;
}

@media (max-width: 900px) {
  .runtime-grid {
    grid-template-columns: 1fr;
  }

  .stream-quality-list__item {
    align-items: flex-start;
    flex-direction: column;
  }

  .ops-health-row {
    flex-direction: column;
  }
}
</style>

