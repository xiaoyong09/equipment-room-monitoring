<template>
  <div class="page-container">
    <div class="page-header">
      <div>
        <h2 class="page-title">报警记录</h2>
        <div class="page-subtitle">支持确认接警、转派、备注模板与超时提醒</div>
      </div>
    </div>

    <div class="sla-overview">
      <div class="sla-overview__item">
        <span>开放告警</span>
        <strong>{{ slaSummary?.open_total || 0 }}</strong>
      </div>
      <div class="sla-overview__item sla-overview__item--danger">
        <span>已超时</span>
        <strong>{{ slaSummary?.overdue_total || 0 }}</strong>
      </div>
      <div class="sla-overview__item sla-overview__item--warning">
        <span>即将到期</span>
        <strong>{{ slaSummary?.due_soon_total || 0 }}</strong>
      </div>
      <div class="sla-overview__item">
        <span>未分配</span>
        <strong>{{ slaSummary?.unassigned_total || 0 }}</strong>
      </div>
      <div class="sla-overview__item">
        <span>优先队列</span>
        <strong>{{ slaSummary?.priority_total || 0 }}</strong>
      </div>
      <div class="sla-overview__meta">
        最久超时：{{ formatDuration(slaSummary?.oldest_overdue_seconds || 0) }}
      </div>
    </div>

    <div class="quality-overview">
      <div class="quality-overview__item">
        <span>复核覆盖率</span>
        <strong>{{ formatRate(alarmQuality.review_coverage_rate) }}</strong>
      </div>
      <div class="quality-overview__item">
        <span>误报率</span>
        <strong>{{ formatRate(alarmReview.false_positive_rate) }}</strong>
      </div>
      <div class="quality-overview__item">
        <span>多源确认</span>
        <strong>{{ alarmQuality.multi_source_confirmed_total || 0 }}</strong>
      </div>
      <div class="quality-overview__item">
        <span>待补证据</span>
        <strong>{{ alarmQuality.single_source_pending_total || 0 }}</strong>
      </div>
      <div class="quality-overview__item quality-overview__item--warning">
        <span>校准建议</span>
        <strong>{{ alarmRecommendations.length }}</strong>
      </div>
    </div>

    <div class="quality-overview">
      <div class="quality-overview__item quality-overview__item--warning">
        <span>待人工复核</span>
        <strong>{{ reviewQueue.pending_total || 0 }}</strong>
      </div>
      <div class="quality-overview__item">
        <span>距 95% 复核</span>
        <strong>{{ reviewQueue.required_to_reach_95pct || 0 }}</strong>
      </div>
    </div>

    <div class="table-container">
      <div class="toolbar">
        <el-radio-group v-model="slaView" size="small" class="sla-view-switch" @change="handleSlaViewChange">
          <el-radio-button value="all">全部 {{ total }}</el-radio-button>
          <el-radio-button value="priority">优先队列 {{ slaSummary?.priority_total || 0 }}</el-radio-button>
          <el-radio-button value="overdue">已超时 {{ slaSummary?.overdue_total || 0 }}</el-radio-button>
          <el-radio-button value="due_soon">即将到期 {{ slaSummary?.due_soon_total || 0 }}</el-radio-button>
          <el-radio-button value="unassigned">未分配 {{ slaSummary?.unassigned_total || 0 }}</el-radio-button>
          <el-radio-button value="review">人工复核 {{ reviewQueue.pending_total || 0 }}</el-radio-button>
        </el-radio-group>
        <el-select v-model="statusFilter" placeholder="状态筛选" clearable @change="fetchAlarms">
          <el-option label="待处理" value="pending" />
          <el-option label="处理中" value="handling" />
          <el-option label="已解决" value="resolved" />
          <el-option label="已关闭" value="closed" />
        </el-select>
      </div>

      <el-table :data="displayedAlarms" v-loading="loading && slaView === 'all'">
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
        <el-table-column label="证据" min-width="150">
          <template #default="{ row }">
            <el-tag
              size="small"
              :type="row.data?.correlation?.evidence_state === 'multi_source_confirmed' ? 'success' : 'info'"
            >
              {{ row.data?.correlation?.evidence_state === 'multi_source_confirmed'
                ? `多源确认 (${row.data.correlation.source_types.join(' + ')})`
                : '单源待确认' }}
            </el-tag>
          </template>
        </el-table-column>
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
              <div v-if="getAlarmRoiSummary(row).expected" class="roi-summary__meta">正常状态：{{ getAlarmRoiSummary(row).expected }}</div>
              <div class="roi-summary__meta">阈值：{{ getAlarmRoiSummary(row).threshold }}</div>
              <div v-if="getAlarmRoiSummary(row).qualityStatus && getAlarmRoiSummary(row).qualityStatus !== 'normal'" class="roi-summary__meta">
                质量状态：{{ getAlarmRoiSummary(row).qualityStatus }}
              </div>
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
        <el-table-column label="操作" width="600" fixed="right">
          <template #default="{ row }">
            <el-button size="small" @click="openDetail(row)">详情</el-button>
            <el-button
              v-if="['pending', 'handling'].includes(row.status)"
              size="small"
              type="success"
              @click="reviewAlarm(row, 'true_positive')"
            >
              确认有效
            </el-button>
            <el-button
              v-if="['pending', 'handling'].includes(row.status)"
              size="small"
              type="warning"
              @click="reviewAlarm(row, 'false_positive')"
            >
              标记误报
            </el-button>
            <el-button
              v-if="row.workflow?.is_overdue"
              type="danger"
              size="small"
              :loading="escalatingAlarmId === row.id"
              @click="quickEscalate(row)"
            >
              一键升级
            </el-button>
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

      <div v-if="slaView === 'all'" class="pagination">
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
          <div class="alarm-detail__section-title">鐜板満褰曢煶</div>
          <div v-if="detailData.alarm?.audio_url" class="alarm-detail__audio">
            <audio :src="detailData.alarm.audio_url" controls preload="none" class="alarm-detail__audio-player"></audio>
            <a :href="detailData.alarm.audio_url" target="_blank" rel="noopener" class="alarm-detail__audio-link">涓嬭浇褰曢煶</a>
          </div>
          <div v-else class="alarm-detail__empty">
            {{ audioEmptyText }}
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
              <span>{{ getWorkOrderStatusText(detailData.workOrder.status) }}</span>
            </div>
            <div class="alarm-detail__item">
              <span class="alarm-detail__label">优先级</span>
              <span>{{ getWorkOrderPriorityText(detailData.workOrder.priority) }}</span>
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

        <div v-if="hasRoiSummary(detailData.alarm)" class="alarm-detail__section">
          <div class="alarm-detail__section-title">ROI 语义</div>
          <div class="alarm-detail__grid">
            <div class="alarm-detail__item">
              <span class="alarm-detail__label">ROI</span>
              <span>{{ getAlarmRoiSummary(detailData.alarm).name }}</span>
            </div>
            <div class="alarm-detail__item">
              <span class="alarm-detail__label">当前状态</span>
              <span>{{ getAlarmRoiSummary(detailData.alarm).value }}</span>
            </div>
            <div class="alarm-detail__item">
              <span class="alarm-detail__label">正常状态</span>
              <span>{{ getAlarmRoiSummary(detailData.alarm).expected || '-' }}</span>
            </div>
            <div class="alarm-detail__item">
              <span class="alarm-detail__label">阈值</span>
              <span>{{ getAlarmRoiSummary(detailData.alarm).threshold }}</span>
            </div>
            <div class="alarm-detail__item">
              <span class="alarm-detail__label">质量状态</span>
              <span>{{ getAlarmRoiSummary(detailData.alarm).qualityStatus || '-' }}</span>
            </div>
          </div>
        </div>

        <div class="alarm-detail__section">
          <div class="alarm-detail__section-title">通知记录</div>
          <div class="alarm-detail__notification-summary">
            <div>
              <span>通知总数</span>
              <strong>{{ alarmNotificationSummary.total }}</strong>
            </div>
            <div>
              <span>已送达</span>
              <strong>{{ alarmNotificationSummary.sent_total }}</strong>
            </div>
            <div>
              <span>发送失败</span>
              <strong>{{ alarmNotificationSummary.failed_total }}</strong>
            </div>
            <div>
              <span>重试次数</span>
              <strong>{{ alarmNotificationSummary.retry_total }}</strong>
            </div>
          </div>
          <div v-if="detailData.notifications.length" class="alarm-detail__history">
            <div v-for="event in detailData.notifications" :key="event.id" class="alarm-detail__history-item">
              <div class="alarm-detail__history-head">
                <span>{{ event.recipient_name || event.recipient_id || '未命名接收人' }}</span>
                <el-tag size="small" :type="getNotificationStatusTag(event.status)">{{ getNotificationStatusText(event.status) }}</el-tag>
              </div>
              <div class="alarm-detail__history-meta">
                回调 / {{ formatTime(event.last_attempt_at || event.sent_at) }} / 尝试 {{ event.attempt_count || 1 }} 次 / {{ event.error_message || event.response_excerpt || '-' }}
              </div>
              <div v-if="event.status === 'failed'" class="alarm-detail__history-actions">
                <el-button
                  size="small"
                  type="warning"
                  :loading="retryingNotificationId === event.id"
                  @click="retryNotification(event)"
                >
                  重试通知
                </el-button>
              </div>
            </div>
          </div>
          <div v-else class="alarm-detail__empty">当前报警没有通知记录。</div>
        </div>
      </div>

      <div class="alarm-detail__section">
        <div class="alarm-detail__section-title">处置证据</div>
        <div class="alarm-detail__evidence-form">
          <el-select v-model="evidenceForm.type" class="alarm-detail__evidence-type" placeholder="证据类型">
            <el-option label="现场抓拍" value="snapshot" />
            <el-option label="照片" value="photo" />
            <el-option label="截图" value="screenshot" />
            <el-option label="备注" value="note" />
          </el-select>
          <el-input v-model="evidenceForm.label" class="alarm-detail__evidence-label" placeholder="证据标题" />
          <el-input v-model="evidenceForm.uri" class="alarm-detail__evidence-uri" placeholder="可选链接或文件路径" />
          <el-input v-model="evidenceForm.note" class="alarm-detail__evidence-note" type="textarea" :rows="2" placeholder="处置说明" />
          <el-button type="primary" :loading="evidenceSubmitting" @click="submitEvidence">留存证据</el-button>
        </div>
        <div class="alarm-detail__evidence-toolbar">
          <el-select v-model="evidenceTypeFilter" class="alarm-detail__evidence-filter" clearable placeholder="筛选类型">
            <el-option label="现场抓拍" value="snapshot" />
            <el-option label="照片" value="photo" />
            <el-option label="截图" value="screenshot" />
            <el-option label="备注" value="note" />
          </el-select>
          <el-input v-model="evidenceKeywordFilter" class="alarm-detail__evidence-keyword" clearable placeholder="按标题、说明或链接搜索" />
          <el-button @click="resetEvidenceFilters">重置筛选</el-button>
          <div class="alarm-detail__evidence-count">
            显示 {{ filteredDetailEvidence.length }} / {{ detailEvidenceTotal }} 条
          </div>
        </div>
        <div v-if="filteredDetailEvidence.length" class="alarm-detail__history">
          <div v-for="item in filteredDetailEvidence" :key="item.id" class="alarm-detail__history-item">
            <div class="alarm-detail__history-head">
              <span>{{ item.label || item.type || '证据' }}</span>
              <el-tag size="small">{{ item.type || '-' }}</el-tag>
            </div>
            <div class="alarm-detail__history-meta">
              {{ formatTime(item.captured_at) }} / {{ item.captured_by || '系统' }} / {{ item.uri || item.note || '-' }}
            </div>
          </div>
        </div>
        <div v-else-if="detailEvidenceTotal > 0" class="alarm-detail__empty">当前筛选条件下没有匹配的证据。</div>
        <div v-else class="alarm-detail__empty">当前告警尚未留存处置证据。</div>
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
  ElRadioButton,
  ElRadioGroup,
  ElSelect,
  ElTable,
  ElTableColumn,
  ElTag
} from 'element-plus'
import { alarmApi } from '@/api'
import { useAlarmStore } from '@/stores/alarm'
import { useAuthStore } from '@/stores/auth'
import {
  filterAlarmEvidence,
  getAlarmAudioEmptyText,
  getAlarmSnapshotEmptyText,
  getNotificationStatusText,
  getWorkOrderPriorityText,
  getWorkOrderStatusText,
  normalizeAlarmDetail
} from '@/utils/alarmDetail'
import { buildAlarmNotificationSummary } from '@/utils/alarmNotificationStats'
import { getAlarmRoiSummary, getSeverityTagType, getSeverityText } from '@/utils/roiRealtime'

