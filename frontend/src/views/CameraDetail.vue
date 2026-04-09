<template>
  <div class="page-container">
    <div class="page-header">
      <div class="header-main">
        <el-button @click="$router.back()">
          <el-icon><Back /></el-icon>
          返回
        </el-button>
        <h2 class="page-title">{{ camera?.name || '摄像头详情' }}</h2>
        <el-tag v-if="camera" :type="getStatusTag(camera.status)">{{ getStatusText(camera.status) }}</el-tag>
      </div>
      <div v-if="camera" class="header-actions">
        <el-button @click="refreshDetail">刷新</el-button>
        <el-button v-if="camera.status !== 'analyzing'" type="success" @click="startAnalysis">启动分析</el-button>
        <el-button v-else type="warning" @click="stopAnalysis">停止分析</el-button>
        <el-button @click="captureAnnotationSample">Capture Sample</el-button>
        <el-button @click="openAnnotationWorkspace">Annotation Queue</el-button>
        <el-button @click="openCopyDialog">批量复制 ROI</el-button>
      </div>
    </div>

    <el-row v-if="camera" :gutter="20">
      <el-col :span="14">
        <div class="chart-container">
          <div class="chart-title">最新快照</div>
          <div class="snapshot-box">
            <div v-if="snapshotSrc" class="snapshot-stage">
              <img
                ref="snapshotImage"
                :src="snapshotSrc"
                alt="camera snapshot"
                @load="onSnapshotLoad"
                @mousedown="onDrawMouseDown"
                @mousemove="onDrawMouseMove"
                @mouseup="onDrawMouseUp"
                @mouseleave="onDrawMouseUp"
              >
              <div class="roi-overlay">
                <div
                  v-for="item in overlayRois"
                  :key="item.overlayKey"
                  class="roi-rect"
                  :class="{
                    'roi-rect--abnormal': item.is_abnormal,
                    'roi-rect--selected': selectedRoiId === item.roi_id
                  }"
                  :style="getOverlayStyle(item)"
                  @click.stop="selectRoi(item.roi_id, true)"
                >
                  <span class="roi-rect__label">{{ item.displayName }}</span>
                </div>
                <div
                  v-if="currentRect"
                  class="roi-rect roi-rect--draft"
                  :style="getDraftOverlayStyle(currentRect)"
                />
              </div>
            </div>
            <el-empty v-else :description="snapshotEmptyText" />
          </div>
        </div>

        <div class="chart-container" style="margin-top: 20px;">
          <div class="chart-title">ROI 实时结果</div>
          <div v-if="hasRoiResults" class="runtime-sections">
            <section v-for="section in roiResultSections" :key="section.key" class="runtime-section">
              <div class="runtime-section__title">{{ section.label }}</div>
              <div v-if="section.items.length" class="runtime-list">
                <div
                  v-for="item in section.items"
                  :key="item.roi_id"
                  class="runtime-item"
                  :class="{ 'runtime-item--active': selectedRoiId === item.roi_id }"
                  :data-roi-id="item.roi_id"
                  @click="selectRoi(item.roi_id)"
                >
                  <div class="runtime-head">
                    <div>
                      <div class="runtime-name">{{ item.roi_name || item.roi_id }}</div>
                      <div class="runtime-meta">{{ getRoiTypeText(item.roi_type) }}</div>
                    </div>
                    <el-tag size="small" :type="getSeverityTagType(item.severity)">
                      {{ getSeverityText(item.severity) }}
                    </el-tag>
                  </div>
                  <div class="runtime-grid">
                    <div>当前值：{{ formatRoiValue(item.value) }}</div>
                    <div>阈值：{{ formatThresholdRange(item) }}</div>
                    <div>状态：{{ formatState(item) }}</div>
                    <div>确认：{{ formatConfirmation(item) }}</div>
                    <div>质量：{{ getQualityText(item) }}</div>
                    <div>等级：{{ getSeverityText(item.severity) }}</div>
                  </div>
                  <div v-if="item.diagnostic_message" class="runtime-diagnostic">
                    {{ item.diagnostic_message }}
                  </div>
                </div>
              </div>
              <el-empty v-else :description="`暂无${section.label}结果`" />
            </section>
          </div>
          <el-empty v-else description="暂无 ROI 实时结果" />
        </div>
      </el-col>

      <el-col :span="10">
        <div class="chart-container">
          <div class="chart-title">基础信息</div>
          <el-descriptions :column="1" border>
            <el-descriptions-item label="名称">{{ camera.name }}</el-descriptions-item>
            <el-descriptions-item label="IP 地址">{{ camera.ip || '-' }}</el-descriptions-item>
            <el-descriptions-item label="类型">{{ getCameraTypeText(camera.camera_type) }}</el-descriptions-item>
            <el-descriptions-item label="机房">{{ camera.room || '-' }}</el-descriptions-item>
            <el-descriptions-item label="位置">{{ camera.location || '-' }}</el-descriptions-item>
            <el-descriptions-item label="RTSP">{{ camera.rtsp_sub || camera.rtsp_url || '-' }}</el-descriptions-item>
          </el-descriptions>
        </div>

        <div class="chart-container" style="margin-top: 20px;">
          <div class="chart-title">分析统计</div>
          <el-descriptions :column="1" border>
            <el-descriptions-item label="已读帧数">{{ stats?.frames_read ?? '-' }}</el-descriptions-item>
            <el-descriptions-item label="已分析帧数">{{ stats?.frames_analyzed ?? '-' }}</el-descriptions-item>
            <el-descriptions-item label="触发报警">{{ stats?.alerts_triggered ?? '-' }}</el-descriptions-item>
            <el-descriptions-item label="运行时长">{{ formatUptime(stats?.uptime) }}</el-descriptions-item>
            <el-descriptions-item label="模型状态">{{ stats?.model_loaded ? '已加载' : '未加载' }}</el-descriptions-item>
            <el-descriptions-item label="关键模式">{{ stats?.critical_mode ? '开启' : '关闭' }}</el-descriptions-item>
            <el-descriptions-item label="分析间隔">{{ formatInterval(stats?.effective_analyze_interval) }}</el-descriptions-item>
          </el-descriptions>
        </div>

        <div class="chart-container" style="margin-top: 20px;">
          <div class="chart-title">ROI 草稿试跑</div>
          <el-form label-width="120px">
            <el-form-item label="试跑时长(秒)">
              <el-input-number v-model="previewDuration" :min="15" :max="300" :step="15" />
            </el-form-item>
            <el-form-item label="当前状态">
              <div class="preview-status">
                <el-tag :type="previewState?.preview_active ? 'warning' : 'info'">
                  {{ previewState?.preview_active ? '试跑中' : '未试跑' }}
                </el-tag>
                <span v-if="previewState?.expires_at" class="preview-status__meta">结束时间 {{ formatTime(previewState.expires_at) }}</span>
              </div>
            </el-form-item>
            <el-form-item>
              <el-button type="warning" @click="startPreview">试跑草稿</el-button>
              <el-button :disabled="!previewState?.preview_active" @click="clearPreview">结束试跑</el-button>
            </el-form-item>
          </el-form>

          <div class="debug-summary">
            <div class="debug-summary__item">
              <div class="debug-summary__label">异常 ROI</div>
              <div class="debug-summary__value">{{ roiDebugSummary.abnormalCount }}</div>
            </div>
            <div class="debug-summary__item">
              <div class="debug-summary__label">预警 / 严重</div>
              <div class="debug-summary__value">{{ roiDebugSummary.warningCount }} / {{ roiDebugSummary.criticalCount }}</div>
            </div>
            <div class="debug-summary__item">
              <div class="debug-summary__label">质量异常</div>
              <div class="debug-summary__value">{{ roiDebugSummary.qualityIssueCount }}</div>
            </div>
          </div>
        </div>

        <div class="chart-container" style="margin-top: 20px;">
          <div class="chart-title">关键验收配置</div>
          <el-form :model="reliabilityConfig" label-width="140px">
            <el-form-item label="关键验收模式">
              <el-switch v-model="reliabilityConfig.critical_mode" />
            </el-form-item>
            <el-form-item label="目标报警时延(秒)">
              <el-input-number v-model="reliabilityConfig.target_alarm_latency_seconds" :min="1" :max="10" :step="0.5" />
            </el-form-item>
            <el-form-item label="漏水确认帧数">
              <el-input-number v-model="reliabilityConfig.water_confirmation_frames" :min="1" :max="10" />
            </el-form-item>
            <el-form-item label="入侵确认帧数">
              <el-input-number v-model="reliabilityConfig.intrusion_confirmation_frames" :min="1" :max="10" />
            </el-form-item>
            <el-form-item label="指示灯确认帧数">
              <el-input-number v-model="reliabilityConfig.indicator_confirmation_frames" :min="1" :max="10" />
            </el-form-item>
            <el-form-item label="仪表确认帧数">
              <el-input-number v-model="reliabilityConfig.meter_confirmation_frames" :min="1" :max="10" />
            </el-form-item>
            <el-form-item label="恢复确认帧数">
              <el-input-number v-model="reliabilityConfig.recovery_confirmation_frames" :min="1" :max="10" />
            </el-form-item>
            <el-form-item label="启用 ROI 诊断">
              <el-switch v-model="reliabilityConfig.enable_roi_diagnostics" />
            </el-form-item>
            <el-form-item label="暗光阈值">
              <el-input-number v-model="reliabilityConfig.roi_dark_threshold" :min="0" :max="255" />
            </el-form-item>
            <el-form-item label="过曝阈值">
              <el-input-number v-model="reliabilityConfig.roi_bright_threshold" :min="0" :max="255" />
            </el-form-item>
            <el-form-item label="模糊阈值">
              <el-input-number v-model="reliabilityConfig.roi_blur_threshold" :min="0" :max="500" :step="5" />
            </el-form-item>
            <el-form-item>
              <el-button type="primary" @click="saveReliabilityConfig">保存配置</el-button>
            </el-form-item>
          </el-form>
        </div>

        <div class="chart-container" style="margin-top: 20px;">
          <div class="chart-title">ROI 标注</div>
          <div class="roi-toolbar">
            <el-switch v-model="drawMode" active-text="标注模式" inactive-text="标注关闭" />
            <el-radio-group v-model="roiType" size="small">
              <el-radio-button value="indicator">指示灯</el-radio-button>
              <el-radio-button value="meter">仪表</el-radio-button>
            </el-radio-group>
          </div>
          <div class="roi-list">
            <div v-if="activeRois.length === 0" class="roi-empty">暂无 ROI</div>
            <div
              v-for="(roi, index) in activeRois"
              :key="roi.id || `${roiType}-${index}`"
              class="roi-item"
              :class="{ 'roi-item--active': selectedRoiId === roi.id }"
              @click="selectRoi(roi.id || `${roiType}-${index}`)"
            >
              <div>
                <div class="roi-name">{{ roi.name || `ROI ${index + 1}` }}</div>
                <div class="roi-coord">
                  x:{{ Math.round(roi.x) }} y:{{ Math.round(roi.y) }} w:{{ Math.round(roi.width) }} h:{{ Math.round(roi.height) }}
                </div>
              </div>
              <div class="roi-item__actions">
                <el-tag
                  v-if="getRoiRuntime(roi.id)?.severity"
                  size="small"
                  :type="getSeverityTagType(getRoiRuntime(roi.id)?.severity)"
                >
                  {{ getSeverityText(getRoiRuntime(roi.id)?.severity) }}
                </el-tag>
                <el-button text type="danger" size="small" @click.stop="removeRoi(index)">删除</el-button>
              </div>
            </div>
          </div>
          <el-button type="primary" size="small" @click="saveRois">保存 ROI</el-button>
        </div>
      </el-col>
    </el-row>

    <el-dialog v-model="copyDialogVisible" title="批量复制 ROI" width="480px">
      <div class="copy-dialog__hint">选择目标摄像头后，将把当前摄像头的 ROI 配置复制过去。</div>
      <el-checkbox-group v-model="copyTargetIds" class="copy-dialog__list">
        <el-checkbox v-for="item in copyCandidates" :key="item.id" :label="item.id">
          {{ item.name }} / {{ item.room || '-' }}
        </el-checkbox>
      </el-checkbox-group>
      <template #footer>
        <el-button @click="copyDialogVisible = false">取消</el-button>
        <el-button type="primary" @click="submitCopy">复制</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  ElButton,
  ElCol,
  ElDescriptions,
  ElDescriptionsItem,
  ElEmpty,
  ElCheckbox,
  ElCheckboxGroup,
  ElForm,
  ElFormItem,
  ElIcon,
  ElInputNumber,
  ElMessage,
  ElRadioButton,
  ElRadioGroup,
  ElRow,
  ElSwitch,
  ElTag
} from 'element-plus'
import { cameraApi } from '@/utils/api'
import {
  buildCameraDetailPollingPlan,
  MONITOR_REALTIME_EVENT,
  formatRoiValue,
  formatThresholdRange,
  getSeverityBorderColor,
  getSeverityFillColor,
  isCameraDetailNotFoundError,
  getSeverityTagType,
  getSeverityText,
  shouldFetchCameraRuntime,
  sortRoiResults
} from '@/utils/roiRealtime'
import { getCameraSnapshotEmptyText } from '@/utils/watchboardStatusPoster'

