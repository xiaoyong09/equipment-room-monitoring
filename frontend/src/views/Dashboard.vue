<template>
  <div class="page-container dashboard">
    <el-row :gutter="16" class="stat-row">
      <el-col :xs="24" :sm="12" :lg="6">
        <div class="stat-card">
          <div class="stat-icon blue">
            <el-icon><VideoCamera /></el-icon>
          </div>
          <div class="stat-info">
            <div class="stat-value">{{ cameraCount }}</div>
            <div class="stat-label">Cameras</div>
          </div>
        </div>
      </el-col>
      <el-col :xs="24" :sm="12" :lg="6">
        <div class="stat-card">
          <div class="stat-icon green">
            <el-icon><DataAnalysis /></el-icon>
          </div>
          <div class="stat-info">
            <div class="stat-value">{{ sensorCount }}</div>
            <div class="stat-label">Sensors</div>
          </div>
        </div>
      </el-col>
      <el-col :xs="24" :sm="12" :lg="6">
        <div class="stat-card">
          <div class="stat-icon red">
            <el-icon><Bell /></el-icon>
          </div>
          <div class="stat-info">
            <div class="stat-value">{{ pendingAlarmCount }}</div>
            <div class="stat-label">Pending Alarms</div>
          </div>
        </div>
      </el-col>
      <el-col :xs="24" :sm="12" :lg="6">
        <div class="stat-card">
          <div class="stat-icon orange">
            <el-icon><Monitor /></el-icon>
          </div>
          <div class="stat-info">
            <div class="stat-value">{{ overview.service?.uptime_text || '-' }}</div>
            <div class="stat-label">Service Uptime</div>
          </div>
        </div>
      </el-col>
    </el-row>

    <el-row :gutter="16" class="chart-row">
      <el-col :xs="24" :xl="14">
        <div class="chart-container">
          <div class="chart-title">System Health</div>
          <div class="health-grid">
            <div class="health-panel">
              <div class="health-panel__label">Risk Cameras</div>
              <div class="health-panel__value">{{ riskyCameras.length }}</div>
              <div class="health-panel__meta">Frame and analysis timestamps are included in this check.</div>
            </div>
            <div class="health-panel">
              <div class="health-panel__label">Risk Sensors</div>
              <div class="health-panel__value">{{ riskySensors.length }}</div>
              <div class="health-panel__meta">Based on each sensor's last reported value time.</div>
            </div>
            <div class="health-panel">
              <div class="health-panel__label">Risk Gateways</div>
              <div class="health-panel__value">{{ riskyGateways.length }}</div>
              <div class="health-panel__meta">Grouped by gateway activity and downstream sensor health.</div>
            </div>
            <div class="health-panel">
              <div class="health-panel__label">Disk Free</div>
              <div class="health-panel__value">{{ formatDisk(overview.storage?.free_gb) }}</div>
              <div class="health-panel__meta">Warning threshold {{ overview.storage?.warning_threshold_gb ?? '-' }} GB</div>
            </div>
          </div>

          <div class="health-table">
            <div class="health-table__section">
              <div class="health-table__title">Camera Runtime</div>
              <div v-for="camera in overview.cameras?.slice(0, 6)" :key="camera.id" class="health-row">
                <div>
                  <div class="health-row__name">{{ camera.name }}</div>
                  <div class="health-row__meta">
                    Last frame {{ formatTime(camera.last_frame_at) }} | Last analyze {{ formatTime(camera.last_analyze_at) }}
                  </div>
                </div>
                <el-tag :type="camera.is_offline_risk ? 'danger' : 'success'">
                  {{ camera.is_offline_risk ? 'Risk' : 'OK' }}
                </el-tag>
              </div>
            </div>
            <div class="health-table__section">
              <div class="health-table__title">Sensor Runtime</div>
              <div v-for="sensor in overview.sensors?.slice(0, 6)" :key="sensor.id" class="health-row">
                <div>
                  <div class="health-row__name">{{ sensor.name }}</div>
                  <div class="health-row__meta">Last report {{ formatTime(sensor.last_value_time) }}</div>
                </div>
                <el-tag :type="sensor.is_offline_risk ? 'warning' : 'success'">
                  {{ sensor.is_offline_risk ? 'Risk' : 'OK' }}
                </el-tag>
              </div>
            </div>
          </div>
        </div>
      </el-col>

      <el-col :xs="24" :xl="10">
        <div class="chart-container">
          <div class="chart-title">Alarm Types</div>
          <div ref="alarmTypeChart" style="height: 300px;"></div>
        </div>
        <div class="chart-container dashboard-gap">
          <div class="chart-title">Recent Alarms</div>
          <div class="recent-list">
            <div v-for="alarm in recentAlarms" :key="alarm.id" class="recent-item">
              <div>
                <div class="recent-item__title">{{ alarm.title }}</div>
                <div class="recent-item__meta">{{ formatTime(alarm.occurred_at) }}</div>
              </div>
              <el-tag :type="getStatusTag(alarm.status)">{{ getStatusText(alarm.status) }}</el-tag>
            </div>
            <el-empty v-if="recentAlarms.length === 0" description="No recent alarms" />
          </div>
        </div>
        <div class="chart-container dashboard-gap">
          <div class="chart-title">Water Acceptance</div>
          <div class="acceptance-room-summary">
            <div class="acceptance-room-summary__stats">
              <el-tag type="info">Rooms {{ waterAcceptanceSummary.room_count || 0 }}</el-tag>
              <el-tag type="warning">Baseline Pending {{ waterAcceptanceSummary.baseline_pending_count || 0 }}</el-tag>
              <el-tag type="danger">Report Missing {{ waterAcceptanceSummary.report_missing_count || 0 }}</el-tag>
              <el-tag type="warning">Refresh Needed {{ waterAcceptanceSummary.report_stale_count || 0 }}</el-tag>
              <el-tag type="success">Pass {{ waterAcceptanceSummary.pass_count || 0 }}</el-tag>
            </div>
            <div v-for="room in waterAcceptanceRooms.slice(0, 6)" :key="room.room_name" class="acceptance-room-summary__row">
              <div>
                <div class="acceptance-room-summary__name">{{ room.room_name }}</div>
                <div class="acceptance-room-summary__meta">
                  ROI {{ room.ready_roi_count }}/{{ room.enabled_roi_count }} | report {{ room.report_status }} | {{ getReportFreshnessText(room.report_freshness) }}
                </div>
                <div class="acceptance-room-summary__actions">
                  <el-button link type="primary" @click="openWaterAcceptanceRoom(room.room_name, 'summary')">Summary</el-button>
                  <el-button link @click="openWaterAcceptanceRoom(room.room_name, 'history')">Reports</el-button>
                  <el-button link @click="openWaterAcceptanceRoom(room.room_name)">Cameras</el-button>
                  <el-button
                    v-if="room.remediation_target?.camera_id"
                    link
                    type="danger"
                    @click="openWaterAcceptanceRemediation(room.remediation_target)"
                  >
                    Fix Next
                  </el-button>
                </div>
                <div v-if="room.remediation_target" class="acceptance-room-summary__hint">
                  Next: {{ room.remediation_target.camera_name }}<span v-if="room.remediation_target.roi_name"> / {{ room.remediation_target.roi_name }}</span>
                  <span> / {{ room.remediation_target.issue_label }}</span>
                </div>
              </div>
              <div class="acceptance-room-summary__aside">
                <el-tag :type="getAcceptanceStateTag(room.acceptance_state)">{{ room.acceptance_state }}</el-tag>
                <el-tag v-if="room.report_needs_refresh" :type="getReportFreshnessTag(room.report_freshness)">
                  {{ getReportFreshnessText(room.report_freshness) }}
                </el-tag>
              </div>
            </div>
            <el-empty v-if="waterAcceptanceRooms.length === 0" description="No water-risk rooms" />
          </div>
        </div>
      </el-col>
    </el-row>
  </div>
