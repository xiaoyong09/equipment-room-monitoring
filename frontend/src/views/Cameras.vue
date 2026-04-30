<template>
  <div class="page-container">
    <div class="page-header cameras-header">
      <div>
        <h2 class="page-title">摄像头管理</h2>
        <div class="page-subtitle">支持批量启停分析、批量导入设备与跳转 ROI 调试</div>
      </div>
      <div class="header-actions">
        <el-button @click="importVisible = true">批量导入</el-button>
        <el-button type="primary" @click="showAddDialog">
          <el-icon><Plus /></el-icon>
          添加摄像头
        </el-button>
      </div>
    </div>

    <div class="table-container">
      <div class="bulk-toolbar">
        <div class="bulk-toolbar__meta">已选择 {{ selectedIds.length }} 台摄像头</div>
        <div class="bulk-toolbar__actions">
          <el-button :disabled="selectedIds.length === 0" type="success" @click="bulkStart">批量启动分析</el-button>
          <el-button :disabled="selectedIds.length === 0" type="warning" @click="bulkStop">批量停止分析</el-button>
          <el-button :disabled="selectedIds.length === 0" type="primary" plain @click="bulkCaptureWaterLeakBaselines">Capture Water Baselines</el-button>
          <el-button :disabled="selectedIds.length === 0" type="danger" plain @click="bulkClearWaterLeakBaselines">Clear Water Baselines</el-button>
          <el-button :disabled="selectedIds.length === 0" plain @click="reviewWaterLeakSummary">Review Water Summary</el-button>
        </div>
      </div>

      <div v-if="currentRoomScope" class="room-scope-banner">
        <div>
          <div class="room-scope-banner__title">Room Scope</div>
          <div class="room-scope-banner__meta">
            {{ currentRoomScope }} | {{ cameras.length }} cameras selected for the water workflow
          </div>
          <div v-if="currentRoomWaterAcceptance" class="room-scope-banner__queue">
            <el-tag type="danger">Targets {{ roomRemediationTargets.length }}</el-tag>
            <el-tag type="warning">Pending ROI {{ currentRoomWaterAcceptance.pending_roi_count || 0 }}</el-tag>
            <el-tag type="danger">File Missing {{ currentRoomWaterAcceptance.file_missing_count || 0 }}</el-tag>
            <el-tag
              v-if="currentRoomWaterAcceptance.report_needs_refresh"
              :type="getWaterAcceptanceReportFreshnessTag(currentRoomWaterAcceptance.report_freshness)"
            >
              {{ getWaterAcceptanceReportFreshnessText(currentRoomWaterAcceptance.report_freshness) }}
            </el-tag>
            <el-button
              v-if="roomRemediationTargets.length > 0"
              size="small"
              type="danger"
              plain
              @click="openRoomRemediationTarget(roomRemediationTargets[0])"
            >
              Fix First
            </el-button>
            <el-button
              v-for="(target, index) in roomRemediationTargets.slice(0, 3)"
              :key="`${target.camera_id}-${target.roi_id || 'no-roi'}-${target.issue_code}`"
              size="small"
              plain
              @click="openRoomRemediationTarget(target)"
            >
              {{ index + 1 }}. {{ target.camera_name }}<span v-if="target.roi_name"> / {{ target.roi_name }}</span>
            </el-button>
            <span v-if="roomRemediationTargets.length > 3" class="room-scope-banner__more">
              +{{ roomRemediationTargets.length - 3 }} more
            </span>
          </div>
        </div>
        <div class="room-scope-banner__actions">
          <el-button size="small" plain @click="reviewWaterLeakSummary">Open Summary</el-button>
          <el-button size="small" plain @click="openWaterLeakAcceptanceHistory()">Saved Reports</el-button>
          <el-button size="small" @click="clearRoomScope">Show All Cameras</el-button>
        </div>
      </div>

      <el-table ref="cameraTableRef" :data="cameras" v-loading="loading" @selection-change="handleSelectionChange">
        <el-table-column type="selection" width="48" />
        <el-table-column prop="name" label="名称" min-width="160">
          <template #default="{ row }">
            <el-button link type="primary" @click="$router.push(`/cameras/${row.id}`)">
              {{ row.name }}
            </el-button>
          </template>
        </el-table-column>
        <el-table-column prop="ip" label="IP地址" width="150" />
        <el-table-column prop="camera_type" label="类型" width="120">
          <template #default="{ row }">
            {{ getCameraTypeText(row.camera_type) }}
          </template>
        </el-table-column>
        <el-table-column prop="room" label="机房" width="120" />
        <el-table-column prop="location" label="位置" min-width="160" />
        <el-table-column prop="status" label="状态" width="120">
          <template #default="{ row }">
            <el-tag :type="getStatusTag(row.status)">{{ getStatusText(row.status) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="300" fixed="right">
          <template #default="{ row }">
            <div v-if="currentRoomScope && getRoomCameraRemediationTargets(row.id).length > 0" class="remediation-cell">
              <el-tag size="small" type="danger">
                {{ getRoomCameraRemediationTargets(row.id)[0].issue_label }}
              </el-tag>
              <span v-if="getRoomCameraRemediationTargets(row.id)[0].roi_name" class="remediation-cell__meta">
                {{ getRoomCameraRemediationTargets(row.id)[0].roi_name }}
              </span>
              <span v-if="getRoomCameraRemediationTargets(row.id).length > 1" class="remediation-cell__meta">
                +{{ getRoomCameraRemediationTargets(row.id).length - 1 }}
              </span>
              <el-button link type="primary" @click="openRoomRemediationTarget(getRoomCameraRemediationTargets(row.id)[0])">
                处理
              </el-button>
            </div>
            <el-button
              v-if="row.status !== 'analyzing'"
              type="success"
              size="small"
              @click="startAnalysis(row.id)"
            >
              启动分析
            </el-button>
            <el-button
              v-else
              type="warning"
              size="small"
              @click="stopAnalysis(row.id)"
            >
              停止分析
            </el-button>
            <el-button size="small" @click="$router.push(`/cameras/${row.id}`)">ROI调试</el-button>
            <el-button size="small" @click="editCamera(row)">编辑</el-button>
            <el-popconfirm title="确定删除该摄像头？" @confirm="deleteCamera(row.id)">
              <template #reference>
                <el-button type="danger" size="small">删除</el-button>
              </template>
            </el-popconfirm>
          </template>
        </el-table-column>
      </el-table>
    </div>

    <el-dialog v-model="dialogVisible" :title="isEdit ? '编辑摄像头' : '添加摄像头'" width="520px">
      <el-form :model="form" label-width="100px">
        <el-form-item label="名称" required>
          <el-input v-model="form.name" placeholder="请输入摄像头名称" />
        </el-form-item>
        <el-form-item label="IP地址" required>
          <el-input v-model="form.ip" placeholder="请输入IP地址" />
        </el-form-item>
        <el-form-item label="类型">
          <el-select v-model="form.camera_type" placeholder="请选择">
            <el-option label="海康威视" value="hikvision" />
            <el-option label="萤石" value="ezviz" />
            <el-option label="大华" value="dahua" />
            <el-option label="宇视" value="uniview" />
          </el-select>
        </el-form-item>
        <el-form-item label="用户名">
          <el-input v-model="form.username" placeholder="默认 admin" />
        </el-form-item>
        <el-form-item label="密码">
          <el-input v-model="form.password" type="password" show-password />
        </el-form-item>
        <el-form-item label="机房">
          <el-input v-model="form.room" />
        </el-form-item>
        <el-form-item label="位置">
          <el-input v-model="form.location" />
        </el-form-item>
        <el-form-item label="RTSP地址">
          <el-input v-model="form.rtsp_url" placeholder="可选，留空时自动生成" />
        </el-form-item>
        <el-form-item label="机房类型">
          <el-select v-model="form.config.room_type" placeholder="请选择机房类型" @change="handleRoomTypeChange">
            <el-option
              v-for="item in roomTypeOptions"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="风险模板">
          <el-select v-model="form.config.risk_profile" placeholder="请选择风险模板" @change="handleRiskProfileChange">
            <el-option
              v-for="item in riskProfileOptions"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="识别任务">
          <el-select v-model="form.config.detect_types" multiple collapse-tags collapse-tags-tooltip>
            <el-option
              v-for="item in detectionOptions"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" @click="submitForm">确定</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="importVisible" title="批量导入摄像头" width="720px">
      <el-alert type="info" :closable="false" show-icon title="请输入 JSON 数组，每项至少包含 name 和 ip。" />
      <el-input v-model="importText" type="textarea" :rows="14" class="import-box" />
      <template #footer>
        <el-button @click="importVisible = false">取消</el-button>
        <el-button type="primary" @click="submitImport">导入</el-button>
      </template>
    </el-dialog>
    <el-dialog v-model="waterLeakSummaryVisible" title="Water Leak Commissioning Summary" width="1180px">
      <div class="summary-toolbar">
        <div class="summary-toolbar__meta">
          <el-tag type="info">Requested {{ waterLeakSummary.requested || 0 }}</el-tag>
          <el-tag type="success">Processed {{ waterLeakSummary.processed || 0 }}</el-tag>
          <el-tag :type="(waterLeakSummary.failed || 0) > 0 ? 'danger' : 'info'">Failed {{ waterLeakSummary.failed || 0 }}</el-tag>
          <span v-if="waterLeakSummaryExportedAt" class="summary-toolbar__stamp">Loaded {{ waterLeakSummaryExportedAt }}</span>
        </div>
        <div class="summary-toolbar__actions">
          <el-button :disabled="waterLeakSummaryRows.length === 0" plain @click="openWaterLeakAcceptanceReport">Build Acceptance Report</el-button>
          <el-button plain @click="openWaterLeakAcceptanceHistory">Saved Reports</el-button>
          <el-button :disabled="waterLeakSummaryRows.length === 0" @click="exportWaterLeakSummaryJson">Export JSON</el-button>
          <el-button :disabled="waterLeakSummaryRows.length === 0" type="primary" plain @click="exportWaterLeakSummaryCsv">Export CSV</el-button>
        </div>
      </div>

      <el-table :data="waterLeakSummaryRows" v-loading="waterLeakSummaryLoading" max-height="460">
        <el-table-column prop="camera_name" label="Camera" min-width="160" />
        <el-table-column prop="room" label="Room" min-width="130" />
        <el-table-column prop="location" label="Location" min-width="140" />
        <el-table-column prop="roi_name" label="ROI" min-width="140" />
        <el-table-column label="Status" min-width="140">
          <template #default="{ row }">
            <el-tag :type="row.baseline_status === 'captured' ? 'success' : (row.baseline_status === 'no_roi' ? 'info' : 'warning')">
              {{ row.baseline_status_text }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="baseline_captured_at" label="Captured At" min-width="170" />
        <el-table-column label="Thresholds" min-width="160">
          <template #default="{ row }">
            <span>{{ row.diff_threshold || '-' }} / {{ row.change_ratio_threshold || '-' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="Last Audit" min-width="210">
          <template #default="{ row }">
            <span>{{ row.last_audit_action || '-' }} / {{ row.last_audit_operator || '-' }} / {{ row.last_audit_at || '-' }}</span>
          </template>
        </el-table-column>
      </el-table>
    </el-dialog>
    <el-dialog v-model="waterLeakAcceptanceVisible" title="Water Leak Acceptance Report" width="980px">
      <el-form :model="waterLeakAcceptanceMeta" label-width="140px">
        <el-form-item label="Report Name">
          <el-input v-model="waterLeakAcceptanceMeta.report_name" />
        </el-form-item>
        <el-form-item label="Room Name">
          <el-input v-model="waterLeakAcceptanceMeta.room_name" />
        </el-form-item>
        <el-form-item label="Operator">
          <el-input v-model="waterLeakAcceptanceMeta.operator" />
        </el-form-item>
        <el-form-item label="Reviewer">
          <el-input v-model="waterLeakAcceptanceMeta.reviewer" />
        </el-form-item>
        <el-form-item label="Notes">
          <el-input v-model="waterLeakAcceptanceMeta.notes" type="textarea" :rows="3" />
        </el-form-item>
      </el-form>

      <div class="acceptance-checklist">
        <div v-if="waterLeakAcceptanceCurrentReportId" class="acceptance-checklist__saved">
          <el-tag type="success">Saved {{ waterLeakAcceptanceCurrentReportId }}</el-tag>
        </div>
        <div v-else-if="waterLeakAcceptanceRefreshSourceReportId" class="acceptance-checklist__saved">
          <el-tag type="warning">Refreshing {{ waterLeakAcceptanceRefreshSourceReportId }}</el-tag>
        </div>
        <div
          v-for="item in waterLeakAcceptanceChecklist"
          :key="item.id"
          class="acceptance-checklist__row"
        >
          <div class="acceptance-checklist__label">{{ item.label }}</div>
          <el-select v-model="item.status" class="acceptance-checklist__status">
            <el-option label="Pass" value="pass" />
            <el-option label="Fail" value="fail" />
            <el-option label="Pending" value="pending" />
          </el-select>
          <el-input v-model="item.note" placeholder="Optional note" />
        </div>
      </div>

      <template #footer>
        <el-button @click="waterLeakAcceptanceVisible = false">Close</el-button>
        <el-button plain @click="openWaterLeakAcceptanceHistory">Saved Reports</el-button>
        <el-button :loading="waterLeakAcceptanceSaveLoading" type="success" @click="saveWaterLeakAcceptanceReport">Save Report</el-button>
        <el-button :disabled="waterLeakSummaryRows.length === 0" @click="exportWaterLeakAcceptanceJson">Export JSON</el-button>
        <el-button :disabled="waterLeakSummaryRows.length === 0" type="primary" @click="exportWaterLeakAcceptanceMarkdown">Export Markdown</el-button>
        <el-button :disabled="!waterLeakAcceptanceCurrentReportId" @click="downloadWaterLeakAcceptanceArtifact('docx')">Download DOCX</el-button>
        <el-button :disabled="!waterLeakAcceptanceCurrentReportId" @click="downloadWaterLeakAcceptanceArtifact('pdf')">Download PDF</el-button>
      </template>
    </el-dialog>
    <el-dialog v-model="waterLeakAcceptanceHistoryVisible" title="Saved Water Acceptance Reports" width="1120px">
      <div class="summary-toolbar">
        <div class="summary-toolbar__meta">
          <el-tag type="info">Reports {{ waterLeakAcceptanceHistory.length }}</el-tag>
          <el-tag v-if="waterLeakAcceptanceHistoryRoomFilter" type="primary">Room {{ waterLeakAcceptanceHistoryRoomFilter }}</el-tag>
          <el-tag v-if="filteredWaterLeakAcceptanceHistoryStaleCount > 0" type="warning">
            Refresh Needed {{ filteredWaterLeakAcceptanceHistoryStaleCount }}
          </el-tag>
        </div>
        <div class="summary-toolbar__actions">
          <el-input
            v-model="waterLeakAcceptanceHistoryRoomFilter"
            class="summary-toolbar__room-filter"
            clearable
            placeholder="Filter room"
          />
          <span class="summary-toolbar__label">Keep Latest</span>
          <el-input v-model="waterLeakAcceptanceRetentionCount" class="summary-toolbar__count" />
          <el-button :loading="waterLeakAcceptanceCleanupLoading" type="warning" plain @click="cleanupWaterLeakAcceptanceReports">Cleanup</el-button>
        </div>
      </div>
      <el-table :data="filteredWaterLeakAcceptanceHistory" v-loading="waterLeakAcceptanceHistoryLoading" max-height="460">
        <el-table-column prop="report_name" label="Report" min-width="220" />
        <el-table-column prop="room_name" label="Room" min-width="140" />
        <el-table-column prop="overall_status" label="Status" min-width="120">
          <template #default="{ row }">
            <el-tag :type="getWaterAcceptanceStatusTag(row.overall_status)">{{ row.overall_status }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="Freshness" min-width="160">
          <template #default="{ row }">
            <div class="history-freshness">
              <el-tag :type="getWaterAcceptanceReportFreshnessTag(row.report_freshness)">
                {{ getWaterAcceptanceReportFreshnessText(row.report_freshness) }}
              </el-tag>
            </div>
          </template>
        </el-table-column>
        <el-table-column prop="checked_at" label="Checked At" min-width="170" />
        <el-table-column prop="saved_at" label="Saved At" min-width="170" />
        <el-table-column label="Actions" width="430" fixed="right">
          <template #default="{ row }">
            <el-button size="small" type="primary" @click="loadSavedWaterLeakAcceptanceReport(row.report_id)">Load</el-button>
            <el-button
              v-if="row.report_needs_refresh"
              size="small"
              type="warning"
              plain
              @click="refreshWaterLeakAcceptanceReport(row.report_id)"
            >
              Refresh
            </el-button>
            <el-button size="small" @click="downloadWaterLeakAcceptanceArtifact('docx', row.report_id)">DOCX</el-button>
            <el-button size="small" @click="downloadWaterLeakAcceptanceArtifact('pdf', row.report_id)">PDF</el-button>
            <el-popconfirm title="Delete this saved report?" @confirm="deleteSavedWaterLeakAcceptanceReport(row.report_id)">
              <template #reference>
                <el-button size="small" type="danger" plain>Delete</el-button>
              </template>
            </el-popconfirm>
          </template>
        </el-table-column>
      </el-table>
      <template #footer>
        <el-button @click="waterLeakAcceptanceHistoryVisible = false">Close</el-button>
        <el-button :loading="waterLeakAcceptanceHistoryLoading" type="primary" plain @click="loadWaterLeakAcceptanceHistory">Refresh</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  ElAlert,
  ElButton,
  ElDialog,
  ElForm,
  ElFormItem,
  ElIcon,
  ElInput,
  ElMessage,
  ElOption,
  ElPopconfirm,
  ElSelect,
  ElTable,
  ElTableColumn,
  ElTag
} from 'element-plus'
import { useCameraStore } from '@/stores/camera'
import { useOperationsStore } from '@/stores/operations'
import { cameraApi, systemApi } from '@/utils/api'
import { createSingleFlightRunner } from '@/utils/roiRealtime'
import {
  applyRiskProfileDefaults,
  defaultRiskProfileForRoomType,
  detectionOptions,
  riskProfileOptions,
  roomTypeOptions
} from '@/utils/cameraRiskProfiles'
import {
  buildWaterLeakCommissioningCsv,
  buildWaterLeakCommissioningRows,
} from '@/utils/waterLeakCommissioning'
import {
  buildWaterLeakAcceptanceReport,
  buildWaterLeakAcceptanceRefreshDraft,
  createDefaultWaterLeakAcceptanceChecklist,
  renderWaterLeakAcceptanceReportMarkdown,
  restoreWaterLeakAcceptanceDraft,
} from '@/utils/waterLeakAcceptanceReport'
import {
  buildWaterAcceptanceRemediationRoute,
  buildWaterAcceptanceRouteQuery,
  parseWaterAcceptanceRouteQuery,
  stripWaterAcceptanceRouteQuery
} from '@/utils/waterAcceptanceRouteQuery'

const cameraStore = useCameraStore()
const operationsStore = useOperationsStore()
const route = useRoute()
const router = useRouter()

const loading = computed(() => cameraStore.loading)
const cameras = computed(() => cameraStore.cameras)
const selectedIds = ref([])
const cameraTableRef = ref(null)
const currentRoomScope = ref('')
let refreshTimer = null

const currentRoomWaterAcceptance = computed(() => {
  if (!currentRoomScope.value) {
    return null
  }
  return (operationsStore.overview?.water_acceptance?.rooms || []).find(item => item.room_name === currentRoomScope.value) || null
})

const roomRemediationTargets = computed(() => currentRoomWaterAcceptance.value?.remediation_targets || [])

const roomRemediationTargetsByCamera = computed(() => {
  const grouped = {}
  for (const target of roomRemediationTargets.value) {
    if (!target?.camera_id) {
      continue
    }
    grouped[target.camera_id] = grouped[target.camera_id] || []
    grouped[target.camera_id].push(target)
  }
  return grouped
})

async function fetchCameraList(room = currentRoomScope.value) {
  const normalizedRoom = typeof room === 'string' ? room.trim() : ''
  currentRoomScope.value = normalizedRoom
  await cameraStore.fetchCameras(normalizedRoom || undefined)
  await loadRoomWaterAcceptanceOverview(normalizedRoom)
}

const refreshCameras = createSingleFlightRunner(fetchCameraList)

const dialogVisible = ref(false)
const importVisible = ref(false)
const isEdit = ref(false)
const editId = ref(null)
const waterLeakSummaryVisible = ref(false)
const waterLeakSummaryLoading = ref(false)
const waterLeakSummary = ref({ requested: 0, processed: 0, failed: 0, items: [] })
const waterLeakSummaryRows = ref([])
const waterLeakSummaryExportedAt = ref('')
const waterLeakAcceptanceVisible = ref(false)
const waterLeakAcceptanceSaveLoading = ref(false)
const waterLeakAcceptanceHistoryVisible = ref(false)
const waterLeakAcceptanceHistoryLoading = ref(false)
const waterLeakAcceptanceCleanupLoading = ref(false)
const waterLeakAcceptanceHistory = ref([])
const waterLeakAcceptanceHistoryRoomFilter = ref('')
const waterLeakAcceptanceCurrentReportId = ref('')
const waterLeakAcceptanceRefreshSourceReportId = ref('')
const waterLeakAcceptanceRetentionCount = ref('20')
const waterLeakAcceptanceMeta = ref({
  report_name: '',
  room_name: '',
  operator: '',
  reviewer: '',
  notes: '',
})
const waterLeakAcceptanceChecklist = ref(createDefaultWaterLeakAcceptanceChecklist())
const filteredWaterLeakAcceptanceHistory = computed(() => {
  const roomFilter = waterLeakAcceptanceHistoryRoomFilter.value.trim().toLowerCase()
  if (!roomFilter) {
    return waterLeakAcceptanceHistory.value
  }
  return waterLeakAcceptanceHistory.value.filter(item => String(item?.room_name || '').toLowerCase().includes(roomFilter))
})
const filteredWaterLeakAcceptanceHistoryStaleCount = computed(() => (
  filteredWaterLeakAcceptanceHistory.value.filter(item => item?.report_needs_refresh === true).length
))
const importText = ref('[\n  {\n    "name": "机房摄像头1",\n    "ip": "192.168.1.10",\n    "camera_type": "hikvision"\n  }\n]')

function buildDefaultCameraConfig() {
  return applyRiskProfileDefaults({
    room_type: 'custom',
    risk_profile: 'custom',
    detect_types: detectionOptions.map(item => item.value)
  })
}

const form = ref({
  name: '',
  ip: '',
  camera_type: 'hikvision',
  username: 'admin',
  password: '',
  room: '',
  location: '',
  rtsp_url: '',
  config: buildDefaultCameraConfig()
})

async function loadRoomWaterAcceptanceOverview(room = currentRoomScope.value) {
  const normalizedRoom = typeof room === 'string' ? room.trim() : ''
  if (!normalizedRoom) {
    return
  }

  try {
    await operationsStore.fetchOverview()
  } catch (error) {
    console.error('Load room water acceptance overview failed:', error)
  }
}

function resetForm() {
  form.value = {
    name: '',
    ip: '',
    camera_type: 'hikvision',
    username: 'admin',
    password: '',
    room: '',
    location: '',
    rtsp_url: '',
    config: buildDefaultCameraConfig()
  }
}

function applyRecommendedConfig(roomType, riskProfile) {
  const nextConfig = applyRiskProfileDefaults({
    room_type: roomType,
    risk_profile: riskProfile,
    detect_types: []
  })
  form.value.config = {
    ...(form.value.config || {}),
    room_type: nextConfig.room_type,
    risk_profile: nextConfig.risk_profile,
    detect_types: [...nextConfig.detect_types]
  }
}

function handleRoomTypeChange(value) {
  applyRecommendedConfig(value, defaultRiskProfileForRoomType(value))
}

function handleRiskProfileChange(value) {
  if (value === 'custom') {
    form.value.config = {
      ...(form.value.config || {}),
      risk_profile: 'custom'
    }
    return
  }
  applyRecommendedConfig(form.value.config?.room_type, value)
}

function handleSelectionChange(rows) {
  selectedIds.value = rows.map(item => item.id)
}

async function syncTableSelection(ids = []) {
  const availableIds = new Set((cameras.value || []).map(item => item.id))
  const nextSelectedIds = [...new Set(ids.filter(id => availableIds.has(id)))]
  selectedIds.value = nextSelectedIds
  await nextTick()
  if (!cameraTableRef.value) {
    return
  }
  cameraTableRef.value.clearSelection()
  for (const camera of cameras.value) {
    if (nextSelectedIds.includes(camera.id)) {
      cameraTableRef.value.toggleRowSelection(camera, true)
    }
  }
}

async function selectAllVisibleCameras() {
  await syncTableSelection((cameras.value || []).map(item => item.id))
}

function clearWaterAcceptanceRouteView() {
  const { room } = parseWaterAcceptanceRouteQuery(route.query)
  return router.replace({
    path: '/cameras',
    query: buildWaterAcceptanceRouteQuery({
      room,
      extraQuery: stripWaterAcceptanceRouteQuery(route.query)
    })
  })
}

async function clearRoomScope() {
  await router.replace({
    path: '/cameras',
    query: stripWaterAcceptanceRouteQuery(route.query)
  })
}

function openRoomRemediationTarget(target) {
  if (!target?.camera_id) {
    return
  }
  router.push(buildWaterAcceptanceRemediationRoute(target, stripWaterAcceptanceRouteQuery(route.query)))
}

function getRoomCameraRemediationTargets(cameraId) {
  return roomRemediationTargetsByCamera.value[cameraId] || []
}

function showAddDialog() {
  isEdit.value = false
  editId.value = null
  resetForm()
  dialogVisible.value = true
}

function editCamera(camera) {
  isEdit.value = true
  editId.value = camera.id
  form.value = {
    name: camera.name,
    ip: camera.ip,
    camera_type: camera.camera_type,
    username: camera.username || 'admin',
    password: '',
    room: camera.room || '',
    location: camera.location || '',
    rtsp_url: camera.rtsp_url || '',
    config: {
      room_type: camera.config?.room_type || 'custom',
      risk_profile: camera.config?.risk_profile || 'custom',
      detect_types: Array.isArray(camera.config?.detect_types) && camera.config.detect_types.length > 0
        ? [...camera.config.detect_types]
        : detectionOptions.map(item => item.value)
    }
  }
  dialogVisible.value = true
}

async function submitForm() {
  if (!form.value.name || !form.value.ip) {
    ElMessage.warning('请填写名称和 IP 地址')
    return
  }

  try {
    const payload = {
      ...form.value,
      config: {
        ...(form.value.config || {}),
        detect_types: [...(form.value.config?.detect_types || detectionOptions.map(item => item.value))]
      }
    }
    if (isEdit.value) {
      await cameraStore.updateCamera(editId.value, payload)
      ElMessage.success('更新成功')
    } else {
      await cameraStore.createCamera(payload)
      ElMessage.success('添加成功')
    }
    dialogVisible.value = false
    await refreshCameras()
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '操作失败')
  }
}

async function submitImport() {
  try {
    const items = JSON.parse(importText.value)
    await cameraStore.bulkUpsert(items)
    ElMessage.success('批量导入完成')
    importVisible.value = false
  } catch (error) {
    ElMessage.error(error.message || error.response?.data?.detail || '导入失败')
  }
}

async function deleteCamera(id) {
  try {
    await cameraStore.deleteCamera(id)
    ElMessage.success('删除成功')
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '删除失败')
  }
}

async function startAnalysis(id) {
  try {
    await cameraStore.startAnalysis(id)
    ElMessage.success('已启动分析')
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '启动失败')
    await refreshCameras()
  }
}

async function stopAnalysis(id) {
  try {
    await cameraStore.stopAnalysis(id)
    ElMessage.success('已停止分析')
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '停止失败')
  }
}

async function bulkStart() {
  try {
    const result = await cameraStore.bulkStartAnalysis(selectedIds.value)
    ElMessage.success(`已批量启动 ${result.started} 台摄像头`)
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '批量启动失败')
  }
}