const route = useRoute()
const router = useRouter()

const camera = ref(null)
const stats = ref(null)
const roiResults = ref([])
const snapshotSrc = ref('')
const drawMode = ref(false)
const roiType = ref('indicator')
const currentRect = ref(null)
const indicatorRois = ref([])
const meterRois = ref([])
const dragStart = ref(null)
const selectedRoiId = ref('')
const imageMetrics = ref({ displayWidth: 0, displayHeight: 0, naturalWidth: 0, naturalHeight: 0 })
const reliabilityConfig = ref(buildDefaultReliabilityConfig())
const liveAvailability = ref({
  snapshotUnavailable: false,
  statsUnavailable: false
})
const snapshotEmptyText = computed(() => getCameraSnapshotEmptyText({
  status: camera.value?.status,
  snapshotUnavailable: liveAvailability.value.snapshotUnavailable
}))
const previewDuration = ref(90)
const previewState = ref(null)
const copyDialogVisible = ref(false)
const copyTargetIds = ref([])
const copyCandidates = ref([])

let snapshotTimer = null
let runtimeTimer = null

const activeRois = computed(() => (roiType.value === 'indicator' ? indicatorRois.value : meterRois.value))
const hasRoiResults = computed(() => roiResultSections.value.some(section => section.items.length > 0))

