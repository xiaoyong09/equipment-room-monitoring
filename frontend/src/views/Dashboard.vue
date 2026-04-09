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
            <div class="stat-label">摄像头总数</div>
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
            <div class="stat-label">传感器总数</div>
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
            <div class="stat-label">待处理报警</div>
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
          <div class="chart-title">设备健康看板</div>
          <div class="health-grid">
            <div class="health-panel">
              <div class="health-panel__label">最后一帧风险摄像头</div>
              <div class="health-panel__value">{{ riskyCameras.length }}</div>
              <div class="health-panel__meta">最后成功分析时间与帧时间均纳入检查</div>
            </div>
            <div class="health-panel">
              <div class="health-panel__label">最后上报风险传感器</div>
              <div class="health-panel__value">{{ riskySensors.length }}</div>
              <div class="health-panel__meta">依据传感器最后上报时间判定</div>
            </div>
            <div class="health-panel">
              <div class="health-panel__label">网关风险</div>
              <div class="health-panel__value">{{ riskyGateways.length }}</div>
              <div class="health-panel__meta">按 gateway_id 聚合最近活跃时间</div>
            </div>
            <div class="health-panel">
              <div class="health-panel__label">磁盘剩余</div>
              <div class="health-panel__value">{{ formatDisk(overview.storage?.free_gb) }}</div>
              <div class="health-panel__meta">阈值 {{ overview.storage?.warning_threshold_gb ?? '-' }} GB</div>
            </div>
          </div>

          <div class="health-table">
            <div class="health-table__section">
              <div class="health-table__title">摄像头状态</div>
              <div v-for="camera in overview.cameras?.slice(0, 6)" :key="camera.id" class="health-row">
                <div>
                  <div class="health-row__name">{{ camera.name }}</div>
                  <div class="health-row__meta">最后一帧 {{ formatTime(camera.last_frame_at) }} / 最后分析 {{ formatTime(camera.last_analyze_at) }}</div>
                </div>
                <el-tag :type="camera.is_offline_risk ? 'danger' : 'success'">
                  {{ camera.is_offline_risk ? '风险' : '正常' }}
                </el-tag>
              </div>
            </div>
            <div class="health-table__section">
              <div class="health-table__title">传感器状态</div>
              <div v-for="sensor in overview.sensors?.slice(0, 6)" :key="sensor.id" class="health-row">
                <div>
                  <div class="health-row__name">{{ sensor.name }}</div>
                  <div class="health-row__meta">最后上报 {{ formatTime(sensor.last_value_time) }}</div>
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
          <div class="chart-title">报警类型统计</div>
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
            <el-empty v-if="recentAlarms.length === 0" description="暂无报警记录" />
          </div>
        </div>
      </el-col>
    </el-row>
  </div>
</template>

<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { ElCol, ElEmpty, ElIcon, ElRow, ElTag } from 'element-plus'
import { useAlarmStore } from '@/stores/alarm'
import { useOperationsStore } from '@/stores/operations'
import { echarts } from '@/utils/echarts'

const operationsStore = useOperationsStore()
const alarmStore = useAlarmStore()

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
    fire: '火情',
    smoke: '烟雾',
    water_leak: '漏水',
    intrusion: '入侵',
    temp_high: '温度过高',
    temp_low: '温度过低',
    humidity_high: '湿度过高',
    humidity_low: '湿度过低',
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

function handleResize() {
  alarmChart?.resize()
}

async function refresh() {
  await Promise.all([
    operationsStore.fetchOverview(),
    alarmStore.fetchAlarms({ limit: 20, offset: 0 }),
    alarmStore.fetchPendingAlarms(),
    alarmStore.fetchStats()
  ])
  initChart()
}

onMounted(async () => {
  await refresh()
  refreshTimer = window.setInterval(refresh, 15000)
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
