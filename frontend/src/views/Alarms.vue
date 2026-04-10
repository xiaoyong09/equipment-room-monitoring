<template>
  <div class="page-container">
    <div class="page-header">
      <div>
        <h2 class="page-title">报警记录</h2>
        <div class="page-subtitle">支持确认接警、转派、备注模板与超时提醒</div>
      </div>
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
        <el-table-column label="流程" min-width="220">
          <template #default="{ row }">
            <div class="workflow-cell">
              <div class="workflow-cell__line">处理人：{{ row.handler || row.workflow?.assigned_to || '-' }}</div>
              <div class="workflow-cell__line">截止：{{ formatTime(row.workflow?.due_at) }}</div>
              <div class="workflow-cell__line">
                <el-tag v-if="row.workflow?.is_overdue" type="danger">已超时</el-tag>
                <el-tag v-else-if="row.workflow?.assigned_to" type="warning">已转派</el-tag>
                <el-tag v-else type="info">待确认</el-tag>
              </div>
            </div>
          </template>
        </el-table-column>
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
        <el-table-column prop="occurred_at" label="发生时间" width="180">
          <template #default="{ row }">
            {{ formatTime(row.occurred_at) }}
          </template>
        </el-table-column>
        <el-table-column label="操作" width="380" fixed="right">
          <template #default="{ row }">
            <el-button size="small" @click="openDetail(row)">详情</el-button>
            <el-button
              v-if="row.status === 'pending'"
              type="warning"
              size="small"
              @click="handleAlarm(row)"
            >
              确认接警
            </el-button>
            <el-button size="small" @click="showAssignDialog(row)">转派</el-button>
            <el-button
              v-if="['pending', 'handling'].includes(row.status)"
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

    <el-dialog v-model="detailVisible" title="报警详情" width="860px">
      <div v-loading="detailLoading" class="alarm-detail">
        <div class="alarm-detail__section">
          <div class="alarm-detail__section-title">报警信息</div>
          <div class="alarm-detail__grid">
            <div class="alarm-detail__item">
              <span class="alarm-detail__label">标题</span>
              <span>{{ detailData.alarm?.title || '-' }}</span>
            </div>
            <div class="alarm-detail__item">
              <span class="alarm-detail__label">类型</span>
              <span>{{ getAlarmTypeText(detailData.alarm?.alarm_type) }}</span>
            </div>
            <div class="alarm-detail__item">
              <span class="alarm-detail__label">级别</span>
              <span>{{ getLevelText(detailData.alarm?.level) }}</span>
            </div>
            <div class="alarm-detail__item">
              <span class="alarm-detail__label">来源</span>
              <span>{{ detailData.alarm?.source_name || '-' }}</span>
            </div>
            <div class="alarm-detail__item">
              <span class="alarm-detail__label">机房</span>
              <span>{{ detailData.alarm?.room || '-' }}</span>
            </div>
            <div class="alarm-detail__item">
              <span class="alarm-detail__label">发生时间</span>
              <span>{{ formatTime(detailData.alarm?.occurred_at) }}</span>
            </div>
          </div>
        </div>

        <div class="alarm-detail__section">
          <div class="alarm-detail__section-title">现场截图</div>
          <div v-if="detailData.alarm?.image_url" class="alarm-detail__snapshot">
            <img :src="detailData.alarm.image_url" alt="alarm snapshot">
          </div>
          <div v-else class="alarm-detail__empty">
            {{ snapshotEmptyText }}
          </div>
        </div>

        <div class="alarm-detail__section">
          <div class="alarm-detail__section-title">工单</div>
          <div v-if="detailData.workOrder" class="alarm-detail__grid">
            <div class="alarm-detail__item">
              <span class="alarm-detail__label">工单号</span>
              <span>{{ detailData.workOrder.id }}</span>
            </div>
            <div class="alarm-detail__item">
              <span class="alarm-detail__label">状态</span>
              <span>{{ detailData.workOrder.status || '-' }}</span>
            </div>
            <div class="alarm-detail__item">
              <span class="alarm-detail__label">优先级</span>
              <span>{{ detailData.workOrder.priority || '-' }}</span>
            </div>
            <div class="alarm-detail__item">
              <span class="alarm-detail__label">负责人</span>
              <span>{{ detailData.workOrder.assignee_name || detailData.workOrder.assignee_id || '-' }}</span>
            </div>
            <div class="alarm-detail__item">
              <span class="alarm-detail__label">要求完成</span>
              <span>{{ formatTime(detailData.workOrder.due_at) }}</span>
            </div>
            <div class="alarm-detail__item alarm-detail__item--full">
              <span class="alarm-detail__label">说明</span>
              <span>{{ detailData.workOrder.description || '-' }}</span>
            </div>
          </div>
          <div v-else class="alarm-detail__empty">当前报警还没有关联工单。</div>
        </div>

        <div class="alarm-detail__section">
          <div class="alarm-detail__section-title">通知记录</div>
          <div v-if="detailData.notifications.length" class="alarm-detail__history">
            <div v-for="event in detailData.notifications" :key="event.id" class="alarm-detail__history-item">
              <div class="alarm-detail__history-head">
                <span>{{ event.recipient_name || event.recipient_id || '未命名接收人' }}</span>
                <el-tag size="small" :type="getNotificationStatusTag(event.status)">{{ getNotificationStatusText(event.status) }}</el-tag>
              </div>
              <div class="alarm-detail__history-meta">
                webhook / {{ formatTime(event.sent_at) }} / {{ event.error_message || event.response_excerpt || '-' }}
              </div>
            </div>
          </div>
          <div v-else class="alarm-detail__empty">当前报警没有通知记录。</div>
        </div>
      </div>
    </el-dialog>

    <el-dialog v-model="assignVisible" title="转派报警" width="420px">
      <el-form :model="assignForm" label-width="90px">
        <el-form-item label="转派给">
          <el-input v-model="assignForm.assignee" placeholder="请输入接手人" />
        </el-form-item>
        <el-form-item label="截止分钟">
          <el-input-number v-model="assignForm.due_minutes" :min="1" :max="240" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="assignVisible = false">取消</el-button>
        <el-button type="primary" @click="submitAssign">确定</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="resolveVisible" title="解决报警" width="460px">
      <el-form :model="resolveForm" label-width="90px">
        <el-form-item label="处理人">
          <el-input v-model="resolveForm.handler" placeholder="请输入处理人" />
        </el-form-item>
        <el-form-item label="备注模板">
          <el-select v-model="templateCategory" placeholder="模板分类" clearable class="template-category">
            <el-option v-for="category in templateCategories" :key="category" :label="category" :value="category" />
          </el-select>
          <div class="note-templates">
            <el-button v-for="template in filteredNoteTemplates" :key="template.key" size="small" @click="applyTemplate(template)">
              {{ template.label }}
            </el-button>
          </div>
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
  ElInputNumber,
  ElMessage,
  ElOption,
  ElPagination,
  ElSelect,
  ElTable,
  ElTableColumn,
  ElTag
} from 'element-plus'
import { alarmApi } from '@/utils/api'
import { useAlarmStore } from '@/stores/alarm'
import { useAuthStore } from '@/stores/auth'
import { getAlarmSnapshotEmptyText, getNotificationStatusText, normalizeAlarmDetail } from '@/utils/alarmDetail'
import { getAlarmRoiSummary, getSeverityTagType, getSeverityText } from '@/utils/roiRealtime'