async function bulkStop() {
  try {
    const result = await cameraStore.bulkStopAnalysis(selectedIds.value)
    ElMessage.success(`已批量停止 ${result.stopped} 台摄像头`)
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '批量停止失败')
  }
}

function showBulkWaterLeakBaselineMessage(actionText, result) {
  const processed = Number(result?.processed ?? 0)
  const failed = Number(result?.failed ?? 0)
  const message = `${actionText}: ${processed} cameras, ${failed} failed`
  if (failed > 0) {
    ElMessage.warning(message)
    return
  }
  ElMessage.success(message)
}

async function bulkCaptureWaterLeakBaselines() {
  try {
    const result = await cameraStore.bulkCaptureWaterLeakBaselines(selectedIds.value, 'camera-list-bulk-capture')
    showBulkWaterLeakBaselineMessage('Baseline capture', result)
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || 'Bulk water baseline capture failed')
  }
}

async function bulkClearWaterLeakBaselines() {
  try {
    const result = await cameraStore.bulkClearWaterLeakBaselines(selectedIds.value, 'camera-list-bulk-clear')
    showBulkWaterLeakBaselineMessage('Baseline clear', result)
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || 'Bulk water baseline clear failed')
  }
}

async function reviewWaterLeakSummary() {
  if (selectedIds.value.length === 0) {
    ElMessage.warning('Select at least one camera to review')
    return false
  }
  waterLeakSummaryLoading.value = true
  try {
    const result = await cameraStore.getWaterLeakCommissioningSummary(selectedIds.value)
    waterLeakSummary.value = result
    waterLeakSummaryRows.value = buildWaterLeakCommissioningRows(result)
    waterLeakSummaryExportedAt.value = new Date().toISOString()
    waterLeakSummaryVisible.value = true
    return true
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || 'Water summary load failed')
    return false
  } finally {
    waterLeakSummaryLoading.value = false
  }
}

