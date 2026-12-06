<template>
  <div class="ai-model-center">
    <section class="page-panel">
      <div class="page-panel__header">
        <div>
          <h2>大模型与推理资源</h2>
          <p>管理 Copilot 大模型开关、文案生成、算力状态和推理资源策略。</p>
        </div>
        <el-button :loading="loading" @click="loadAll">刷新</el-button>
      </div>

      <div class="layout-grid">
        <div class="section-box">
          <div class="section-title">大模型配置</div>
          <el-form label-position="top">
            <el-form-item label="启用大模型">
              <el-switch v-model="llmForm.enabled" />
            </el-form-item>
            <el-form-item label="Provider">
              <el-select v-model="llmForm.provider" filterable allow-create clearable>
                <el-option label="OpenAI Compatible" value="openai_compatible" />
                <el-option label="Local Runtime" value="local" />
                <el-option label="Azure OpenAI" value="azure_openai" />
              </el-select>
            </el-form-item>
            <el-form-item label="Model">
              <el-input v-model="llmForm.model" placeholder="例如 gpt-4.1-mini 或本地模型名" />
            </el-form-item>
            <el-form-item label="API Key">
              <el-input v-model="llmForm.api_key" show-password placeholder="留空则保留已有密钥" />
              <div class="field-hint">当前状态：{{ llmConfig.api_key_set ? '已设置' : '未设置' }}</div>
            </el-form-item>
            <el-form-item label="本地模型地址">
              <el-input v-model="llmForm.local_model_url" placeholder="http://127.0.0.1:11434/v1/chat/completions" />
            </el-form-item>
            <div class="switch-row">
              <el-checkbox v-model="llmForm.parse_enabled">Copilot 可选 LLM 解析</el-checkbox>
              <el-checkbox v-model="llmForm.copywriting_enabled">启用文案生成</el-checkbox>
            </div>
            <el-form-item label="超时秒数">
              <el-input-number v-model="llmForm.timeout_seconds" :min="1" :max="60" />
            </el-form-item>
            <el-button type="primary" :loading="savingConfig" @click="saveLlmConfig">保存配置</el-button>
          </el-form>
        </div>

        <div class="section-box">
          <div class="section-title">算力监控</div>
          <div class="metric-grid">
            <div>
              <span>CPU</span>
              <strong>{{ formatPercent(compute.host?.cpu_load_percent) }}</strong>
            </div>
            <div>
              <span>内存</span>
              <strong>{{ formatPercent(compute.host?.memory?.used_percent) }}</strong>
            </div>
            <div>
              <span>GPU</span>
              <strong>{{ compute.gpu?.available ? `${compute.gpu.device_count} 个` : '未检测' }}</strong>
            </div>
            <div>
              <span>队列</span>
              <strong>{{ compute.inference?.queue_length ?? '-' }}</strong>
            </div>
          </div>
          <div class="status-list">
            <div>
              <span>视觉模型</span>
              <strong>{{ compute.inference?.active_visual_model || '-' }}</strong>
            </div>
            <div>
              <span>模型加载</span>
              <el-tag :type="compute.inference?.model_loaded ? 'success' : 'warning'">
                {{ compute.inference?.model_loaded ? '已就绪' : '未确认' }}
              </el-tag>
            </div>
            <div>
              <span>LLM 状态</span>
              <el-tag :type="llmConfig.status?.ready ? 'success' : 'info'">
                {{ llmConfig.status?.ready ? '已配置' : '未启用' }}
              </el-tag>
            </div>
          </div>
        </div>
      </div>
    </section>

    <section class="page-panel">
      <div class="section-title">文案生成</div>
      <div class="copywriting-grid">
        <el-select v-model="copyForm.kind">
          <el-option label="报警通知文案" value="alarm_notification" />
          <el-option label="验收报告摘要" value="acceptance_summary" />
          <el-option label="整改建议" value="remediation_advice" />
          <el-option label="现场复测说明" value="retest_instruction" />
        </el-select>
        <el-input v-model="copyForm.room" placeholder="机房/位置" />
        <el-input v-model="copyForm.subject" placeholder="主题，例如 漏水识别" />
        <el-input v-model="copyForm.severity" placeholder="级别" />
        <el-button type="primary" :loading="generatingCopy" @click="generateCopy">生成</el-button>
      </div>
      <el-input v-model="copyResult" type="textarea" :rows="4" readonly />
    </section>

    <section class="page-panel">
      <div class="section-title">模型推理资源策略</div>
      <el-table :data="policyRows" border>
        <el-table-column prop="name" label="资源" width="180" />
        <el-table-column label="启用" width="100">
          <template #default="scope">
            <el-switch v-if="scope?.row" v-model="scope.row.enabled" />
          </template>
        </el-table-column>
        <el-table-column prop="role" label="用途" min-width="220" />
        <el-table-column prop="fallback" label="回退策略" min-width="180" />
      </el-table>
      <div class="policy-actions">
        <el-button type="primary" :loading="savingPolicy" @click="savePolicy">保存策略</el-button>
      </div>
    </section>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { systemApi } from '@/api'

const loading = ref(false)
const savingConfig = ref(false)
const savingPolicy = ref(false)
const generatingCopy = ref(false)
const llmConfig = ref({})
const compute = ref({})
const policy = ref({})
const copyResult = ref('')