const roiResultsById = computed(() => {
  const index = {}
  for (const item of roiResults.value) {
    if (item?.roi_id) {
      index[item.roi_id] = item
    }
  }
  return index
})

const overlayRois = computed(() => {
  const decorate = (items, type) => items.map((roi, index) => {
    const fallbackId = roi.id || `${type}-${index + 1}`
    const runtime = roiResultsById.value[fallbackId]
    return {
      ...roi,
      roi_id: fallbackId,
      roi_type: type,
      overlayKey: `${type}-${fallbackId}`,
      displayName: roi.name || `ROI ${index + 1}`,
      severity: runtime?.severity || 'normal',
      is_abnormal: Boolean(runtime?.is_abnormal),
      runtime
    }
  })

  return [
    ...decorate(indicatorRois.value, 'indicator'),
    ...decorate(meterRois.value, 'meter')
  ]
})

const roiResultSections = computed(() => {
  const groups = [
    {
      key: 'indicator',
      label: '指示灯',
      items: roiResults.value.filter(item => item.roi_type === 'indicator')
    },
    {
      key: 'meter',
      label: '仪表',
      items: roiResults.value.filter(item => item.roi_type === 'meter')
    }
  ]

  return groups.map(section => ({
    ...section,
    items: sortRoiResults(section.items)
  }))
})

