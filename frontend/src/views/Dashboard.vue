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
            <div class="stat-label">摄像头</div>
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
            <div class="stat-label">传感器</div>
          </div>
        </div>
      </el-col>
      <el-col :xs="24" :sm="12" :lg="6">
        <div class="stat-card">
          <div class="stat-icon red">
            <el-icon><Bell /></el-icon>
          </div>
          <div class="stat-info">
            <div class="stat-value">{{ pendingAlarmCountText }}</div>
            <div class="stat-label">待处理报警</div>
            <div v-if="isPendingAlarmCountCapped" class="stat-hint">仅展示超过 99 条的摘要数量</div>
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
            <div class="stat-label">服务运行时长</div>
          </div>
        </div>
      </el-col>
    </el-row>

    <el-row :gutter="16" class="chart-row">
      <el-col :xs="24" :xl="14">
        <div class="chart-container">
          <div class="chart-title">系统健康</div>
          <div class="health-grid">
            <div class="health-panel">
              <div class="health-panel__label">风险摄像头</div>
              <div class="health-panel__value">{{ riskyCameras.length }}</div>
              <div class="health-panel__meta">基于画面帧和分析时间判断。</div>
            </div>
            <div class="health-panel">
              <div class="health-panel__label">风险传感器</div>
              <div class="health-panel__value">{{ riskySensors.length }}</div>
              <div class="health-panel__meta">基于传感器最近上报时间判断。</div>
            </div>
            <div class="health-panel">
              <div class="health-panel__label">风险网关</div>
              <div class="health-panel__value">{{ riskyGateways.length }}</div>
              <div class="health-panel__meta">结合网关活跃度和下挂传感器状态。</div>
            </div>
            <div class="health-panel">
              <div class="health-panel__label">磁盘剩余</div>
              <div class="health-panel__value">{{ formatDisk(overview.storage?.free_gb) }}</div>
              <div class="health-panel__meta">预警阈值 {{ overview.storage?.warning_threshold_gb ?? '-' }} GB</div>
            </div>
          </div>

          <div class="health-table">
            <div class="health-table__section">
              <div class="health-table__title">摄像头运行</div>
              <div v-for="camera in displayCameras.slice(0, 6)" :key="camera.id" class="health-row">
                <div>
                  <div class="health-row__name">{{ getDisplayCameraName(camera) }}</div>
                  <div class="health-row__meta">
                    最近画面 {{ formatTime(camera.last_frame_at) }} | 最近分析 {{ formatTime(camera.last_analyze_at) }}
                  </div>
                </div>
                <el-tag :type="camera.is_offline_risk ? 'danger' : 'success'">
                  {{ camera.is_offline_risk ? '风险' : '正常' }}
                </el-tag>
              </div>
            </div>
            <div class="health-table__section">
              <div class="health-table__title">传感器运行</div>
              <div v-for="sensor in displaySensors.slice(0, 6)" :key="sensor.id" class="health-row">
                <div>
                  <div class="health-row__name">{{ getDisplaySensorName(sensor) }}</div>
                  <div class="health-row__meta">
                    {{ getDisplayRoomName(sensor.room) }} / {{ getDisplayLocationName(sensor.location) }} | 最近上报 {{ formatTime(sensor.last_value_time) }}
                  </div>
                </div>
                <el-tag :type="sensor.is_offline_risk ? 'warning' : 'success'">
                  {{ sensor.is_offline_risk ? '风险' : '正常' }}
                </el-tag>
              </div>
            </div>
          </div>
        </div>
      </el-col>

      <el-col :xs="24" :xl="10">
        <div class="chart-container">
          <div class="chart-title">报警类型</div>
          <div ref="alarmTypeChart" style="height: 300px;"></div>
        </div>
        <div class="chart-container dashboard-gap">
          <div class="chart-title">最近报警</div>
          <div class="recent-list">
            <div v-for="alarm in recentAlarms" :key="alarm.id" class="recent-item">
              <div>
                <div class="recent-item__title">{{ alarm.title }}</div>
                <div class="recent-item__meta">{{ formatTime(alarm.occurred_at) }}</div>
              </div>
              <el-tag :type="getStatusTag(alarm.status)">{{ getStatusText(alarm.status) }}</el-tag>
            </div>
            <el-empty v-if="recentAlarms.length === 0" description="暂无最近报警" />
          </div>
        </div>
        <div class="chart-container dashboard-gap">
          <div class="chart-title">处置统计</div>
          <div class="closure-stats">
            <div class="closure-stats__summary">
              <div>
                <span>备注模板使用</span>
                <strong>{{ alarmTemplateUsageTotal }}</strong>
              </div>
              <div>
                <span>证据留存</span>
                <strong>{{ alarmEvidenceTotal }}</strong>
              </div>
            </div>
            <div class="closure-stats__grid">
              <div>
                <div class="health-table__title">模板使用 Top</div>
                <div v-for="row in alarmTemplateUsageRows" :key="row.key" class="health-row">
                  <div class="health-row__name">{{ row.label }}</div>
                  <el-tag type="info">{{ row.count }}</el-tag>
                </div>
                <el-empty v-if="alarmTemplateUsageRows.length === 0" description="暂无模板使用记录" />
              </div>
              <div>
                <div class="health-table__title">证据类型频次</div>
                <div v-for="row in alarmEvidenceFrequencyRows" :key="row.key" class="health-row">
                  <div class="health-row__name">{{ row.label }}</div>
                  <el-tag type="success">{{ row.count }}</el-tag>
                </div>
                <el-empty v-if="alarmEvidenceFrequencyRows.length === 0" description="暂无证据留存记录" />
              </div>
            </div>
          </div>
        </div>
        <div class="chart-container dashboard-gap">
          <div class="chart-title">积水验收</div>
          <div class="acceptance-room-summary">
            <div class="acceptance-room-summary__stats">
              <el-tag type="info">机房 {{ waterAcceptanceSummary.room_count || 0 }}</el-tag>
              <el-tag type="warning">待采基线 {{ waterAcceptanceSummary.baseline_pending_count || 0 }}</el-tag>
              <el-tag type="danger">缺少报告 {{ waterAcceptanceSummary.report_missing_count || 0 }}</el-tag>
              <el-tag type="warning">需刷新 {{ waterAcceptanceSummary.report_stale_count || 0 }}</el-tag>
              <el-tag type="success">通过 {{ waterAcceptanceSummary.pass_count || 0 }}</el-tag>
            </div>
            <div v-for="room in waterAcceptanceRooms.slice(0, 6)" :key="room.room_name" class="acceptance-room-summary__row">
              <div>
                <div class="acceptance-room-summary__name">{{ getDisplayRoomName(room.room_name) }}</div>
                <div class="acceptance-room-summary__meta">
                  ROI {{ room.ready_roi_count }}/{{ room.enabled_roi_count }} | 报告 {{ getWaterAcceptanceReportStatusText(room.report_status) }} | {{ getReportFreshnessText(room.report_freshness) }}
                </div>
                <div class="acceptance-room-summary__actions">
                  <el-button link type="primary" @click="openWaterAcceptanceRoom(room.room_name, 'summary')">汇总</el-button>
                  <el-button link @click="openWaterAcceptanceRoom(room.room_name, 'history')">报告</el-button>
                  <el-button
                    v-if="room.report_needs_refresh && room.latest_report_id"
                    link
                    type="warning"
                    @click="openWaterAcceptanceReportRefresh(room)"
                  >
                    刷新报告
                  </el-button>
                  <el-button link @click="openWaterAcceptanceRoom(room.room_name)">摄像头</el-button>
                  <el-button
                    v-if="room.remediation_target?.camera_id"
                    link
                    type="danger"
                    @click="openWaterAcceptanceRemediation(room.remediation_target)"
                  >
                    处理下一项
                  </el-button>
                </div>
                <div v-if="room.remediation_target" class="acceptance-room-summary__hint">
                  下一项：{{ getRemediationCameraName(room.remediation_target) }}
                  <span v-if="room.remediation_target.roi_name"> / {{ getRemediationRoiName(room.remediation_target) }}</span>
                  <span> / {{ getRemediationIssueLabel(room.remediation_target) }}</span>
                </div>
              </div>
              <div class="acceptance-room-summary__aside">
                <el-tag :type="getAcceptanceStateTag(room.acceptance_state)">{{ getAcceptanceStateText(room.acceptance_state) }}</el-tag>
                <el-tag v-if="room.report_needs_refresh" :type="getReportFreshnessTag(room.report_freshness)">
                  {{ getReportFreshnessText(room.report_freshness) }}
                </el-tag>
              </div>
            </div>
            <el-empty v-if="waterAcceptanceRooms.length === 0" description="暂无积水风险机房" />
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
import { createIntervalRefreshController } from '@/composables/useIntervalRefresh'
import { createSingleFlightRunner } from '@/utils/roiRealtime'
import {
  buildAlarmEvidenceFrequencyRows,
  buildAlarmNoteTemplateUsageRows
} from '@/utils/alarmStats'
import {
  filterDisplayCameras,
  getDisplayCameraName,
  getDisplayCountText,
  getDisplayLabel,
  getDisplayLocationName,
  getDisplayRoomName,
  getDisplaySensorName,
  sortDisplayCameras,
  sortDisplaySensors
} from '@/utils/monitorDisplay'
import {
  buildWaterAcceptanceReportRefreshRouteForRoom,
  buildWaterAcceptanceRemediationRoute,
  buildWaterAcceptanceRouteQuery
} from '@/utils/waterAcceptanceRouteQuery'