</template>

<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElButton, ElCol, ElEmpty, ElIcon, ElRow, ElTag } from 'element-plus'
import { useAlarmStore } from '@/stores/alarm'
import { useOperationsStore } from '@/stores/operations'
import { echarts } from '@/utils/echarts'
import { createSingleFlightRunner } from '@/utils/roiRealtime'
import {
  buildWaterAcceptanceRemediationRoute,
  buildWaterAcceptanceRouteQuery
} from '@/utils/waterAcceptanceRouteQuery'

const operationsStore = useOperationsStore()
const alarmStore = useAlarmStore()
const router = useRouter()

const alarmTypeChart = ref(null)
let alarmChart = null
let refreshTimer = null

const overview = computed(() => operationsStore.overview || {})
const cameraCount = computed(() => overview.value.cameras?.length || 0)
const sensorCount = computed(() => overview.value.sensors?.length || 0)
const pendingAlarmCount = computed(() => alarmStore.pendingAlarms.length)
const recentAlarms = computed(() => alarmStore.alarms.slice(0, 6))
const riskyCameras = computed(() => (overview.value.cameras || []).filter(item => item.is_offline_risk))
const riskySensors = computed(() => (overview.value.sensors || []).filter(item => item.is_offline_risk))
const riskyGateways = computed(() => (overview.value.gateways || []).filter(item => item.is_offline_risk))
const waterAcceptanceSummary = computed(() => overview.value.water_acceptance?.summary || {})
const waterAcceptanceRooms = computed(() => overview.value.water_acceptance?.rooms || [])

function initChart() {
  if (!alarmTypeChart.value) {
    return
  }
  alarmChart?.dispose()
  alarmChart = echarts.init(alarmTypeChart.value)
  const typeStats = alarmStore.stats?.by_type || {}
  alarmChart.setOption({
    tooltip: { trigger: 'item' },
    series: [{
      type: 'pie',
      radius: ['42%', '72%'],
      data: Object.entries(typeStats).map(([name, value]) => ({ name: getAlarmTypeText(name), value }))
    }]
  })
}

function formatDisk(value) {
  if (value == null) {
    return '-'
  }
  return `${Number(value).toFixed(1)} GB`
}

function formatTime(value) {
  if (!value) {
    return '-'
  }
  return new Date(value).toLocaleString('zh-CN')
}

