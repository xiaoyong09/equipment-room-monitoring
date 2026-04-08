<template>
  <div class="page-container">
    <div class="page-header">
      <h2 class="page-title">报警记录</h2>
    </div>

    <div class="table-container">
      <div class="toolbar">
        <el-select v-model="statusFilter" placeholder="状态筛选" clearable @change="fetchAlarms">
          <el-option label="待处理" value="pending" />
          <el-option label="处理中" value="handling" />
          <el-option label="已解决" value="resolved" />
          <el-option label="已关闭" value="closed" />
        </el-select>
      </div>

      <el-table :data="alarms" v-loading="loading">
        <el-table-column prop="title" label="报警标题" min-width="220" show-overflow-tooltip />
        <el-table-column prop="alarm_type" label="类型" width="120">
          <template #default="{ row }">
            <el-tag :type="getAlarmTypeTag(row.alarm_type)">{{ getAlarmTypeText(row.alarm_type) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="level" label="级别" width="100">
          <template #default="{ row }">
            <el-tag :type="getLevelTag(row.level)">{{ getLevelText(row.level) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="source_name" label="来源" width="140" />
        <el-table-column label="ROI 详情" min-width="240">
          <template #default="{ row }">
            <div v-if="hasRoiSummary(row)" class="roi-summary">
              <div class="roi-summary__head">
                <span class="roi-summary__name">{{ getAlarmRoiSummary(row).name }}</span>
                <el-tag size="small" :type="getSeverityTagType(getAlarmRoiSummary(row).severity)">
                  {{ getSeverityText(getAlarmRoiSummary(row).severity) }}
                </el-tag>
              </div>
              <div class="roi-summary__meta">当前值：{{ getAlarmRoiSummary(row).value }}</div>
              <div class="roi-summary__meta">阈值：{{ getAlarmRoiSummary(row).threshold }}</div>
            </div>
            <span v-else>-</span>
          </template>
        </el-table-column>
        <el-table-column prop="room" label="机房" width="120" />
        <el-table-column prop="status" label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="getStatusTag(row.status)">{{ getStatusText(row.status) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="handler" label="处理人" width="100" />
        <el-table-column prop="occurred_at" label="发生时间" width="180">
          <template #default="{ row }">
            {{ formatTime(row.occurred_at) }}
          </template>
        </el-table-column>
        <el-table-column label="操作" width="240" fixed="right">
          <template #default="{ row }">
            <el-button
              v-if="row.status === 'pending'"
              type="warning"
              size="small"
              @click="handleAlarm(row)"
            >
              处理
            </el-button>
            <el-button
              v-if="row.status === 'handling'"
              type="success"
              size="small"
              @click="showResolveDialog(row)"
            >
              解决
            </el-button>
            <el-button
              v-if="row.status === 'pending'"
              type="info"
              size="small"
              @click="ignoreAlarm(row.id)"
            >
              忽略
            </el-button>
            <el-button
              v-if="row.status === 'resolved'"
              type="info"
              size="small"
              @click="closeAlarm(row.id)"
            >
              关闭
            </el-button>
          </template>
        </el-table-column>
      </el-table>

      <div class="pagination">
        <el-pagination
          v-model:current-page="currentPage"
          v-model:page-size="pageSize"
          :total="total"
          :page-sizes="[10, 20, 50, 100]"
          layout="total, sizes, prev, pager, next"
          @size-change="fetchAlarms"
          @current-change="fetchAlarms"
        />
      </div>
    </div>

    <el-dialog v-model="resolveVisible" title="解决报警" width="420px">
      <el-form :model="resolveForm" label-width="90px">
        <el-form-item label="处理人">
          <el-input v-model="resolveForm.handler" placeholder="请输入处理人" />
        </el-form-item>
        <el-form-item label="处理备注">
          <el-input v-model="resolveForm.note" type="textarea" rows="3" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="resolveVisible = false">取消</el-button>
        <el-button type="primary" @click="submitResolve">确定</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import {
  ElButton,
  ElDialog,
  ElForm,
  ElFormItem,
  ElInput,
  ElMessage,
  ElOption,
  ElPagination,
  ElSelect,
  ElTable,
  ElTableColumn,
  ElTag
} from 'element-plus'
import { useAlarmStore } from '@/stores/alarm'
import { getAlarmRoiSummary, getSeverityTagType, getSeverityText } from '@/utils/roiRealtime'

const alarmStore = useAlarmStore()

const loading = computed(() => alarmStore.loading)
const alarms = computed(() => alarmStore.alarms)
const total = computed(() => alarmStore.total)

const statusFilter = ref('')
const currentPage = ref(1)
const pageSize = ref(20)

const resolveVisible = ref(false)
const resolveId = ref(null)
const resolveForm = ref({
  handler: '',
  note: ''
})

async function fetchAlarms() {
  await alarmStore.fetchAlarms({
    status: statusFilter.value,
    limit: pageSize.value,
    offset: (currentPage.value - 1) * pageSize.value
  })
}

async function handleAlarm(alarm) {
  try {
    await alarmStore.handleAlarm(alarm.id, { handler: '当前用户' })
    ElMessage.success('已开始处理')
    fetchAlarms()
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '操作失败')
  }
}

function showResolveDialog(alarm) {
  resolveId.value = alarm.id
  resolveForm.value = { handler: '', note: '' }
  resolveVisible.value = true
}

async function submitResolve() {
  try {
    await alarmStore.resolveAlarm(resolveId.value, resolveForm.value)
    ElMessage.success('报警已解决')
    resolveVisible.value = false
    fetchAlarms()
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '操作失败')
  }
}

async function closeAlarm(id) {
  try {
    await alarmStore.closeAlarm(id)
    ElMessage.success('报警已关闭')
    fetchAlarms()
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '操作失败')
  }
}

async function ignoreAlarm(id) {
  try {
    await alarmStore.ignoreAlarm(id)
    ElMessage.success('报警已忽略')
    fetchAlarms()
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '操作失败')
  }
}

function hasRoiSummary(alarm) {
  return Boolean(alarm?.data?.roi)
}

function getAlarmTypeTag(type) {
  const map = {
    fire: 'danger',
    smoke: 'warning',
    water_leak: 'info',
    intrusion: 'danger',
    abnormal: 'warning',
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
    abnormal: '异常',
    temp_high: '温度过高',
    temp_low: '温度过低',
    humidity_high: '湿度过高',
    humidity_low: '湿度过低',
    smoke_sensor: '烟感报警',
    water_leak_sensor: '漏水报警'
  }
  return map[type] || type
}

function getLevelTag(level) {
  const map = { critical: 'danger', error: 'danger', warning: 'warning', info: 'info' }
  return map[level] || 'info'
}

function getLevelText(level) {
  const map = { critical: '严重', error: '错误', warning: '警告', info: '提示' }
  return map[level] || level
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

onMounted(() => {
  fetchAlarms()
})
</script>

<style scoped lang="scss">
.toolbar {
  margin-bottom: 16px;
}

.pagination {
  margin-top: 20px;
  display: flex;
  justify-content: flex-end;
}

.roi-summary {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.roi-summary__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.roi-summary__name {
  font-weight: 600;
  color: #0f172a;
}

.roi-summary__meta {
  font-size: 12px;
  color: #64748b;
}
</style>