const alarmStore = useAlarmStore()
const authStore = useAuthStore()

const loading = computed(() => alarmStore.loading)
const alarms = computed(() => alarmStore.alarms)
const total = computed(() => alarmStore.total)

const statusFilter = ref('')
const currentPage = ref(1)
const pageSize = ref(20)
const detailVisible = ref(false)
const detailLoading = ref(false)
const detailData = ref(normalizeAlarmDetail())
const snapshotEmptyText = computed(() => getAlarmSnapshotEmptyText(detailData.value))

const assignVisible = ref(false)
const assignId = ref(null)
const assignForm = ref({
  assignee: '',
  due_minutes: 30
})

const resolveVisible = ref(false)
const resolveId = ref(null)
const resolveForm = ref({
  handler: '',
  note: ''
})

const noteTemplates = ref([])
const templateCategory = ref('')
const templateCategories = computed(() =>
  [...new Set((noteTemplates.value || []).map(item => item.category).filter(Boolean))]
)
const filteredNoteTemplates = computed(() => {
  const items = [...(noteTemplates.value || [])]
  items.sort((left, right) => {
    const categoryDelta = String(left.category || '').localeCompare(String(right.category || ''))
    if (categoryDelta !== 0) {
      return categoryDelta
    }
    return String(left.label || '').localeCompare(String(right.label || ''))
  })
  if (!templateCategory.value) {
    return items
  }
  return items.filter(item => item.category === templateCategory.value)
})

