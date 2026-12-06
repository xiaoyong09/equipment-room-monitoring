<template>
  <div class="copilot-workflows">
    <div class="page-panel">
      <div class="page-panel__header">
        <div>
          <h2>AI Copilot 工作流</h2>
          <p>查看自然语言生成的设备房识别任务，并回到摄像机继续推进。</p>
        </div>
        <el-button type="primary" :loading="loading" @click="loadWorkflows">
          刷新
        </el-button>
      </div>

      <div class="create-panel">
        <div class="create-panel__field">
          <el-select
            v-model="createForm.cameraId"
            filterable
            clearable
            :loading="camerasLoading"
            placeholder="摄像机（可选，支持自动匹配）"
          >
            <el-option
              v-for="camera in cameraOptions"
              :key="camera.id"
              :label="`${camera.name || camera.id} / ${camera.room || '-'}`"
              :value="camera.id"
            />
          </el-select>
          <div class="create-panel__hint">
            <span v-if="selectedCreateCameraLabel">当前选择：{{ selectedCreateCameraLabel }}</span>
            <span v-else>不选摄像机时，系统会按需求自动匹配候选摄像机并回填结果。</span>
          </div>
          <div v-if="createPreview && !createPreviewError" class="create-preview">
            <div class="create-preview__header">
              <span>解析结果</span>
              <el-tag size="small" :type="createPreviewPlan?.status === 'ready' ? 'success' : 'warning'">
                {{ getRoiTypeText(createPreviewIntent?.roi_type) }}
              </el-tag>
            </div>
            <div class="create-preview__grid">
              <div>
                <span>场景</span>
                <strong>{{ createPreviewIntent?.scene || '-' }}</strong>
              </div>
              <div>
                <span>推荐摄像机</span>
                <strong>{{ formatCameraLabel(createPreviewTargetCamera) }}</strong>
              </div>
            </div>
            <div v-if="createPreviewMatch?.candidate_count > 1" class="create-preview__note">
              {{ createPreviewMatch.selection_reason }}
            </div>
            <div v-if="createPreviewWarnings.length" class="create-preview__warning">
              <span v-for="warning in createPreviewWarnings.slice(0, 2)" :key="warning">{{ warning }}</span>
            </div>
          </div>
          <div v-else-if="createPreviewLoading" class="create-preview create-preview--loading">
            正在解析 Copilot 需求并匹配摄像机...
          </div>
        </div>
        <div class="create-panel__field">
          <el-input
            v-model="createForm.message"
            type="textarea"
            :rows="2"
            placeholder="输入自然语言需求，例如：帮我生成水泵房漏水识别算法"
          />
          <div class="create-panel__hint">
            先说需求，系统会理解场景、规划 ROI，并给出可继续推进的工作流。
          </div>
          <div v-if="createPreviewError" class="create-preview create-preview--error">
            {{ createPreviewError }}
          </div>
        </div>
        <el-button type="primary" :loading="createSubmitting" @click="submitCreateWorkflow">
          生成工作流
        </el-button>
      </div>

      <div class="filter-bar">
        <el-input
          v-model="filters.cameraId"
          clearable
          placeholder="摄像机 ID"
          @keyup.enter="loadWorkflows"
        />
        <el-select v-model="filters.status" clearable placeholder="状态">
          <el-option label="可推进" value="ready" />
          <el-option label="进行中" value="in_progress" />
          <el-option label="已部署" value="deployed" />
          <el-option label="已生成验收" value="accepted" />
          <el-option label="需补充" value="needs_input" />
          <el-option label="动作失败" value="action_failed" />
        </el-select>
        <el-select v-model="filters.roiType" clearable placeholder="ROI 类型">
          <el-option label="温度表" value="meter" />
          <el-option label="指示灯" value="indicator" />
          <el-option label="开关" value="switch" />
          <el-option label="漏水" value="water_leak" />
          <el-option label="未知" value="unknown" />
        </el-select>
        <el-button @click="resetFilters">重置</el-button>
        <el-button type="primary" plain @click="loadWorkflows">筛选</el-button>
      </div>

      <div class="summary-strip">
        <div>
          <span>总数</span>
          <strong>{{ summary.total }}</strong>
        </div>
        <div>
          <span>进行中</span>
          <strong>{{ summary.active }}</strong>
        </div>
        <div>
          <span>已生成验收</span>
          <strong>{{ summary.accepted }}</strong>
        </div>
        <div>
          <span>需补充</span>
          <strong>{{ summary.needsInput }}</strong>
        </div>
      </div>

      <el-table v-loading="loading" :data="items" border>
        <el-table-column prop="message" label="需求" min-width="260" show-overflow-tooltip />
        <el-table-column label="摄像机" min-width="220">
          <template #default="scope">
            <div v-if="scope?.row" class="camera-cell">
              <strong>{{ scope.row.camera_id || '-' }}</strong>
              <span>{{ formatCameraLabel(scope.row) }}</span>
            </div>
          </template>
        </el-table-column>
        <el-table-column prop="algorithm_type" label="算法" width="220" />
        <el-table-column label="状态" width="130">
          <template #default="scope">
            <el-tag v-if="scope?.row" :type="getWorkflowStatusType(scope.row.status)">
              {{ getWorkflowStatusText(scope.row.status) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="最后动作" min-width="170">
          <template #default="scope">
            <span>{{ scope?.row?.last_action_key || 'no_action' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="验收报告" min-width="170">
          <template #default="scope">
            <span>{{ scope?.row?.report_id || '-' }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="updated_at" label="更新时间" width="190" />
        <el-table-column label="操作" width="120" fixed="right">
          <template #default="scope">
            <div v-if="scope?.row" class="row-actions">
              <el-button link type="primary" :disabled="!scope.row.camera_id || !scope.row.workflow_id" @click="openWorkflowDetail(scope.row)">
                详情
              </el-button>
              <el-button link type="primary" :disabled="!scope.row.camera_id || !scope.row.workflow_id" @click="continueWorkflow(scope.row)">
                继续
              </el-button>
            </div>
          </template>
        </el-table-column>
      </el-table>

      <el-empty v-if="!loading && !items.length" description="暂无 Copilot 工作流" />
    </div>

    <el-drawer v-model="detailVisible" size="520px" title="Copilot 工作流详情">
      <div v-loading="detailLoading" class="detail-panel">
        <template v-if="selectedWorkflow">
          <div class="detail-summary">
            <div>
              <span>需求</span>
              <strong>{{ selectedWorkflow.message || selectedWorkflow.workflow_id }}</strong>
            </div>
            <div>
              <span>摄像机</span>
              <strong>{{ selectedWorkflow.camera_id || '-' }}</strong>
            </div>
            <div>
              <span>系统匹配</span>
              <strong>{{ formatCameraLabel(selectedWorkflow) }}</strong>
            </div>
            <div>
              <span>状态</span>
              <strong>{{ getWorkflowStatusText(selectedWorkflow.status) }}</strong>
            </div>
            <div>
              <span>报告</span>
              <strong>{{ selectedWorkflow.report_id || '-' }}</strong>
            </div>
          </div>

          <section class="detail-section">
            <div class="detail-section__title">下一步动作</div>
            <div v-if="pendingWorkflowActions.length" class="workflow-action-list">
              <div v-for="action in pendingWorkflowActions" :key="action.key" class="workflow-action-card">
                <div>
                  <strong>{{ action.label || getWorkflowActionLabel(action.key) }}</strong>
                  <span>{{ getWorkflowActionHelp(action.key) }}</span>
                </div>
                <div class="workflow-action-card__buttons">
                  <el-button
                    v-if="shouldOpenCameraForAction(action.key)"
                    size="small"
                    plain
                    :disabled="!selectedWorkflow.camera_id"
                    @click="continueWorkflow(selectedWorkflow)"
                  >
                    打开摄像机
                  </el-button>
                  <el-button
                    size="small"
                    type="primary"
                    :loading="isWorkflowActionSubmitting(action.key)"
                    @click="submitWorkflowAction(action)"
                  >
                    {{ getWorkflowActionButtonText(action.key) }}
                  </el-button>
                </div>
              </div>
            </div>
            <el-empty v-else description="暂无待推进动作" />
          </section>

          <section class="detail-section">
            <div class="detail-section__title">阶段</div>
            <div class="detail-list">
              <div v-for="stage in selectedWorkflow.stages || []" :key="stage.key" class="detail-row">
                <div>
                  <strong>{{ stage.title }}</strong>
                  <span>{{ stage.detail }}</span>
                </div>
                <el-tag size="small" :type="getWorkflowStatusType(stage.status)">
                  {{ getWorkflowStatusText(stage.status) }}
                </el-tag>
              </div>
            </div>
          </section>

          <section class="detail-section">
            <div class="detail-section__title">动作日志</div>
            <div class="detail-list">
              <div v-for="entry in selectedWorkflow.action_log || []" :key="`${entry.key}-${entry.occurred_at}`" class="detail-row">
                <div>
                  <strong>{{ entry.key }}</strong>
                  <span>{{ entry.operator || '-' }} / {{ entry.occurred_at || '-' }}</span>
                </div>
                <el-tag size="small" :type="getWorkflowStatusType(entry.status)">
                  {{ getWorkflowStatusText(entry.status) }}
                </el-tag>
              </div>
            </div>
          </section>

          <section v-if="selectedWorkflow.camera_match" class="detail-section">
            <div class="detail-section__title">系统匹配</div>
            <div class="detail-list">
              <div class="detail-row">
                <div>
                  <strong>匹配方式</strong>
                  <span>{{ selectedWorkflow.camera_match.selected_by || '-' }}</span>
                </div>
                <el-tag size="small" type="info">
                  {{ selectedWorkflow.camera_match.candidate_count || 0 }} 台候选
                </el-tag>
              </div>
              <div class="detail-row">
                <div>
                  <strong>匹配依据</strong>
                  <span>{{ selectedWorkflow.camera_match.selection_reason || '-' }}</span>
                </div>
              </div>
              <div
                v-for="candidate in selectedWorkflow.camera_match.candidates || []"
                :key="candidate.id"
                class="detail-row"
              >
                <div>
                  <strong>{{ formatCameraLabel(candidate) }}</strong>
                  <span>{{ candidate.reasons?.join(', ') || 'candidate' }}</span>
                </div>
                <el-tag size="small" :type="candidate.id === selectedWorkflow.camera_id ? 'success' : 'info'">
                  {{ candidate.id === selectedWorkflow.camera_id ? '已选中' : '候选' }}
                </el-tag>
              </div>
            </div>
          </section>

          <section v-if="selectedWorkflow.report_id" class="detail-section">
            <div class="detail-section__title">验收产物</div>
            <div class="detail-actions">
              <el-button
                size="small"
                type="primary"
                plain
                :href="cameraApi.getWaterLeakAcceptanceReportDownloadUrl(selectedWorkflow.report_id, 'markdown')"
                target="_blank"
              >
                下载 Markdown
              </el-button>
              <el-button
                size="small"
                type="primary"
                plain
                :href="cameraApi.getWaterLeakAcceptanceReportDownloadUrl(selectedWorkflow.report_id, 'pdf')"
                target="_blank"
              >
                下载 PDF
              </el-button>
            </div>
          </section>

          <div class="drawer-footer">
            <el-button @click="continueWorkflow(selectedWorkflow)">继续推进</el-button>
            <el-button type="primary" @click="detailVisible = false">关闭</el-button>
          </div>
        </template>
      </div>
    </el-drawer>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { cameraApi, copilotApi } from '@/api'

const router = useRouter()
const loading = ref(false)
const items = ref([])
const detailLoading = ref(false)
const detailVisible = ref(false)
const selectedWorkflow = ref(null)
const workflowActionSubmitting = ref({})
const camerasLoading = ref(false)
const cameraOptions = ref([])
const createSubmitting = ref(false)
const createPreview = ref(null)
const createPreviewLoading = ref(false)
const createPreviewError = ref('')
const createForm = ref({
  cameraId: '',
  message: '',
})
const filters = ref({
  cameraId: '',
  status: '',
  roiType: '',
})

const summary = computed(() => {
  const total = items.value.length
  const active = items.value.filter(item => ['ready', 'in_progress', 'deployed'].includes(item.status)).length
  const accepted = items.value.filter(item => item.status === 'accepted').length
  const needsInput = items.value.filter(item => item.status === 'needs_input').length
  return { total, active, accepted, needsInput }
})

const selectedCreateCamera = computed(() => {
  const targetId = String(createForm.value.cameraId || '').trim()
  if (!targetId) {
    return null
  }
  return cameraOptions.value.find(camera => String(camera.id || '').trim() === targetId) || null
})

const selectedCreateCameraLabel = computed(() => {
  const camera = selectedCreateCamera.value
  if (!camera) {
    return ''
  }
  const name = String(camera.name || camera.id || '').trim()
  const room = String(camera.room || '').trim()
  return room ? `${name} / ${room}` : name
})

const createPreviewIntent = computed(() => createPreview.value?.intent || {})
const createPreviewPlan = computed(() => createPreview.value?.plan || {})
const createPreviewTargetCamera = computed(() => createPreviewPlan.value?.target_camera || null)
const createPreviewMatch = computed(() => createPreviewPlan.value?.camera_match || {})
const createPreviewWarnings = computed(() => Array.isArray(createPreviewPlan.value?.warnings) ? createPreviewPlan.value.warnings : [])
const pendingWorkflowActions = computed(() => (
  Array.isArray(selectedWorkflow.value?.next_actions)
    ? selectedWorkflow.value.next_actions.filter(action => action?.status !== 'done' && action?.status !== 'skipped')
    : []
))

function getWorkflowStatusType(status) {
  const map = {
    done: 'success',
    ready: 'success',
    in_progress: 'warning',
    deployed: 'success',
    accepted: 'success',
    action_failed: 'danger',
    failed: 'danger',
    pending: 'info',
    manual_pending: 'warning',
    needs_input: 'warning',
    skipped: 'info',
  }
  return map[status] || 'info'
}

function getWorkflowStatusText(status) {
  if (status === 'done') return '完成'
  if (status === 'failed') return '失败'
  if (status === 'pending') return '待执行'
  if (status === 'manual_pending') return '待人工'
  if (status === 'skipped') return '跳过'
  const map = {
    ready: '可推进',
    in_progress: '进行中',
    deployed: '已部署',
    accepted: '已生成验收',
    action_failed: '动作失败',
    needs_input: '需补充',
  }
  return map[status] || status || '-'
}

function formatCameraLabel(row) {
  const cameraName = String(row?.target_camera_name || row?.name || '').trim()
  const cameraRoom = String(row?.target_camera_room || row?.room || '').trim()
  const cameraId = String(row?.target_camera_id || row?.camera_id || row?.id || '').trim()
  if (!cameraName && !cameraRoom) {
    return cameraId || '-'
  }
  const name = cameraName || cameraId || '-'
  return cameraRoom ? `${name} / ${cameraRoom}` : name
}

function getRoiTypeText(roiType) {
  const map = {
    meter: '仪表',
    indicator: '指示灯',
    switch: '开关',
    water_leak: '漏水',
    unknown: '未识别',
  }
  return map[String(roiType || '').trim()] || '未识别'
}

function getWorkflowActionLabel(actionKey) {
  const map = {
    complete_inputs: '补充需求信息',
    import_roi_draft: '导入 ROI 草稿',
    calibrate_roi_box: '人工校准 ROI',
    run_roi_preview: '启动 ROI 预览',
    capture_dry_baseline: '采集干燥基线',
    save_roi_config: '保存 ROI 配置',
    write_acceptance_report: '生成现场验收记录',
  }
  return map[String(actionKey || '').trim()] || actionKey || '动作'
}

function getWorkflowActionHelp(actionKey) {
  const map = {
    complete_inputs: '补充自然语言需求后重新生成工作流。',
    import_roi_draft: '建议进入摄像机详情，把 Copilot 草稿导入当前 ROI 配置草稿。',
    calibrate_roi_box: '需要在画面上人工拖拽 ROI 到真实风险区域。',
    run_roi_preview: '启动 ROI 预览并观察实时结果，确认检测输出稳定。',
    capture_dry_baseline: '水浸/漏水任务需要采集干燥基线后才能验收。',
    save_roi_config: '确认预览结果后保存 ROI 配置。',
    write_acceptance_report: '系统会基于当前摄像机水浸基线状态生成验收报告。',
  }
  return map[String(actionKey || '').trim()] || '记录该动作的推进结果。'
}

function getWorkflowActionButtonText(actionKey) {
  return actionKey === 'write_acceptance_report' ? '生成报告' : '标记完成'
}

function shouldOpenCameraForAction(actionKey) {
  return [
    'import_roi_draft',
    'calibrate_roi_box',
    'run_roi_preview',
    'capture_dry_baseline',
    'save_roi_config',
  ].includes(String(actionKey || '').trim())
}

function isWorkflowActionSubmitting(actionKey) {
  return Boolean(workflowActionSubmitting.value?.[actionKey])
}

async function submitWorkflowAction(action) {
  const workflowId = String(selectedWorkflow.value?.workflow_id || '').trim()
  const actionKey = String(action?.key || '').trim()
  if (!workflowId || !actionKey) {
    return
  }
  workflowActionSubmitting.value = {
    ...workflowActionSubmitting.value,
    [actionKey]: true,
  }
  try {
    const payload = {
      status: 'done',
      note: actionKey === 'write_acceptance_report' ? '从 Copilot 工作流页生成验收报告。' : '从 Copilot 工作流页手动确认完成。',
      result: {},
    }
    if (actionKey === 'write_acceptance_report') {
      payload.camera_id = selectedWorkflow.value.camera_id
    }
    selectedWorkflow.value = await copilotApi.recordWorkflowAction(workflowId, actionKey, payload)
    await loadWorkflows()
    ElMessage.success(actionKey === 'write_acceptance_report' ? '验收报告已生成' : '工作流动作已记录')
  } catch (error) {
    ElMessage.error(error?.response?.data?.detail?.message || error?.response?.data?.detail || error?.message || '工作流动作记录失败')
  } finally {
    const next = { ...workflowActionSubmitting.value }
    delete next[actionKey]
    workflowActionSubmitting.value = next
  }
}

let createPreviewTimer = null
let createPreviewRequestId = 0

function clearCreatePreviewTimer() {
  if (createPreviewTimer) {
    window.clearTimeout(createPreviewTimer)
    createPreviewTimer = null
  }
}

async function refreshCreatePreview() {
  const message = String(createForm.value.message || '').trim()
  const cameraId = String(createForm.value.cameraId || '').trim()
  if (!message) {
    createPreview.value = null
    createPreviewError.value = ''
    createPreviewLoading.value = false
    return
  }

  const requestId = ++createPreviewRequestId
  createPreviewLoading.value = true
  createPreviewError.value = ''
  try {
    const response = await copilotApi.parse({
      message,
      camera_id: cameraId,
    })
    if (requestId !== createPreviewRequestId) {
      return
    }
    createPreview.value = response
  } catch (error) {
    if (requestId !== createPreviewRequestId) {
      return
    }
    createPreview.value = null
    createPreviewError.value = error?.response?.data?.detail || error?.message || 'Copilot 需求解析失败'
  } finally {
    if (requestId === createPreviewRequestId) {
      createPreviewLoading.value = false
    }
  }
}

function scheduleCreatePreview() {
  clearCreatePreviewTimer()
  createPreviewTimer = window.setTimeout(() => {
    refreshCreatePreview()
  }, 450)
}

async function loadWorkflows() {
  loading.value = true
  try {
    const response = await copilotApi.workflows({
      cameraId: filters.value.cameraId.trim(),
      status: filters.value.status,
      roiType: filters.value.roiType,
    })
    items.value = Array.isArray(response?.items) ? response.items : []
  } catch (error) {
    ElMessage.error(error?.response?.data?.detail || error?.message || 'Copilot 工作流加载失败')
  } finally {
    loading.value = false
  }
}

async function loadCameras() {
  camerasLoading.value = true
  try {
    const response = await cameraApi.getAll()
    cameraOptions.value = Array.isArray(response) ? response : []
  } catch (error) {
    ElMessage.warning(error?.response?.data?.detail || error?.message || '摄像机列表加载失败')
  } finally {
    camerasLoading.value = false
  }
}

async function submitCreateWorkflow() {
  const cameraId = String(createForm.value.cameraId || '').trim()
  const message = String(createForm.value.message || '').trim()
  if (!message) {
    ElMessage.warning('请输入 Copilot 需求')
    return
  }
  createSubmitting.value = true
  try {
    const workflow = await copilotApi.createWorkflow({
      camera_id: cameraId,
      message,
    })
    filters.value.cameraId = String(workflow?.camera_id || cameraId || '').trim()
    createForm.value.cameraId = String(workflow?.camera_id || cameraId || '').trim()
    await loadWorkflows()
    selectedWorkflow.value = workflow
    detailVisible.value = true
    createForm.value.message = ''
    createPreview.value = null
    createPreviewError.value = ''
    ElMessage.success('Copilot 工作流已生成')
  } catch (error) {
    ElMessage.error(error?.response?.data?.detail || error?.message || 'Copilot 工作流生成失败')
  } finally {
    createSubmitting.value = false
  }
}

async function openWorkflowDetail(row) {
  const workflowId = String(row?.workflow_id || '').trim()
  if (!workflowId) {
    return
  }
  detailVisible.value = true
  detailLoading.value = true
  selectedWorkflow.value = null
  try {
    selectedWorkflow.value = await copilotApi.workflow(workflowId)
  } catch (error) {
    ElMessage.error(error?.response?.data?.detail || error?.message || 'Copilot 工作流详情加载失败')
  } finally {
    detailLoading.value = false
  }
}

function resetFilters() {
  filters.value = {
    cameraId: '',
    status: '',
    roiType: '',
  }
  loadWorkflows()
}

function continueWorkflow(row) {
  router.push({
    name: 'CameraDetail',
    params: { id: row.camera_id },
    query: { copilotWorkflowId: row.workflow_id },
  })
}

onMounted(() => {
  loadWorkflows()
  loadCameras()
})

watch(
  [() => createForm.value.message, () => createForm.value.cameraId],
  () => {
    scheduleCreatePreview()
  },
  { immediate: true }
)

onBeforeUnmount(() => {
  clearCreatePreviewTimer()
})
</script>

<style scoped lang="scss">
.copilot-workflows {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.page-panel {
  background: #fff;
  border-radius: 8px;
  padding: 18px;
  box-shadow: 0 2px 10px rgba(15, 23, 42, 0.06);
}

.page-panel__header {
  display: flex;
  justify-content: space-between;
  gap: 16px;
  align-items: flex-start;
  margin-bottom: 16px;
}

.page-panel__header h2 {
  margin: 0 0 6px;
  font-size: 20px;
  font-weight: 700;
}

.page-panel__header p {
  margin: 0;
  color: #64748b;
}

.create-panel {
  display: grid;
  grid-template-columns: minmax(220px, 0.8fr) minmax(280px, 1.8fr) auto;
  gap: 10px;
  align-items: stretch;
  margin-bottom: 14px;
  padding: 12px;
  border: 1px solid #dbeafe;
  border-radius: 8px;
  background: #f8fbff;
}

.create-panel__field {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.create-panel__hint {
  color: #64748b;
  font-size: 12px;
  line-height: 1.4;
}

.create-preview {
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  padding: 10px;
  background: #fff;
}

.create-preview--loading,
.create-preview--error {
  color: #475569;
  font-size: 12px;
}

.create-preview--error {
  border-color: #fecaca;
  background: #fff5f5;
  color: #b91c1c;
}

.create-preview__header {
  display: flex;
  justify-content: space-between;
  gap: 8px;
  align-items: center;
  margin-bottom: 8px;
  color: #0f172a;
  font-size: 12px;
  font-weight: 600;
}

.create-preview__grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}

.create-preview__grid > div {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.create-preview__grid span {
  color: #64748b;
  font-size: 11px;
}

.create-preview__grid strong {
  color: #0f172a;
  font-size: 12px;
  font-weight: 600;
}

.create-preview__note,
.create-preview__warning {
  margin-top: 8px;
  color: #475569;
  font-size: 12px;
  line-height: 1.5;
}

.create-preview__warning {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.create-panel :deep(.el-button) {
  min-height: 54px;
}

.filter-bar {
  display: grid;
  grid-template-columns: minmax(180px, 1.2fr) minmax(150px, 0.8fr) minmax(150px, 0.8fr) auto auto;
  gap: 10px;
  align-items: center;
  margin-bottom: 14px;
}

.summary-strip {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
  margin-bottom: 16px;
}

.summary-strip > div {
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  padding: 12px;
  background: #f8fafc;
}

.summary-strip span {
  display: block;
  color: #64748b;
  font-size: 13px;
}

.summary-strip strong {
  display: block;
  margin-top: 4px;
  color: #0f172a;
  font-size: 22px;
}

.row-actions {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}

.detail-panel {
  min-height: 240px;
}

.detail-summary {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
  margin-bottom: 16px;
}

.detail-summary > div {
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  padding: 10px;
  background: #f8fafc;
}

.detail-summary span {
  display: block;
  color: #64748b;
  font-size: 12px;
}

.detail-summary strong {
  display: block;
  margin-top: 4px;
  color: #0f172a;
  font-size: 14px;
}

.camera-cell {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.camera-cell strong {
  color: #0f172a;
  font-size: 13px;
}

.camera-cell span {
  color: #64748b;
  font-size: 12px;
}

.detail-section {
  margin-top: 16px;
}

.detail-section__title {
  margin-bottom: 8px;
  font-weight: 600;
  color: #0f172a;
}

.detail-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.detail-row {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  align-items: center;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  padding: 10px;
}

.detail-row strong {
  display: block;
  font-size: 13px;
}

.detail-row span {
  display: block;
  margin-top: 2px;
  color: #64748b;
  font-size: 12px;
}

.detail-actions {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}

.workflow-action-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.workflow-action-card {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  align-items: center;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  padding: 10px;
  background: #f8fafc;
}

.workflow-action-card strong {
  display: block;
  font-size: 13px;
  color: #0f172a;
}

.workflow-action-card span {
  display: block;
  margin-top: 2px;
  color: #64748b;
  font-size: 12px;
  line-height: 1.4;
}

.workflow-action-card__buttons {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}

.drawer-footer {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 18px;
}

@media (max-width: 960px) {
  .create-panel,
  .filter-bar,
  .summary-strip {
    grid-template-columns: 1fr;
  }
  .detail-summary {
    grid-template-columns: 1fr;
  }
}
</style>