const alarmStore = useAlarmStore()
const authStore = useAuthStore()

const loading = computed(() => alarmStore.loading)
const alarms = computed(() => alarmStore.alarms)
const total = computed(() => alarmStore.total)
const slaSummary = computed(() => alarmStore.slaSummary || {})
const alarmStats = computed(() => alarmStore.stats || {})
const alarmQuality = computed(() => alarmStats.value.quality || {})
const alarmReview = computed(() => alarmStats.value.review || {})
const alarmRecommendations = computed(() => Array.isArray(alarmStats.value.recommendations) ? alarmStats.value.recommendations : [])
const reviewQueue = ref({})
const slaView = ref('all')
const slaSampleLimit = 50

const slaViewItems = computed(() => {
  const summary = slaSummary.value || {}
  switch (slaView.value) {
    case 'priority':
      return Array.isArray(summary.priority_items) ? summary.priority_items : []
    case 'overdue':
      return Array.isArray(summary.overdue_items) ? summary.overdue_items : []
    case 'due_soon':
      return Array.isArray(summary.due_soon_items) ? summary.due_soon_items : []
    case 'unassigned':
      return Array.isArray(summary.unassigned_items) ? summary.unassigned_items : []
    case 'review':
      return Array.isArray(reviewQueue.value.items) ? reviewQueue.value.items : []
    default:
      return alarms.value
  }
})
const displayedAlarms = computed(() => slaViewItems.value)