const roiDebugSummary = computed(() => {
  const items = roiResults.value || []
  return {
    abnormalCount: items.filter(item => item.is_abnormal).length,
    warningCount: items.filter(item => item.severity === 'warning').length,
    criticalCount: items.filter(item => ['error', 'critical'].includes(item.severity)).length,
    qualityIssueCount: items.filter(item => item.quality_ok === false).length
  }
})

function buildDefaultReliabilityConfig() {
  return {
    critical_mode: false,
    target_alarm_latency_seconds: 3.0,
    water_confirmation_frames: 2,
    intrusion_confirmation_frames: 2,
    indicator_confirmation_frames: 3,
    meter_confirmation_frames: 3,
    recovery_confirmation_frames: 2,
    enable_roi_diagnostics: false,
    roi_dark_threshold: 10,
    roi_bright_threshold: 245,
    roi_blur_threshold: 0
  }
}

function syncReliabilityConfig(config) {
  reliabilityConfig.value = {
    ...buildDefaultReliabilityConfig(),
    ...(config || {})
  }
}

function resetLiveAvailability() {
  liveAvailability.value = {
    snapshotUnavailable: false,
    statsUnavailable: false
  }
}

function clamp(value, min, max) {
  return Math.min(Math.max(value, min), max)
}

function getImagePoint(event) {
  const target = event?.target
  if (!target || !target.naturalWidth || !target.naturalHeight) {
    return null
  }

  const rect = target.getBoundingClientRect()
  const scaleX = target.naturalWidth / rect.width
  const scaleY = target.naturalHeight / rect.height
  const x = clamp((event.clientX - rect.left) * scaleX, 0, target.naturalWidth)
  const y = clamp((event.clientY - rect.top) * scaleY, 0, target.naturalHeight)
  return { x, y }
}

