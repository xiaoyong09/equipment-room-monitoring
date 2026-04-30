<template>
  <div class="page-container">
    <div class="page-header">
      <h2 class="page-title">系统健康</h2>
      <div class="health-actions">
        <el-button @click="loadHealth">刷新</el-button>
        <el-button type="primary" :loading="exporting" @click="downloadFieldDiagnostics">一键现场诊断包</el-button>
      </div>
    </div>

    <div class="health-summary">
      <div class="health-summary__status" :class="{ 'health-summary__status--blocked': hasBlockingIssues }">
        {{ hasBlockingIssues ? '需要处理' : '运行就绪' }}
      </div>
      <div class="health-summary__meta">检查时间 {{ formatTime(readiness.checked_at) }}</div>
    </div>

    <div class="health-grid" v-loading="loading">
      <div v-for="row in healthRows" :key="row.key" class="health-card">
        <div class="health-card__head">
          <span class="health-card__label">{{ row.label }}</span>
          <el-tag :type="row.ok ? 'success' : 'danger'" size="small">{{ row.ok ? 'OK' : 'FAIL' }}</el-tag>
        </div>
        <div class="health-card__value">{{ row.value }}</div>
      </div>
    </div>

    <div class="chart-container">
      <div class="chart-title">阻塞项</div>
      <div v-for="issue in readiness.issues" :key="issue.check" class="health-issue">
        <div class="health-issue__check">{{ issue.check }}</div>
        <div class="health-issue__message">{{ issue.message }}</div>
      </div>
      <div v-if="!hasBlockingIssues" class="diagnostics-empty">暂无阻塞项</div>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { ElButton, ElMessage, ElTag } from 'element-plus'
import { systemApi } from '@/utils/api'
import { buildHealthRows, hasHealthBlockingIssues } from '@/utils/systemHealth'

const loading = ref(false)
const exporting = ref(false)
const readiness = ref({ checks: {}, issues: [], checked_at: null })
const healthRows = computed(() => buildHealthRows(readiness.value))
const hasBlockingIssues = computed(() => hasHealthBlockingIssues(readiness.value))

async function loadHealth() {
  loading.value = true
  try {
    readiness.value = await systemApi.getReadiness()
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '加载系统健康失败')
  } finally {
    loading.value = false
  }
}

async function downloadFieldDiagnostics() {
  exporting.value = true
  try {
    window.open(systemApi.getFieldDiagnosticsDownloadUrl(), '_blank')
    ElMessage.success('已生成自动脱敏现场诊断包')
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '生成诊断包失败')
  } finally {
    exporting.value = false
  }
}

function formatTime(value) {
  if (!value) {
    return '-'
  }
  return new Date(value).toLocaleString('zh-CN')
}

onMounted(() => {
  loadHealth()
})
</script>

<style scoped lang="scss">
.health-actions {
  display: flex;
  gap: 10px;
}

.health-summary {
  margin-bottom: 16px;
  padding: 12px 0;
  border-bottom: 1px solid #e5e7eb;
}

.health-summary__status {
  font-size: 22px;
  font-weight: 700;
  color: #16a34a;
}

.health-summary__status--blocked {
  color: #dc2626;
}

.health-summary__meta,
.health-card__value,
.health-issue__message {
  margin-top: 4px;
  color: #64748b;
  font-size: 13px;
  word-break: break-all;
}

.health-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
  gap: 12px;
  margin-bottom: 16px;
}

.health-card {
  min-height: 96px;
  padding: 14px;
  border-radius: 8px;
  border: 1px solid #e5e7eb;
  background: #fff;
}

.health-card__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.health-card__label,
.health-issue__check {
  font-weight: 600;
  color: #0f172a;
}

.health-issue {
  padding: 10px 0;
  border-bottom: 1px solid #e5e7eb;
}
</style>