const statusFilter = ref('')
const currentPage = ref(1)
const pageSize = ref(20)
const detailVisible = ref(false)
const detailLoading = ref(false)
const detailData = ref(normalizeAlarmDetail())
const snapshotEmptyText = computed(() => getAlarmSnapshotEmptyText(detailData.value))
const audioEmptyText = computed(() => getAlarmAudioEmptyText(detailData.value))
const detailEvidence = computed(() => {
  const items = detailData.value.alarm?.workflow?.evidence
  return Array.isArray(items) ? items : []
})
const detailEvidenceTotal = computed(() => detailEvidence.value.length)
const evidenceTypeFilter = ref('')
const evidenceKeywordFilter = ref('')
const filteredDetailEvidence = computed(() => filterAlarmEvidence(detailEvidence.value, {
  type: evidenceTypeFilter.value,
  keyword: evidenceKeywordFilter.value
}))
const alarmNotificationSummary = computed(() => buildAlarmNotificationSummary(detailData.value.notifications))
const evidenceSubmitting = ref(false)
const retryingNotificationId = ref('')
const escalatingAlarmId = ref('')
const evidenceForm = ref({
  type: 'snapshot',
  label: '',
  uri: '',
  note: ''
})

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
  await Promise.all([
    alarmStore.fetchAlarms({
      status: statusFilter.value,
      limit: pageSize.value,
      offset: (currentPage.value - 1) * pageSize.value
    }),
    refreshSlaSummary(),
    refreshReviewQueue(),
    alarmStore.fetchStats(30)
  ])
}