function buildWaterLeakSummaryFileName(extension) {
  const timestamp = new Date().toISOString().replace(/[:.]/g, '-')
  return `water-leak-summary-${timestamp}.${extension}`
}

function downloadTextFile(filename, content, mimeType) {
  const blob = new Blob([content], { type: mimeType })
  const objectUrl = window.URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = objectUrl
  link.download = filename
  link.click()
  window.URL.revokeObjectURL(objectUrl)
}

function exportWaterLeakSummaryJson() {
  const payload = JSON.stringify(
    {
      exported_at: waterLeakSummaryExportedAt.value || new Date().toISOString(),
      ...waterLeakSummary.value
    },
    null,
    2
  )
  downloadTextFile(buildWaterLeakSummaryFileName('json'), payload, 'application/json;charset=utf-8')
}

function exportWaterLeakSummaryCsv() {
  const csv = buildWaterLeakCommissioningCsv(waterLeakSummary.value)
  downloadTextFile(buildWaterLeakSummaryFileName('csv'), csv, 'text/csv;charset=utf-8')
}

function buildDefaultWaterLeakAcceptanceMeta() {
  const firstItem = (waterLeakSummary.value?.items || []).find(item => item?.room || item?.camera_name) || {}
  const roomName = firstItem.room || currentRoomScope.value || ''
  return {
    report_name: roomName ? `${roomName} Water Acceptance` : 'Water Leak Acceptance Report',
    room_name: roomName,
    operator: '',
    reviewer: '',
    notes: '',
  }
}