const operationsStore = useOperationsStore()
const alarmStore = useAlarmStore()
const router = useRouter()

const alarmTypeChart = ref(null)
let alarmChart = null
const refreshTimer = createIntervalRefreshController({
  refresh: () => refresh()
})

const overview = computed(() => operationsStore.overview || {})
const displayCameras = computed(() => sortDisplayCameras(filterDisplayCameras(overview.value.cameras || [])))
const displaySensors = computed(() => sortDisplaySensors(overview.value.sensors || []))
const cameraCount = computed(() => displayCameras.value.length)
const sensorCount = computed(() => displaySensors.value.length)
const pendingAlarmCount = computed(() => alarmStore.pendingAlarms.length)
const pendingAlarmCountText = computed(() => getDisplayCountText(pendingAlarmCount.value))
const isPendingAlarmCountCapped = computed(() => pendingAlarmCount.value > 99)
const recentAlarms = computed(() => alarmStore.alarms.slice(0, 6))
const riskyCameras = computed(() => displayCameras.value.filter(item => item.is_offline_risk))
const riskySensors = computed(() => displaySensors.value.filter(item => item.is_offline_risk))
const riskyGateways = computed(() => (overview.value.gateways || []).filter(item => item.is_offline_risk))
const waterAcceptanceSummary = computed(() => overview.value.water_acceptance?.summary || {})
const waterAcceptanceRooms = computed(() => overview.value.water_acceptance?.rooms || [])
const alarmStats = computed(() => alarmStore.stats || {})
const alarmTemplateUsageRows = computed(() => buildAlarmNoteTemplateUsageRows(alarmStats.value, 5))
const alarmEvidenceFrequencyRows = computed(() => buildAlarmEvidenceFrequencyRows(alarmStats.value, 5))
const alarmTemplateUsageTotal = computed(() => Number(alarmStats.value.note_templates?.total_used || 0))
const alarmEvidenceTotal = computed(() => Number(alarmStats.value.evidence?.evidence_total || 0))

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
    fire: '火灾',
    smoke: '烟雾',
    water_leak: '积水',
    intrusion: '入侵',
    temp_high: '高温',
    temp_low: '低温',
    humidity_high: '高湿度',
    humidity_low: '低湿度',
    camera_offline: '摄像头离线',
    sensor_offline: '传感器离线',
    gateway_offline: '网关离线',
    disk_low: '磁盘不足',
    service_anomaly: '服务异常'
  }
  return map[type] || type
}

