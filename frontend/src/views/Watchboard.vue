<template>
  <div class="watchboard">
    <div class="watchboard__header">
      <div>
        <div class="watchboard__eyebrow">运维值守看板</div>
        <h1>机房值守大屏</h1>
        <div class="watchboard__hint">当前为独立大屏模式。AI工具和声纹监测位于物业运营工作台内。</div>
      </div>
      <div class="watchboard__actions">
        <el-button plain @click="router.push('/')">返回运营工作台</el-button>
        <el-select v-model="watchboardConfig.watchboard_priority_mode" class="watchboard__select" @change="refresh">
          <el-option label="风险优先" value="risk_first" />
          <el-option label="分析中优先" value="analyzing_first" />
          <el-option label="全部轮播" value="all" />
        </el-select>
        <el-select v-model="watchboardConfig.watchboard_group_mode" class="watchboard__select" @change="refresh">
          <el-option label="不分组" value="all" />
          <el-option label="按机房分组" value="room" />
          <el-option label="按状态分组" value="status" />
        </el-select>
        <el-select v-model="watchboardConfig.watchboard_filter_mode" class="watchboard__select" @change="refresh">
          <el-option label="全部设备" value="all" />
          <el-option label="仅风险设备" value="risk_only" />
          <el-option label="仅分析中设备" value="analyzing_only" />
        </el-select>
        <el-select v-model="watchboardConfig.watchboard_risk_type_filter" class="watchboard__select" @change="refresh">
          <el-option label="全部风险类型" value="all" />
          <el-option label="离线风险" value="offline" />
          <el-option label="异常风险" value="error" />
          <el-option label="长时间无新帧" value="stale_frame" />
          <el-option label="未建立有效帧" value="no_frame" />
        </el-select>
        <el-select v-model="watchboardConfig.watchboard_page_size" class="watchboard__select" @change="refresh">
          <el-option label="每页 2 画面" :value="2" />
          <el-option label="每页 4 画面" :value="4" />
          <el-option label="每页 6 画面" :value="6" />
        </el-select>
        <el-select v-model="watchboardConfig.watchboard_rotation_seconds" class="watchboard__select" @change="startRotationTimer">
          <el-option label="3 秒切换" :value="3" />
          <el-option label="8 秒切换" :value="8" />
          <el-option label="15 秒切换" :value="15" />
        </el-select>
        <el-select v-model="watchboardConfig.watchboard_saved_room" class="watchboard__select" clearable @change="refresh">
          <el-option label="全部机房" value="" />
          <el-option v-for="room in watchboardRooms" :key="room.value" :label="room.label" :value="room.value" />
        </el-select>
        <el-button @click="refresh">刷新</el-button>
        <el-button @click="saveCurrentRule">保存当前规则</el-button>
        <el-button type="primary" @click="toggleFullscreen">{{ isFullscreen ? '退出全屏' : '全屏显示' }}</el-button>
      </div>
    </div>

    <div class="watchboard__hero">
      <div class="hero-tile hero-tile--green">
        <div class="hero-tile__label">服务运行时长</div>
        <div class="hero-tile__value">{{ overview.service?.uptime_text || '-' }}</div>
      </div>
      <div class="hero-tile hero-tile--blue">
        <div class="hero-tile__label">磁盘剩余</div>
        <div class="hero-tile__value">{{ formatDisk(overview.storage?.free_gb) }}</div>
      </div>
      <div class="hero-tile hero-tile--amber">
        <div class="hero-tile__label hero-tile__label--dynamic">{{ riskHeadline.label }}</div>
        <div class="hero-tile__label">失联风险设备</div>
        <div class="hero-tile__value">{{ riskHeadline.value }}</div>
        <div v-if="riskHeadline.meta" class="hero-tile__meta">{{ riskHeadline.meta }}</div>
        <div v-else-if="activeRiskFilterSummary" class="hero-tile__meta">{{ activeRiskFilterSummary }}</div>
      </div>
      <div class="hero-tile hero-tile--red">
        <div class="hero-tile__label">待处理报警</div>
        <div class="hero-tile__value">{{ pendingAlarms.length }}</div>
      </div>
    </div>

    <section class="watchboard-card watchboard-card--snapshot">
      <div class="watchboard-card__title">
        轮播摄像头快照
        <span class="watchboard-card__subtitle">
          {{ snapshotPageMeta.groupLabel }} / 第 {{ snapshotPageMeta.pageIndex }} 页 / 共 {{ snapshotPageMeta.pageCount }} 页
        </span>
      </div>
      <div v-if="watchboardConfig.watchboard_risk_type_filter !== 'all'" class="watchboard-card__subtitle watchboard-card__subtitle--block">
        {{ activeRiskTypeLabel }}
      </div>
      <div class="snapshot-grid">
        <RouterLink
          v-for="card in currentSnapshotCards"
          :key="card.camera.id"
          :to="getWatchboardCameraDetailRoute(card.camera)"
          class="snapshot-card"
        >
          <div class="snapshot-stage">
            <img v-if="card.snapshotSrc" :src="card.snapshotSrc" alt="watchboard snapshot">
            <div v-else class="snapshot-poster" :class="`snapshot-poster--${card.poster.tone}`">
              <div class="snapshot-poster__top">
                <el-tag v-if="card.poster.showRiskBadge" type="danger" effect="dark">{{ card.poster.riskLabel || '风险' }}</el-tag>
                <div class="snapshot-poster__status">{{ card.poster.statusText }}</div>
              </div>
              <div class="snapshot-poster__reason">{{ card.poster.reasonText }}</div>
              <div v-if="card.poster.riskSummary" class="snapshot-poster__risk">{{ card.poster.riskSummary }}</div>
              <div class="snapshot-poster__meta">
                <div
                  v-for="item in card.poster.metaItems"
                  :key="`${card.camera.id}-${item.label}`"
                  class="snapshot-poster__meta-item"
                >
                  <span class="snapshot-poster__meta-label">{{ item.label }}</span>
                  <span class="snapshot-poster__meta-value">{{ item.value }}</span>
                </div>
              </div>
            </div>
          </div>
          <div class="snapshot-meta">
            <div class="snapshot-meta__title">{{ getDisplayCameraName(card.camera) }}</div>
            <div class="snapshot-meta__detail">{{ getDisplayRoomName(card.camera.room) }} / 状态 {{ getCameraStatusText(card.camera) }} / 最后一帧 {{ formatTime(card.camera.last_frame_at) }}</div>
            <div class="snapshot-meta__cta">查看详情 -></div>
          </div>
        </RouterLink>
      </div>
    </section>

    <div class="watchboard__grid">
      <section class="watchboard-card">
        <div class="watchboard-card__focus" :class="{ 'watchboard-card__focus--active': activeSection === 'alarms' }"></div>
        <div class="watchboard-card__title">最新报警</div>
        <div class="watch-list">
          <div v-for="alarm in recentAlarms" :key="alarm.id" class="watch-item">
            <div>
              <div class="watch-item__name">{{ alarm.title }}</div>
              <div class="watch-item__meta">{{ formatTime(alarm.occurred_at) }}</div>
            </div>
            <el-tag :type="getAlarmTag(alarm.level)">{{ getStatusText(alarm.status) }}</el-tag>
          </div>
          <el-empty v-if="recentAlarms.length === 0" description="暂无报警" />
        </div>
      </section>

      <section class="watchboard-card">
        <div class="watchboard-card__focus" :class="{ 'watchboard-card__focus--active': activeSection === 'cameras' }"></div>
        <div class="watchboard-card__title">
          摄像头健康
          <span v-if="watchboardConfig.watchboard_risk_type_filter !== 'all'" class="watchboard-card__subtitle">
            {{ activeRiskTypeLabel }}
          </span>
        </div>
        <div class="watch-list">
          <div v-for="camera in riskyCameras" :key="camera.id" class="watch-item">
            <div>
              <div class="watch-item__name">{{ getDisplayCameraName(camera) }}</div>
              <div class="watch-item__meta">最后一帧 {{ formatTime(camera.last_frame_at) }}</div>
            </div>
            <el-tag type="danger">{{ getWatchboardRiskTypeLabel(camera.offline_risk_code || camera.status) }}</el-tag>
          </div>
          <el-empty v-if="riskyCameras.length === 0" :description="riskyCameraEmptyText" />
        </div>
      </section>

      <section class="watchboard-card">
        <div class="watchboard-card__focus" :class="{ 'watchboard-card__focus--active': activeSection === 'sensors' }"></div>
        <div class="watchboard-card__title">
          传感器 / 网关健康
          <span v-if="filterScopeHint" class="watchboard-card__subtitle">
            {{ filterScopeHint }}
          </span>
        </div>
        <div class="watch-list">
          <div v-for="sensor in riskySensors" :key="sensor.id" class="watch-item">
            <div>
              <div class="watch-item__name">{{ getDisplaySensorName(sensor) }}</div>
              <div class="watch-item__meta">{{ getDisplayRoomName(sensor.room) }} / 最后上报 {{ formatTime(sensor.last_value_time) }}</div>
            </div>
            <el-tag type="warning">风险</el-tag>
          </div>
          <div v-for="gateway in riskyGateways" :key="gateway.id" class="watch-item">
            <div>
              <div class="watch-item__name">{{ getDisplayGatewayName(gateway) }}</div>
              <div class="watch-item__meta">最后活跃 {{ formatTime(gateway.last_seen) }}</div>
            </div>
            <el-tag type="danger">网关风险</el-tag>
          </div>
          <el-empty v-if="riskySensors.length === 0 && riskyGateways.length === 0" :description="sensorGatewayEmptyText" />
        </div>
      </section>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElButton, ElEmpty, ElMessage, ElOption, ElSelect, ElTag } from 'element-plus'