function buildRect(start, end) {
  const x1 = Math.min(start.x, end.x)
  const y1 = Math.min(start.y, end.y)
  const x2 = Math.max(start.x, end.x)
  const y2 = Math.max(start.y, end.y)
  return { x: x1, y: y1, width: x2 - x1, height: y2 - y1 }
}

function onDrawMouseDown(event) {
  if (!drawMode.value || !snapshotSrc.value) {
    return
  }

  const point = getImagePoint(event)
  if (!point) {
    return
  }

  dragStart.value = point
  currentRect.value = { x: point.x, y: point.y, width: 0, height: 0 }
}

function onDrawMouseMove(event) {
  if (!dragStart.value) {
    return
  }

  const point = getImagePoint(event)
  if (!point) {
    return
  }

  currentRect.value = buildRect(dragStart.value, point)
}

function onDrawMouseUp(event) {
  if (!dragStart.value) {
    return
  }

  const point = getImagePoint(event)
  dragStart.value = null

  if (!point) {
    currentRect.value = null
    return
  }

  const rect = buildRect(currentRect.value || point, point)
  currentRect.value = null

  if (rect.width <= 0 || rect.height <= 0) {
    return
  }

  activeRois.value.push(rect)
}

function removeRoi(index) {
  activeRois.value.splice(index, 1)
}

function onSnapshotLoad(event) {
  const target = event?.target
  if (!target) {
    return
  }

  const rect = target.getBoundingClientRect()
  imageMetrics.value = {
    displayWidth: rect.width,
    displayHeight: rect.height,
    naturalWidth: target.naturalWidth,
    naturalHeight: target.naturalHeight
  }
}

function getRectStyle(roi) {
  const metrics = imageMetrics.value
  if (!metrics.naturalWidth || !metrics.displayWidth) {
    return {}
  }

  const scaleX = metrics.displayWidth / metrics.naturalWidth
  const scaleY = metrics.displayHeight / metrics.naturalHeight
  return {
    left: `${roi.x * scaleX}px`,
    top: `${roi.y * scaleY}px`,
    width: `${roi.width * scaleX}px`,
    height: `${roi.height * scaleY}px`
  }
}

function getOverlayStyle(roi) {
  const selected = selectedRoiId.value === roi.roi_id
  const borderColor = getSeverityBorderColor(roi.severity)

  return {
    ...getRectStyle(roi),
    borderColor,
    backgroundColor: getSeverityFillColor(roi.severity),
    boxShadow: selected ? `0 0 0 2px rgba(255,255,255,0.9), 0 0 18px ${borderColor}` : `0 0 0 1px rgba(255,255,255,0.35)`,
    zIndex: selected ? 2 : 1
  }
}

function getDraftOverlayStyle(roi) {
  return getRectStyle(roi)
}

function buildRoiPayload(items, kind) {
  return items.map((roi, index) => ({
    id: roi.id || `${kind}-${index + 1}`,
    name: roi.name || `ROI ${index + 1}`,
    x: Math.round(roi.x),
    y: Math.round(roi.y),
    width: Math.round(roi.width),
    height: Math.round(roi.height),
    enabled: true
  }))
}

function applyRoiResults(items = []) {
  roiResults.value = items.map(item => ({ ...item }))

  if (!roiResults.value.length) {
    selectedRoiId.value = ''
    return
  }

  if (!selectedRoiId.value || !roiResults.value.some(item => item.roi_id === selectedRoiId.value)) {
    const firstAbnormal = roiResults.value.find(item => item.is_abnormal)
    selectedRoiId.value = firstAbnormal?.roi_id || roiResults.value[0].roi_id || ''
  }
}

function getRoiRuntime(roiId) {
  if (!roiId) {
    return null
  }
  return roiResultsById.value[roiId] || null
}

