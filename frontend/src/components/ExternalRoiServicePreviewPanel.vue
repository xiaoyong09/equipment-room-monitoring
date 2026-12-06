<template>
  <section class="external-roi-preview-panel">
    <div class="external-roi-preview-panel__header">
      <h3 class="external-roi-preview-panel__title">外部 ROI 服务预览</h3>
      <div class="external-roi-preview-panel__actions">
        <el-button :icon="Refresh" :loading="statusLoading" @click="loadStatus">检查状态</el-button>
        <el-button
          type="primary"
          plain
          :icon="VideoPlay"
          :loading="previewLoading"
          :disabled="!canPreviewSingle"
          @click="runSinglePreview"
        >
          单 ROI 预览
        </el-button>
        <el-button
          type="primary"
          :icon="VideoPlay"
          :loading="previewLoading"
          :disabled="!canPreviewBatch"
          @click="runBatchPreview"
        >
          批量预览
        </el-button>
      </div>
    </div>

    <div class="external-roi-preview-panel__controls">
      <el-select v-model="selectedType" class="external-roi-preview-panel__select" size="small">
        <el-option label="仪表" value="meter" />
        <el-option label="指示灯" value="indicator" />
        <el-option label="开关" value="switch" />
      </el-select>
      <el-select
        v-model="selectedRoiId"
        class="external-roi-preview-panel__select"
        size="small"
        clearable
        placeholder="全部启用 ROI"
      >
        <el-option
          v-for="roi in roiOptions"
          :key="roi.value"
          :label="roi.label"
          :value="roi.value"
        />
      </el-select>
      <el-tag :type="statusSummary.type" effect="plain">{{ statusSummary.text }}</el-tag>
    </div>

    <el-alert
      v-if="payloadError"
      class="external-roi-preview-panel__alert"
      type="warning"
      :closable="false"
      :title="payloadError"
    />

    <el-table
      v-if="previewSummary.items.length"
      class="external-roi-preview-panel__table"
      :data="previewSummary.items"
      size="small"
      border
    >
      <el-table-column prop="roi_type" label="类型" width="110" />
      <el-table-column prop="roi_id" label="ROI" min-width="140" />
      <el-table-column prop="state" label="状态" width="120" />
      <el-table-column prop="value" label="数值" width="120" />
      <el-table-column prop="confidence" label="置信度" width="120" />
      <el-table-column label="异常" width="110">
        <template #default="{ row }">
          <el-tag :type="row.is_abnormal ? 'danger' : 'success'" size="small" effect="plain">
            {{ row.is_abnormal ? '是' : '否' }}
          </el-tag>
        </template>
      </el-table-column>
    </el-table>
    <el-empty v-else class="external-roi-preview-panel__empty" :description="previewSummary.text" />
  </section>
</template>

<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { Refresh, VideoPlay } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { cameraApi, roiRecognitionServiceApi } from '@/api'
import {
  buildExternalRoiPreviewBatchPayload,
  buildExternalRoiPreviewItems,
  summarizeExternalRoiPreviewResult,
  summarizeRoiRecognitionServiceStatus
} from '@/utils/roiRecognitionServicePreview'

const props = defineProps({
  cameraId: {
    type: [Number, String],
    default: ''
  },
  imageBase64: {
    type: String,
    default: ''
  },
  roiType: {
    type: String,
    default: 'meter'
  },
  roiId: {
    type: String,
    default: ''
  },
  indicatorRois: {
    type: Array,
    default: () => []
  },
  meterRois: {
    type: Array,
    default: () => []
  },
  switchRois: {
    type: Array,
    default: () => []
  }
})

const emit = defineEmits(['status-loaded', 'preview-done', 'preview-failed'])

const selectedType = ref(props.roiType || 'meter')
const selectedRoiId = ref(props.roiId || '')
const statusLoading = ref(false)
const previewLoading = ref(false)
const status = ref({ configured: false })
const previewResponse = ref({})

const roiCollections = computed(() => ({
  indicator: props.indicatorRois,
  meter: props.meterRois,
  switch: props.switchRois
}))