import { useAlarmStore } from '@/stores/alarm'
import { cameraApi, systemApi } from '@/api'
import { useOperationsStore } from '@/stores/operations'
import { createSingleFlightRunner } from '@/utils/roiRealtime'
import { DEFAULT_WATCHBOARD_VIEW } from '@/utils/watchboardQuery'
import { getCameraStatusText } from '@/utils/cameraRiskProfiles'
import {
  filterDisplayCameras,
  getDisplayCameraName,
  getDisplayLabel,
  getDisplayRoomName,
  getDisplaySensorName,
  sortDisplayCameras,
  sortDisplaySensors
} from '@/utils/monitorDisplay'
import {
  buildWatchboardFilterScopeHint,
  buildWatchboardRiskHeadline,
  buildWatchboardPosterState,
  buildWatchboardRiskFilterSummary,
  getWatchboardCameraDetailRoute,
  getWatchboardRiskTypeLabel,
  matchesWatchboardRiskType,
  shouldRequestWatchboardSnapshot
} from '@/utils/watchboardStatusPoster'

const alarmStore = useAlarmStore()
const operationsStore = useOperationsStore()
const router = useRouter()

const overview = computed(() => operationsStore.overview)
const pendingAlarms = computed(() => alarmStore.pendingAlarms)
const recentAlarms = computed(() => alarmStore.alarms.slice(0, 8))
const displayCameras = computed(() => sortDisplayCameras(filterDisplayCameras(overview.value.cameras || [])))
const allRiskyCameras = computed(() => displayCameras.value.filter(item => item.is_offline_risk))
const displaySensors = computed(() => sortDisplaySensors(overview.value.sensors || []))
const riskySensors = computed(() => displaySensors.value.filter(item => item.is_offline_risk))
const riskyGateways = computed(() => (overview.value.gateways || []).filter(item => item.is_offline_risk))
const totalOfflineRisks = computed(() =>
  Number(allRiskyCameras.value.length || 0) +
  Number(overview.value.offline_risks?.sensor_count || 0) +
  Number(overview.value.offline_risks?.gateway_count || 0)
)

