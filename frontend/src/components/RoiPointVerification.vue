<template>
  <section class="point-check">
    <div class="point-check__head">
      <strong>逐点样本核对{{ status?.roi_name ? ` · ${status.roi_name}` : '' }}</strong>
      <el-tag :type="statusType">{{ statusText }}</el-tag>
      <el-button size="small" :loading="loading" @click="load">刷新记录</el-button>
    </div>
    <p>{{ status?.requirement || '先保存该点位的 ROI，再采集画面并核对。' }}</p>
    <p class="point-check__scope">{{ status?.scope || '核对冻结画面的读数和静态亮灭；项目验收需另行验证。' }}</p>
    <p v-if="unsavedChanges" class="point-check__error">当前点位有未保存的改动，请先保存 ROI，再按当前参数采样。</p>
    <p v-if="error" class="point-check__error">{{ error }}</p>
    <p v-if="status">通过 {{ status.passed_count }} / 已核对 {{ status.reviewed_count }}；{{ status.coverage.join('，') }}</p>
    <el-button size="small" type="primary" :disabled="!status || unsavedChanges" :loading="busy" @click="capture">
      冻结画面并识别
    </el-button>
    <template v-if="kind === 'indicator'">
      <p>首次配置可先标注亮、灭样本，再生成颜色与亮度参数建议。保存新参数后，重新采样核对。</p>
      <el-button size="small" :disabled="!status || unsavedChanges || status.reviewed_count < 2" :loading="busy" @click="proposeCalibration">用亮灭样本生成标定建议</el-button>
      <div v-if="calibration">
        <p>HSV 下限 {{ calibration.proposal.hsv_lower.join(', ') }}；上限 {{ calibration.proposal.hsv_upper.join(', ') }}；亮阈值 {{ calibration.proposal.brightness_on_threshold }} / 灭阈值 {{ calibration.proposal.brightness_off_threshold }}</p>
        <p>{{ calibration.message }}</p>
        <div v-if="calibration.replay" class="point-check__replay">
          <strong>{{ calibration.ready ? '来源样本回放通过' : '来源样本回放未通过，不能应用' }}</strong>
          <p>原参数 {{ calibration.replay.before_passed }}/{{ calibration.replay.sample_total }}；建议参数 {{ calibration.replay.after_passed }}/{{ calibration.replay.sample_total }}（同时检查前一状态为亮、灭的结果）</p>
          <p>模拟曝光 ±10% 与 JPEG 压缩：{{ calibration.replay.robustness_failures }} / {{ calibration.replay.robustness_total }} 项不一致</p>
          <p v-for="warning in calibration.replay.warnings" :key="warning">{{ warning }}</p>
          <p>{{ calibration.replay.scope }}</p>
        </div>
        <el-button size="small" :disabled="unsavedChanges || calibration.ready === false" @click="emit('calibration-draft', calibration.proposal)">将标定建议写入 ROI 草稿</el-button>
      </div>
    </template>
    <template v-if="kind === 'meter' && meterType === 'analog'">
      <p>在不同负载下人工核对至少 3 个读数，再按指针角度生成实测标定建议。只在实测区间内插值，保存后重新采样核对。</p>
      <el-button size="small" :disabled="!status || unsavedChanges || status.reviewed_count < 3" :loading="busy" @click="proposeCalibration">用仪表样本生成标定建议</el-button>
      <div v-if="calibration">
        <p>实测读数 {{ calibration.observed_value_min }} — {{ calibration.observed_value_max }}；覆盖量程 {{ Math.round(calibration.scale_coverage_ratio * 100) }}%</p>
        <p>{{ calibration.proposal.angle_calibration_points.map(point => `${Number(point.angle).toFixed(2)}° → ${point.value}`).join('；') }}</p>
        <p>{{ calibration.message }}</p>
        <el-button size="small" :disabled="unsavedChanges" @click="emit('calibration-draft', calibration.proposal)">将仪表标定建议写入 ROI 草稿</el-button>
      </div>
    </template>
    <div v-if="sample" class="point-check__sample">
      <p v-if="sample.result.primary_field">本次数值核对对象：{{ sample.result.primary_field }}；其他显示区仅作辅助展示。</p>
      <p v-for="(field, name) in sample.result.fields || {}" :key="name">显示区 {{ name }}：{{ fieldText(field) }}</p>
      <img :src="`data:image/jpeg;base64,${sample.image}`" alt="本次核对的点位冻结画面" />
      <p>采样时间：{{ formatDate(sample.frame_at) }}；识别结果：{{ recognizedText }}</p>
      <p v-if="sample.result.pointer_angle != null">指针角度：{{ Number(sample.result.pointer_angle).toFixed(2) }}°；置信度：{{ sample.result.pointer_confidence == null ? '未提供' : Number(sample.result.pointer_confidence).toFixed(2) }}</p>
      <p v-if="sample.result.diagnostic_message">{{ sample.result.diagnostic_message }}</p>
      <el-form v-if="!sample.review" label-width="110px" size="small">
        <el-form-item label="核对人"><el-input v-model="draft.operator" maxlength="100" placeholder="填写现场核对人" /></el-form-item>
        <template v-if="kind === 'meter'">
          <el-form-item label="实际读数"><el-input-number v-model="draft.actual_value" :controls="false" /></el-form-item>
          <el-form-item label="允许绝对误差"><el-input-number v-model="draft.tolerance" :min="0" :controls="false" /></el-form-item>
        </template>
        <el-form-item v-else label="画面实际状态">
          <el-select v-model="draft.actual_state" placeholder="人工核对后选择">
            <el-option label="亮" value="on" /><el-option label="灭" value="off" />
          </el-select>
        </el-form-item>
        <el-form-item label="含义与规则">
          <el-checkbox v-model="draft.semantics_confirmed">已核对该点位含义、单位量程及报警规则</el-checkbox>
        </el-form-item>
        <el-form-item label="工况与备注"><el-input v-model="draft.notes" type="textarea" maxlength="2000" placeholder="记录负载、照明等实际条件" /></el-form-item>
        <el-form-item>
          <el-button type="primary" :disabled="unsavedChanges || !draft.semantics_confirmed" :loading="busy" @click="review">保存本次核对</el-button>
        </el-form-item>
      </el-form>
      <p v-else>本次核对{{ sample.review.passed ? '通过' : '未通过' }} · {{ sample.review.operator }} · {{ formatDate(sample.review.reviewed_at) }}</p>
    </div>
    <div v-for="item in status?.items || []" :key="item.id" class="point-check__record">
      <span>{{ formatDate(item.created_at) }} · {{ item.stale ? '配置已失效' : item.review ? (item.review.passed ? '通过' : '未通过') : '待人工核对' }}</span>
      <el-button size="small" link @click="showEvidence(item.id)">查看证据</el-button>
    </div>
  </section>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { ElButton, ElCheckbox, ElForm, ElFormItem, ElInput, ElInputNumber, ElOption, ElSelect, ElTag } from 'element-plus'