async function loadWaterLeakAcceptanceRetentionDefault() {
  try {
    const runtimeConfig = await systemApi.getConfig()
    const parsedCount = Number.parseInt(runtimeConfig?.water_acceptance_report_retention_count, 10)
    waterLeakAcceptanceRetentionCount.value = String(Number.isFinite(parsedCount) && parsedCount >= 0 ? parsedCount : 20)
  } catch (error) {
    console.error('Load water acceptance retention default failed:', error)
  }
}

function buildWaterLeakAcceptancePayload() {
  return buildWaterLeakAcceptanceReport({
    metadata: {
      ...waterLeakAcceptanceMeta.value,
      checked_at: waterLeakSummaryExportedAt.value || new Date().toISOString(),
    },
    commissioningSummary: waterLeakSummary.value,
    checklist: waterLeakAcceptanceChecklist.value,
  })
}

function applyWaterLeakAcceptanceDraft(restored) {
  waterLeakSummary.value = restored.commissioningSummary || { requested: 0, processed: 0, failed: 0, items: [] }
  waterLeakSummaryRows.value = buildWaterLeakCommissioningRows(waterLeakSummary.value)
  waterLeakSummaryExportedAt.value = restored.checkedAt || new Date().toISOString()
  waterLeakAcceptanceMeta.value = {
    ...buildDefaultWaterLeakAcceptanceMeta(),
    ...(restored.metadata || {}),
  }
  waterLeakAcceptanceChecklist.value = restored.checklist || createDefaultWaterLeakAcceptanceChecklist()
  waterLeakAcceptanceCurrentReportId.value = restored.reportId || ''
  waterLeakAcceptanceRefreshSourceReportId.value = restored.sourceReportId || ''
}