const watchboardConfig = ref({ ...DEFAULT_WATCHBOARD_VIEW })

const watchboardRooms = computed(() => {
  const rooms = new Map()
  for (const camera of displayCameras.value) {
    const value = String(camera.room || '').trim()
    if (value && !rooms.has(value)) {
      rooms.set(value, { value, label: getDisplayRoomName(value) })
    }
  }
  return [...rooms.values()]
})

const riskyCameras = computed(() =>
  allRiskyCameras.value.filter((item) => matchesWatchboardRiskType(item, watchboardConfig.value.watchboard_risk_type_filter))
)
const activeRiskTypeLabel = computed(() => getWatchboardRiskTypeLabel(watchboardConfig.value.watchboard_risk_type_filter))
const activeRiskFilterSummary = computed(() => buildWatchboardRiskFilterSummary({
  riskType: watchboardConfig.value.watchboard_risk_type_filter,
  filteredCount: riskyCameras.value.length,
  totalCount: allRiskyCameras.value.length
}))
const riskHeadline = computed(() => buildWatchboardRiskHeadline({
  riskType: watchboardConfig.value.watchboard_risk_type_filter,
  filteredCount: riskyCameras.value.length,
  totalCount: allRiskyCameras.value.length,
  overallCount: totalOfflineRisks.value
}))
const filterScopeHint = computed(() => buildWatchboardFilterScopeHint(watchboardConfig.value.watchboard_risk_type_filter))
const riskyCameraEmptyText = computed(() =>
  watchboardConfig.value.watchboard_risk_type_filter === 'all'
    ? '摄像头状态正常'
    : '当前筛选下暂无摄像头风险'
)
const sensorGatewayEmptyText = computed(() =>
  filterScopeHint.value
    ? `${filterScopeHint.value}；传感器与网关状态正常`
    : '传感器与网关状态正常'
)