import { cameraApi } from '@/api'

const props = defineProps({
  cameraId: { type: String, required: true }, kind: { type: String, required: true },
  meterType: { type: String, default: 'analog' },
  roiId: { type: String, required: true }, savedRevision: { type: String, default: '' },
  unsavedChanges: { type: Boolean, default: false }
})
const emit = defineEmits(['calibration-draft', 'changed'])
const status = ref(null)
const sample = ref(null)
const calibration = ref(null)
const loading = ref(false)
const busy = ref(false)
const error = ref('')
const draft = ref({})
let generation = 0
const context = () => [props.cameraId, props.kind, props.roiId]
const statusText = computed(() => props.unsavedChanges ? '配置待保存' : ({
  pending: '待核对', partial: '部分工况已核对', checked: '样本核对通过', stale: '需重新核对', failed: '存在未通过样本'
}[status.value?.status] || '待配置'))
const statusType = computed(() => !props.unsavedChanges && status.value?.status === 'checked' ? 'success' : 'warning')
const recognizedText = computed(() => {
  const result = sample.value?.result || {}
  if (result.quality_ok !== true || ['unavailable', 'unknown', 'unstable'].includes(result.state)) return '不可判读'
  return props.kind === 'meter'
    ? result.value == null ? '不可判读' : `${result.value} ${sample.value?.point_configuration?.unit || ''}`
    : ({ on: '亮', off: '灭' }[result.state] || '不可判读')
})
function resetDraft() {
  // Do not prefill human truth from the algorithm's result.
  draft.value = { operator: draft.value.operator || '', actual_value: undefined, tolerance: undefined,
    actual_state: '', semantics_confirmed: false, notes: '' }
}
function message(exc) { return exc.response?.data?.detail || exc.message || '点位核对操作失败' }
function fieldText(field) { return field?.raw_text || (field?.value ?? '不可判读') }
function formatDate(value) {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? String(value || '') : date.toLocaleString('zh-CN', { hour12: false })
}
async function load() {
  const token = ++generation
  loading.value = true
  error.value = ''
  status.value = null
  sample.value = null
  calibration.value = null
  try {
    const result = await cameraApi.getPointVerification(...context())
    if (token === generation) status.value = result
  } catch (exc) {
    if (token === generation) error.value = message(exc)
  } finally {
    if (token === generation) loading.value = false
  }
}
async function capture() {
  const token = generation
  busy.value = true
  error.value = ''
  try {
    const result = await cameraApi.capturePointVerification(...context(), { configuration_signature: status.value.configuration_signature })
    if (token !== generation) return
    sample.value = result
    resetDraft()
    const nextStatus = await cameraApi.getPointVerification(...context())
    if (token === generation) {
      status.value = nextStatus
      emit('changed')
    }
  } catch (exc) { if (token === generation) error.value = message(exc) }
  finally { busy.value = false }
}
async function review() {
  const token = generation
  busy.value = true
  error.value = ''
  try {
    const result = await cameraApi.reviewPointVerification(...context(), sample.value.id, draft.value)
    if (token !== generation) return
    status.value = result
    emit('changed')
    const evidence = await cameraApi.getPointVerificationEvidence(...context(), sample.value.id)
    if (token === generation) sample.value = evidence
  } catch (exc) { if (token === generation) error.value = message(exc) }
  finally { busy.value = false }
}
async function showEvidence(id) {
  const token = generation
  try {
    const result = await cameraApi.getPointVerificationEvidence(...context(), id)
    if (token !== generation) return
    sample.value = result
    resetDraft()
  } catch (exc) { if (token === generation) error.value = message(exc) }
}
async function proposeCalibration() {
  const token = generation
  busy.value = true
  error.value = ''
  calibration.value = null
  try {
    const result = await cameraApi.createPointCalibrationDraft(...context())
    if (token === generation) calibration.value = result
  } catch (exc) { if (token === generation) error.value = message(exc) }
  finally { busy.value = false }
}
watch(() => [...context(), props.savedRevision], load, { immediate: true })
</script>

<style scoped>
.point-check { padding: 16px; margin: 12px 0; border: 1px solid var(--el-border-color); border-radius: 8px; min-width: 0; }
.point-check__head { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.point-check p { font-size: 13px; line-height: 1.6; overflow-wrap: anywhere; }
.point-check :deep(.el-button) { white-space: normal; height: auto; min-height: 24px; max-width: 100%; }
.point-check :deep(.el-checkbox) { white-space: normal; height: auto; }
.point-check :deep(.el-checkbox__label) { white-space: normal; }
.point-check :deep(.el-tag) { white-space: normal; height: auto; line-height: 1.5; }
.point-check__scope { color: var(--el-text-color-secondary); }
.point-check__error { color: var(--el-color-warning-dark-2); }
.point-check__sample { margin-top: 12px; }
.point-check__sample img { max-width: 100%; max-height: 280px; object-fit: contain; border: 1px solid var(--el-border-color); }
.point-check__record { display: flex; justify-content: space-between; gap: 8px; flex-wrap: wrap; font-size: 12px; padding: 4px 0; }
.point-check__replay { padding: 10px; margin: 8px 0; border-left: 3px solid var(--el-color-primary); background: var(--el-fill-color-light); }
</style>