function openWaterLeakAcceptanceReport() {
  waterLeakAcceptanceCurrentReportId.value = ''
  waterLeakAcceptanceRefreshSourceReportId.value = ''
  waterLeakAcceptanceMeta.value = buildDefaultWaterLeakAcceptanceMeta()
  waterLeakAcceptanceChecklist.value = createDefaultWaterLeakAcceptanceChecklist()
  waterLeakAcceptanceVisible.value = true
}

async function saveWaterLeakAcceptanceReport() {
  waterLeakAcceptanceSaveLoading.value = true
  try {
    const result = await cameraStore.saveWaterLeakAcceptanceReport(buildWaterLeakAcceptancePayload())
    waterLeakAcceptanceCurrentReportId.value = result.report_id || ''
    waterLeakAcceptanceRefreshSourceReportId.value = ''
    ElMessage.success('Water acceptance report saved')
    await loadWaterLeakAcceptanceHistory(false)
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || 'Save water acceptance report failed')
  } finally {
    waterLeakAcceptanceSaveLoading.value = false
  }
}

async function loadWaterLeakAcceptanceHistory(showDialog = false) {
  waterLeakAcceptanceHistoryLoading.value = true
  try {
    const result = await cameraStore.listWaterLeakAcceptanceReports()
    waterLeakAcceptanceHistory.value = result.items || []
    if (showDialog === true) {
      waterLeakAcceptanceHistoryVisible.value = true
    }
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || 'Load water acceptance history failed')
  } finally {
    waterLeakAcceptanceHistoryLoading.value = false
  }
}