const baseCameras = computed(() => {
  let items = [...displayCameras.value]
  if (watchboardConfig.value.watchboard_saved_room) {
    items = items.filter(item => item.room === watchboardConfig.value.watchboard_saved_room)
  }
  if (watchboardConfig.value.watchboard_filter_mode === 'risk_only') {
    items = items.filter(item => item.is_offline_risk)
  } else if (watchboardConfig.value.watchboard_filter_mode === 'analyzing_only') {
    items = items.filter(item => item.status === 'analyzing')
  }
  items = items.filter(item => matchesWatchboardRiskType(item, watchboardConfig.value.watchboard_risk_type_filter))
  return items
})

function sortByPriority(items) {
  const mode = watchboardConfig.value.watchboard_priority_mode
  return [...items].sort((left, right) => {
    const riskDelta = Number(Boolean(right.is_offline_risk)) - Number(Boolean(left.is_offline_risk))
    const analyzingDelta = Number(right.status === 'analyzing') - Number(left.status === 'analyzing')
    if (mode === 'risk_first' && riskDelta !== 0) {
      return riskDelta
    }
    if (mode === 'risk_first' && analyzingDelta !== 0) {
      return analyzingDelta
    }
    if (mode === 'analyzing_first' && analyzingDelta !== 0) {
      return analyzingDelta
    }
    if (mode === 'analyzing_first' && riskDelta !== 0) {
      return riskDelta
    }
    return String(left.name || '').localeCompare(String(right.name || ''), 'zh-CN')
  })
}

const groupedPages = computed(() => {
  const pageSize = Math.max(1, Number(watchboardConfig.value.watchboard_page_size || 4))
  const groupMode = watchboardConfig.value.watchboard_group_mode
  const groups = []

  if (groupMode === 'room') {
    const roomMap = new Map()
    for (const camera of baseCameras.value) {
      const roomKey = camera.room || '未分组'
      if (!roomMap.has(roomKey)) {
        roomMap.set(roomKey, [])
      }
      roomMap.get(roomKey).push(camera)
    }
    for (const [groupLabel, cameras] of roomMap.entries()) {
      groups.push({ groupLabel, cameras: sortByPriority(cameras) })
    }
  } else if (groupMode === 'status') {
    const statusOrder = ['analyzing', 'online', 'error', 'offline']
    for (const statusKey of statusOrder) {
      const cameras = sortByPriority(baseCameras.value.filter(item => item.status === statusKey))
      if (cameras.length) {
        groups.push({ groupLabel: `状态 ${getCameraStatusText(statusKey)}`, cameras })
      }
    }
  } else {
    groups.push({ groupLabel: '全部设备', cameras: sortByPriority(baseCameras.value) })
  }

  return groups.flatMap((group) => {
    const pages = []
    const pageCount = Math.max(1, Math.ceil(group.cameras.length / pageSize))
    for (let index = 0; index < pageCount; index += 1) {
      pages.push({
        groupLabel: group.groupLabel,
        pageIndex: index + 1,
        pageCount,
        cameras: group.cameras.slice(index * pageSize, index * pageSize + pageSize)
      })
    }
    return pages
  })
})

const currentSnapshotPageEntry = computed(() => {
  if (!groupedPages.value.length) {
    return { groupLabel: '暂无分组', pageIndex: 0, pageCount: 0, cameras: [] }
  }
  return groupedPages.value[snapshotRotationIndex.value % groupedPages.value.length]
})