function scrollToSelectedRoi() {
  if (!selectedRoiId.value) {
    return
  }

  nextTick(() => {
    const selector = `[data-roi-id="${selectedRoiId.value}"]`
    const element = document.querySelector(selector)
    element?.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
  })
}

function selectRoi(roiId, scrollIntoView = false) {
  if (!roiId) {
    return
  }

  selectedRoiId.value = roiId
  const overlay = overlayRois.value.find(item => item.roi_id === roiId)
  if (overlay?.roi_type) {
    roiType.value = overlay.roi_type
  }
  if (scrollIntoView) {
    scrollToSelectedRoi()
  }
}

function handleRealtimeEvent(event) {
  const message = event?.detail
  if (!message || message.type !== 'camera_roi_update') {
    return
  }
  if (message.camera_id !== route.params.id) {
    return
  }

  applyRoiResults(message.items || [])
}

function clearLiveTimers() {
  if (snapshotTimer) {
    window.clearInterval(snapshotTimer)
    snapshotTimer = null
  }
  if (runtimeTimer) {
    window.clearInterval(runtimeTimer)
    runtimeTimer = null
  }
}

function syncLiveTimers() {
  clearLiveTimers()
  const plan = buildCameraDetailPollingPlan({
    status: camera.value?.status,
    visible: document.visibilityState === 'visible',
    snapshotUnavailable: liveAvailability.value.snapshotUnavailable,
    statsUnavailable: liveAvailability.value.statsUnavailable
  })

  if (!plan.shouldPoll) {
    return
  }

  if (plan.pollSnapshot) {
    snapshotTimer = window.setInterval(() => {
      loadSnapshot({ silent: true }).catch(() => null)
    }, 500)
  }

  if (plan.pollStats) {
    runtimeTimer = window.setInterval(() => {
      Promise.all([loadStats({ silent: true }), loadRoiResults({ silent: true })]).catch(() => null)
    }, 3000)
  }
}

function handleVisibilityChange() {
  syncLiveTimers()
}

async function loadCamera() {
  camera.value = await cameraApi.get(route.params.id)
  indicatorRois.value = (camera.value?.indicators || []).map(item => ({ ...item }))
  meterRois.value = (camera.value?.meters || []).map(item => ({ ...item }))
  syncReliabilityConfig(camera.value?.config)
}

async function loadStats(options = {}) {
  try {
    stats.value = await cameraApi.getStats(route.params.id, { skipErrorLog: Boolean(options.silent) })
    liveAvailability.value.statsUnavailable = false
  } catch (error) {
    stats.value = null
    if (isCameraDetailNotFoundError(error)) {
      liveAvailability.value.statsUnavailable = true
      syncLiveTimers()
      return
    }
    throw error
  }
}

async function loadRoiResults(options = {}) {
  try {
    const response = await cameraApi.getRoiResults(route.params.id, { skipErrorLog: Boolean(options.silent) })
    applyRoiResults(response?.items || [])
  } catch (error) {
    applyRoiResults([])
    if (isCameraDetailNotFoundError(error)) {
      return
    }
    throw error
  }
}

async function loadPreviewState(options = {}) {
  try {
    const response = await cameraApi.getRoiPreview(route.params.id, { skipErrorLog: Boolean(options.silent) })
    previewState.value = response?.preview || null
  } catch (error) {
    previewState.value = null
    if (isCameraDetailNotFoundError(error)) {
      return
    }
    throw error
  }
}

async function loadSnapshot(options = {}) {
  try {
    const snapshot = await cameraApi.getSnapshot(route.params.id, { skipErrorLog: Boolean(options.silent) })
    if (snapshot?.available === false) {
      snapshotSrc.value = ''
      liveAvailability.value.snapshotUnavailable = true
      syncLiveTimers()
      return
    }
    snapshotSrc.value = snapshot?.image ? `data:image/jpeg;base64,${snapshot.image}` : ''
    liveAvailability.value.snapshotUnavailable = false
  } catch (error) {
    snapshotSrc.value = ''
    if (isCameraDetailNotFoundError(error)) {
      liveAvailability.value.snapshotUnavailable = true
      syncLiveTimers()
      return
    }
    throw error
  }
}