async function fetchAlarms() {
  await alarmStore.fetchAlarms({
    status: statusFilter.value,
    limit: pageSize.value,
    offset: (currentPage.value - 1) * pageSize.value
  })
}

async function openDetail(alarm) {
  detailVisible.value = true
  detailLoading.value = true
  detailData.value = normalizeAlarmDetail()
  try {
    detailData.value = normalizeAlarmDetail(await alarmApi.getDetail(alarm.id))
  } catch (error) {
    detailVisible.value = false
    ElMessage.error(error.response?.data?.detail || '加载报警详情失败')
  } finally {
    detailLoading.value = false
  }
}

async function handleAlarm(alarm) {
  try {
    await alarmStore.handleAlarm(alarm.id, { handler: authStore.username || '管理员' })
    ElMessage.success('已确认接警')
    fetchAlarms()
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '操作失败')
  }
}

function showAssignDialog(alarm) {
  assignId.value = alarm.id
  assignForm.value = {
    assignee: alarm.handler || '',
    due_minutes: 30
  }
  assignVisible.value = true
}

async function submitAssign() {
  try {
    await alarmStore.assignAlarm(assignId.value, {
      assignee: assignForm.value.assignee,
      assigned_by: authStore.username || '管理员',
      due_minutes: assignForm.value.due_minutes
    })
    ElMessage.success('转派成功')
    assignVisible.value = false
    fetchAlarms()
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '转派失败')
  }
}

function showResolveDialog(alarm) {
  resolveId.value = alarm.id
  resolveForm.value = { handler: authStore.username || alarm.handler || '', note: alarm.handle_note || '' }
  templateCategory.value = ''
  resolveVisible.value = true
}

async function applyTemplate(template) {
  resolveForm.value.note = template.note
  try {
    await alarmStore.applyNoteTemplate(resolveId.value, {
      template_key: template.key,
      note: template.note
    })
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '应用模板失败')
  }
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
    camera_offline: 'danger',
    sensor_offline: 'warning',
    gateway_offline: 'warning',
    disk_low: 'danger',
    service_anomaly: 'danger'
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
    water_leak_sensor: '漏水报警',
    camera_offline: '摄像头离线',
    sensor_offline: '传感器离线',
    gateway_offline: '网关离线',
    disk_low: '磁盘不足',
    service_anomaly: '服务异常'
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

function getNotificationStatusTag(status) {
  const map = { sent: 'success', failed: 'danger', skipped: 'info' }
  return map[status] || 'warning'
}

function formatTime(value) {
  if (!value) {
    return '-'
  }
  return new Date(value).toLocaleString('zh-CN')
}

onMounted(() => {
  Promise.all([
    fetchAlarms(),
    alarmApi.getNoteTemplates().then((payload) => {
      noteTemplates.value = payload.items || []
    }).catch(() => {
      noteTemplates.value = []
    })
  ])
})
</script>

<style scoped lang="scss">
.page-subtitle {
  margin-top: 4px;
  font-size: 13px;
  color: #64748b;
}

.toolbar {
  margin-bottom: 16px;
}

.pagination {
  margin-top: 20px;
  display: flex;
  justify-content: flex-end;
}

.workflow-cell,
.roi-summary {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.workflow-cell__line,
.roi-summary__meta {
  font-size: 12px;
  color: #64748b;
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

.note-templates {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}

.template-category {
  width: 160px;
}

.alarm-detail {
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.alarm-detail__section {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.alarm-detail__section-title {
  font-size: 15px;
  font-weight: 600;
  color: #0f172a;
}

.alarm-detail__grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}

.alarm-detail__item {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 12px;
  border-radius: 10px;
  background: #f8fafc;
  color: #0f172a;
}

.alarm-detail__item--full {
  grid-column: 1 / -1;
}

.alarm-detail__label {
  font-size: 12px;
  color: #64748b;
}

.alarm-detail__snapshot {
  padding: 12px;
  border-radius: 12px;
  background: #0f172a;
}

.alarm-detail__snapshot img {
  display: block;
  width: 100%;
  max-height: 360px;
  object-fit: contain;
  border-radius: 8px;
}

.alarm-detail__empty {
  padding: 14px;
  border-radius: 10px;
  background: #f8fafc;
  color: #64748b;
}

.alarm-detail__history {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.alarm-detail__history-item {
  padding: 12px;
  border-radius: 10px;
  background: #f8fafc;
}

.alarm-detail__history-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.alarm-detail__history-meta {
  margin-top: 8px;
  font-size: 12px;
  color: #64748b;
}
</style>