const roiOptions = computed(() => {
  const source = Array.isArray(roiCollections.value[selectedType.value])
    ? roiCollections.value[selectedType.value]
    : []
  return source
    .filter(item => item && (item.enabled ?? true))
    .map(item => {
      const value = String(item.id || item.roi_id || '')
      return {
        value,
        label: item.name || item.label || value
      }
    })
    .filter(item => item.value)
})

const selectedPreviewItems = computed(() => buildExternalRoiPreviewItems({
  roiType: selectedType.value,
  roiId: selectedRoiId.value,
  indicatorRois: props.indicatorRois,
  meterRois: props.meterRois,
  switchRois: props.switchRois
}))

const batchPreviewItems = computed(() => buildExternalRoiPreviewItems({
  roiType: selectedType.value,
  roiId: '',
  indicatorRois: props.indicatorRois,
  meterRois: props.meterRois,
  switchRois: props.switchRois
}))

const selectedPayloadState = computed(() => buildExternalRoiPreviewBatchPayload(props.imageBase64, selectedPreviewItems.value))
const batchPayloadState = computed(() => buildExternalRoiPreviewBatchPayload(props.imageBase64, batchPreviewItems.value))
const payloadError = computed(() => (selectedPayloadState.value.ok ? '' : selectedPayloadState.value.message))
const statusSummary = computed(() => summarizeRoiRecognitionServiceStatus(status.value))
const previewSummary = computed(() => summarizeExternalRoiPreviewResult(previewResponse.value))
const serviceReady = computed(() => Boolean(props.cameraId) && status.value.ok === true)
const canPreviewSingle = computed(() => serviceReady.value && Boolean(selectedRoiId.value) && selectedPayloadState.value.ok)
const canPreviewBatch = computed(() => serviceReady.value && batchPayloadState.value.ok)

watch(() => props.roiType, value => {
  selectedType.value = value || 'meter'
})

watch(() => props.roiId, value => {
  selectedRoiId.value = value || ''
})

watch(selectedType, () => {
  selectedRoiId.value = ''
  previewResponse.value = {}
})

async function loadStatus() {
  statusLoading.value = true
  try {
    status.value = await roiRecognitionServiceApi.status()
    emit('status-loaded', status.value)
  } catch (error) {
    status.value = {
      configured: true,
      ok: false,
      message: error.response?.data?.detail || error.message || 'ROI 识别服务状态检查失败'
    }
    emit('status-loaded', status.value)
  } finally {
    statusLoading.value = false
  }
}

async function runPreview(payloadState) {
  if (!payloadState.ok) {
    ElMessage.warning(payloadState.message)
    return
  }
  previewLoading.value = true
  try {
    const response = await cameraApi.previewExternalRoiRecognitionBatch(props.cameraId, payloadState.payload)
    previewResponse.value = response
    emit('preview-done', response)
  } catch (error) {
    const failed = {
      ok: false,
      message: error.response?.data?.detail || error.message || '外部 ROI 预览失败'
    }
    previewResponse.value = failed
    emit('preview-failed', failed)
    ElMessage.error(failed.message)
  } finally {
    previewLoading.value = false
  }
}

function runSinglePreview() {
  runPreview(selectedPayloadState.value)
}

function runBatchPreview() {
  runPreview(batchPayloadState.value)
}

onMounted(() => {
  loadStatus()
})
</script>

<style scoped lang="scss">
.external-roi-preview-panel {
  padding: 16px 0;
  border-top: 1px solid #e5e7eb;
}

.external-roi-preview-panel__header,
.external-roi-preview-panel__controls {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.external-roi-preview-panel__title {
  margin: 0;
  font-size: 16px;
  font-weight: 700;
  color: #111827;
}

.external-roi-preview-panel__actions,
.external-roi-preview-panel__controls {
  display: flex;
  gap: 8px;
}

.external-roi-preview-panel__controls {
  margin-top: 12px;
  justify-content: flex-start;
}

.external-roi-preview-panel__select {
  width: 180px;
}

.external-roi-preview-panel__alert,
.external-roi-preview-panel__table,
.external-roi-preview-panel__empty {
  margin-top: 12px;
}
</style>