async function refreshSlaSummary() {
  await alarmStore.fetchSlaSummary({ due_soon_minutes: 15, sample_limit: slaSampleLimit })
}

async function refreshReviewQueue() {
  try {
    reviewQueue.value = await alarmApi.getReviewQueue({ days: 30, limit: slaSampleLimit })
  } catch (error) {
    reviewQueue.value = {}
    ElMessage.error(error.response?.data?.detail || 'Failed to load manual review queue')
  }
}

async function handleSlaViewChange() {
  currentPage.value = 1
  if (slaView.value === 'review') {
    await refreshReviewQueue()
  } else if (slaView.value !== 'all') {
    await refreshSlaSummary()
  }
}

async function openDetail(alarm) {
  detailVisible.value = true
  detailLoading.value = true
  detailData.value = normalizeAlarmDetail()
  resetEvidenceFilters()
  resetEvidenceForm(alarm)
  try {
    detailData.value = normalizeAlarmDetail(await alarmApi.getDetail(alarm.id))
    resetEvidenceForm(detailData.value.alarm)
  } catch (error) {
    detailVisible.value = false
    ElMessage.error(error.response?.data?.detail || '加载报警详情失败')
  } finally {
    detailLoading.value = false
  }
}

function resetEvidenceForm(alarm = {}) {
  evidenceForm.value = {
    type: alarm?.image_url ? 'snapshot' : 'note',
    label: alarm?.image_url ? 'Snapshot' : 'Disposition note',
    uri: alarm?.image_url || '',
    note: ''
  }
}

function resetEvidenceFilters() {
  evidenceTypeFilter.value = ''
  evidenceKeywordFilter.value = ''
}

async function submitEvidence() {
  const alarmId = detailData.value.alarm?.id
  if (!alarmId) {
    return
  }
  evidenceSubmitting.value = true
  try {
    await alarmApi.addEvidence(alarmId, {
      ...evidenceForm.value,
      captured_by: authStore.username || detailData.value.alarm?.handler || 'admin',
      metadata: { source: 'alarm_detail' }
    })
    detailData.value = normalizeAlarmDetail(await alarmApi.getDetail(alarmId))
    resetEvidenceForm(detailData.value.alarm)
    fetchAlarms()
    refreshSlaSummary()
    ElMessage.success('Evidence saved')
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || 'Failed to save evidence')
  } finally {
    evidenceSubmitting.value = false
  }
}

