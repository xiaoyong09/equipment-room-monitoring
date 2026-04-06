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
      <div class="header-actions" v-if="camera">
        <el-button @click="refreshDetail">刷新</el-button>
        <el-button v-if="camera.status !== 'analyzing'" type="success" @click="startAnalysis">启动分析</el-button>
        <el-button v-else type="warning" @click="stopAnalysis">停止分析</el-button>
      </div>
    </div>

    <el-row :gutter="20" v-if="camera">
      <el-col :span="14">
        <div class="chart-container">
          <div class="chart-title">最新快照</div>
          <div class="snapshot-box">
            <img v-if="snapshotSrc" :src="snapshotSrc" alt="camera snapshot">
            <el-empty v-else description="暂无快照，请先启动分析后刷新" />
          </div>
        </div>
      </el-col>
      <el-col :span="10">
        <div class="chart-container">
          <div class="chart-title">基础信息</div>
          <el-descriptions :column="1" border>
            <el-descriptions-item label="名称">{{ camera.name }}</el-descriptions-item>
            <el-descriptions-item label="IP地址">{{ camera.ip || '-' }}</el-descriptions-item>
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
            <el-descriptions-item label="模型状态">
              {{ stats?.model_loaded ? '已加载' : '未加载' }}
            </el-descriptions-item>
          </el-descriptions>
        </div>
      </el-col>
    </el-row>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
import { cameraApi } from '@/utils/api'

const route = useRoute()
const camera = ref(null)
const stats = ref(null)
const snapshotSrc = ref('')
const drawMode = ref(false)
const currentRect = ref(null)
const indicatorRois = ref([])
const meterRois = ref([])
const dragStart = ref(null)

function toggleDrawMode() {
  drawMode.value = !drawMode.value
}

function getActiveRois() {
  return drawMode.value ? indicatorRois.value : meterRois.value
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
  return { x, y, width: target.naturalWidth, height: target.naturalHeight }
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

  dragStart.value = { x: point.x, y: point.y }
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
  if (!point) {
    dragStart.value = null
    currentRect.value = null
    return
  }

  const rect = buildRect(dragStart.value, point)
  dragStart.value = null
  currentRect.value = null

  if (rect.width <= 0 || rect.height <= 0) {
    return
  }

  getActiveRois().push(rect)
}

async function loadCamera() {
  camera.value = await cameraApi.get(route.params.id)
}

async function loadStats() {
  try {
    stats.value = await cameraApi.getStats(route.params.id)
  } catch (error) {
    stats.value = null
  }
}

async function loadSnapshot() {
  try {
    const snapshot = await cameraApi.getSnapshot(route.params.id)
    snapshotSrc.value = snapshot?.image ? `data:image/jpeg;base64,${snapshot.image}` : ''
  } catch (error) {
    snapshotSrc.value = ''
  }
}

async function refreshDetail() {
  try {
    await Promise.all([loadCamera(), loadStats(), loadSnapshot()])
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '刷新失败')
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
  const map = { hikvision: '海康威视', ezviz: '萤石', dahua: '大华', uniview: '宇视' }
  return map[type] || type
}

function getStatusTag(status) {
  const map = { online: 'success', offline: 'info', analyzing: 'warning', error: 'danger' }
  return map[status] || 'info'
}

function getStatusText(status) {
  const map = { online: '在线', offline: '离线', analyzing: '分析中', error: '异常' }
  return map[status] || status
}

function formatUptime(seconds) {
  if (!seconds && seconds !== 0) {
    return '-'
  }

  const hours = Math.floor(seconds / 3600)
  const minutes = Math.floor((seconds % 3600) / 60)
  return `${hours}小时${minutes}分钟`
}

onMounted(() => {
  refreshDetail()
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
  min-height: 340px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: #0f172a;
  border-radius: 8px;
  overflow: hidden;
}

.snapshot-box img {
  width: 100%;
  height: auto;
  object-fit: contain;
}
</style>
