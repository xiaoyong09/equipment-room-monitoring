<template>
  <div class="page-container external-roi-page">
    <div class="page-header">
      <div>
        <h2 class="page-title">外部 ROI 识别预览</h2>
        <div class="external-roi-page__subtitle">{{ cameraTitle }}</div>
      </div>
      <div class="external-roi-page__actions">
        <el-button :icon="Back" @click="backToCamera">返回详情</el-button>
        <el-button :icon="Refresh" :loading="loading" @click="loadPreviewContext">刷新当前截图</el-button>
      </div>
    </div>

    <el-alert
      class="external-roi-page__alert"
      type="info"
      :closable="false"
      title="该页面只做外部服务识别预览，不保存摄像机、ROI、报警、读数或工单数据。"
    />

    <div class="external-roi-page__layout" v-loading="loading">
      <section class="chart-container external-roi-page__snapshot">
        <div class="chart-title">预览图片</div>
        <div class="external-roi-page__upload">
          <el-upload
            :auto-upload="false"
            :show-file-list="false"
            accept="image/*"
            :on-change="handleImageUpload"
          >
            <el-button>上传图片</el-button>
          </el-upload>
          <el-button :disabled="!uploadedImageBase64" @click="useSnapshotImage">使用当前截图</el-button>
          <el-tag effect="plain">{{ imageSourceText }}</el-tag>
        </div>
        <img v-if="previewImageSrc" :src="previewImageSrc" alt="ROI 预览图片" />
        <el-empty v-else :description="snapshotEmptyText" />
      </section>

      <section class="chart-container external-roi-page__panel">
        <div class="chart-title">预览配置</div>
        <div class="external-roi-page__counts">
          <el-tag effect="plain">指示灯 {{ previewState.counts.indicators }}</el-tag>
          <el-tag effect="plain">仪表 {{ previewState.counts.meters }}</el-tag>
          <el-tag effect="plain">开关 {{ previewState.counts.switches }}</el-tag>
        </div>
        <ExternalRoiServicePreviewPanel
          :camera-id="route.params.id"
          :image-base64="activeImageBase64"
          :indicator-rois="previewState.indicator_rois"
          :meter-rois="previewState.meter_rois"
          :switch-rois="previewState.switch_rois"
          @preview-done="handlePreviewDone"
        />
      </section>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Back, Refresh } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { cameraApi } from '@/api'
import ExternalRoiServicePreviewPanel from '@/components/ExternalRoiServicePreviewPanel.vue'
import {
  buildExternalRoiPreviewCameraState,
  extractImageBase64
} from '@/utils/roiRecognitionServicePreview'
import { getDisplayCameraName } from '@/utils/monitorDisplay'

const route = useRoute()
const router = useRouter()

const loading = ref(false)
const camera = ref(null)
const snapshot = ref({})
const uploadedImageBase64 = ref('')
const previewState = ref(buildExternalRoiPreviewCameraState())

const cameraTitle = computed(() => getDisplayCameraName(camera.value || { id: route.params.id }))
const snapshotBase64 = computed(() => extractImageBase64(snapshot.value?.image || ''))
const activeImageBase64 = computed(() => uploadedImageBase64.value || previewState.value.image_base64)
const previewImageSrc = computed(() => (activeImageBase64.value ? `data:image/jpeg;base64,${activeImageBase64.value}` : ''))
const imageSourceText = computed(() => (uploadedImageBase64.value ? '使用上传图片' : '使用当前截图'))
const snapshotEmptyText = computed(() => {
  if (snapshot.value?.available === false) {
    return '当前摄像机没有可用快照，可上传本地图片继续预览'
  }
  return '请刷新当前截图或上传本地图片'
})

async function loadPreviewContext() {
  loading.value = true
  try {
    const [cameraResponse, snapshotResponse] = await Promise.all([
      cameraApi.get(route.params.id),
      cameraApi.getSnapshot(route.params.id, { skipErrorLog: true })
    ])
    camera.value = cameraResponse
    snapshot.value = snapshotResponse || {}
    previewState.value = buildExternalRoiPreviewCameraState(cameraResponse, snapshotResponse)
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '外部 ROI 预览上下文加载失败')
  } finally {
    loading.value = false
  }
}

function handleImageUpload(file) {
  const raw = file?.raw
  if (!raw) {
    return false
  }
  const reader = new FileReader()
  reader.onload = () => {
    uploadedImageBase64.value = extractImageBase64(String(reader.result || ''))
    ElMessage.success('已使用上传图片进行预览。')
  }
  reader.onerror = () => {
    ElMessage.error('图片读取失败。')
  }
  reader.readAsDataURL(raw)
  return false
}

function useSnapshotImage() {
  uploadedImageBase64.value = ''
  if (!snapshotBase64.value) {
    ElMessage.warning('当前没有可用截图。')
  }
}

function handlePreviewDone(response) {
  const count = Array.isArray(response?.result?.items) ? response.result.items.length : 0
  ElMessage.success(`外部 ROI 预览完成，返回 ${count} 条结果。`)
}

function backToCamera() {
  router.push({ name: 'CameraDetail', params: { id: route.params.id } })
}

onMounted(() => {
  loadPreviewContext()
})
</script>

<style scoped lang="scss">
.external-roi-page__subtitle {
  margin-top: 4px;
  color: #64748b;
  font-size: 13px;
}

.external-roi-page__actions,
.external-roi-page__counts,
.external-roi-page__upload {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  align-items: center;
}

.external-roi-page__alert {
  margin-bottom: 16px;
}

.external-roi-page__layout {
  display: grid;
  grid-template-columns: minmax(320px, 0.9fr) minmax(420px, 1.1fr);
  gap: 16px;
  align-items: start;
}

.external-roi-page__upload {
  margin-bottom: 12px;
}

.external-roi-page__snapshot img {
  width: 100%;
  max-height: 520px;
  object-fit: contain;
  background: #0f172a;
  border-radius: 6px;
}

.external-roi-page__panel :deep(.external-roi-preview-panel) {
  margin-top: 12px;
}

@media (max-width: 980px) {
  .external-roi-page__layout {
    grid-template-columns: 1fr;
  }
}
</style>