const currentSnapshotPage = computed(() => currentSnapshotPageEntry.value.cameras)
const snapshotPageMeta = computed(() => ({
  groupLabel: currentSnapshotPageEntry.value.groupLabel,
  pageIndex: currentSnapshotPageEntry.value.pageIndex,
  pageCount: currentSnapshotPageEntry.value.pageCount
}))
const currentSnapshotCards = computed(() =>
  currentSnapshotPage.value.map((camera) => {
    const snapshotState = snapshotStateMap.value[camera.id] || {
      available: false,
      image: null,
      reason: shouldRequestWatchboardSnapshot(camera) ? 'snapshot_unavailable' : 'camera_not_analyzing'
    }
    const poster = buildWatchboardPosterState(camera, snapshotState)
    return {
      camera,
      snapshotSrc: snapshotState.available && snapshotState.image ? `data:image/jpeg;base64,${snapshotState.image}` : '',
      poster: {
        ...poster,
        metaItems: poster.metaItems.map((item) => ({
          ...item,
          value: item.isTime ? formatTime(item.value) : item.value
        }))
      }
    }
  })
)

const isFullscreen = ref(false)
const sectionRotationIndex = ref(0)
const snapshotRotationIndex = ref(0)
const snapshotStateMap = ref({})
let refreshTimer = null
let rotationTimer = null

const sectionKeys = ['alarms', 'cameras', 'sensors']
const activeSection = computed(() => sectionKeys[sectionRotationIndex.value % sectionKeys.length])

async function performRefresh() {
  await Promise.all([
    operationsStore.fetchOverview(),
    alarmStore.fetchAlarms({ limit: 20, offset: 0 }),
    alarmStore.fetchPendingAlarms()
  ])
  if (snapshotRotationIndex.value >= groupedPages.value.length) {
    snapshotRotationIndex.value = 0
  }
  startRotationTimer()
  await loadSnapshot()
}

async function loadWatchboardConfig() {
  const payload = await systemApi.getConfig()
  watchboardConfig.value = {
    watchboard_page_size: payload.watchboard_page_size ?? 4,
    watchboard_rotation_seconds: payload.watchboard_rotation_seconds ?? 8,
    watchboard_priority_mode: payload.watchboard_priority_mode ?? 'risk_first',
    watchboard_group_mode: payload.watchboard_group_mode ?? 'all',
    watchboard_filter_mode: payload.watchboard_filter_mode ?? 'all',
    watchboard_risk_type_filter: payload.watchboard_risk_type_filter ?? 'all',
    watchboard_saved_room: payload.watchboard_saved_room ?? ''
  }
}

async function saveCurrentRule() {
  try {
    const currentConfig = await systemApi.getConfig()
    await systemApi.updateConfig({
      ...currentConfig,
      ...watchboardConfig.value
    })
    ElMessage.success('值守大屏规则已保存为全局系统规则')
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '保存值守大屏规则失败')
  }
}

async function performLoadSnapshot() {
  if (!currentSnapshotPage.value.length) {
    snapshotStateMap.value = {}
    return
  }
  const pairs = await Promise.all(
    currentSnapshotPage.value.map(async (camera) => {
      if (!shouldRequestWatchboardSnapshot(camera)) {
        return [camera.id, { available: false, image: null, reason: 'camera_not_analyzing' }]
      }
      try {
        const snapshot = await cameraApi.getSnapshot(camera.id, { skipErrorLog: true })
        return [camera.id, snapshot || { available: false, image: null, reason: 'snapshot_unavailable' }]
      } catch {
        return [camera.id, { available: false, image: null, reason: 'snapshot_unavailable' }]
      }
    })
  )
  snapshotStateMap.value = Object.fromEntries(pairs)
}

const loadSnapshot = createSingleFlightRunner(performLoadSnapshot)
const refresh = createSingleFlightRunner(performRefresh)

function formatTime(value) {
  if (!value) {
    return '-'
  }
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) {
    return '-'
  }
  return date.toLocaleString('zh-CN')
}

function formatDisk(value) {
  if (value == null) {
    return '-'
  }
  return `${Number(value).toFixed(1)} GB`
}

function getAlarmTag(level) {
  return ['critical', 'error'].includes(level) ? 'danger' : 'warning'
}

function getStatusText(status) {
  const map = { pending: '待处理', handling: '处理中', resolved: '已解决', closed: '已关闭', ignored: '已忽略' }
  return map[status] || status
}

function getDisplayGatewayName(gateway = {}) {
  return getDisplayLabel(gateway?.name, '未命名网关')
}

