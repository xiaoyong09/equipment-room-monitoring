<template>
  <section class="cabinet-verification-summary">
    <div class="cabinet-verification-summary__head">
      <strong>整柜点位核对清单</strong>
      <el-button size="small" :loading="loading" @click="load">刷新清单</el-button>
      <el-button size="small" :loading="exporting" @click="download">下载核对证据包</el-button>
    </div>
    <p>清单与证据包以已保存的配置为准。{{ summary?.scope }}</p>
    <p v-if="error" class="cabinet-verification-summary__error">{{ error }}</p>
    <template v-if="summary">
      <p v-if="summary.counts.enabled === 0">当前没有启用的指示灯或仪表，不计为核对通过。</p>
      <p v-else>
        启用 {{ summary.counts.enabled }} · 样本已核对 {{ summary.counts.checked }} · 待完成 {{ summary.counts.outstanding }}
        · 禁用 {{ summary.counts.disabled }}
      </p>
      <p v-if="summary.counts.unreadable_rule_missing">{{ summary.counts.unreadable_rule_missing }} 个启用点位尚未配置持续不可读提示；打开点位后可添加“不可读规则”。</p>
      <label class="cabinet-verification-summary__filter">
        <input v-model="onlyOutstanding" type="checkbox" />仅显示启用且待完成点位
      </label>
      <div v-for="item in visibleItems" :key="`${item.roi_kind}:${item.roi_id}`" class="cabinet-verification-summary__row">
        <div>
          <strong>{{ item.roi_name || item.roi_id }}</strong>
          <el-tag size="small" :type="item.status === 'checked' && item.enabled ? 'success' : 'warning'">
            {{ item.enabled ? statusLabel(item.status) : `已禁用 · ${statusLabel(item.status)}` }}
          </el-tag>
          <p>{{ item.roi_kind === 'indicator' ? '指示灯' : '仪表' }} · {{ item.algorithm }} {{ item.unit }} · {{ item.coverage.join('，') || '尚无有效核对' }}</p>
          <p v-if="item.template_sources.length">来源：{{ item.template_sources.map(sourceLabel).join('；') }}</p>
          <p>当前通过 {{ item.passed_count }} / 未通过 {{ item.failed_count }} · 历史失效 {{ item.stale_count }}</p>
          <p v-if="item.enabled && !item.unreadable_rule_configured">待补：不可读提示规则</p>
        </div>
        <el-button size="small" @click="emit('select-point', item)">打开点位</el-button>
      </div>
      <p v-if="visibleItems.length === 0">当前筛选下没有点位。</p>
      <p v-if="summary.removed_point_observation_count">已删除点位的 {{ summary.removed_point_observation_count }} 条历史证据仍保留在下载包中。</p>
      <p>{{ summary.other_tasks.audio }}；可见开关 {{ summary.other_tasks.switches }} 处，积水区域 {{ summary.other_tasks.water_leak_rois }} 处，按对应流程验收。</p>
    </template>
  </section>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { ElButton, ElTag } from 'element-plus'
import { cameraApi } from '@/api'

const props = defineProps({ cameraId: { type: String, required: true }, savedRevision: { type: String, default: '' },
  refreshKey: { type: Number, default: 0 } })
const emit = defineEmits(['select-point'])
const summary = ref(null)
const error = ref('')
const loading = ref(false)
const exporting = ref(false)
const onlyOutstanding = ref(true)
let generation = 0
const visibleItems = computed(() => (summary.value?.items || []).filter(item => !onlyOutstanding.value || (item.enabled && item.status !== 'checked')))
const statusLabel = state => ({ checked: '样本核对通过', pending: '待核对', partial: '部分工况已核对', stale: '需重新核对', failed: '存在未通过样本' }[state] || state)
const sourceLabel = source => `${source.template_name} / ${source.cabinet_identity.manufacturer} ${source.cabinet_identity.model} / ${source.cabinet_identity.layout_version} / v${source.cabinet_identity.template_version}`
async function load() {
  const token = ++generation
  loading.value = true
  error.value = ''
  summary.value = null
  try {
    const result = await cameraApi.getPointVerificationSummary(props.cameraId)
    if (token === generation) summary.value = result
  } catch (exc) {
    if (token === generation) error.value = exc.response?.data?.detail || exc.message
  } finally { if (token === generation) loading.value = false }
}
async function download() {
  const token = generation
  exporting.value = true
  error.value = ''
  try {
    const blob = await cameraApi.getPointVerificationReport(props.cameraId)
    if (token !== generation) return
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = 'cabinet-point-verification.zip'
    document.body.append(link)
    link.click()
    link.remove()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  } catch (exc) {
    let detail = exc.response?.data?.detail
    if (exc.response?.data instanceof Blob) {
      try { detail = JSON.parse(await exc.response.data.text()).detail } catch { /* retain request error */ }
    }
    if (token === generation) error.value = detail || exc.message
  } finally { exporting.value = false }
}
watch(() => [props.cameraId, props.savedRevision, props.refreshKey], load, { immediate: true })
</script>

<style scoped>
.cabinet-verification-summary { padding: 16px; margin: 12px 0; border: 1px solid var(--el-border-color); border-radius: 8px; }
.cabinet-verification-summary__head { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
.cabinet-verification-summary p, .cabinet-verification-summary__filter { font-size: 13px; line-height: 1.7; overflow-wrap: anywhere; }
.cabinet-verification-summary__error { color: var(--el-color-danger); }
.cabinet-verification-summary__row { display: flex; align-items: flex-start; justify-content: space-between; gap: 8px; flex-wrap: wrap; padding: 12px 0; border-bottom: 1px solid var(--el-border-color-lighter); }
.cabinet-verification-summary__row > div { min-width: 0; }
.cabinet-verification-summary__row p { margin: 4px 0; }
.cabinet-verification-summary__row strong { margin-right: 8px; }
.cabinet-verification-summary :deep(.el-tag) { white-space: normal; height: auto; line-height: 1.5; }
</style>