async function retryNotification(event) {
  const alarmId = detailData.value.alarm?.id
  if (!alarmId || !event?.id) {
    return
  }
  retryingNotificationId.value = event.id
  try {
    await alarmApi.retryNotification(alarmId, event.id)
    detailData.value = normalizeAlarmDetail(await alarmApi.getDetail(alarmId))
    ElMessage.success('通知已重试')
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '通知重试失败')
  } finally {
    retryingNotificationId.value = ''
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

async function reviewAlarm(alarm, classification) {
  try {
    await alarmStore.reviewAlarm(alarm.id, {
      classification,
      reviewer: authStore.username || 'admin',
      reason: classification === 'false_positive' ? 'operator_review' : 'operator_confirmed',
      note: classification === 'false_positive' ? 'Marked as false positive by operator.' : 'Confirmed as a valid alarm by operator.'
    })
    ElMessage.success(classification === 'false_positive' ? '已标记为误报' : '已标记为有效告警')
    await fetchAlarms()
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '复核操作失败')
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

async function quickEscalate(alarm) {
  if (!alarm?.id) {
    return
  }
  escalatingAlarmId.value = alarm.id
  try {
    await alarmStore.escalateAlarm(alarm.id, {
      assigned_by: authStore.username || '管理员'
    })
    ElMessage.success('已按分发规则升级')
    await fetchAlarms()
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '升级失败，请先检查告警分发联系人')
  } finally {
    escalatingAlarmId.value = ''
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

function formatDuration(seconds) {
  const totalSeconds = Math.max(0, Number(seconds || 0))
  if (totalSeconds <= 0) {
    return '-'
  }
  const hours = Math.floor(totalSeconds / 3600)
  const minutes = Math.floor((totalSeconds % 3600) / 60)
  if (hours > 0) {
    return `${hours}h ${minutes}m`
  }
  return `${minutes}m`
}

function formatRate(value) {
  return `${(Math.max(0, Math.min(1, Number(value || 0))) * 100).toFixed(1)}%`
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
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  margin-bottom: 16px;
}

.sla-overview {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr)) auto;
  gap: 12px;
  align-items: stretch;
  margin-bottom: 16px;
}

.quality-overview {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 16px;
}

.quality-overview__item {
  padding: 12px 14px;
  border: 1px solid #dbe5ef;
  border-radius: 8px;
  background: #ffffff;
}

.quality-overview__item span {
  display: block;
  font-size: 12px;
  color: #64748b;
}

.quality-overview__item strong {
  display: block;
  margin-top: 6px;
  font-size: 20px;
  color: #0f172a;
}

.quality-overview__item--warning strong {
  color: #b45309;
}

.sla-overview__item,
.sla-overview__meta {
  padding: 12px 14px;
  border-radius: 10px;
  background: #f8fafc;
}

.sla-overview__item {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.sla-overview__item span,
.sla-overview__meta {
  font-size: 12px;
  color: #64748b;
}

.sla-overview__item strong {
  font-size: 22px;
  line-height: 1.1;
  color: #0f172a;
}

.sla-overview__item--danger strong {
  color: #dc2626;
}

.sla-overview__item--warning strong {
  color: #d97706;
}

.sla-overview__meta {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  white-space: nowrap;
}

.sla-view-switch {
  flex: 1 1 auto;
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

.alarm-detail__audio {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.alarm-detail__audio-player {
  width: 100%;
}

.alarm-detail__audio-link {
  width: fit-content;
  color: #2563eb;
  text-decoration: none;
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

.alarm-detail__notification-summary {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
  margin-bottom: 10px;
}

.alarm-detail__notification-summary > div {
  padding: 10px 12px;
  border-radius: 8px;
  background: #f8fafc;
}

.alarm-detail__notification-summary span {
  display: block;
  font-size: 12px;
  color: #64748b;
}

.alarm-detail__notification-summary strong {
  display: block;
  margin-top: 6px;
  font-size: 20px;
  color: #0f172a;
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

.alarm-detail__history-actions {
  margin-top: 10px;
}

.alarm-detail__evidence-form {
  display: grid;
  grid-template-columns: 130px minmax(0, 1fr);
  gap: 10px;
  align-items: start;
}

.alarm-detail__evidence-toolbar {
  display: grid;
  grid-template-columns: minmax(130px, 180px) minmax(220px, 1fr) auto auto;
  gap: 10px;
  align-items: center;
  margin: 12px 0;
}

.alarm-detail__evidence-count {
  color: #64748b;
  font-size: 13px;
}

.alarm-detail__evidence-uri,
.alarm-detail__evidence-note {
  grid-column: 1 / -1;
}

.alarm-detail__evidence-form .el-button {
  width: fit-content;
}
</style>
