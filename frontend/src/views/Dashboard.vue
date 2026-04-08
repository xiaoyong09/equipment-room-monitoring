<template>
  <div class="page-container dashboard">
    <el-row :gutter="20" class="stat-row">
      <el-col :span="6">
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
      <el-col :span="6">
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
      <el-col :span="6">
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
      <el-col :span="6">
        <div class="stat-card">
          <div class="stat-icon orange">
            <el-icon><CircleCheck /></el-icon>
          </div>
          <div class="stat-info">
            <div class="stat-value">{{ onlineCameraCount }}</div>
            <div class="stat-label">在线/分析中摄像头</div>
          </div>
        </div>
      </el-col>
    </el-row>

    <el-row :gutter="20" class="chart-row">
      <el-col :span="12">
        <div class="chart-container">
          <div class="chart-title">报警类型统计</div>
          <div ref="alarmTypeChart" style="height: 320px;"></div>
        </div>
      </el-col>
      <el-col :span="12">
        <div class="chart-container">
          <div class="chart-title">传感器历史趋势</div>
          <div v-if="hasSensorTrendData" ref="sensorTrendChart" style="height: 320px;"></div>
          <el-empty v-else description="暂无传感器历史数据" />
        </div>
      </el-col>
    </el-row>

    <el-row :gutter="20" class="list-row">
      <el-col :span="14">
        <div class="chart-container">
          <div class="chart-title">最新报警</div>
          <el-table :data="recentAlarms" empty-text="暂无报警记录">
            <el-table-column prop="title" label="标题" />
            <el-table-column prop="alarm_type" label="类型" width="120">
              <template #default="{ row }">
                <el-tag :type="getAlarmTypeTag(row.alarm_type)">
                  {{ getAlarmTypeText(row.alarm_type) }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="status" label="状态" width="100">
              <template #default="{ row }">
                <el-tag :type="getStatusTag(row.status)">
                  {{ getStatusText(row.status) }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="occurred_at" label="发生时间" width="180">
              <template #default="{ row }">
                {{ formatTime(row.occurred_at) }}
              </template>
            </el-table-column>
          </el-table>
        </div>
      </el-col>
      <el-col :span="10">
        <div class="chart-container">
          <div class="chart-title">关键传感器概览</div>
          <div class="sensor-list">
            <div v-for="sensor in sensorSummary" :key="sensor.id" class="sensor-item">
              <div>
                <div class="sensor-name">{{ sensor.name }}</div>
                <div class="sensor-location">{{ sensor.room || '-' }} / {{ sensor.location || '-' }}</div>
              </div>
              <div class="sensor-value">
                {{ sensor.current_value ?? '-' }}{{ sensor.unit || '' }}
              </div>
            </div>
            <el-empty v-if="sensorSummary.length === 0" description="暂无传感器数据" />
          </div>
        </div>
      </el-col>
    </el-row>
  </div>
</template>

<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue'
import {
  ElCol,
  ElEmpty,
  ElIcon,
  ElRow,
  ElTable,
  ElTableColumn,
  ElTag
} from 'element-plus'
import { useAlarmStore } from '@/stores/alarm'
import { useCameraStore } from '@/stores/camera'
import { useSensorStore } from '@/stores/sensor'
import { echarts } from '@/utils/echarts'

const cameraStore = useCameraStore()
const sensorStore = useSensorStore()
const alarmStore = useAlarmStore()

const alarmTypeChart = ref(null)
const sensorTrendChart = ref(null)
const sensorTrendSeries = ref([])
const hasSensorTrendData = ref(false)

let alarmChart = null
let trendChart = null

const cameraCount = computed(() => cameraStore.cameras.length)
const sensorCount = computed(() => sensorStore.sensors.length)
const pendingAlarmCount = computed(() => alarmStore.pendingAlarms.length)
const onlineCameraCount = computed(() =>
  cameraStore.cameras.filter(camera => ['online', 'analyzing'].includes(camera.status)).length
)
const recentAlarms = computed(() => alarmStore.alarms.slice(0, 5))
const sensorSummary = computed(() => sensorStore.sensors.slice(0, 6))

async function loadSensorTrend() {
  const candidates = sensorStore.sensors
    .filter(sensor => ['temperature', 'humidity', 'power', 'ups', 'ac'].includes(sensor.sensor_type))
    .slice(0, 2)

  if (!candidates.length) {
    sensorTrendSeries.value = []
    hasSensorTrendData.value = false
    return
  }

  const histories = await Promise.all(
    candidates.map(async sensor => {
      const history = await sensorStore.getHistory(sensor.id, 24, 50)
      return { sensor, history }
    })
  )

  const series = histories
    .filter(item => item.history.length > 0)
    .map(item => ({
      name: item.sensor.name,
      type: 'line',
      smooth: true,
      data: item.history
        .slice()
        .reverse()
        .map(point => [point.timestamp, point.value])
    }))

  sensorTrendSeries.value = series
  hasSensorTrendData.value = series.length > 0
}

function initCharts() {
  if (alarmTypeChart.value) {
    alarmChart = echarts.init(alarmTypeChart.value)
    const typeStats = alarmStore.stats?.by_type || {}
    alarmChart.setOption({
      tooltip: { trigger: 'item' },
      series: [{
        type: 'pie',
        radius: '70%',
        data: Object.entries(typeStats).map(([name, value]) => ({ name: getAlarmTypeText(name), value }))
      }]
    })
  }

  if (sensorTrendChart.value) {
    trendChart = echarts.init(sensorTrendChart.value)
    trendChart.setOption({
      tooltip: { trigger: 'axis' },
      xAxis: { type: 'time' },
      yAxis: { type: 'value' },
      series: sensorTrendSeries.value
    })
  }
}

function getAlarmTypeTag(type) {
  const map = {
    fire: 'danger',
    smoke: 'warning',
    water_leak: 'info',
    intrusion: 'danger',
    temp_high: 'danger',
    temp_low: 'warning',
    humidity_high: 'warning',
    humidity_low: 'warning'
  }
  return map[type] || 'info'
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
    smoke_sensor: '烟感报警',
    water_leak_sensor: '漏水报警'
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

function formatTime(value) {
  if (!value) {
    return '-'
  }
  return new Date(value).toLocaleString('zh-CN')
}

function handleResize() {
  alarmChart?.resize()
  trendChart?.resize()
}

onMounted(async () => {
  await Promise.all([
    cameraStore.fetchCameras(),
    sensorStore.fetchSensors(),
    alarmStore.fetchAlarms(),
    alarmStore.fetchPendingAlarms(),
    alarmStore.fetchStats()
  ])

  await loadSensorTrend()
  initCharts()
  window.addEventListener('resize', handleResize)
})

onUnmounted(() => {
  window.removeEventListener('resize', handleResize)
  alarmChart?.dispose()
  trendChart?.dispose()
})
</script>

<style scoped lang="scss">
.dashboard {
  .stat-row,
  .chart-row {
    margin-bottom: 20px;
  }
}

.sensor-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.sensor-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 12px 14px;
  background: #f5f7fa;
  border-radius: 8px;
}

.sensor-name {
  font-weight: 600;
  color: #303133;
}

.sensor-location {
  font-size: 12px;
  color: #909399;
  margin-top: 4px;
}

.sensor-value {
  font-size: 18px;
  font-weight: 600;
  color: #303133;
}
</style>