async function refreshDetail() {
  try {
    resetLiveAvailability()
    await loadCamera()
    await Promise.all([
      loadRoiResults({ silent: true }),
      loadPreviewState({ silent: true })
    ])

    if (shouldFetchCameraRuntime(camera.value?.status)) {
      await Promise.all([
        loadStats({ silent: true }),
        loadSnapshot({ silent: true })
      ])
    } else {
      stats.value = null
      snapshotSrc.value = ''
    }

    syncLiveTimers()
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '刷新失败')
  }
}

async function saveReliabilityConfig() {
  try {
    await cameraApi.update(route.params.id, { config: reliabilityConfig.value })
    ElMessage.success('关键验收配置已保存')
    await refreshDetail()
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '保存配置失败')
  }
}

async function saveRois() {
  try {
    await Promise.all([
      cameraApi.updateIndicators(route.params.id, buildRoiPayload(indicatorRois.value, 'indicator')),
      cameraApi.updateMeters(route.params.id, buildRoiPayload(meterRois.value, 'meter'))
    ])
    ElMessage.success('ROI 已保存')
    await refreshDetail()
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '保存 ROI 失败')
  }
}

async function startPreview() {
  try {
    previewState.value = await cameraApi.startRoiPreview(route.params.id, {
      indicators: buildRoiPayload(indicatorRois.value, 'indicator'),
      meters: buildRoiPayload(meterRois.value, 'meter').map(item => ({ ...item, meter_type: 'analog' })),
      duration_seconds: previewDuration.value
    })
    ElMessage.success('已开始草稿试跑')
    await loadRoiResults({ silent: true })
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '试跑失败')
  }
}

async function clearPreview() {
  try {
    await cameraApi.clearRoiPreview(route.params.id)
    previewState.value = null
    ElMessage.success('已结束试跑')
    await loadRoiResults({ silent: true })
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '结束试跑失败')
  }
}

async function captureAnnotationSample() {
  const projectId = window.prompt('Enter annotation project id')
  if (!projectId) {
    return
  }

  try {
    const item = await cameraApi.captureAnnotationSample(route.params.id, {
      project_id: projectId,
      filename: `${route.params.id}-sample.jpg`
    })
    ElMessage.success(`Sample queued: ${item.filename || item.id}`)
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '抓取标注样本失败')
  }
}

function openAnnotationWorkspace() {
  router.push({ name: 'AnnotationWorkspace' })
}

async function openCopyDialog() {
  try {
    const cameras = await cameraApi.getAll()
    copyCandidates.value = (cameras || []).filter(item => item.id !== route.params.id)
    copyTargetIds.value = []
    copyDialogVisible.value = true
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '加载摄像头列表失败')
  }
}

async function submitCopy() {
  try {
    const response = await cameraApi.copyRoiProfile(route.params.id, copyTargetIds.value)
    ElMessage.success(`已复制到 ${response.copied} 台摄像头`)
    copyDialogVisible.value = false
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '复制失败')
  }
}

async function startAnalysis() {
  try {
    await cameraApi.startAnalysis(route.params.id)
    ElMessage.success('已启动分析')
    await refreshDetail()
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '启动失败')
  }
}

async function stopAnalysis() {
  try {
    await cameraApi.stopAnalysis(route.params.id)
    ElMessage.success('已停止分析')
    await refreshDetail()
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '停止失败')
  }
}

function getCameraTypeText(type) {
  const map = {
    hikvision: '海康威视',
    ezviz: '萤石',
    dahua: '大华',
    uniview: '宇视'
  }
  return map[type] || type || '-'
}

function getStatusTag(status) {
  const map = { online: 'success', offline: 'info', analyzing: 'warning', error: 'danger' }
  return map[status] || 'info'
}

function getStatusText(status) {
  const map = { online: '在线', offline: '离线', analyzing: '分析中', error: '异常' }
  return map[status] || status || '-'
}

function getRoiTypeText(type) {
  const map = { indicator: '指示灯', meter: '仪表' }
  return map[type] || type || '-'
}

function getQualityText(item) {
  if (item?.quality_ok === undefined) {
    return '-'
  }

  const map = {
    normal: '正常',
    too_dark: '过暗',
    too_bright: '过曝',
    blurry: '模糊',
    invalid_roi: 'ROI 无效'
  }
  return map[item.quality_status] || item.quality_status || '-'
}

function formatConfirmation(item) {
  if (item?.required_confirmation_count === undefined) {
    return item?.confirmed ? '已确认' : '-'
  }
  return `${item.confirmation_count || 0}/${item.required_confirmation_count}${item.confirmed ? '（已确认）' : '（确认中）'}`
}