const llmForm = ref({
  enabled: false,
  provider: '',
  model: '',
  api_key: '',
  local_model_url: '',
  parse_enabled: false,
  copywriting_enabled: true,
  timeout_seconds: 8,
})

const copyForm = ref({
  kind: 'alarm_notification',
  room: '设备机房',
  subject: '设备异常',
  severity: 'warning',
})

const policyRows = computed({
  get() {
    return Object.entries(policy.value || {}).map(([key, value]) => ({
      key,
      name: getPolicyName(key),
      enabled: Boolean(value?.enabled),
      role: value?.role || '',
      fallback: value?.fallback || '',
    }))
  },
  set(rows) {
    policy.value = Object.fromEntries((rows || []).map(row => [row.key, {
      enabled: Boolean(row.enabled),
      role: row.role,
      fallback: row.fallback,
    }]))
  }
})

function getPolicyName(key) {
  const map = {
    local_visual_model: '本地视觉模型',
    external_roi_service: '外部 ROI 服务',
    llm_service: 'LLM 服务',
  }
  return map[key] || key
}

function formatPercent(value) {
  if (value === null || value === undefined || value === '') return '-'
  return `${value}%`
}

function applyLlmConfig(config) {
  llmConfig.value = config || {}
  llmForm.value = {
    enabled: Boolean(config?.enabled),
    provider: config?.provider || '',
    model: config?.model || '',
    api_key: '',
    local_model_url: config?.local_model_url || '',
    parse_enabled: Boolean(config?.parse_enabled),
    copywriting_enabled: config?.copywriting_enabled !== false,
    timeout_seconds: Number(config?.timeout_seconds || 8),
  }
}

async function loadAll() {
  loading.value = true
  try {
    const [llm, computeStatus, inferencePolicy] = await Promise.all([
      systemApi.getAiLlmConfig(),
      systemApi.getAiComputeStatus(),
      systemApi.getAiInferencePolicy(),
    ])
    applyLlmConfig(llm)
    compute.value = computeStatus || {}
    policy.value = inferencePolicy?.policy || {}
  } catch (error) {
    ElMessage.error(error?.response?.data?.detail || error?.message || 'AI 模型中心加载失败')
  } finally {
    loading.value = false
  }
}

async function saveLlmConfig() {
  savingConfig.value = true
  try {
    const next = await systemApi.updateAiLlmConfig(llmForm.value)
    applyLlmConfig(next)
    ElMessage.success('大模型配置已保存')
  } catch (error) {
    ElMessage.error(error?.response?.data?.detail || error?.message || '大模型配置保存失败')
  } finally {
    savingConfig.value = false
  }
}

async function generateCopy() {
  generatingCopy.value = true
  try {
    const result = await systemApi.generateAiCopywriting({
      kind: copyForm.value.kind,
      context: {
        room: copyForm.value.room,
        subject: copyForm.value.subject,
        severity: copyForm.value.severity,
      },
    })
    copyResult.value = result?.content || ''
  } catch (error) {
    ElMessage.error(error?.response?.data?.detail || error?.message || '文案生成失败')
  } finally {
    generatingCopy.value = false
  }
}

async function savePolicy() {
  savingPolicy.value = true
  try {
    const rows = policyRows.value
    const nextPolicy = Object.fromEntries(rows.map(row => [row.key, {
      enabled: Boolean(row.enabled),
      role: row.role,
      fallback: row.fallback,
    }]))
    const result = await systemApi.updateAiInferencePolicy(nextPolicy)
    policy.value = result?.policy || nextPolicy
    ElMessage.success('推理资源策略已保存')
  } catch (error) {
    ElMessage.error(error?.response?.data?.detail || error?.message || '推理资源策略保存失败')
  } finally {
    savingPolicy.value = false
  }
}

onMounted(loadAll)
</script>

<style scoped lang="scss">
.ai-model-center {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.page-panel {
  background: #fff;
  border-radius: 8px;
  padding: 18px;
  box-shadow: 0 2px 10px rgba(15, 23, 42, 0.06);
}

.page-panel__header {
  display: flex;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 16px;
}

.page-panel__header h2 {
  margin: 0 0 6px;
  font-size: 20px;
}

.page-panel__header p,
.field-hint {
  margin: 0;
  color: #64748b;
  font-size: 12px;
}

.layout-grid {
  display: grid;
  grid-template-columns: minmax(320px, 1fr) minmax(320px, 1fr);
  gap: 16px;
}

.section-box {
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  padding: 14px;
}

.section-title {
  margin-bottom: 12px;
  color: #0f172a;
  font-weight: 700;
}

.switch-row {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  margin-bottom: 16px;
}

.metric-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
}

.metric-grid > div,
.status-list > div {
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  padding: 12px;
  background: #f8fafc;
}

.metric-grid span,
.status-list span {
  display: block;
  color: #64748b;
  font-size: 12px;
}

.metric-grid strong,
.status-list strong {
  display: block;
  margin-top: 4px;
  color: #0f172a;
  font-size: 18px;
}

.status-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 12px;
}

.copywriting-grid {
  display: grid;
  grid-template-columns: 180px 1fr 1fr 140px auto;
  gap: 10px;
  margin-bottom: 12px;
}

.policy-actions {
  display: flex;
  justify-content: flex-end;
  margin-top: 12px;
}

@media (max-width: 980px) {
  .layout-grid,
  .copywriting-grid,
  .metric-grid {
    grid-template-columns: 1fr;
  }
}
</style>