async function toggleFullscreen() {
  try {
    if (!document.fullscreenElement) {
      await document.documentElement.requestFullscreen()
      isFullscreen.value = true
      return
    }
    await document.exitFullscreen()
    isFullscreen.value = false
  } catch {
    ElMessage.warning('当前浏览器未允许全屏显示，请检查浏览器权限或手动使用全屏模式。')
  }
}

function syncFullscreenState() {
  isFullscreen.value = Boolean(document.fullscreenElement)
}

function startRotationTimer() {
  if (rotationTimer) {
    window.clearInterval(rotationTimer)
  }
  rotationTimer = window.setInterval(() => {
    sectionRotationIndex.value += 1
    snapshotRotationIndex.value = groupedPages.value.length ? (snapshotRotationIndex.value + 1) % groupedPages.value.length : 0
    loadSnapshot().catch(() => null)
  }, Math.max(3, Number(watchboardConfig.value.watchboard_rotation_seconds || 8)) * 1000)
}

onMounted(async () => {
  await loadWatchboardConfig()
  await refresh()
  refreshTimer = window.setInterval(() => {
    refresh().catch(() => null)
  }, 15000)
  startRotationTimer()
  document.addEventListener('fullscreenchange', syncFullscreenState)
})

onUnmounted(() => {
  if (refreshTimer) {
    window.clearInterval(refreshTimer)
  }
  if (rotationTimer) {
    window.clearInterval(rotationTimer)
  }
  document.removeEventListener('fullscreenchange', syncFullscreenState)
})
</script>

<style scoped lang="scss">
.watchboard {
  min-height: 100vh;
  padding: 12px;
  color: #e2e8f0;
  background:
    radial-gradient(circle at top left, rgba(56, 189, 248, 0.18), transparent 28%),
    radial-gradient(circle at top right, rgba(248, 113, 113, 0.14), transparent 22%),
    linear-gradient(160deg, #020617 0%, #0f172a 46%, #111827 100%);
}

.watchboard__header,
.watchboard__actions,
.watchboard__hero {
  display: flex;
  align-items: center;
}

.watchboard__header {
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 16px;
}

.watchboard__header h1 {
  margin: 6px 0 0;
  font-size: 32px;
  color: #f8fafc;
}

.watchboard__eyebrow {
  letter-spacing: 0.12em;
  text-transform: uppercase;
  font-size: 12px;
  color: #94a3b8;
}

.watchboard__hint {
  margin-top: 8px;
  font-size: 13px;
  color: #cbd5e1;
}

.watchboard__actions {
  gap: 12px;
  flex-wrap: wrap;
}

.watchboard__select {
  width: 150px;
}

.watchboard__hero {
  gap: 16px;
  margin-bottom: 16px;
  flex-wrap: wrap;
}

.hero-tile {
  flex: 1 1 220px;
  padding: 18px;
  border-radius: 18px;
  border: 1px solid rgba(255, 255, 255, 0.08);
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.08);
}

.hero-tile--green { background: linear-gradient(135deg, rgba(22, 163, 74, 0.26), rgba(15, 23, 42, 0.94)); }
.hero-tile--blue { background: linear-gradient(135deg, rgba(14, 165, 233, 0.26), rgba(15, 23, 42, 0.94)); }
.hero-tile--amber { background: linear-gradient(135deg, rgba(245, 158, 11, 0.24), rgba(15, 23, 42, 0.94)); }
.hero-tile--red { background: linear-gradient(135deg, rgba(239, 68, 68, 0.24), rgba(15, 23, 42, 0.94)); }

.hero-tile__label {
  font-size: 13px;
  color: #cbd5e1;
}

.hero-tile--amber .hero-tile__label:not(.hero-tile__label--dynamic) {
  display: none;
}

.hero-tile__value {
  margin-top: 10px;
  font-size: 34px;
  font-weight: 700;
}

.hero-tile__meta {
  margin-top: 8px;
  font-size: 12px;
  color: #cbd5e1;
}

.watchboard__grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 16px;
}

.watchboard-card--snapshot {
  margin-bottom: 16px;
}

.watchboard-card {
  position: relative;
  min-height: 320px;
  padding: 18px;
  border-radius: 20px;
  background: rgba(15, 23, 42, 0.86);
  border: 1px solid rgba(148, 163, 184, 0.18);
}