async function openWaterLeakAcceptanceHistory(roomFilter = currentRoomScope.value) {
  waterLeakAcceptanceHistoryRoomFilter.value = typeof roomFilter === 'string' ? roomFilter.trim() : ''
  await loadWaterLeakAcceptanceRetentionDefault()
  await loadWaterLeakAcceptanceHistory(true)
}

async function deleteSavedWaterLeakAcceptanceReport(reportId) {
  try {
    await cameraStore.deleteWaterLeakAcceptanceReport(reportId)
    if (waterLeakAcceptanceCurrentReportId.value === reportId) {
      waterLeakAcceptanceCurrentReportId.value = ''
    }
    ElMessage.success('Saved water acceptance report deleted')
    await loadWaterLeakAcceptanceHistory(false)
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || 'Delete saved water acceptance report failed')
  }
}

async function cleanupWaterLeakAcceptanceReports() {
  waterLeakAcceptanceCleanupLoading.value = true
  try {
    const parsedCount = Number.parseInt(waterLeakAcceptanceRetentionCount.value, 10)
    const result = await cameraStore.cleanupWaterLeakAcceptanceReports({
      retention_count: Number.isFinite(parsedCount) && parsedCount >= 0 ? parsedCount : 20,
    })
    await loadWaterLeakAcceptanceHistory(false)
    if (waterLeakAcceptanceCurrentReportId.value) {
      const stillExists = (waterLeakAcceptanceHistory.value || []).some(item => item.report_id === waterLeakAcceptanceCurrentReportId.value)
      if (!stillExists) {
        waterLeakAcceptanceCurrentReportId.value = ''
      }
    }
    ElMessage.success(`Cleanup finished: ${result.deleted} deleted, ${result.remaining} kept`)
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || 'Cleanup water acceptance reports failed')
  } finally {
    waterLeakAcceptanceCleanupLoading.value = false
  }
}