function getStatusTag(status) {
  const map = { pending: 'danger', handling: 'warning', resolved: 'success', closed: 'info', ignored: 'info' }
  return map[status] || 'info'
}

function getStatusText(status) {
  const map = { pending: '待处理', handling: '处理中', resolved: '已解决', closed: '已关闭', ignored: '已忽略' }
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

function getAcceptanceStateText(status) {
  const map = {
    pass: '已通过',
    manual_pending: '待人工确认',
    baseline_pending: '待采基线',
    report_missing: '缺少报告',
    fail: '未通过'
  }
  return map[status] || status
}

function getWaterAcceptanceReportStatusText(status) {
  const map = {
    pass: '通过',
    manual_pending: '待人工确认',
    report_missing: '缺少报告',
    fail: '不通过'
  }
  return map[status] || status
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
    fresh: '报告最新',
    stale: '报告需刷新',
    missing: '无已保存报告',
    unknown: '新鲜度未知'
  }
  return map[freshness] || '新鲜度未知'
}

function getRemediationCameraName(target = {}) {
  return getDisplayCameraName({ name: target.camera_name })
}

function getRemediationRoiName(target = {}) {
  return getDisplayLabel(target.roi_name, '未命名区域')
}

function getRemediationIssueLabel(target = {}) {
  return getDisplayLabel(target.issue_label, '待处理问题')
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

function openWaterAcceptanceReportRefresh(room) {
  router.push(buildWaterAcceptanceReportRefreshRouteForRoom(room, router.currentRoute.value.query))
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
  refreshTimer.start(15000)
  window.addEventListener('resize', handleResize)
})

onUnmounted(() => {
  refreshTimer.stop()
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

.closure-stats {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.closure-stats__summary {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}

.closure-stats__summary > div {
  padding: 12px;
  border-radius: 10px;
  background: #f8fafc;
}

.closure-stats__summary span {
  display: block;
  font-size: 12px;
  color: #64748b;
}

.closure-stats__summary strong {
  display: block;
  margin-top: 6px;
  font-size: 22px;
  color: #0f172a;
}

.closure-stats__grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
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

.stat-hint {
  margin-top: 4px;
  font-size: 12px;
  color: #94a3b8;
}

@media (max-width: 900px) {
  .health-grid,
  .health-table {
    grid-template-columns: 1fr;
  }
}
</style>