.watchboard-card__focus {
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  height: 4px;
  border-radius: 20px 20px 0 0;
  background: transparent;
}

.watchboard-card__focus--active {
  background: linear-gradient(90deg, #38bdf8, #f97316, #ef4444);
}

.watchboard-card__title {
  display: flex;
  align-items: baseline;
  gap: 10px;
  margin-bottom: 14px;
  font-size: 18px;
  font-weight: 700;
  color: #f8fafc;
}

.watchboard-card__subtitle {
  font-size: 12px;
  color: #94a3b8;
  font-weight: 500;
}

.watchboard-card__subtitle--block {
  display: block;
  margin: -6px 0 12px;
}

.watch-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.snapshot-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}

.snapshot-card {
  display: block;
  padding: 10px;
  border-radius: 14px;
  background: rgba(30, 41, 59, 0.92);
  cursor: pointer;
  transition: transform 0.2s ease, box-shadow 0.2s ease, border-color 0.2s ease;
  border: 1px solid transparent;
  color: inherit;
  text-decoration: none;
}

.snapshot-card:hover,
.snapshot-card:focus-visible {
  transform: translateY(-2px);
  box-shadow: 0 12px 30px rgba(15, 23, 42, 0.28);
  border-color: rgba(56, 189, 248, 0.42);
  outline: none;
}

.snapshot-stage {
  min-height: 160px;
  border-radius: 16px;
  overflow: hidden;
  background: rgba(30, 41, 59, 0.92);
  display: flex;
  align-items: center;
  justify-content: center;
}

.snapshot-stage img {
  width: 100%;
  display: block;
}

.snapshot-poster {
  width: 100%;
  min-height: 160px;
  padding: 16px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 12px;
  color: #e2e8f0;
  background: linear-gradient(160deg, rgba(15, 23, 42, 0.96), rgba(30, 41, 59, 0.9));
}

.snapshot-poster--info {
  background: linear-gradient(160deg, rgba(15, 23, 42, 0.96), rgba(30, 64, 175, 0.28));
}

.snapshot-poster--warning {
  background: linear-gradient(160deg, rgba(15, 23, 42, 0.96), rgba(217, 119, 6, 0.28));
}

.snapshot-poster--danger {
  background: linear-gradient(160deg, rgba(15, 23, 42, 0.96), rgba(185, 28, 28, 0.32));
}

.snapshot-poster__top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.snapshot-poster__status {
  font-size: 24px;
  font-weight: 700;
  color: #f8fafc;
}

.snapshot-poster__reason {
  font-size: 13px;
  line-height: 1.6;
  color: #cbd5e1;
}

.snapshot-poster__risk {
  padding: 8px 10px;
  border-radius: 10px;
  font-size: 12px;
  color: #fecaca;
  background: rgba(127, 29, 29, 0.34);
  border: 1px solid rgba(248, 113, 113, 0.24);
}

.snapshot-poster__meta {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}

.snapshot-poster__meta-item {
  padding: 10px;
  border-radius: 12px;
  background: rgba(15, 23, 42, 0.42);
  border: 1px solid rgba(148, 163, 184, 0.14);
}

.snapshot-poster__meta-label {
  display: block;
  font-size: 11px;
  color: #94a3b8;
}

.snapshot-poster__meta-value {
  display: block;
  margin-top: 4px;
  font-size: 12px;
  color: #f8fafc;
  word-break: break-word;
}

.snapshot-meta {
  margin-top: 12px;
}

.snapshot-meta__title {
  font-weight: 700;
}

.snapshot-meta__detail {
  margin-top: 4px;
  font-size: 12px;
  color: #94a3b8;
}

.snapshot-meta__cta {
  margin-top: 8px;
  font-size: 12px;
  font-weight: 600;
  color: #7dd3fc;
}

.watch-item {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 14px;
  border-radius: 14px;
  background: rgba(30, 41, 59, 0.92);
}

.watch-item__name {
  font-weight: 600;
}

.watch-item__meta {
  margin-top: 4px;
  font-size: 12px;
  color: #94a3b8;
}

@media (max-width: 1200px) {
  .watchboard__grid {
    grid-template-columns: 1fr;
  }

  .snapshot-grid {
    grid-template-columns: 1fr;
  }

  .watchboard__header {
    flex-direction: column;
    align-items: flex-start;
  }
}
</style>