async function loadSavedWaterLeakAcceptanceReport(reportId) {
  try {
    const detail = await cameraStore.getWaterLeakAcceptanceReport(reportId)
    applyWaterLeakAcceptanceDraft(restoreWaterLeakAcceptanceDraft(detail))
    waterLeakAcceptanceHistoryVisible.value = false
    waterLeakAcceptanceVisible.value = true
    ElMessage.success('Saved water acceptance report loaded')
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || 'Load saved water acceptance report failed')
  }
}

function getWaterLeakAcceptanceReportCameraIds(detail) {
  const report = detail?.report || detail || {}
  const summary = report.commissioning_summary || {}
  const ids = []
  for (const item of summary.items || []) {
    const cameraId = String(item?.camera_id || '').trim()
    if (cameraId) {
      ids.push(cameraId)
    }
  }
  return [...new Set(ids)]
}

async function refreshWaterLeakAcceptanceReport(reportId) {
  try {
    const detail = await cameraStore.getWaterLeakAcceptanceReport(reportId)
    const restored = restoreWaterLeakAcceptanceDraft(detail)
    let cameraIds = getWaterLeakAcceptanceReportCameraIds(detail)

    if (cameraIds.length === 0 && restored.metadata?.room_name) {
      const roomName = String(restored.metadata.room_name || '').trim()
      if (roomName && roomName !== currentRoomScope.value) {
        await fetchCameraList(roomName)
      }
      cameraIds = (cameras.value || []).map(item => item.id).filter(Boolean)
    }

    if (cameraIds.length === 0) {
      cameraIds = [...selectedIds.value]
    }

    if (cameraIds.length === 0) {
      ElMessage.warning('No cameras found for this saved report')
      return
    }

    const latestSummary = await cameraStore.getWaterLeakCommissioningSummary(cameraIds)
    applyWaterLeakAcceptanceDraft(buildWaterLeakAcceptanceRefreshDraft({
      saved: detail,
      commissioningSummary: latestSummary,
      checkedAt: new Date().toISOString(),
    }))
    waterLeakAcceptanceHistoryVisible.value = false
    waterLeakSummaryVisible.value = false
    waterLeakAcceptanceVisible.value = true
    ElMessage.success('Latest water summary loaded into a refresh draft')
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || 'Refresh water acceptance report failed')
  }
}

function exportWaterLeakAcceptanceJson() {
  const payload = JSON.stringify(buildWaterLeakAcceptancePayload(), null, 2)
  downloadTextFile(buildWaterLeakSummaryFileName('acceptance.json'), payload, 'application/json;charset=utf-8')
}

function exportWaterLeakAcceptanceMarkdown() {
  const markdown = renderWaterLeakAcceptanceReportMarkdown(buildWaterLeakAcceptancePayload())
  downloadTextFile(buildWaterLeakSummaryFileName('acceptance.md'), markdown, 'text/markdown;charset=utf-8')
}