function formatState(item) {
  if (!item?.state) {
    return '-'
  }

  const map = {
    normal: '正常',
    on: '亮',
    off: '灭',
    high: '偏高',
    low: '偏低',
    unavailable: '不可用'
  }
  return map[item.state] || item.state
}

function formatUptime(seconds) {
  if (seconds === null || seconds === undefined) {
    return '-'
  }

  const hours = Math.floor(seconds / 3600)
  const minutes = Math.floor((seconds % 3600) / 60)
  return `${hours} 小时 ${minutes} 分钟`
}

function formatInterval(value) {
  if (value === null || value === undefined) {
    return '-'
  }
  return `${Number(value).toFixed(2)} 秒`
}

watch(() => camera.value?.status, () => {
  syncLiveTimers()
})

onMounted(async () => {
  window.addEventListener(MONITOR_REALTIME_EVENT, handleRealtimeEvent)
  document.addEventListener('visibilitychange', handleVisibilityChange)
  await refreshDetail()
})

onUnmounted(() => {
  clearLiveTimers()
  window.removeEventListener(MONITOR_REALTIME_EVENT, handleRealtimeEvent)
  document.removeEventListener('visibilitychange', handleVisibilityChange)
})
</script>

<style scoped lang="scss">
.header-main,
.header-actions {
  display: flex;
  align-items: center;
  gap: 12px;
}

.snapshot-box {
  min-height: 360px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: #0f172a;
  border-radius: 10px;
  overflow: hidden;
}

.snapshot-stage {
  position: relative;
  width: 100%;
}

.snapshot-box img {
  width: 100%;
  height: auto;
  object-fit: contain;
  display: block;
}

.roi-overlay {
  position: absolute;
  inset: 0;
  pointer-events: none;
}

.roi-rect {
  position: absolute;
  border: 2px solid #38bdf8;
  background: rgba(56, 189, 248, 0.12);
  box-sizing: border-box;
  pointer-events: auto;
  cursor: pointer;
  transition: box-shadow 0.2s ease, transform 0.2s ease;
}

.roi-rect:hover {
  transform: scale(1.01);
}

.roi-rect--selected {
  border-width: 3px;
}

.roi-rect--draft {
  border-style: dashed;
  pointer-events: none;
}

.roi-rect__label {
  position: absolute;
  top: -24px;
  left: 0;
  padding: 2px 6px;
  border-radius: 999px;
  background: rgba(15, 23, 42, 0.88);
  color: #fff;
  font-size: 11px;
  white-space: nowrap;
}

.runtime-sections {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.runtime-section__title {
  margin-bottom: 10px;
  font-size: 13px;
  font-weight: 600;
  color: #475569;
}

.runtime-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.runtime-item {
  padding: 12px;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  cursor: pointer;
  transition: border-color 0.2s ease, box-shadow 0.2s ease, background 0.2s ease;
}

.runtime-item--active {
  border-color: #0f172a;
  box-shadow: 0 12px 24px rgba(15, 23, 42, 0.08);
  background: #ffffff;
}

.runtime-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.runtime-name,
.roi-name {
  font-weight: 600;
  color: #0f172a;
}

.runtime-meta,
.roi-coord,
.runtime-diagnostic {
  font-size: 12px;
  color: #64748b;
}

.runtime-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px 12px;
  margin-top: 10px;
  font-size: 13px;
  color: #334155;
}

.runtime-diagnostic {
  margin-top: 8px;
}

.roi-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
  flex-wrap: wrap;
}

.roi-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-bottom: 12px;
}

.roi-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 12px;
  border-radius: 8px;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  cursor: pointer;
}

.roi-item--active {
  border-color: #0f172a;
  background: #ffffff;
}

.roi-item__actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.roi-empty {
  font-size: 12px;
  color: #94a3b8;
}

.preview-status {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.preview-status__meta,
.copy-dialog__hint {
  font-size: 12px;
  color: #64748b;
}

.debug-summary {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
}

.debug-summary__item {
  padding: 10px 12px;
  border-radius: 10px;
  background: #f8fafc;
}

.debug-summary__label {
  font-size: 12px;
  color: #64748b;
}

.debug-summary__value {
  margin-top: 6px;
  font-size: 18px;
  font-weight: 700;
  color: #0f172a;
}

.copy-dialog__list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 16px;
}
</style>