function getAlarmTypeText(type) {
  const map = {
    fire: 'Fire',
    smoke: 'Smoke',
    water_leak: 'Water Leak',
    intrusion: 'Intrusion',
    temp_high: 'High Temp',
    temp_low: 'Low Temp',
    humidity_high: 'High Humidity',
    humidity_low: 'Low Humidity',
    camera_offline: 'Camera Offline',
    sensor_offline: 'Sensor Offline',
    gateway_offline: 'Gateway Offline',
    disk_low: 'Low Disk',
    service_anomaly: 'Service Anomaly'
  }
  return map[type] || type
}

function getStatusTag(status) {
  const map = { pending: 'danger', handling: 'warning', resolved: 'success', closed: 'info', ignored: 'info' }
  return map[status] || 'info'
}

function getStatusText(status) {
  const map = { pending: 'Pending', handling: 'Handling', resolved: 'Resolved', closed: 'Closed', ignored: 'Ignored' }
  return map[status] || status
}

function getAcceptanceStateTag(status) {
  const map = {
    pass: 'success',
    manual_pending: 'warning',
    baseline_pending: 'warning',
    report_missing: 'danger',
    fail: 'danger'
  }
  return map[status] || 'info'
}

function getReportFreshnessTag(freshness) {
  const map = {
    fresh: 'success',
    stale: 'warning',
    missing: 'info',
    unknown: 'info'
  }
  return map[freshness] || 'info'
}

function getReportFreshnessText(freshness) {
  const map = {
    fresh: 'Report Fresh',
    stale: 'Report Needs Refresh',
    missing: 'No Saved Report',
    unknown: 'Freshness Unknown'
  }
  return map[freshness] || 'Freshness Unknown'
}

function openWaterAcceptanceRoom(roomName, waterView = '') {
  if (!roomName) {
    return
  }
  router.push({
    path: '/cameras',
    query: buildWaterAcceptanceRouteQuery({
      room: roomName,
      waterView
    })
  })
}

function openWaterAcceptanceRemediation(target) {
  router.push(buildWaterAcceptanceRemediationRoute(target))
}

function handleResize() {
  alarmChart?.resize()
}

async function performRefresh() {
  await Promise.all([
    operationsStore.fetchOverview(),
    alarmStore.fetchAlarms({ limit: 20, offset: 0 }),
    alarmStore.fetchPendingAlarms(),
    alarmStore.fetchStats()
  ])
  initChart()
}

const refresh = createSingleFlightRunner(performRefresh)

onMounted(async () => {
  await refresh()
  refreshTimer = window.setInterval(() => {
    refresh().catch(() => null)
  }, 15000)
  window.addEventListener('resize', handleResize)
})

onUnmounted(() => {
  if (refreshTimer) {
    window.clearInterval(refreshTimer)
  }
  window.removeEventListener('resize', handleResize)
  alarmChart?.dispose()
})
</script>

<style scoped lang="scss">
.dashboard {
  .stat-row,
  .chart-row {
    margin-bottom: 16px;
  }
}

.dashboard-gap {
  margin-top: 16px;
}

.acceptance-room-summary {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.acceptance-room-summary__stats {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}

.acceptance-room-summary__row {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  align-items: flex-start;
  padding: 10px 0;
  border-bottom: 1px solid #e2e8f0;
}

.acceptance-room-summary__name {
  font-size: 13px;
  font-weight: 600;
  color: #0f172a;
}

.acceptance-room-summary__meta {
  margin-top: 4px;
  font-size: 12px;
  color: #64748b;
}

.acceptance-room-summary__actions {
  display: flex;
  gap: 8px;
  margin-top: 6px;
  flex-wrap: wrap;
}

.acceptance-room-summary__hint {
  margin-top: 4px;
  font-size: 12px;
  color: #475569;
}

.acceptance-room-summary__aside {
  display: flex;
  align-items: flex-start;
  flex-direction: column;
  gap: 6px;
}

.health-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 16px;
}

.health-panel {
  padding: 14px;
  border-radius: 14px;
  background: linear-gradient(160deg, #f8fafc 0%, #eef2ff 100%);
  border: 1px solid #dbeafe;
}

.health-panel__label {
  font-size: 13px;
  color: #475569;
}

.health-panel__value {
  margin-top: 6px;
  font-size: 26px;
  font-weight: 700;
  color: #0f172a;
}

.health-panel__meta {
  margin-top: 6px;
  font-size: 12px;
  color: #64748b;
}

.health-table {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
}

.health-table__title {
  margin-bottom: 10px;
  font-weight: 700;
  color: #334155;
}

.health-row,
.recent-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 12px;
  border-radius: 10px;
  background: #f8fafc;
  margin-bottom: 8px;
}

.health-row__name,
.recent-item__title {
  font-weight: 600;
  color: #0f172a;
}

.health-row__meta,
.recent-item__meta {
  margin-top: 4px;
  font-size: 12px;
  color: #64748b;
}

@media (max-width: 900px) {
  .health-grid,
  .health-table {
    grid-template-columns: 1fr;
  }
}
</style>