function downloadWaterLeakAcceptanceArtifact(kind, reportId = waterLeakAcceptanceCurrentReportId.value) {
  if (!reportId) {
    ElMessage.warning('Save or load a report first')
    return
  }
  const link = document.createElement('a')
  link.href = cameraApi.getWaterLeakAcceptanceReportDownloadUrl(reportId, kind)
  link.target = '_blank'
  link.click()
}

function getCameraTypeText(type) {
  const map = { hikvision: '海康威视', ezviz: '萤石', dahua: '大华', uniview: '宇视' }
  return map[type] || type
}

function getWaterAcceptanceStatusTag(status) {
  const map = { pass: 'success', manual_pending: 'warning', fail: 'danger' }
  return map[status] || 'info'
}

function getWaterAcceptanceReportFreshnessTag(freshness) {
  const map = {
    fresh: 'success',
    stale: 'warning',
    missing: 'info',
    unknown: 'info'
  }
  return map[freshness] || 'info'
}

function getWaterAcceptanceReportFreshnessText(freshness) {
  const map = {
    fresh: 'Report Fresh',
    stale: 'Report Needs Refresh',
    missing: 'No Saved Report',
    unknown: 'Freshness Unknown'
  }
  return map[freshness] || 'Freshness Unknown'
}

function getStatusTag(status) {
  const map = { online: 'success', offline: 'info', analyzing: 'warning', error: 'danger' }
  return map[status] || 'info'
}

function getStatusText(status) {
  const map = { online: '在线', offline: '离线', analyzing: '分析中', error: '异常' }
  return map[status] || status
}

async function applyRouteDrilldown(query = route.query) {
  const previousRoomScope = currentRoomScope.value
  const { room, waterView } = parseWaterAcceptanceRouteQuery(query)
  const shouldRefreshRoom = room !== currentRoomScope.value || (room === '' && (cameras.value || []).length === 0)
  if (shouldRefreshRoom) {
    await fetchCameraList(room)
  } else {
    currentRoomScope.value = room
  }

  if (room) {
    await selectAllVisibleCameras()
  } else if (previousRoomScope) {
    await syncTableSelection([])
  } else {
    await syncTableSelection(selectedIds.value)
  }

  if (waterView === 'summary') {
    if (selectedIds.value.length === 0) {
      ElMessage.warning(room ? `No cameras found for room ${room}` : 'No cameras available for the water summary')
    } else {
      await reviewWaterLeakSummary()
    }
    await clearWaterAcceptanceRouteView()
    return
  }

  if (waterView === 'history') {
    await openWaterLeakAcceptanceHistory(room)
    await clearWaterAcceptanceRouteView()
  }
}

watch(cameras, () => {
  syncTableSelection(selectedIds.value).catch(() => null)
})

watch(
  () => [route.query.room, route.query.waterView],
  () => {
    applyRouteDrilldown(route.query).catch(() => null)
  },
  { immediate: true }
)

onMounted(() => {
  refreshTimer = window.setInterval(() => {
    refreshCameras(currentRoomScope.value).catch(() => null)
  }, 15000)
})

onUnmounted(() => {
  if (refreshTimer) {
    window.clearInterval(refreshTimer)
  }
})
</script>

<style scoped lang="scss">
.cameras-header {
  gap: 16px;
}

.page-subtitle {
  margin-top: 4px;
  font-size: 13px;
  color: #64748b;
}

.header-actions,
.bulk-toolbar,
.bulk-toolbar__actions {
  display: flex;
  align-items: center;
}

.header-actions,
.bulk-toolbar__actions {
  gap: 10px;
}

.bulk-toolbar {
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 14px;
  flex-wrap: wrap;
}

.bulk-toolbar__meta {
  font-size: 13px;
  color: #475569;
}

.room-scope-banner {
  display: flex;
  justify-content: space-between;
  gap: 16px;
  padding: 12px 14px;
  margin-bottom: 14px;
  border: 1px solid #bfdbfe;
  border-radius: 10px;
  background: #eff6ff;
  flex-wrap: wrap;
}

.room-scope-banner__title {
  font-size: 13px;
  font-weight: 700;
  color: #1d4ed8;
}

.room-scope-banner__meta {
  margin-top: 4px;
  font-size: 12px;
  color: #475569;
}

.room-scope-banner__queue {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin-top: 8px;
}

.room-scope-banner__more {
  font-size: 12px;
  color: #64748b;
}

.room-scope-banner__actions {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.remediation-cell {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 8px;
}

.remediation-cell__meta,
.remediation-cell__empty {
  font-size: 12px;
  color: #64748b;
}

.summary-toolbar,
.summary-toolbar__meta,
.summary-toolbar__actions {
  display: flex;
  align-items: center;
}

.summary-toolbar {
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 12px;
  flex-wrap: wrap;
}

.summary-toolbar__meta,
.summary-toolbar__actions {
  gap: 10px;
  flex-wrap: wrap;
}

.summary-toolbar__stamp {
  font-size: 12px;
  color: #64748b;
}

.summary-toolbar__label {
  font-size: 12px;
  color: #64748b;
}

.summary-toolbar__count {
  width: 88px;
}

.summary-toolbar__room-filter {
  width: 180px;
}

.history-freshness {
  display: flex;
  align-items: center;
}

.acceptance-checklist {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin-top: 8px;
}

.acceptance-checklist__saved {
  display: flex;
  justify-content: flex-start;
}

.acceptance-checklist__row {
  display: grid;
  grid-template-columns: minmax(220px, 1.4fr) 140px minmax(220px, 1fr);
  gap: 10px;
  align-items: center;
}

.acceptance-checklist__label {
  font-size: 13px;
  color: #334155;
}

.acceptance-checklist__status {
  width: 100%;
}

.import-box {
  margin-top: 12px;
}
</style>
